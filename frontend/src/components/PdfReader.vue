<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,shallowRef,watch} from 'vue'
import {ChevronLeft,ChevronRight,FileSearch,List,LoaderCircle,Minus,Moon,Plus,Search,Sun,X} from 'lucide-vue-next'
import type {PDFDocumentLoadingTask,RenderTask,TextLayer} from 'pdfjs-dist'
import {loadPdf,LocalPdfResources,matchQuote,pdfText,quoteLocation,quoteOffsets,quoteRange,selectedLocation,
  type PdfDocument,type PdfAnchor,type PdfLocation,type ReaderPosition,type ReaderSelection} from '../pdf_reader'

const props=withDefaults(defineProps<{url:string;title:string;initialState:ReaderPosition;initialAnnotation?:Mark&{quote:string};bookDirectoryOpen?:boolean}>(),{bookDirectoryOpen:undefined})
const emit=defineEmits<{state:[value:ReaderPosition];selection:[value:ReaderSelection|null];availability:[value:boolean];ready:[pages:number];lookup:[origin:ReaderPosition];anchor:[id:string,value:PdfLocation];'reveal-quote':[];'toggle-book-directory':[]}>()
const host=ref<HTMLElement>(),scrollArea=ref<HTMLElement>(),canvas=ref<HTMLCanvasElement>(),textLayer=ref<HTMLElement>(),paper=ref<HTMLElement>()
const doc=shallowRef<PdfDocument|null>(null),page=ref(1),pageInput=ref(1),zoom=ref(1),baseWidth=ref(640),height=ref(900)
const loading=ref(true),painting=ref(false),error=ref(''),hint=ref(''),hasText=ref(false),directory=ref(false),searchOpen=ref(false),query=ref(''),searching=ref(false)
const nightFilter=ref(false)
try{nightFilter.value=localStorage.getItem('inkdesk.pdf.night')==='true'}catch{}
function toggleNightFilter(){
  nightFilter.value=!nightFilter.value
  try{localStorage.setItem('inkdesk.pdf.night',String(nightFilter.value))}catch{}
}
function onScrollWheel(event:WheelEvent){
  if(!event.ctrlKey||!doc.value)return
  event.preventDefault()
  changeZoom(zoom.value+(event.deltaY<0?0.1:-0.1))
}
const outline=ref<{title:string;page:number;depth:number}[]>([]),highlights=ref<{left:number;top:number;width:number;height:number}[]>([])
const count=computed(()=>doc.value?.numPages||0),pageWidth=computed(()=>Math.round(baseWidth.value*zoom.value))
let documentSequence=0,renderSequence=0,searchSequence=0,disposed=false,loadTask:PDFDocumentLoadingTask|null=null,renderTask:RenderTask|null=null,layer:TextLayer|null=null
let observer:ResizeObserver|undefined,resizeTimer:ReturnType<typeof setTimeout>|undefined,scrollFrame=0,restoring=false,positionReady=false
type Mark={id:string;offset:number;pdf_anchor?:PdfAnchor}
type Target={quote:string;occurrence?:number;mark?:Mark}
let pendingPosition:Pick<ReaderPosition,'scroll'|'pdf_y'>={scroll:0}
let pendingQuote:Target|undefined,activeQuote:Target|undefined,highlightTimer:ReturnType<typeof setTimeout>|undefined
let drawing:Promise<void>|undefined,navigation=0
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
const lastShown=shallowRef<ReaderPosition|null>(null),searchBox=ref<HTMLInputElement>()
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
  return {page:page.value,zoom:zoom.value,scroll,pdf_y:clipped?.y??Math.min(1,Math.max(0,scroll/height.value))}
}
function publishPosition(){
  if(!positionReady||restoring||loading.value||painting.value||error.value||!doc.value)return
  const current=pagePosition(),last=lastShown.value
  if(last&&last.page===current.page&&last.zoom===current.zoom&&last.scroll===current.scroll&&last.pdf_y===current.pdf_y)return
  lastShown.value=current
  emit('state',{...current})
}
function preservePosition(){
  if(positionReady)pendingPosition=pagePosition()
}
function restorePosition(){
  const area=scrollArea.value
  if(!area)return
  restoring=true
  const y=pendingPosition.pdf_y
  const pixels=y===undefined?pendingPosition.scroll:y*height.value
  area.scrollTop=pixels
  viewportHeight=area.clientHeight
  // 很短的页面或页底可能无法顶对齐。没有主动滚动前仍保留原来的参考点。
  clipped=y!==undefined&&pixels>area.scrollTop+1?{scroll:area.scrollTop,y}:undefined
  restoring=false
}
function scrolled(){cancelAnimationFrame(scrollFrame);scrollFrame=requestAnimationFrame(publishPosition)}
function selectionChanged(){
  const selection=window.getSelection()
  if(!selection||selection.isCollapsed)return
  const anchorInside=!!textLayer.value?.contains(selection.anchorNode),focusInside=!!textLayer.value?.contains(selection.focusNode)
  if(anchorInside!==focusInside){hint.value='选段只支持当前页内的文字，请在同一页重新选择。';emit('selection',null);return}
  if(!anchorInside)return
  const quote=selection.toString().replace(/\s+/g,' ').trim()
  if(!quote)return
  if(quote.length>20000){hint.value='选中文字超过 20000 字，请缩小范围后重试。';emit('selection',null);return}
  if(!positionReady||!textLayer.value||!selection.rangeCount)return
  const location=selectedLocation(textLayer.value,selection.getRangeAt(0),quote)
  if(!location){hint.value='无法核实选文位置，请在当前页重新选择。';emit('selection',null);return}
  hint.value='';emit('selection',{page:page.value,quote,...location})
}
function clearSelection(){window.getSelection()?.removeAllRanges();emit('selection',null)}
function clearHighlight(){clearTimeout(highlightTimer);highlights.value=[];activeQuote=undefined}
function paint(){
  drawing=paintPage()
  return drawing
}
async function paintPage(){
  if(!doc.value||!canvas.value||!textLayer.value)return
  // 仅成功绘制的页可以覆盖上一次可读位置。
  positionReady=false;clearSelection()
  const sequence=++renderSequence,current=doc.value
  const previous=renderTask;previous?.cancel();layer?.cancel();renderTask=null;layer=null
  if(previous)await previous.promise.catch(()=>{})
  if(sequence!==renderSequence||disposed)return
  painting.value=true;error.value='';hasText.value=false;emit('availability',false);highlights.value=[]
  try{
    const [pdfjs,source]=await Promise.all([loadPdf(),current.getPage(page.value)])
    if(sequence!==renderSequence||disposed)return
    const natural=source.getViewport({scale:1}),scale=pageWidth.value/natural.width,viewport=source.getViewport({scale})
    height.value=Math.ceil(viewport.height)
    const draw=async()=>{
      const target=canvas.value;if(!target)return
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
      hasText.value=content.items.some(item=>'str' in item&&!!item.str.trim());emit('availability',hasText.value)
    }
    const results=await Promise.allSettled([draw(),text()])
    if(sequence!==renderSequence||disposed)return
    if(results[0].status==='rejected')throw results[0].reason
    if(results[1].status==='rejected')hint.value='这一页的文字层未能载入，原文仍可阅读。'
    await nextTick()
    if(sequence!==renderSequence||disposed)return
    restorePosition()
    positionReady=true
    const target=pendingQuote
    pendingQuote=undefined
    if(target)highlightQuote(target)
    else if(activeQuote)highlightQuote(activeQuote,false)
  }catch(e){if(sequence===renderSequence&&!disposed&&(e as Error)?.name!=='RenderingCancelledException')error.value='这一页未能显示：'+errorText(e)}
  finally{if(sequence===renderSequence){painting.value=false;publishPosition()}}
}
async function load(){
  const sequence=++documentSequence;++renderSequence;++searchSequence
  lastShown.value=null;pendingQuote=props.initialAnnotation?{quote:props.initialAnnotation.quote,mark:props.initialAnnotation}:undefined;clearHighlight();cancelChoice();match.value=null;searching.value=false;positionReady=false
  renderTask?.cancel();layer?.cancel();if(loadTask)await loadTask.destroy().catch(()=>{})
  if(sequence!==documentSequence||disposed)return
  doc.value=null;outline.value=[];loading.value=true;positionReady=false;error.value='';hint.value='';clearSelection()
  page.value=Math.max(1,props.initialState.page||1);pageInput.value=page.value;zoom.value=Math.max(.25,Math.min(4,props.initialState.zoom||1));pendingPosition={scroll:Math.max(0,props.initialState.scroll||0),pdf_y:props.initialState.pdf_y}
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
          if(row.dest){const dest=typeof row.dest==='string'?await result.getDestination(row.dest):row.dest;if(dest){const at=typeof dest[0]==='number'?dest[0]:await result.getPageIndex(dest[0]);items.push({title:row.title,page:at+1,depth})}}
          if(row.items.length)await collect(row.items,depth+1)
        }
      }
      if(raw)await collect(raw,0)
      if(sequence===documentSequence&&!disposed)outline.value=items
    }catch{if(sequence===documentSequence)outline.value=[]}
  }catch(e){if(sequence===documentSequence&&!disposed){error.value=(e as Error)?.name==='PasswordException'?'此 PDF 受密码保护，请先导入可阅读的副本。':'文档未能载入：'+errorText(e);loading.value=false}}
}
function measure(){
  const width=Math.max(240,Math.floor((scrollArea.value?.clientWidth||host.value?.clientWidth||680)-48))
  if(Math.abs(width-baseWidth.value)>2){preservePosition();baseWidth.value=width;return true}return false
}
function resize(){
  clearTimeout(resizeTimer)
  resizeTimer=setTimeout(()=>{
    if(measure())void paint()
    else if(positionReady&&clipped){
      preservePosition()
      restorePosition()
      publishPosition()
    }
  },120)
}
function changeZoom(value:number){
  const next=Math.max(.25,Math.min(4,Math.round(value*100)/100))
  if(next===zoom.value)return
  preservePosition()
  zoom.value=next
  void paint()
}
async function goTo(value:number,target?:Target,restore?:ReaderPosition){
  if(!doc.value||!Number.isFinite(value))return false
  const action=++navigation
  const next=Math.max(1,Math.min(count.value,Math.floor(value)))
  if(target?.occurrence===undefined){++searchSequence;searching.value=false;match.value=null}
  clearHighlight();cancelChoice();hint.value=''
  if(next===page.value&&positionReady&&!restore){
    if(target)highlightQuote(target)
    publishPosition()
    return true
  }
  if(restore)zoom.value=restore.zoom
  page.value=next;pageInput.value=next;pendingPosition=restore??{scroll:0};pendingQuote=target
  let task=paint()
  while(action===navigation&&!disposed){
    await task
    if(!drawing||drawing===task)break
    task=drawing
  }
  return action===navigation&&positionReady&&page.value===next
}
function openSearch(){searchOpen.value=true;void nextTick(()=>{searchBox.value?.focus();searchBox.value?.select()})}
function resetSearch(){
  ++searchSequence;searching.value=false;match.value=null;hint.value=''
  if(pendingQuote?.occurrence!==undefined)pendingQuote=undefined
  clearHighlight()
}
function closeSearch(){searchOpen.value=false;resetSearch()}
function searchKey(event:KeyboardEvent){
  if(event.defaultPrevented||choiceDialog.value?.open||document.querySelector('[aria-modal="true"]')||host.value?.closest('[inert]'))return
  const inInput=!!(event.target as HTMLElement)?.closest('input,textarea,select,[contenteditable=true]')
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'&&!inInput){
    event.preventDefault();openSearch()
  }else if(event.key==='Escape'&&searchOpen.value){event.preventDefault();closeSearch()}
  else if(!inInput&&doc.value&&!loading.value&&!painting.value&&!event.ctrlKey&&!event.altKey&&!event.metaKey){
    if((event.key==='ArrowLeft'||event.key==='PageUp')&&page.value>1){event.preventDefault();void goTo(page.value-1)}
    else if((event.key==='ArrowRight'||event.key==='PageDown')&&page.value<count.value){event.preventDefault();void goTo(page.value+1)}
  }
}
function jumpInput(){if(Number.isFinite(Number(pageInput.value)))void goTo(Number(pageInput.value));pageInput.value=page.value}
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
    clipped=undefined
    if(area){
      const first=highlights.value[0]
      area.scrollTop=Math.max(0,first.top-80)
      if(mark){
        const x=rect.left+first.left-area.getBoundingClientRect().left
        if(x<0||x+first.width>area.clientWidth)area.scrollLeft+=x-24
      }
    }
    activeQuote=target
    clearTimeout(highlightTimer);highlightTimer=setTimeout(clearHighlight,6000)
    hint.value=search?'':'已标出完整匹配的原文。'
  }
  return true
}
async function search(direction:0|1|-1=0){
  if(!doc.value||searching.value||!query.value.trim())return
  const sequence=++searchSequence,current=doc.value,needle=pdfText(query.value,true),start=page.value
  const previous=direction&&match.value?.page===start?match.value:null,origin=lastShown.value
  searching.value=true;hint.value='正在查找全文…'
  try{
    for(let step=0;step<current.numPages+(previous?1:0);step++){
      const at=(start-1+current.numPages+(direction||1)*step)%current.numPages+1
      const source=await current.getPage(at),content=await source.getTextContent()
      if(sequence!==searchSequence||disposed)return
      const value=pdfText(content.items.map(item=>'str' in item?item.str:'').join(''),true)
      const total=quoteOffsets(value,needle,true).length
      const index=previous&&!step?previous.index+direction:direction===-1?total-1:0
      if(index<0||index>=total)continue
      const ok=await goTo(at,{quote:query.value,occurrence:index})
      if(sequence!==searchSequence||disposed)return
      if(ok){
        match.value={page:at,index,count:total}
        if(origin)emit('lookup',origin)
        if(hint.value.startsWith('已定位'))hint.value='已找到匹配页，请对照原文查看。'
      }else hint.value=''
      return
    }
    match.value=null;hint.value='全文没有找到这段文字。扫描页需要先进行文字识别。'
  }catch(e){if(sequence===searchSequence)hint.value='查找未完成：'+errorText(e)}finally{if(sequence===searchSequence)searching.value=false}
}
watch(()=>props.url,()=>{void load()})
watch(query,resetSearch)
watch(directory,()=>{void nextTick(resize)})
onMounted(()=>{window.addEventListener('keydown',searchKey);observer=new ResizeObserver(resize);if(host.value)observer.observe(host.value);document.addEventListener('selectionchange',selectionChanged);void load()})
onUnmounted(()=>{window.removeEventListener('keydown',searchKey);disposed=true;++documentSequence;++renderSequence;++searchSequence;observer?.disconnect();clearTimeout(resizeTimer);clearTimeout(highlightTimer);cancelAnimationFrame(scrollFrame);document.removeEventListener('selectionchange',selectionChanged);renderTask?.cancel();layer?.cancel();void loadTask?.destroy().catch(()=>{})})
defineExpose({goTo,outline,publishPosition,position:()=>positionReady?pagePosition():lastShown.value??props.initialState})
</script>

<template>
  <section ref="host" class="pdf-reader" :aria-label="title+'阅读器'">
    <div class="pdf-toolbar">
      <button class="icon" :aria-pressed="bookDirectoryOpen??directory" aria-label="展开文档目录" data-tooltip="文档目录" :disabled="!doc" @click="bookDirectoryOpen===undefined ? directory=!directory : emit('toggle-book-directory')"><List/></button>
      <span class="pdf-toolbar-divider"/>
      <button class="icon" aria-label="上一页" data-tooltip="上一页" :disabled="page<=1||loading||painting" @click="goTo(page-1)"><ChevronLeft/></button>
      <label class="pdf-page-input"><input v-model.number="pageInput" type="number" min="1" :max="count" aria-label="当前页码" :disabled="!doc" @change="jumpInput" @keydown.enter="jumpInput"/><span>/ {{count||'—'}}</span></label>
      <button class="icon" aria-label="下一页" data-tooltip="下一页" :disabled="page>=count||loading||painting" @click="goTo(page+1)"><ChevronRight/></button>
      <span class="pdf-toolbar-divider"/>
      <button class="icon" aria-label="缩小" data-tooltip="缩小" :disabled="!doc||zoom<=.25" @click="changeZoom(zoom-.1)"><Minus/></button>
      <button class="pdf-zoom" data-tooltip="恢复适合宽度" :disabled="!doc" @click="changeZoom(1)">{{Math.round(zoom*100)}}%</button>
      <button class="icon" aria-label="放大" data-tooltip="放大 (Ctrl+滚轮)" :disabled="!doc||zoom>=4" @click="changeZoom(zoom+.1)"><Plus/></button>
      <span class="pdf-toolbar-divider"/>
      <button class="icon" :aria-pressed="nightFilter" :aria-label="nightFilter?'关闭夜间护眼':'开启夜间护眼'" :data-tooltip="nightFilter?'恢复原色':'夜间反色护眼'" :disabled="!doc" @click="toggleNightFilter"><Sun v-if="nightFilter"/><Moon v-else/></button>
      <button class="icon pdf-search-toggle" :aria-pressed="searchOpen" aria-label="查找全文" data-tooltip="查找全文 (Ctrl+F)" :disabled="!doc" @click="searchOpen?closeSearch():openSearch()"><Search/></button>
      <span v-if="painting" class="pdf-rendering" role="status"><LoaderCircle/> 正在显示</span>
    </div>
    <form v-if="searchOpen" class="pdf-search" @submit.prevent="search(match?1:0)">
      <Search/><input ref="searchBox" v-model="query" placeholder="在这份文档中查找" aria-label="查找文档全文"/>
      <span v-if="match&&match.page===page">本页 {{match.index+1}} / {{match.count}}</span>
      <button :disabled="searching||!query.trim()">{{match?'下一处':'查找'}}</button>
      <button type="button" :disabled="searching||!query.trim()" @click="search(-1)">上一处</button>
      <button type="button" class="icon" aria-label="关闭查找" @click="closeSearch"><X/></button>
    </form>
    <div v-if="hint" class="pdf-hint" role="status">{{hint}}<button class="icon" aria-label="关闭阅读提示" @click="hint=''"><X/></button></div>
    <div class="pdf-body">
      <aside v-if="directory" class="pdf-directory" aria-label="文档目录"><header><strong>目录</strong><button class="icon" aria-label="收起目录" @click="directory=false"><X/></button></header><div><button v-for="(item,index) in outline" :key="index" :style="{paddingLeft:(12+Math.min(5,item.depth)*12)+'px'}" :class="{active:item.page===page}" @click="goTo(item.page)"><span>{{item.title}}</span><small>{{item.page}}</small></button><p v-if="!outline.length">这份文档没有可用目录，可使用页码或全文查找。</p></div></aside>
      <div ref="scrollArea" class="pdf-scroll" tabindex="0" aria-label="文档正文，可滚动与方向键翻页" @scroll.passive="scrolled" @wheel="onScrollWheel">
        <div v-if="loading" class="pdf-placeholder" role="status"><LoaderCircle class="spin"/><p>正在打开原文…</p></div>
        <div v-else-if="error" class="pdf-placeholder" role="alert"><FileSearch/><p>{{error}}</p><button v-if="doc" @click="paint">重试本页</button><button v-if="doc&&lastShown" @click="goTo(lastShown.page,undefined,lastShown)">返回上次可读页</button><button v-if="!doc" @click="load">重新打开</button></div>
        <div v-show="doc&&!error" class="pdf-page-wrap" :style="{width:(pageWidth+48)+'px',minWidth:'100%'}">
          <div ref="paper" class="pdf-paper" :class="{'is-night':nightFilter}" :style="{width:pageWidth+'px',height:height+'px'}"><canvas ref="canvas" :aria-label="'原文第 '+page+' 页'"/><div ref="textLayer" class="pdf-text-layer"/><div class="pdf-highlights" aria-hidden="true"><i v-for="(rect,index) in highlights" :key="index" :style="{left:rect.left+'px',top:rect.top+'px',width:rect.width+'px',height:rect.height+'px'}"/></div></div>
          <p v-if="!painting&&!hasText" class="pdf-no-text">本页没有可选择文字，仍可阅读原文。扫描页暂不支持选段提问。</p>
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
.pdf-reader{display:flex;flex-direction:column;min-width:0;min-height:0;height:100%;color:var(--ui-ink);background:var(--ui-surface)}
.pdf-toolbar,.pdf-search{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:8px 14px;min-height:48px;border-bottom:1px solid var(--ui-line);background:var(--reading-panel);flex-shrink:0;font-size:calc(12px * var(--font-scale))}
.pdf-toolbar .icon,.pdf-search .icon,.pdf-directory .icon,.pdf-hint .icon{width:32px;min-height:32px;padding:6px;border-color:transparent;flex-shrink:0}.pdf-reader svg{width:16px;height:16px;flex-shrink:0}.pdf-toolbar-divider{height:18px;border-left:1px solid var(--ui-line);margin:0 4px}.pdf-page-input{display:flex;flex-direction:row;align-items:center;gap:7px;white-space:nowrap;color:var(--ui-muted)}.pdf-page-input input{width:54px;min-height:30px;padding:4px;text-align:center;font-size:inherit;appearance:textfield}.pdf-page-input input::-webkit-inner-spin-button{appearance:none}.pdf-toolbar .pdf-zoom{min-width:64px;padding:5px 8px;font-size:inherit;border-color:transparent}.pdf-search-toggle{margin-left:auto}.pdf-rendering{display:flex;align-items:center;gap:5px;color:var(--ui-muted)}.pdf-rendering svg,.spin{animation:pdf-spin 1s linear infinite}.pdf-search>input{flex:1;min-width:120px;font-size:inherit;padding:7px 10px}.pdf-search>button{font-size:inherit;padding:6px 9px}
.pdf-body{display:flex;flex:1;min-height:0;min-width:0;position:relative}.pdf-directory{width:220px;max-width:70%;flex-shrink:0;display:flex;flex-direction:column;background:var(--reading-panel);border-right:1px solid var(--ui-line);font-size:calc(12px * var(--font-scale));z-index:3}.pdf-directory header{display:flex;align-items:center;justify-content:space-between;padding:8px 12px;border-bottom:1px solid var(--ui-line)}.pdf-directory>div{overflow:auto;min-height:0;padding:8px}.pdf-directory>div>button{display:flex;gap:12px;align-items:baseline;justify-content:space-between;width:100%;white-space:normal;font-size:inherit;line-height:1.6;padding:9px 10px;border:1px solid transparent;text-align:left;background:transparent}.pdf-directory button>span{min-width:0;overflow-wrap:anywhere}.pdf-directory small{color:var(--ui-muted);font-size:inherit}.pdf-directory .active{background:var(--ui-surface);border-color:var(--ui-line)}.pdf-directory p{padding:12px;color:var(--ui-muted);line-height:1.7}
.pdf-scroll{flex:1;min-width:0;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable}.pdf-page-wrap{padding:24px;box-sizing:border-box;width:max-content;min-height:100%}.pdf-paper{position:relative;overflow:hidden;background:white;box-shadow:0 1px 5px #0002;margin:auto;isolation:isolate;transition:filter 160ms ease}.pdf-paper.is-night{filter:invert(.88) hue-rotate(180deg)}.pdf-paper>canvas{display:block;width:100%;height:100%}.pdf-placeholder{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:40px 24px;min-height:260px;text-align:center;font-size:calc(13px * var(--font-scale));color:var(--ui-muted)}.pdf-placeholder>svg{width:28px;height:28px}.pdf-placeholder>p{max-width:560px;overflow-wrap:anywhere;line-height:1.8}.pdf-no-text{text-align:center;white-space:normal;color:var(--ui-muted);font-size:calc(12px * var(--font-scale));line-height:1.8;padding:12px;max-width:720px;margin:auto}.pdf-hint{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:4px 12px;font-size:calc(12px * var(--font-scale));line-height:1.7;background:var(--ui-control);border-bottom:1px solid var(--ui-line);color:var(--ui-muted)}
.pdf-text-layer{position:absolute;inset:0;overflow:clip;line-height:1;text-align:initial;letter-spacing:normal;word-spacing:normal;text-size-adjust:none;forced-color-adjust:none;transform-origin:0 0;color-scheme:only light;--min-font-size:1;--text-scale-factor:calc(var(--total-scale-factor) * var(--min-font-size));--min-font-size-inv:calc(1 / var(--min-font-size))}.pdf-text-layer :deep(:is(span,br)){color:transparent;position:absolute;white-space:pre;cursor:text;transform-origin:0 0;user-select:text}.pdf-text-layer :deep(> :not(.markedContent)),.pdf-text-layer :deep(.markedContent span:not(.markedContent)){z-index:1;--font-height:0;font-size:calc(var(--text-scale-factor) * var(--font-height));--scale-x:1;--rotate:0deg;transform:rotate(var(--rotate)) scaleX(var(--scale-x)) scale(var(--min-font-size-inv))}.pdf-text-layer :deep(.markedContent){display:contents}.pdf-text-layer :deep(::selection){color:transparent;background:rgba(70,105,170,.28)}.pdf-highlights{position:absolute;inset:0;pointer-events:none}.pdf-highlights i{position:absolute;background:#e4b72f55;outline:1px solid #9d730466;border-radius:2px}
@container reading (max-width:850px){.pdf-directory{position:absolute;inset:0 auto 0 0;box-shadow:5px 0 16px #0001}.pdf-rendering{display:none}}
@keyframes pdf-spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.pdf-rendering svg,.spin{animation:none}}
</style>
