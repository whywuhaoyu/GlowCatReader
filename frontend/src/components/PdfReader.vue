<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,shallowRef,watch} from 'vue'
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Columns2, FileSearch, FileText, List, LoaderCircle, Maximize, Minimize, Minus, Moon, MoveHorizontal, PanelLeft, Plus, Search, Sun, X } from 'lucide-vue-next'
import PdfPageNavigator from './PdfPageNavigator.vue'
import '../reader-pdf.css'
import {syncPreference} from '../preferences_sync'
import type {PDFDocumentLoadingTask,PDFPageProxy,RenderTask,TextLayer} from 'pdfjs-dist'
import type { BookSelection } from '../book_types'
import {loadPdf,LocalPdfResources,matchQuote,pdfText,quoteLocation,quoteOffsets,quoteRange,selectedLocation,
  type PdfDocument,type PdfAnchor,type PdfLocation,type ReaderPosition,type ReaderSelection} from '../pdf_reader'

// 横向记录视口中心在纸面上的比例，不依赖上次窗口像素宽度。
type FitMode='width'|'page'|'custom'
type PdfView=ReaderPosition&{fitMode?:FitMode}
const props=withDefaults(defineProps<{url:string;title:string;viewTarget?:HTMLElement;toolTarget?:HTMLElement;initialState:ReaderPosition;initialAnnotation?:Mark&{quote:string};bookDirectoryOpen?:boolean;selected?:BookSelection|null;fullscreen?:boolean;comparison?:boolean}>(),{bookDirectoryOpen:undefined})
const emit=defineEmits<{state:[value:ReaderPosition];selection:[value:ReaderSelection|null];availability:[value:boolean];readable:[value:boolean];endVisible:[value:boolean];ready:[pages:number];lookup:[origin:PdfView];anchor:[id:string,value:PdfLocation];'reveal-quote':[];'toggle-book-directory':[];'toggle-fullscreen':[event:MouseEvent]}>()
const host=ref<HTMLElement>(),scrollArea=ref<HTMLElement>(),canvasHost=ref<HTMLElement>(),textLayer=ref<HTMLElement>(),paper=ref<HTMLElement>()
const doc=shallowRef<PdfDocument|null>(null),page=ref(1),pageInput=ref(1),zoom=ref(1),baseWidth=ref(640),paintedWidth=ref(640),height=ref(900)
const loading=ref(true),painting=ref(false),error=ref(''),hint=ref(''),hasText=ref(false),directory=ref(false),searchOpen=ref(false),query=ref(''),searching=ref(false)
const nightFilter=ref(false),availableHeight=ref(0),panelWidth=ref(0)
const railChoice=ref<boolean|null>(null),wideWindow=ref(window.innerWidth>=1100)
// 切换容器只移动同一组按钮。查找和窄窗展开完整工具行，避免压缩书名或遮住页码。
const wideTools=ref(window.innerWidth>=1240)
const toolsInHeader=computed(()=>!!props.toolTarget&&wideTools.value&&!searchOpen.value)
const viewInHeader=computed(()=>!!props.viewTarget&&wideWindow.value)
const showThumbnails=computed(()=>count.value>1&&!directory.value&&!props.bookDirectoryOpen&&panelWidth.value>=540&&(railChoice.value??panelWidth.value>=1120))
const zoomInput=ref(100),fitMode=ref<FitMode>('width')
const columnsOpen=ref(false)
const columnGroups=[{label:'双栏',names:['左栏','右栏']},{label:'三栏',names:['左栏','中栏','右栏']}]
const pageField=ref<HTMLInputElement>(),selectionLow=ref(false)
const fitLimitNotice='此页过长，缩至最小比例 25% 后仍需上下滚动。'
function wholePageScale(width:number,naturalHeight:number){
  if(!availableHeight.value||!naturalHeight)return 1
  // 纸面上下各 24 px，留 2 px 消化画布取整。缩放仍按版面可用宽度计算。
  const limit=Math.floor((availableHeight.value-50)*width/naturalHeight)
  return Math.min(1,Math.floor(limit*100/baseWidth.value)/100)
}
const fitZoom=computed(()=>wholePageScale(paintedWidth.value,height.value))
function toggleThumbnails(){
  railChoice.value=!showThumbnails.value
  directory.value=false
  if(props.bookDirectoryOpen)emit('toggle-book-directory')
}
function selectField(event:FocusEvent){(event.currentTarget as HTMLInputElement).select()}
function returnToPage(){scrollArea.value?.focus({preventScroll:true})}
try{nightFilter.value=localStorage.getItem('inkdesk.pdf.night')==='true'}catch{}
function toggleNightFilter(){
  nightFilter.value=!nightFilter.value
  try{localStorage.setItem('inkdesk.pdf.night',String(nightFilter.value))}catch{}
  syncPreference('inkdesk.pdf.night',nightFilter.value)
}
let lastWheel=-Infinity,turnedByWheel=false
function onScrollWheel(event:WheelEvent){
  const area=scrollArea.value
  if(!area||!doc.value||event.defaultPrevented||!event.deltaY)return
  const now=performance.now(),fresh=now-lastWheel>260
  lastWheel=now
  if(event.ctrlKey){
    event.preventDefault()
    changeZoom(zoom.value+(event.deltaY<0?0.1:-0.1))
    return
  }
  if(event.shiftKey||event.altKey||event.metaKey||event.buttons||Math.abs(event.deltaX)>=Math.abs(event.deltaY)||
    area.scrollWidth>area.clientWidth+1&&Math.abs(event.deltaX)>.5)return
  // 到达边缘的这次手势只读完当前页，下一次独立滚动才翻页。换页后的惯性不得卷走新页开头。
  if(fresh)turnedByWheel=false
  if(turnedByWheel||painting.value){event.preventDefault();return}
  if(!fresh||!positionReady||restoring||error.value||props.selected||searching.value||choice.value)return
  if(document.activeElement?.closest('input,textarea,select,[contenteditable=true],.book-reader-sidebar,.book-reader-assistant'))return
  const selected=window.getSelection()
  if(selected&&!selected.isCollapsed&&paper.value?.contains(selected.anchorNode))return
  const back=event.deltaY<0,next=page.value+(back?-1:1)
  const edge=back?area.scrollTop<=.5:area.scrollTop+area.clientHeight>=area.scrollHeight-1
  if(!edge||next<1||next>count.value)return
  event.preventDefault()
  turnedByWheel=true
  returnToPage()
  void goTo(next,undefined,undefined,back)
}
const outline=ref<{title:string;page:number;depth:number}[]>([]),highlights=ref<{left:number;top:number;width:number;height:number}[]>([])
const count=computed(()=>doc.value?.numPages||0),pageWidth=computed(()=>Math.round(baseWidth.value*zoom.value))
let documentSequence=0,renderSequence=0,searchSequence=0,disposed=false,loadTask:PDFDocumentLoadingTask|null=null,renderTask:RenderTask|null=null,layer:TextLayer|null=null
let observer:ResizeObserver|undefined,resizeTimer:ReturnType<typeof setTimeout>|undefined,scrollFrame=0,restoring=false,positionReady=false
type Mark={id:string;offset:number;pdf_anchor?:PdfAnchor}
type Target={quote:string;occurrence?:number;mark?:Mark}
let pendingPosition:Pick<ReaderPosition,'scroll'|'pdf_y'>&{end?:boolean}={scroll:0}
let centerX:number|undefined
let clippedX:{scroll:number;center:number}|undefined
let pendingQuote:Target|undefined,activeQuote:Target|undefined,highlightTimer:ReturnType<typeof setTimeout>|undefined
let drawing:Promise<void>|undefined,navigation=0,firstSheet=false
let clipped:{scroll:number;y:number}|undefined,viewportHeight=0
const choiceDialog=ref<HTMLDialogElement>(),remember=ref(false),choiceStart=ref(0)
const choice=shallowRef<{target:Target;text:string;term:string;offsets:number[];display:string}>()
const candidates=computed(()=>{
  const item=choice.value
  if(!item)return []
  // 匹配锚点不含排版空白，候选摘要仍按原词距显示。
  const indices:number[]=[]
  for(let i=0;i<item.display.length;i++)if(item.display[i]!==' ')indices.push(i)
  return item.offsets.slice(choiceStart.value,choiceStart.value+10).map((offset,i)=>{
    const location=quoteLocation(item.text,item.term.length,offset,choiceStart.value+i)
    const {before,after}=location.pdf_anchor,end=offset+item.term.length
    return {location,before:item.display.slice(indices[offset-before.length],indices[offset]),
      after:item.display.slice(indices[end-1]+1,indices[end+after.length])}
  })
})
const lastShown=shallowRef<PdfView|null>(null),searchBox=ref<HTMLInputElement>()
const match=ref<{page:number;index:number;count:number}|null>(null)
function errorText(e:unknown){
  const err=e as {name?:string;status?:number;message?:string}
  if(err?.status===404||err?.name==='MissingPDFException')return '找不到原文件，请检查资料位置或重新导入。'
  if(err?.name==='InvalidPDFException')return '文件为空或不是有效的 PDF，请检查原文件。'
  if(/worker|dynamically imported module/i.test(err?.message||''))return '阅读模块未能启动，请检查程序目录是否完整。'
  return '暂时无法读取文档，请检查文件后重试。'
}

function pagePosition(){
  const area=scrollArea.value,scroll=area?.scrollTop??0,last=lastShown.value
  // 窗口增高会在重绘前先触发一次原生滚动，不能把这个临时底边当作新的阅读位置。
  if(area&&area.clientHeight>viewportHeight&&last?.pdf_y!==undefined&&last.page===page.value&&
    last.scroll>scroll+.5&&area.scrollHeight-area.clientHeight-scroll<1){
    clipped={scroll,y:last.pdf_y}
  }else if(clipped&&Math.abs(clipped.scroll-scroll)>.5)clipped=undefined
  viewportHeight=area?.clientHeight??0
  return {page:page.value,zoom:zoom.value,scroll,pdf_x:zoom.value>1?horizontalCenter(area):undefined,pdf_y:clipped?.y??Math.min(1,Math.max(0,scroll/height.value))}
}
function horizontalCenter(area=scrollArea.value){
  if(!area||!paintedWidth.value)return
  const visibleWidth=area.clientWidth-48
  // 边栏先改变视口，旧画布可能已被浏览器横向限位。此时只用变更前最后一次可见的中心。
  if(Math.abs(visibleWidth-baseWidth.value)>2)return lastShown.value?.pdf_x
  if(clippedX&&Math.abs(clippedX.scroll-area.scrollLeft)<=.5)return clippedX.center
  clippedX=undefined
  return paintedWidth.value<=visibleWidth?0.5:Math.min(1,Math.max(0,(area.scrollLeft+visibleWidth/2)/paintedWidth.value))
}
function publishPosition(){
  if(!positionReady||restoring||loading.value||painting.value||error.value||!doc.value)return
  const current=pagePosition(),last=lastShown.value,area=scrollArea.value
  // 查找栏和窗口高度可改变末屏是否可见，即使书库中的位置无需更新。
  emit('endVisible',!!area&&current.page===count.value&&current.scroll+area.clientHeight>=area.scrollHeight-2)
  const moved=!last||last.page!==current.page||last.zoom!==current.zoom||last.scroll!==current.scroll||
    last.pdf_x!==current.pdf_x||last.pdf_y!==current.pdf_y
  if(moved||last.fitMode!==fitMode.value)lastShown.value={...current,fitMode:fitMode.value}
  if(moved)emit('state',current)
}
function viewPosition():PdfView{
  if(!positionReady)return lastShown.value??props.initialState
  return {...pagePosition(),fitMode:fitMode.value}
}
function preservePosition(){
  if(!positionReady)return
  publishPosition()
  const position=lastShown.value
  if(!position)return
  pendingPosition=position
  centerX=position.pdf_x??.5
}
function restorePosition(){
  const area=scrollArea.value
  if(!area)return
  restoring=true
  const y=pendingPosition.pdf_y
  const pixels=pendingPosition.end?area.scrollHeight:y===undefined?pendingPosition.scroll:y*height.value
  area.scrollTop=pixels
  clippedX=undefined
  if(centerX!==undefined&&paper.value){
    const sheet=paper.value.getBoundingClientRect()
    const x=area.scrollLeft+sheet.left+sheet.width*centerX-area.getBoundingClientRect().left-area.clientWidth/2
    area.scrollLeft=x
    // 窄窗右侧可能因滚动条被限位。用户还未横移时，复原宽度应恢复原中心。
    if(Math.abs(x-area.scrollLeft)>.5)clippedX={scroll:area.scrollLeft,center:centerX}
    centerX=undefined
  }
  viewportHeight=area.clientHeight
  // 很短的页面或页底可能无法顶对齐。没有主动滚动前仍保留原来的参考点。
  clipped=y!==undefined&&pixels>area.scrollTop+1?{scroll:area.scrollTop,y}:undefined
  restoring=false
}
function placeSelection(){
  const range=window.getSelection(),area=scrollArea.value
  if(!range?.rangeCount||range.isCollapsed||!area||!textLayer.value?.contains(range.anchorNode))return
  const rect=range.getRangeAt(0).getBoundingClientRect()
  selectionLow.value=rect.bottom>area.getBoundingClientRect().bottom-84
}
function scrolled(){
  cancelAnimationFrame(scrollFrame)
  scrollFrame=requestAnimationFrame(()=>{publishPosition();placeSelection()})
}
let redrawingSelection:BookSelection|undefined
function selectionChanged(){
  // 替换文字层会让浏览器短暂折叠原选区。只在同一页的重绘期间忽略该事件。
  if(redrawingSelection&&!positionReady)return
  const selection=window.getSelection()
  if(!selection||selection.isCollapsed){
    if(!selection?.anchorNode||scrollArea.value?.contains(selection.anchorNode))emit('selection',null)
    return
  }
  const anchorInside=!!textLayer.value?.contains(selection.anchorNode),focusInside=!!textLayer.value?.contains(selection.focusNode)
  if(anchorInside!==focusInside){hint.value='选段只支持当前页内的文字，请在同一页重新选择。';emit('selection',null);return}
  if(!anchorInside)return
  const quote=selection.toString().replace(/\s+/g,' ').trim()
  if(!quote)return
  if(quote.length>20000&&Array.from(quote).length>20000){hint.value='选中文字超过 20000 字，请缩小范围后重试。';emit('selection',null);return}
  if(!positionReady||!textLayer.value||!selection.rangeCount)return
  const location=selectedLocation(textLayer.value,selection.getRangeAt(0),quote)
  if(!location){hint.value='无法核实选文位置，请在当前页重新选择。';emit('selection',null);return}
  placeSelection()
  hint.value=''
  const selected=props.selected
  if(selected&&selected.chapter===page.value-1&&selected.offset===location.offset&&selected.quote===quote)return
  emit('selection',{page:page.value,quote,...location})
}
function clearSelection(){
  redrawingSelection=undefined
  const selection=window.getSelection()
  if(selection?.anchorNode&&scrollArea.value?.contains(selection.anchorNode))selection.removeAllRanges()
  emit('selection',null)
}
function startPageGesture(event:PointerEvent){
  if(event.button!==0)return
  if(redrawingSelection||props.selected&&!textLayer.value?.contains(event.target as Node))clearSelection()
}
function holdSelection(){
  const picked=props.selected,native=window.getSelection()
  const live=native&&!native.isCollapsed&&textLayer.value?.contains(native.anchorNode)&&textLayer.value.contains(native.focusNode)
  if(picked&&picked.chapter===page.value-1&&!pendingQuote&&(live||picked===redrawingSelection)){
    redrawingSelection=picked
  }else clearSelection()
}
function restoreSelection(){
  const picked=redrawingSelection
  redrawingSelection=undefined
  // 用户取消、保存、换页、改选了其他原文时，旧选区都不能再出现。
  if(!picked||props.selected!==picked||picked.chapter!==page.value-1)return
  const container=textLayer.value,native=window.getSelection(),term=pdfText(picked.quote)
  if(!container||!native||!term||!pdfText(container.textContent||'').startsWith(term,picked.offset)){
    clearSelection();return
  }
  if(!native.isCollapsed&&!container.contains(native.anchorNode))return
  const range=quoteRange(container,picked.offset,term.length,false)
  if(!range){clearSelection();return}
  native.removeAllRanges();native.addRange(range);placeSelection()
}
function clearHighlight(){clearTimeout(highlightTimer);highlights.value=[];activeQuote=undefined}
type Sheet={canvas:HTMLCanvasElement;source:PDFPageProxy}
let visibleSheet:Sheet|undefined
function releaseSheet(sheet?:Sheet){
  if(!sheet)return
  // 立即归还旧画布的像素缓冲。同一页缩放时仍复用其绘制资源。
  sheet.canvas.width=sheet.canvas.height=0
  if(sheet.source!==visibleSheet?.source)sheet.source.cleanup()
}
function showSheet(next?:Sheet){
  const previous=visibleSheet
  visibleSheet=next
  if(next)canvasHost.value?.replaceChildren(next.canvas)
  else canvasHost.value?.replaceChildren()
  releaseSheet(previous)
}
function paint(){
  drawing=paintPage()
  return drawing
}
async function paintPage(){
  if(!doc.value||!canvasHost.value||!textLayer.value)return
  // 仅成功绘制的页可以覆盖上一次可读位置。
  holdSelection()
  positionReady=false;emit('readable',false)
  const sequence=++renderSequence,current=doc.value
  const previous=renderTask;previous?.cancel();layer?.cancel();renderTask=null;layer=null
  if(previous)await previous.promise.catch(()=>{})
  if(sequence!==renderSequence||disposed)return
  let pendingSheet:Sheet|undefined
  painting.value=true;error.value='';hasText.value=false;emit('availability',false);highlights.value=[]
  try{
    const [pdfjs,source]=await Promise.all([loadPdf(),current.getPage(page.value)])
    if(sequence!==renderSequence||disposed)return
    const natural=source.getViewport({scale:1})
    // 新导入的竖版文档先按纸张尺寸展示。已有进度和手动缩放仍使用书库的原有宽度比例。
    if(firstSheet){
      firstSheet=false
      if(baseWidth.value>930&&natural.height>=natural.width){
        const pointsToPixels=96/72,ideal=Math.max(720,natural.width*pointsToPixels)
        const scale=Math.round(ideal/baseWidth.value*100)/100
        if(scale<1){fitMode.value='custom';zoom.value=Math.max(.25,scale)}
      }
    }
    if(fitMode.value==='page'){
      const fit=wholePageScale(natural.width,natural.height)
      zoom.value=Math.max(.25,fit)
      if(fit<.25)hint.value=fitLimitNotice
      else if(hint.value===fitLimitNotice)hint.value=''
    }
    const scale=pageWidth.value/natural.width,viewport=source.getViewport({scale})
    // 保留上一次完整画面，等新页绘制成功后一起替换，避免缩放中白屏闪烁。
    const target=document.createElement('canvas')
    pendingSheet={canvas:target,source}
    target.setAttribute('aria-label','原文第 '+page.value+' 页')
    const draw=async()=>{
      const ratio=Math.min(2,window.devicePixelRatio||1,Math.sqrt(16_777_216/(viewport.width*viewport.height)))
      target.width=Math.floor(viewport.width*ratio);target.height=Math.floor(viewport.height*ratio)
      const task=source.render({canvas:target,viewport,transform:ratio===1?undefined:[ratio,0,0,ratio,0,0]})
      renderTask=task;await task.promise
    }
    const text=async()=>{
      const content=await source.getTextContent()
      if(sequence!==renderSequence||disposed||!textLayer.value)return
      const container=textLayer.value;container.replaceChildren();container.style.setProperty('--total-scale-factor',String(scale))
      const nextLayer=new pdfjs.TextLayer({textContentSource:content,container,viewport});layer=nextLayer
      await nextLayer.render()
      if(sequence!==renderSequence||disposed)return
      return content.items.some(item=>'str' in item&&!!item.str.trim())
    }
    const results=await Promise.allSettled([draw(),text()])
    if(sequence!==renderSequence||disposed)return
    if(results[0].status==='rejected')throw results[0].reason
    if(results[1].status==='fulfilled'){
      hasText.value=!!results[1].value
      emit('availability',hasText.value)
    }else{
      textLayer.value?.replaceChildren()
      hint.value='这一页的文字层未能载入，原文仍可阅读。'
    }
    paintedWidth.value=Math.round(viewport.width)
    height.value=Math.ceil(viewport.height)
    showSheet(pendingSheet)
    pendingSheet=undefined
    await nextTick()
    if(sequence!==renderSequence||disposed)return
    restorePosition()
    positionReady=true;emit('readable',true)
    if(!lastShown.value&&document.activeElement===document.body)returnToPage()
    restoreSelection()
    const quote=pendingQuote
    pendingQuote=undefined
    if(quote)highlightQuote(quote)
    else if(activeQuote)highlightQuote(activeQuote,false)
  }catch(e){
    if(sequence===renderSequence&&!disposed&&(e as Error)?.name!=='RenderingCancelledException'){
      clearSelection()
      error.value='这一页未能显示：'+errorText(e)
    }
  }finally{
    releaseSheet(pendingSheet)
    if(sequence===renderSequence){renderTask=null;painting.value=false;publishPosition()}
  }
}
async function load(){
  const sequence=++documentSequence;++renderSequence;++searchSequence
  emit('readable',false);centerX=undefined;clipped=undefined;clippedX=undefined;columnsOpen.value=false
  lastWheel=-Infinity;turnedByWheel=false
  panelWidth.value=host.value?.clientWidth??0;railChoice.value=null
  directory.value=false;searchOpen.value=false;selectionLow.value=false
  lastShown.value=null;pendingQuote=props.initialAnnotation?{quote:props.initialAnnotation.quote,mark:props.initialAnnotation}:undefined;clearHighlight();cancelChoice();match.value=null;searching.value=false;positionReady=false
  renderTask?.cancel();layer?.cancel()
  // 同一文件重绘时保留旧帧，换文档时不得短暂显示上一本书的内容。
  showSheet();textLayer.value?.replaceChildren()
  doc.value=null;outline.value=[];loading.value=true;positionReady=false;error.value='';hint.value='';clearSelection()
  if(loadTask)await loadTask.destroy().catch(()=>{})
  if(sequence!==documentSequence||disposed)return
  page.value=Math.max(1,props.initialState.page||1);pageInput.value=page.value;zoom.value=Math.max(.25,Math.min(4,props.initialState.zoom||1));pendingPosition={scroll:Math.max(0,props.initialState.scroll||0),pdf_y:props.initialState.pdf_y}
  if(zoom.value>1&&Number.isFinite(props.initialState.pdf_x))centerX=props.initialState.pdf_x
  fitMode.value=zoom.value===1?'width':'custom'
  firstSheet=props.initialState.updated_at===''&&page.value===1&&zoom.value===1&&
    pendingPosition.scroll===0&&pendingPosition.pdf_y===undefined&&!props.initialAnnotation
  zoomInput.value=Math.round(zoom.value*100)
  try{
    const pdfjs=await loadPdf();if(sequence!==documentSequence||disposed)return
    const url=new URL(props.url,window.location.origin)
    if(url.origin!==window.location.origin||!url.pathname.startsWith('/api/'))throw new Error('仅支持工作台登记的本地文档。')
    const task=pdfjs.getDocument({url:url.href,enableXfa:false,useWorkerFetch:false,BinaryDataFactory:LocalPdfResources,disableAutoFetch:true,disableStream:true})
    loadTask=task
    const result=await task.promise
    if(sequence!==documentSequence||disposed){await task.destroy();return}
    doc.value=result;page.value=Math.min(page.value,result.numPages);pageInput.value=page.value;loading.value=false;emit('ready',result.numPages)
    await nextTick();if(sequence!==documentSequence||disposed)return
    measure();await paint()
    // 目录属于附加内容，损坏的目录不阻塞正文。
    try{
      const raw=await result.getOutline(),items:{title:string;page:number;depth:number}[]=[]
      const collect=async(rows:NonNullable<typeof raw>,depth:number)=>{
        for(const row of rows){
          if(sequence!==documentSequence||disposed)return
          // 单个失效目标不应带走其他章节和子目录。
          if(row.dest)try{
            const dest=typeof row.dest==='string'?await result.getDestination(row.dest):row.dest
            if(dest){
              const at=typeof dest[0]==='number'?dest[0]:await result.getPageIndex(dest[0])
              if(Number.isInteger(at)&&at>=0&&at<result.numPages)items.push({title:row.title,page:at+1,depth})
            }
          }catch{ /* 继续解析同层及子目录 */ }
          if(row.items.length)await collect(row.items,depth+1)
        }
      }
      if(raw)await collect(raw,0)
      if(sequence===documentSequence&&!disposed)outline.value=items
    }catch{if(sequence===documentSequence)outline.value=[]}
  }catch(e){if(sequence===documentSequence&&!disposed){error.value=(e as Error)?.name==='PasswordException'?'此 PDF 受密码保护，请先导入可阅读的副本。':'文档未能载入：'+errorText(e);loading.value=false}}
}
function viewportHeightForFit(){
  // “已到最小比例”只在放不下时出现。计算其消失后的可用高度，避免提示自身阻碍恢复。
  const limitHeight=hint.value===fitLimitNotice?host.value?.querySelector<HTMLElement>('.pdf-hint')?.offsetHeight??0:0
  return (scrollArea.value?.clientHeight??0)+limitHeight
}
function measure(){
  availableHeight.value=viewportHeightForFit()
  const width=Math.max(240,Math.floor((scrollArea.value?.clientWidth||host.value?.clientWidth||680)-48))
  if(Math.abs(width-baseWidth.value)>2){preservePosition();baseWidth.value=width;return true}return false
}
function resize(){
  wideWindow.value=window.innerWidth>=1100
  wideTools.value=window.innerWidth>=1240
  panelWidth.value=host.value?.clientWidth??0
  clearTimeout(resizeTimer)
  resizeTimer=setTimeout(()=>{
    const previousHeight=availableHeight.value
    const widthChanged=measure()
    if(!doc.value||loading.value||error.value)return
    // 页栏、搜索和窗口共同决定可用视口。仅「适合整页」跟随高度，手动百分比保持不变。
    const fitHeight=fitMode.value==='page'&&previousHeight!==availableHeight.value
    const refit=fitHeight&&(Math.max(.25,fitZoom.value)!==zoom.value||hint.value===fitLimitNotice&&fitZoom.value>=.25)
    if(widthChanged||refit){
      if(!widthChanged)preservePosition()
      void paint()
    }else if(positionReady){
      if(clipped){preservePosition();restorePosition()}
      publishPosition()
    }
  },120)
}
function changeZoom(value:number,mode:typeof fitMode.value='custom'){
  if(!Number.isFinite(value)||!doc.value||loading.value||error.value)return
  firstSheet=false
  if(hint.value===fitLimitNotice)hint.value=''
  const next=Math.max(.25,Math.min(4,Math.round(value*100)/100))
  if(next!==zoom.value)preservePosition()
  fitMode.value=mode
  zoomInput.value=Math.round(next*100)
  if(next===zoom.value){publishPosition();return}
  zoom.value=next
  void paint()
}
function applyZoomInput(){
  const value=Number(zoomInput.value)
  if(!Number.isFinite(value)||value<25||value>400){
    zoomInput.value=Math.round(zoom.value*100)
    hint.value='缩放比例可输入 25 到 400 之间的数值。'
    return
  }
  hint.value=''
  changeZoom(value/100)
}
function focusColumn(count:number,index:number){
  if(!positionReady||loading.value||painting.value||error.value)return
  firstSheet=false
  preservePosition()
  centerX=(index+.5)/count
  fitMode.value='custom'
  if(hint.value===fitLimitNotice)hint.value=''
  // 同一倍率切栏只移动视口，保留纵向原句和已有的摘录选区。
  if(zoom.value===count){
    restorePosition()
    publishPosition()
  }else{
    zoom.value=count
    void paint()
  }
  returnToPage()
}
function onColumn(count:number,index:number){
  const x=lastShown.value?.pdf_x
  return zoom.value===count&&x!==undefined&&Math.abs(x-(index+.5)/count)<.01
}
function closeColumns(){columnsOpen.value=false;returnToPage()}
function fitPage(){
  if(!scrollArea.value||!positionReady)return
  availableHeight.value=viewportHeightForFit()
  const fit=fitZoom.value
  changeZoom(fit,'page')
  if(fit<.25)hint.value=fitLimitNotice
}
async function goTo(value:number,target?:Target,restore?:PdfView,fromBottom=false){
  if(!doc.value||!Number.isFinite(value))return false
  firstSheet=false
  const action=++navigation
  const next=Math.max(1,Math.min(count.value,Math.floor(value)))
  if(target?.occurrence===undefined){++searchSequence;searching.value=false;match.value=null}
  clearHighlight();cancelChoice();hint.value=''
  if(props.selected||redrawingSelection)clearSelection()
  if(next===page.value&&positionReady&&!restore){
    if(target)highlightQuote(target)
    publishPosition()
    return true
  }
  // 滚动可能先于下一帧的 scroll 回调，切页前取最后一幅成功绘制的页面。
  publishPosition()
  centerX=Number.isFinite(restore?.pdf_x)?restore?.pdf_x:undefined
  if(restore){
    zoom.value=restore.zoom
    // 旧查阅记录只保存缩放数值。新版查阅历史还保留适应模式。
    fitMode.value=restore.fitMode==='page'||restore.fitMode==='custom'?restore.fitMode:
      zoom.value===1?'width':'custom'
  }
  page.value=next;pageInput.value=next;pendingPosition=restore??{scroll:0,end:fromBottom};pendingQuote=target
  let task=paint()
  while(action===navigation&&!disposed){
    await task
    if(!drawing||drawing===task)break
    task=drawing
  }
  return action===navigation&&positionReady&&page.value===next
}
async function turnPage(delta:1|-1){
  if(await goTo(page.value+delta))returnToPage()
}
async function visitPage(value:number){
  const origin=positionReady?viewPosition():lastShown.value
  if(!await goTo(value))return
  if(origin&&origin.page!==page.value)emit('lookup',origin)
  returnToPage()
}
function openSearch(){searchOpen.value=true;void nextTick(()=>{searchBox.value?.focus();searchBox.value?.select()})}
function resetSearch(){
  ++searchSequence;searching.value=false;match.value=null;hint.value=''
  if(pendingQuote?.occurrence!==undefined)pendingQuote=undefined
  clearHighlight()
}
function closeSearch(){
  searchOpen.value=false;resetSearch()
  scrollArea.value?.focus({preventScroll:true})
}
function searchFormKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  if(event.key==='Escape'){
    event.preventDefault();event.stopPropagation();closeSearch()
  }else if(event.target===searchBox.value&&event.shiftKey&&event.key==='Enter'){
    event.preventDefault();void search(-1)
  }
}
function searchKey(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||host.value?.closest('[inert]')||
    document.querySelector('[aria-modal="true"],:popover-open'))return
  // 对照时由焦点所在栏分发按键；换书、引文选择和隐私遮罩仍优先。
  const owner=props.comparison?host.value?.closest('dialog'):null
  if(Array.from(document.querySelectorAll('dialog[open]')).some(dialog=>dialog!==owner))return
  const target=event.target instanceof HTMLElement?event.target:null
  if(target?.closest('.book-reader-sidebar,.book-reader-assistant,[role="dialog"],[role="listbox"]'))return
  const inInput=!!target?.closest('input,textarea,select,[contenteditable=true]')
  const control=event.ctrlKey||event.metaKey
  if(control&&event.key.toLowerCase()==='f'&&(!inInput||target===searchBox.value)){
    event.preventDefault();openSearch()
  }else if(control&&event.key.toLowerCase()==='g'&&(!inInput||target===searchBox.value)&&doc.value){
    event.preventDefault();pageField.value?.focus();pageField.value?.select()
  }else if(control&&!inInput&&['+','=','-','0'].includes(event.key)&&doc.value){
    event.preventDefault()
    if(event.key==='0')changeZoom(1,'width')
    else changeZoom(zoom.value+(event.key==='-'?-.1:.1))
  }else if(event.key==='F3'&&!control&&!event.altKey&&(!inInput||target===searchBox.value)){
    event.preventDefault()
    if(!searchOpen.value||!query.value.trim())openSearch()
    else if(!event.repeat)void search(event.shiftKey?-1:1)
  }else if(event.key==='Escape'&&searchOpen.value){event.preventDefault();closeSearch()}
  else if(event.key==='Escape'&&columnsOpen.value&&!inInput){event.preventDefault();closeColumns()}
  else if(event.key==='Escape'&&directory.value){event.preventDefault();directory.value=false;returnToPage()}
  else if(event.key==='Escape'&&paper.value?.contains(window.getSelection()?.anchorNode??null)&&!window.getSelection()?.isCollapsed){
    event.preventDefault();clearSelection()
  }
  else if(!inInput&&(!target?.closest('button')||target.closest('.pdf-toolbar,.pdf-view-tools'))&&doc.value&&
    !loading.value&&!painting.value&&!event.ctrlKey&&!event.altKey&&!event.metaKey&&!event.shiftKey){
    if((event.key==='ArrowLeft'||event.key==='PageUp')&&page.value>1){event.preventDefault();void turnPage(-1)}
    else if((event.key==='ArrowRight'||event.key==='PageDown')&&page.value<count.value){event.preventDefault();void turnPage(1)}
  }
}
function jumpInput(){
  const value=Number(pageInput.value)
  pageInput.value=page.value
  if(!Number.isInteger(value)||value<1||value>count.value){
    hint.value='页码范围为 1 到 '+count.value+'，请输入有效页码。'
    return
  }
  if(value!==page.value)void visitPage(value)
}
function cancelChoice(){
  choiceDialog.value?.close()
  choice.value=undefined
  remember.value=false
}
function chooseLocation(location:PdfLocation){
  const item=choice.value
  if(!item||!positionReady)return
  const id=item.target.mark?.id||'',save=remember.value&&id
  cancelChoice()
  const shown=highlightQuote({...item.target,mark:{id,...location}})
  if(shown&&save)emit('anchor',id,location)
  publishPosition()
}
function highlightQuote(target:Target,jump=true){
  if(!textLayer.value||!paper.value)return false
  const {quote,occurrence,mark}=target,search=occurrence!==undefined
  const text=pdfText(textLayer.value.textContent||'',search),term=pdfText(quote,search)
  const offsets=quoteOffsets(text,term,search)
  const index=occurrence??matchQuote(text,term,offsets,mark)
  if(index<0&&offsets.length>1&&jump){
    const display=textLayer.value.innerText.replace(/\s+/g,' ').replace(/[\ufb00-\ufb06]/g,ch=>ch.normalize('NFKC'))
    choice.value={target,text,term,offsets,display:pdfText(display)===text?display:text}
    choiceStart.value=0;remember.value=false
    void nextTick(()=>{if(choice.value&&!choiceDialog.value?.open)choiceDialog.value?.showModal()})
    return false
  }
  // 候选未选定时保留摘录列表。确定结果后让出正文和提示的位置。
  const area=scrollArea.value
  if(jump&&mark){
    emit('reveal-quote')
    area?.focus({preventScroll:true})
  }
  const range=offsets[index]===undefined?null:quoteRange(textLayer.value,offsets[index],term.length,search)
  if(!range){
    if(jump)hint.value='已定位到来源页；未找到完整原句，请对照原文核对。'
    return false
  }
  const rect=paper.value.getBoundingClientRect()
  highlights.value=Array.from(range.getClientRects()).filter(r=>r.width>0&&r.height>0).map(r=>({left:r.left-rect.left,top:r.top-rect.top,width:r.width,height:r.height}))
  if(!highlights.value.length)return false
  if(jump){
    clipped=undefined;clippedX=undefined
    if(area){
      const first=highlights.value[0]
      area.scrollTop=Math.max(0,first.top-80)
      const x=rect.left+first.left-area.getBoundingClientRect().left
      if(x<8||x+first.width>area.clientWidth-8){
        // 摘录与搜索都优先显示首行。若首行过宽，至少把句首留在视野内。
        area.scrollLeft+=x-Math.max(24,(area.clientWidth-first.width)/2)
      }
    }
    activeQuote=target
    clearTimeout(highlightTimer)
    if(!search)highlightTimer=setTimeout(clearHighlight,6000)
    hint.value=search?'':'已标出完整匹配的原文。'
  }
  return true
}
async function search(direction:0|1|-1=0){
  if(!doc.value||searching.value||!query.value.trim())return
  const sequence=++searchSequence,current=doc.value,needle=pdfText(query.value,true),start=page.value
  const previous=direction&&match.value?.page===start?match.value:null,origin=positionReady?viewPosition():lastShown.value
  let textual=false
  searching.value=true;hint.value=''
  try{
    for(let step=0;step<current.numPages+(previous?1:0);step++){
      const at=(start-1+current.numPages+(direction||1)*step)%current.numPages+1
      const source=await current.getPage(at)
      if(sequence!==searchSequence||disposed)return
      const content=await source.getTextContent()
      if(sequence!==searchSequence||disposed)return
      const value=pdfText(content.items.map(item=>'str' in item?item.str:'').join(''),true)
      if(value.trim())textual=true
      const total=quoteOffsets(value,needle,true).length
      const index=previous&&!step?previous.index+direction:direction===-1?total-1:0
      if(index<0||index>=total)continue
      const ok=await goTo(at,{quote:query.value,occurrence:index})
      if(sequence!==searchSequence||disposed)return
      if(ok){
        match.value={page:at,index,count:total}
        // 连续查看同一搜索词的各处结果时，只记查找前的原处，一次 Alt+← 即可回到原文。
        if(origin&&!previous)emit('lookup',origin)
        if(hint.value.startsWith('已定位'))hint.value='已找到匹配页，请对照原文查看。'
      }else hint.value=''
      return
    }
    match.value=null
    hint.value=textual?'可搜索的文字中没有找到这段内容。':'文档没有可检索的文字层，可用 Ctrl+G 按页码定位。'
  }catch(e){if(sequence===searchSequence)hint.value='查找未完成：'+errorText(e)}finally{if(sequence===searchSequence)searching.value=false}
}
watch(()=>props.url,()=>{void load()})
watch(query,resetSearch)
watch(zoom,value=>{zoomInput.value=Math.round(value*100)})
watch([directory,showThumbnails],()=>{void nextTick(resize)})
onMounted(()=>{if(!props.comparison)window.addEventListener('keydown',searchKey);observer=new ResizeObserver(resize);if(host.value)observer.observe(host.value);if(scrollArea.value)observer.observe(scrollArea.value);document.addEventListener('selectionchange',selectionChanged);void load()})
onUnmounted(()=>{window.removeEventListener('keydown',searchKey);disposed=true;++documentSequence;++renderSequence;++searchSequence;observer?.disconnect();clearTimeout(resizeTimer);clearTimeout(highlightTimer);cancelAnimationFrame(scrollFrame);document.removeEventListener('selectionchange',selectionChanged);renderTask?.cancel();layer?.cancel();showSheet();void loadTask?.destroy().catch(()=>{})})
defineExpose({goTo,outline,publishPosition,position:viewPosition,searchKey})
</script>

<template>
  <section ref="host" class="pdf-reader" :class="{'pdf-night':nightFilter,'pdf-selection-low':selectionLow,'pdf-with-thumbs':showThumbnails}" :aria-label="title+'阅读器'">
    <Teleport :to="toolTarget" :disabled="!toolsInHeader">
    <div class="pdf-toolbar" :class="{'pdf-compact-bar':viewInHeader}" role="toolbar" aria-label="PDF 阅读工具">
      <div class="pdf-tool-group pdf-navigation" role="group" aria-label="页面导航">
        <button v-if="bookDirectoryOpen===undefined" class="icon" :aria-pressed="directory" aria-label="展开文档目录"
          data-tooltip="文档目录" :disabled="!doc" @click="directory=!directory"><List/></button>
        <button v-if="count>1&&panelWidth>=540" class="pdf-thumb-toggle" aria-label="缩略图" :aria-pressed="showThumbnails"
          :data-tooltip="showThumbnails?'收起页面缩略图':'查看页面缩略图'" @click="toggleThumbnails">
          <PanelLeft/><span>缩略图</span>
        </button>
        <span v-if="count>1&&panelWidth>=540" class="pdf-toolbar-divider" aria-hidden="true"/>
        <button class="icon" aria-label="上一页" data-tooltip="上一页（Page Up 或页首再次上滚）" :disabled="page<=1||loading||painting" @click="turnPage(-1)"><ChevronLeft/></button>
        <div class="pdf-page-input">
          <input ref="pageField" v-model.number="pageInput" type="number" min="1" :max="count" aria-label="当前页码" aria-keyshortcuts="Control+g"
            data-tooltip="输入页码后回车 (Ctrl+G)" :disabled="!doc" @focus="selectField" @change="jumpInput"
            @keydown.enter.prevent="returnToPage" @keydown.esc.prevent.stop="pageInput=page;nextTick(returnToPage)"/>
          <span>/ {{count||'—'}}</span>
        </div>
        <button class="icon" aria-label="下一页" data-tooltip="下一页（Page Down 或页尾再次下滚）" :disabled="page>=count||loading||painting" @click="turnPage(1)"><ChevronRight/></button>
      </div>
      <div class="pdf-tool-group pdf-scaling" role="group" aria-label="缩放与适配">
        <button class="icon" aria-label="缩小" data-tooltip="缩小 (Ctrl+−)" :disabled="!doc||!!error||zoom<=.25" @click="changeZoom(zoom-.1)"><Minus/></button>
        <div class="pdf-zoom" data-tooltip="输入缩放比例，范围 25% 至 400%">
          <input v-model.number="zoomInput" type="number" inputmode="numeric" min="25" max="400" aria-label="缩放百分比"
            :disabled="!doc||!!error" @focus="selectField" @change="applyZoomInput" @keydown.enter.prevent="returnToPage"
            @keydown.esc.prevent.stop="zoomInput=Math.round(zoom*100);nextTick(returnToPage)"/><span aria-hidden="true">%</span>
        </div>
        <button class="icon" aria-label="放大" data-tooltip="放大 (Ctrl++ 或 Ctrl+滚轮)" :disabled="!doc||!!error||zoom>=4" @click="changeZoom(zoom+.1)"><Plus/></button>
        <span class="pdf-toolbar-divider" aria-hidden="true"/>
        <button class="pdf-fit-width" aria-label="适合宽度" :aria-pressed="fitMode==='width'" data-tooltip="适合宽度 (Ctrl+0)"
          :disabled="!doc||!!error" @click="changeZoom(1,'width')"><MoveHorizontal/><span>适合宽度</span></button>
        <button class="pdf-fit" :aria-label="fitZoom<.25?'缩至 25%':'适合整页'" :aria-pressed="fitMode==='page'"
          :data-tooltip="fitZoom<.25?'本页过长，缩至 25% 后仍需滚动':'适合整页'" :disabled="!doc||loading||painting||!!error"
          @click="fitPage"><FileText/><span>适合整页</span></button>
        <button class="pdf-split" aria-label="分栏阅读" :aria-expanded="columnsOpen" :aria-pressed="columnsOpen"
          data-tooltip="在双栏、三栏文档中放大指定栏" :disabled="!doc||!!error"
          @click="columnsOpen?closeColumns():columnsOpen=true"><Columns2/><span>分栏</span></button>
      </div>
      <span v-if="painting" class="pdf-rendering" role="status" aria-label="正在显示页面"><LoaderCircle/></span>
      <span v-else-if="doc&&!loading&&!error&&!hasText" class="pdf-no-text" role="status" data-tooltip="本页无可选文字，仍可阅读和添加书签"><FileSearch/><span>本页无可选文字</span></span>
      <Teleport :to="viewTarget" :disabled="!viewInHeader">
        <div class="pdf-tool-group pdf-view-tools" role="group" aria-label="查找与显示">
          <button class="pdf-search-toggle" :aria-pressed="searchOpen" aria-label="查找全文" data-tooltip="查找全文 (Ctrl+F)"
            aria-keyshortcuts="Control+f" :disabled="!doc" @click="searchOpen?closeSearch():openSearch()"><Search/><span>查找</span></button>
          <button class="pdf-night-toggle" :aria-pressed="nightFilter" :aria-label="nightFilter?'关闭夜间反色':'开启夜间反色'"
            :data-tooltip="nightFilter?'恢复文档原色':'夜间反色，保留原始文件'" :disabled="!doc" @click="toggleNightFilter">
            <Sun v-if="nightFilter"/><Moon v-else/><span>{{nightFilter?'原色':'夜读'}}</span>
          </button>
          <span v-if="!comparison" class="pdf-toolbar-divider" aria-hidden="true"/>
          <button v-if="!comparison" class="pdf-fullscreen" :class="{icon:!viewInHeader}" :aria-label="fullscreen?'退出全屏':'全屏阅读'" :aria-pressed="fullscreen"
            :data-tooltip="fullscreen?'退出全屏 (Esc)':'全屏阅读'" @click="emit('toggle-fullscreen',$event)">
            <Minimize v-if="fullscreen"/><Maximize v-else/><span v-if="viewInHeader">{{fullscreen?'退出全屏':'全屏'}}</span>
          </button>
        </div>
      </Teleport>
      <form v-if="searchOpen" class="pdf-search" role="search" aria-label="全文查找" @submit.prevent="search(match?1:0)" @keydown="searchFormKey">
        <div class="pdf-search-field">
          <Search/><input ref="searchBox" v-model="query" type="search" placeholder="在这份文档中查找" aria-label="查找文档全文" aria-keyshortcuts="F3 Shift+F3"/>
        </div>
        <span v-if="searching" role="status">正在查找…</span>
        <span v-else-if="match&&match.page===page" role="status">本页 {{match.index+1}} / {{match.count}}</span>
        <button type="button" class="icon" aria-label="上一处" data-tooltip="上一处 (Shift+Enter)" :disabled="searching||!query.trim()" @click="search(-1)"><ChevronUp/></button>
        <button type="submit" :aria-label="match?'下一处':'查找'" :data-tooltip="match?'下一处 (Enter)':'查找 (Enter)'" :disabled="searching||!query.trim()">
          <ChevronDown v-if="match"/><template v-else>查找</template>
        </button>
        <button type="button" class="icon" aria-label="关闭查找" data-tooltip="关闭查找 (Esc)" @click="closeSearch"><X/></button>
      </form>
    </div>
    </Teleport>
    <div v-if="columnsOpen" class="pdf-column-bar" role="group" aria-label="选择要放大的栏">
      <div v-for="group in columnGroups" :key="group.label" class="pdf-tool-group" role="group" :aria-label="group.label">
        <span>{{group.label}}</span>
        <button v-for="(name,index) in group.names" :key="name" :aria-label="group.label+' · '+name"
          :aria-pressed="onColumn(group.names.length,index)" :disabled="loading||painting||!!error"
          @click="focusColumn(group.names.length,index)">{{name}}</button>
      </div>
      <div class="pdf-tool-group"><button class="icon" aria-label="收起分栏选择" data-tooltip="收起分栏选择 (Esc)" @click="closeColumns"><X/></button></div>
    </div>
    <div v-if="hint" class="pdf-hint" role="status">{{hint}}<button class="icon" aria-label="关闭阅读提示" @click="hint=''"><X/></button></div>
    <div class="pdf-body">
      <PdfPageNavigator v-if="doc&&showThumbnails" :file="doc" :page="page" :outline="outline" :paused="painting||loading" @visit="visitPage"/>
      <aside v-if="directory" class="pdf-directory" aria-label="文档目录">
        <header><strong>目录</strong><button class="icon" aria-label="收起目录" @click="directory=false"><X/></button></header>
        <div>
          <button v-for="(item,index) in outline" :key="index" :style="{paddingLeft:(12+Math.min(5,item.depth)*12)+'px'}"
            :class="{active:item.page===page}" @click="visitPage(item.page)"><span>{{item.title}}</span><small>{{item.page}}</small></button>
          <p v-if="!outline.length">这份文档没有可用目录，可使用页码或全文查找。</p>
        </div>
      </aside>
      <div ref="scrollArea" class="pdf-scroll" tabindex="0" aria-label="文档正文，可滚动与方向键翻页" aria-description="到页尾后再次向下滚动进入下一页，在页首再次向上滚动回上一页底部。" @pointerdown="startPageGesture" @scroll.passive="scrolled" @wheel="onScrollWheel">
        <div v-if="loading" class="pdf-placeholder" role="status"><LoaderCircle class="spin"/><p>正在打开原文…</p></div>
        <div v-else-if="error" class="pdf-placeholder" role="alert">
          <FileSearch/><p>{{error}}</p>
          <button v-if="doc" @click="scrollArea?.focus({preventScroll:true});paint()">重试本页</button>
          <button v-if="doc&&lastShown" @click="scrollArea?.focus({preventScroll:true});goTo(lastShown.page,undefined,lastShown)">返回上次可读页</button>
          <button v-if="!doc" @click="scrollArea?.focus({preventScroll:true});load()">重新打开</button>
        </div>
        <div v-show="doc&&!error" class="pdf-page-wrap" :style="{width:(paintedWidth+48)+'px',minWidth:'100%'}">
          <div ref="paper" class="pdf-paper" :class="{'is-night':nightFilter}" :aria-busy="painting" :style="{width:paintedWidth+'px',height:height+'px'}">
            <div ref="canvasHost" class="pdf-canvas"/>
            <div ref="textLayer" class="pdf-text-layer"/>
            <div class="pdf-highlights" aria-hidden="true"><i v-for="(rect,index) in highlights" :key="index" :style="{left:rect.left+'px',top:rect.top+'px',width:rect.width+'px',height:rect.height+'px'}"/></div>
          </div>
        </div>
      </div>
    </div>
    <dialog ref="choiceDialog" class="ui pdf-choices" aria-label="选择引文位置" @cancel.prevent="cancelChoice" @keydown.stop>
      <template v-if="choice">
        <h2>选择引文位置</h2>
        <p>第 {{page}} 页有 {{choice.offsets.length}} 处相同文字，请对照上下文选择。</p>
        <label v-if="choice.target.mark?.id"><input v-model="remember" type="checkbox">记住这次选择，更新摘录位置</label>
        <div class="pdf-matches">
          <button v-for="item in candidates" :key="item.location.offset" @click="chooseLocation(item.location)">
            <strong>第 {{item.location.pdf_anchor.occurrence+1}} 处</strong>
            <span>{{item.before}}<mark>{{choice.target.quote.length>70?choice.target.quote.slice(0,70)+'…':choice.target.quote}}</mark>{{item.after}}</span>
          </button>
        </div>
        <div class="row">
          <button v-if="choiceStart" @click="choiceStart-=10">上一组</button>
          <button v-if="choiceStart+10<choice.offsets.length" @click="choiceStart+=10">下一组</button>
          <button autofocus @click="cancelChoice">取消</button>
        </div>
      </template>
    </dialog>
  </section>
</template>

<style scoped>
.pdf-choices{width:min(530px,90vw);padding:22px;border:1px solid var(--ui-line);border-radius:var(--radius-card);color:var(--ui-ink);background:var(--ui-page)}
.pdf-choices[open]{display:flex;flex-direction:column;gap:14px;max-height:82vh;line-height:1.5}
.pdf-choices::backdrop{background:#10182766}
.pdf-choices label{display:flex;align-items:center;flex-direction:row;gap:8px;cursor:pointer}
.pdf-matches{min-height:0;overflow:auto;padding:3px}
.pdf-matches button{display:grid;gap:5px;width:100%;height:auto;padding:12px;text-align:left;white-space:normal;overflow-wrap:anywhere;border:1px solid var(--ui-line);justify-items:start}
.pdf-matches button+button{margin-top:8px}
.pdf-matches span{font-size:13px;color:var(--ui-muted)}
.pdf-matches mark{color:var(--ui-accent);background:var(--chosen);font-weight:600}
.pdf-choices .row{justify-content:flex-end}
/* 画布已含页面旋转，PDF.js 的文字层仍使用旋转前的宽高和页内坐标。 */
.pdf-text-layer[data-main-rotation="90"]{transform:rotate(90deg) translateY(-100%)}
.pdf-text-layer[data-main-rotation="180"]{transform:rotate(180deg) translate(-100%,-100%)}
.pdf-text-layer[data-main-rotation="270"]{transform:rotate(270deg) translateX(-100%)}
.pdf-text-layer{--scale-round-x:1px;--scale-round-y:1px;position:absolute;inset:0;overflow:clip;line-height:1;text-align:initial;letter-spacing:normal;word-spacing:normal;text-size-adjust:none;forced-color-adjust:none;transform-origin:0 0;color-scheme:only light;--min-font-size:1;--text-scale-factor:calc(var(--total-scale-factor) * var(--min-font-size));--min-font-size-inv:calc(1 / var(--min-font-size))}.pdf-text-layer :deep(:is(span,br)){color:transparent;position:absolute;white-space:pre;cursor:text;transform-origin:0 0;user-select:text}.pdf-text-layer :deep(> :not(.markedContent)),.pdf-text-layer :deep(.markedContent span:not(.markedContent)){z-index:1;--font-height:0;font-size:calc(var(--text-scale-factor) * var(--font-height));--scale-x:1;--rotate:0deg;transform:rotate(var(--rotate)) scaleX(var(--scale-x)) scale(var(--min-font-size-inv))}.pdf-text-layer :deep(.markedContent){display:contents}.pdf-text-layer :deep(::selection){color:transparent;background:rgba(70,105,170,.28)}.pdf-highlights{position:absolute;inset:0;pointer-events:none}.pdf-highlights i{position:absolute;background:#e4b72f55;outline:1px solid #9d730466;border-radius:2px}
</style>
