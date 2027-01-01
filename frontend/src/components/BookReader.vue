<script setup lang="ts">
import {vReaderTitle} from '../reader_title'
import {computed,nextTick,onBeforeUnmount,onMounted,reactive,ref,watch} from 'vue'
import {Ellipsis,ArrowLeft,ArrowLeftRight,Bookmark,BookmarkCheck,BookmarkPlus,Check,CornerUpLeft,ChevronLeft,ChevronRight,ChevronsLeft,ChevronsRight,Clock3,Download,Highlighter,List,Maximize,MessageCircle,Minimize,MousePointer2,Pin,Ruler,Search,CaseSensitive,Unplug,X} from 'lucide-vue-next'
import {locatePassage,novelPath,passage} from '../online'
import {api,ApiError,native} from '../api'
import {curtainOpen,quietReading} from '../privacy'
import type {PdfLocation,ReaderPosition,ReaderSelection} from '../pdf_reader'
import {alignImage,bookmarkAt,visibleImage} from '../epub_bookmarks'
import type {ImageAnchor,BookChapter,BookDetail,BookPosition,BookAnnotation,BookFont,BookGroup,BookMark,BookSelection,ChapterContent,Passage,ReaderSettings} from '../book_types'
import type {MaterialItem} from '../material_types'
import {normalize,preciseProgress} from '../book_shelf'
import {date} from '../types'
import {defaultReaderSettings} from '../book_types'
import {contrastRatio,dimColor,readerThemes,toHexColor,type ReaderTheme} from '../reader_themes'
import {readerSystemFonts,storedReaderSystemFont,type ReaderSystemFont} from '../reader_fonts'
import Cover from './Cover.vue'
import PdfReader from './PdfReader.vue'
import ReaderOptions from './ReaderOptions.vue'
import ReaderSelectionActions from './ReaderSelectionActions.vue'
import ReaderMarginTools from './ReaderMarginTools.vue'
import ReadingRuler from './ReadingRuler.vue'
import AppSelect from './AppSelect.vue'
import '../reader-polish.css'
import '../reader-tools.css'
import '../reader-navigation.css'
import '../reader-options.css'

// 阅读会话一经创建就固定记录策略。卸载和迟到的异步回调不能重新开启写入。
let stagingRound=false
const props=defineProps<{initialMode?:'review'|'reread';bookId:string;backLabel?:string;generation:string;groups?:BookGroup[];initialSourcePage?:number;initialSourceChapter?:string;initialSourceFragment?:string;initialSourceOffset?:number;initialAnnotation?:BookAnnotation;initialImage?:ImageAnchor;initialAssistantIntent?:'question'|'outline'|'draft';assistantBeforeClose?:()=>Promise<void>}>()
const quiet=quietReading.value
const reviewing=ref(props.initialMode==='review'),starting=ref(false),temporarySize=ref(false)
let restartRequested=props.initialMode==='reread'&&!quiet
const emit=defineEmits<{back:[];switchSource:[];changed:[];'open-material':[id:string,book?:BookDetail]}>()
const online=props.bookId.startsWith('web-')
const highlights=CSS.highlights as HighlightRegistry & Pick<Map<string,Highlight>,'set'|'delete'>
const book=ref<BookDetail|null>(null),content=ref<ChapterContent|null>(null),chapter=ref(0),page=ref(1),pdfState=reactive<ReaderPosition>({page:1,zoom:1,scroll:0})
const left=ref<'toc'|'bookmarks'|'notes'|'search'|'sessions'|null>(null),right=ref<'settings'|'assistant'|null>(!online&&props.initialAssistantIntent?'assistant':null),scope=ref<'global'|'book'>('global')
const settings=reactive<ReaderSettings>({...defaultReaderSettings}),fontList=ref<BookFont[]>([]),fontFamilies=reactive<Record<string,string>>({})
// 单书纸色独立于应用主题。先取窗口的实际颜色，再为阅读控件选择明暗底，避免「跟随」反向引用控件配色。
const windowStyle=getComputedStyle(document.documentElement)
const themes=readerThemes.map(item=>item.id==='follow'
  ?{...item,paper:toHexColor(windowStyle.backgroundColor),ink:toHexColor(windowStyle.color)}
  :item)
const palette=computed(()=>{
  const theme=themes.find(item=>item.id===settings.theme)||themes[0]
  const paper=settings.paperColor||theme.paper
  const fallback=contrastRatio(paper,'#111111')>contrastRatio(paper,'#ffffff')?'#111111':'#ffffff'
  const ink=settings.inkColor||(settings.paperColor&&contrastRatio(paper,theme.ink)<4.5?fallback:theme.ink)
  const display=dimColor(paper,settings.brightness)
  const contrast=contrastRatio(display,dimColor(ink,settings.brightness))
  return {paper,ink,display,contrast,dark:contrastRatio(display,'#ffffff')>contrastRatio(display,'#111111')}
})
const themeStyle=computed(()=>{
  const {paper,ink,display}=palette.value
  // 亮度只作用在原文。不改变读者的纸墨，用实际可见的纸色检查独立工具文字。
  const black=contrastRatio(display,'#000000')>contrastRatio(display,'#ffffff')
  const safest=black?'#000000':'#ffffff'
  const chrome=contrastRatio(display,ink)>=5.5?ink:safest
  const quiet=contrastRatio(display,chrome)>=8?'color-mix(in srgb,var(--reader-tools) 80%,var(--reader-display))':chrome
  const accent=black?'#205949':'#9ccab6'
  return {'--reader-paper':paper,'--reader-ink':ink,'--reader-display':display,'--reader-brightness':settings.brightness/100,
    '--reader-tools':chrome,'--reader-calm':quiet,'--reader-action':contrastRatio(display,accent)>=4.5?accent:chrome}

})
const colorNotice=computed(()=>{
  if(palette.value.contrast>=4.5)return ''
  return contrastRatio(palette.value.paper,palette.value.ink)<4.5
    ?'文字和纸色较接近，建议调整墨色或底色。'
    :'当前亮度下文字对比度较低，建议调高亮度。'
})
function selectReaderTheme(theme:ReaderTheme){
  Object.assign(settings,{theme,paperColor:'',inkColor:''})
}
const localFonts=ref<ReaderSystemFont[]>([])
const systemFontBusy=ref(false),systemFontError=ref(''),fontListFailed=ref(false)
const pendingFontChoice=ref<string|null>(null)
const scopeBusy=ref(false)
let fontChoiceVersion=0
function cancelPendingFontChoice(){pendingFontChoice.value=null;return ++fontChoiceVersion}
const pdfViewTarget=ref<HTMLElement>(),pdfToolTarget=ref<HTMLElement>()
const scroll=ref<HTMLElement>(),body=ref<HTMLElement>(),pdf=ref<InstanceType<typeof PdfReader>>(),selection=ref<BookSelection|null>(null)
const readingSurface=ref<HTMLElement>(),selectionToolbar=ref<InstanceType<typeof ReaderSelectionActions>>(),selectionToolbarPosition=reactive({left:'8px',top:'8px'})

const readerWidth=ref(0),columnWidth=ref(0)
const readingSize=computed(()=>temporarySize.value?Math.min(80,Math.round(settings.fontSize*1.35)):settings.fontSize)
const lineCapacity=computed(()=>Math.max(1,Math.floor(columnWidth.value/(readingSize.value+settings.letterSpacing))))
function enlargeTemporarily(){
 if(!body.value||loading.value||chapterLoading.value||scopeBusy.value)return
 const anchor=layoutAnchor()
 temporarySize.value=!temporarySize.value
 void nextTick(()=>restoreAnchor(anchor))
}
watch(body,(element,_,onCleanup)=>{
  if(!element?.parentElement)return
  const observer=new ResizeObserver(([entry])=>{columnWidth.value=entry.contentRect.width})
  observer.observe(element.parentElement)
  onCleanup(()=>observer.disconnect())
},{flush:'post'})
const operationsOpen=ref(false),analysisOffset=ref(0)
const ruler=ref<InstanceType<typeof ReadingRuler>>()
const guideMode=ref<'off'|'follow'|'fixed'>('off')
function toggleGuide(pin=false){
  guideMode.value=pin?(guideMode.value==='fixed'?'follow':'fixed'):(guideMode.value==='off'?'follow':'off')
  if(document.activeElement?.closest('.guide-control'))scroll.value?.focus({preventScroll:true})
}
const readerExtras=reactive({line:false,clock:false,chapter:false,marks:true})
const clockTime=ref('')
const customLayouts=ref<{name:string;settings:ReaderSettings}[]>([])
import {saveLibraryPreference,syncPreference} from '../preferences_sync'
const layoutName=ref('')
try{
  const saved=JSON.parse(localStorage.getItem('inkdesk.reading.display')||'{}')
  for(const k of Object.keys(readerExtras) as (keyof typeof readerExtras)[])if(typeof saved[k]==='boolean')readerExtras[k]=saved[k]
  const layouts=JSON.parse(localStorage.getItem('inkdesk.reading.layouts')||'[]')
  if(Array.isArray(layouts))customLayouts.value=layouts.filter(l=>typeof l?.name==='string'&&l.settings?.mode)
}catch{}
watch(readerExtras,()=>{try{localStorage.setItem('inkdesk.reading.display',JSON.stringify(readerExtras));syncPreference('inkdesk.reading.display',{...readerExtras})}catch{error.value='本机无法保存显示偏好。'}})
function saveLayout(){
  const name=layoutName.value.trim()
  if(!name)return
  const list=[...customLayouts.value.filter(item=>item.name!==name),{name,settings:{...settings}}]
  try{saveLibraryPreference('inkdesk.reading.layouts',list);customLayouts.value=list;layoutName.value=''}
  catch{error.value='本机无法保存排版组合。'}
}
function removeLayout(name:string){
  const list=customLayouts.value.filter(item=>item.name!==name)
  try{saveLibraryPreference('inkdesk.reading.layouts',list);customLayouts.value=list}
  catch{error.value='本机无法删除排版组合。'}
}
const toolsPinned=ref(false),pointerAtTools=ref(false)
const topTools=ref<HTMLElement>(),bottomTools=ref<HTMLElement>()
const topToolsHeight=ref(48),bottomToolsHeight=ref(46)
watch([topTools,bottomTools],([top,bottom],_,onCleanup)=>{
  if(!top||!bottom)return
  const measure=()=>{
    topToolsHeight.value=top.offsetHeight
    bottomToolsHeight.value=bottom.offsetHeight
  }
  measure()
  const observer=new ResizeObserver(measure)
  observer.observe(top)
  observer.observe(bottom)
  onCleanup(()=>observer.disconnect())
},{flush:'post'})
const pageNavigation=reactive({page:1,total:1,atStart:true,atEnd:true})
const loading=ref(true),chapterLoading=ref(false),error=ref(''),notice=ref(''),saving=ref(false),search=ref(''),tocSearch=ref(''),results=ref<{chapter:number;offset:number;quote:string;continued?:boolean}[]>([])
const modal=ref<'annotation'|'font-preview'|null>(null),annotationBody=ref(''),fontBusy=ref(false),searchBusy=ref(false)
const fontPreview=ref<BookFont|null>(null),fontSample=ref('阅读是一场缓慢而持久的积累。\n山河远阔，人间烟火。\n0123456789')
const fontImportButton=ref<HTMLButtonElement>(),fontPreviewInput=ref<HTMLTextAreaElement>(),fontDialog=ref<HTMLDialogElement>()
// 本地切章大多只需一帧，慢章节保留可读原文，在原有页脚提示进度。
const waitingForChapter=ref(false)
watch(chapterLoading,(busy,_,cleanup)=>{
  waitingForChapter.value=false
  if(!busy||!content.value)return
  const id=window.setTimeout(()=>{waitingForChapter.value=true},320)
  cleanup(()=>clearTimeout(id))
})
const searched=ref(''),inChapter=ref(false),searchedChapter=ref<number>()
// 编辑期间保留上次查阅的原处和选中项，迟到的结果也只在输入词相同时显示。
const searchEdited=computed(()=>search.value.trim()!==searched.value||
  (inChapter.value?chapter.value:undefined)!==searchedChapter.value)
const searchSkipped=ref<string[]>([])
const searchId=ref(''),searchProgress=ref({completed:0,total:0}),searchFinished=ref(false),searchCancelling=ref(false)
const relatedNotes=ref<MaterialItem[]>([]),sessions=ref<{id:string;started_at:string;updated_at:string;duration_seconds:number}[]>([])
let sessionId:string=globalThis.crypto?.randomUUID?.()||('reading-'+Date.now()+'-'+Math.random().toString(36).slice(2))
const isPdf=computed(()=>book.value?.format==='pdf'),chapterTitle=computed(()=>book.value?.chapters.find(item=>item.index===chapter.value)?.title||'正文')
const immersive=computed(()=>!!book.value&&!isPdf.value&&!loading.value)
const leftPane=ref<HTMLElement>(),rightPane=ref<HTMLElement>()
const panelTriggers:{left?:HTMLElement;right?:HTMLElement}={}
let lastPanel:'left'|'right'='right'
// 查阅只借用空白页边。调整排版独立留出预览区域，窄窗改为底栏。
const panelSizes={left:308,settings:308,assistant:364}
const panelGap=26,outerGap=0
const availableWidth=computed(()=>readerWidth.value||window.innerWidth)
const paperInset=computed(()=>settings.margin==='wide'?64:settings.margin==='compact'?24:44)
const textGutter=computed(()=>Math.floor(Math.max(16+paperInset.value,(availableWidth.value-settings.width)/2)-6))
const leftReserve=panelSizes.left+outerGap+panelGap
function reserveRight(panel:'assistant'|'settings'|null){
  return panel==='assistant'?panelSizes.assistant+panelGap:panelSizes.settings+outerGap+panelGap
}
const singlePanel=computed(()=>availableWidth.value<1100||textGutter.value*2<leftReserve+reserveRight(right.value))
const showLeft=computed(()=>!!left.value&&!(immersive.value&&singlePanel.value&&right.value))
// 摘录贴近读者标注的右书边。需要并排查看助手或排版时，沿用双侧布局。
const notesRight=computed(()=>immersive.value&&left.value==='notes'&&!right.value)
const moreNotes=ref(false)
watch(notesRight,()=>{moreNotes.value=!!noteQuery.value})
watch(moreNotes,on=>{if(!on)noteQuery.value=''})
const notesWidth=computed(()=>Math.min(400,Math.max(282,Math.round(availableWidth.value*.236))))
const panelLayout=computed(()=>{
  if(!immersive.value||!showLeft.value&&!right.value)return {drawer:false,preview:false,shift:0}
  if(right.value==='settings'&&!showLeft.value)return {drawer:false,preview:true,shift:0}
  const gutter=textGutter.value,space=paperInset.value+8
  const min=(showLeft.value&&!notesRight.value?leftReserve:space)-gutter
  const max=gutter-(notesRight.value?notesWidth.value+outerGap+panelGap:right.value?reserveRight(right.value):space)
  // 以剩余可读区域为中心，避免版芯贴着单侧面板、另一侧却留下大块空白。
  if(min<=max)return {drawer:false,preview:false,shift:Math.round((min+max)/2)}
  if(notesRight.value&&availableWidth.value-notesWidth.value>=460)return {drawer:false,preview:true,shift:0}
  if(right.value==='assistant'&&!showLeft.value&&availableWidth.value-panelSizes.assistant>=460)
    return {drawer:false,preview:true,shift:0}
  return {drawer:true,preview:false,shift:0}
})
const drawerOpen=computed(()=>panelLayout.value.drawer)
const panelStyle=computed(()=>({
  '--reader-shift':panelLayout.value.shift+'px','--reader-outer':outerGap+'px','--reader-inset':paperInset.value+'px',
  '--reader-left-size':(notesRight.value?notesWidth.value:panelSizes.left)+'px','--reader-settings-size':panelSizes.settings+'px',
  '--reader-assistant-size':panelSizes.assistant+'px'
}))
function rememberPanelTrigger(side:'left'|'right'){
  lastPanel=side
  const active=document.activeElement
  if(active instanceof HTMLElement&&!active.closest('.book-reader-sidebar,.book-reader-assistant'))panelTriggers[side]=active
}
function focusOpenPanel(side:'left'|'right'){
  if(!immersive.value)return
  void nextTick(()=>{
    const pane=side==='left'?leftPane.value:rightPane.value
    const close=pane?.querySelector<HTMLButtonElement>('header button[aria-label^="收起"],header button[aria-label^="关闭"]')
    const input=side==='left'&&left.value==='search'?pane?.querySelector<HTMLInputElement>('.book-search-form input'):null
    const focusTarget=input||close||pane
    focusTarget?.focus({preventScroll:true})
    input?.select()
  })
}
function dismissPanel(side:'left'|'right'){
  if(side==='left')left.value=null
  else right.value=null
  if(immersive.value)void nextTick(()=>{
    if(!showLeft.value&&!right.value&&scroll.value){
      scroll.value.focus({preventScroll:true})
      return
    }
    if(showLeft.value&&side==='right'){focusOpenPanel('left');return}
    const pane=right.value?rightPane.value:leftPane.value
    ;(pane||panelTriggers[side])?.focus({preventScroll:true})
  })
}
function dismissDrawer(){
  const focused=document.activeElement
  const closeRight=right.value&&(!showLeft.value||rightPane.value?.contains(focused)||(!leftPane.value?.contains(focused)&&lastPanel==='right'))
  if(closeRight){
    if(right.value==='assistant')void closeAssistant()
    else dismissPanel('right')
  }else if(showLeft.value)dismissPanel('left')
}
async function dismissBackdrop(){
  try{
    if(right.value==='assistant')await checkAssistant()
    const side=right.value&&(!showLeft.value||lastPanel==='right')?'right':'left'
    if(side==='left')right.value=null
    else left.value=null
    dismissPanel(side)
  }catch(e){error.value=fail(e)}
}
const panelOpen=computed(()=>!!(left.value||right.value||operationsOpen.value||modal.value||error.value))
const nearChapterEnd=ref(false)
const endVisible=ref(false),finishDismissed=ref(false),finishDialog=ref<HTMLDialogElement>()
const finishing=ref(false),finishError=ref(''),joinFinished=ref(false)
const finishedGroup=computed(()=>online?undefined:props.groups?.find(group=>group.name==='已读完'&&!book.value?.group_ids.includes(group.id)))
const pdfReadable=ref(false)
const offerFinish=computed(()=>!quiet&&!reviewing.value&&endVisible.value&&(!isPdf.value||pdfReadable.value)&&canReadChapter.value&&(!imageChapter.value||imageStatus.value==='ready')&&!finishDismissed.value&&book.value?.status!=='read'&&!loading.value&&!chapterLoading.value)
// 展开排版后末页可能退到视区外。保留原来的工具宽度，避免指针下的排版变成助手。
const reserveFinish=ref(false)
watch(panelOpen,open=>{reserveFinish.value=open&&offerFinish.value},{flush:'sync'})
const toolsOpen=computed(()=>!immersive.value||!!right.value||!!left.value||operationsOpen.value||!!modal.value||!!error.value||toolsPinned.value||pointerAtTools.value)
// 小说页脚留出九个字，PDF 沿用回顾按钮的位置。短反馈不应盖住正文或高亮句。
const briefNotice=computed(()=>!conflict.value&&!!notice.value&&
  (immersive.value?notice.value.length<=9:isPdf.value&&notice.value.length<=6))
function trackToolEdge(event:PointerEvent){
  if(!immersive.value||event.pointerType==='touch'||event.buttons)return
  const target=event.target as Element,rect=(event.currentTarget as HTMLElement).getBoundingClientRect()
  if(target.closest('.book-resting-tools,.book-resting-footer'))return
  pointerAtTools.value=!!target.closest('.book-reader-toolbar,.book-page-actions')||event.clientY-rect.top<=6||rect.bottom-event.clientY<=22
}
function togglePaperTools(event:MouseEvent){
  if(event.detail>1||panelOpen.value||!window.getSelection()?.isCollapsed)return
  const target=event.target as Element
  if(!target.closest('.book-paper')||target.closest('a,button,input,select,textarea,video,audio'))return
  pointerAtTools.value=false
  toolsPinned.value=!toolsPinned.value
}
function showReadingTools(){
  toolsPinned.value=true
  void nextTick(()=>topTools.value?.querySelector<HTMLButtonElement>('.book-tool')?.focus({preventScroll:true}))
}
// 沉浸阅读时主导航已收起。F6 从正文进入阅读工具，再按一次回到原文。
function focusReadingTools(reverse:boolean){
 const header=topTools.value
 if(!header)return
 if(header.contains(document.activeElement)||bottomTools.value?.contains(document.activeElement)){
  toolsPinned.value=false
  scroll.value?.focus({preventScroll:true})
  return
 }
 toolsPinned.value=true
 void nextTick(()=>{
  const tools=header.querySelectorAll<HTMLButtonElement>('.book-quick-nav .book-tool:enabled,.book-window-tools > .book-tool:enabled')
  tools[reverse?tools.length-1:0]?.focus({preventScroll:true})
 })
}
// Windows 的单窗口阅读器在首尾会多停一次空焦点。只连接两个端点，网页保留浏览器原有的 Tab 路径。
function linkToolEdges(event:KeyboardEvent){
 const first=topTools.value?.querySelector<HTMLButtonElement>('.book-tool:enabled')
 const bar=bottomTools.value
 if(!desktopWindow||!first||!bar||!toolsOpen.value)return
 if(event.shiftKey?event.target!==first:!bar.contains(event.target as Node))return
 const last=Array.from(bar.querySelectorAll<HTMLElement>('button:enabled,input:enabled'))
  .reverse().find(el=>el.tabIndex>=0&&el.getClientRects().length)
 if(!last||!event.shiftKey&&event.target!==last)return
 event.preventDefault()
 const target=event.shiftKey?last:first
 target.focus({preventScroll:true})
}
function revealKeyboardTools(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||removeNoteDialog.value?.open||finishDialog.value?.open||(event.target as Element)?.closest('dialog[open],[aria-modal=true]'))return
  if(event.key==='Escape'&&selection.value&&!modal.value&&!panelOpen.value){clearSelection();event.preventDefault();return}
  if(event.key==='Escape'&&guideMode.value!=='off'&&!panelOpen.value&&!modal.value&&!operationsOpen.value&&!toolsPinned.value){
    guideMode.value='off';event.preventDefault();return
  }
  if(immersive.value&&!panelOpen.value&&!event.altKey&&!event.ctrlKey&&!event.metaKey){
    if(event.key==='F6'&&!selection.value&&!curtainOpen.value&&!document.querySelector(':popover-open,dialog[open]')){
      event.preventDefault()
      if(!event.repeat)focusReadingTools(event.shiftKey)
      return
    }
    if(event.key==='Tab'){
      if(!selection.value)linkToolEdges(event)
      toolsPinned.value=true
    }
  }
  if(event.key==='Escape'&&immersive.value&&!panelOpen.value){
    if(toolsPinned.value)event.preventDefault()
    toolsPinned.value=false
    pointerAtTools.value=false
    if((event.target as Element).closest('.book-reader-toolbar,.book-page-actions'))scroll.value?.focus({preventScroll:true})
  }
}
const navigationTabs=[
  {key:'toc',label:'目录',icon:List}, {key:'bookmarks',label:'书签',icon:Bookmark},
  {key:'notes',label:'摘录与笔记',icon:Highlighter}, {key:'sessions',label:'阅读记录',icon:Clock3},
] as const
// 展开时保留页边工具的顺序和文字。PDF 的搜索入口在文档工具内。
const quickTabs=computed(()=>isPdf.value?navigationTabs:[
  navigationTabs[0],{key:'search',label:'搜索',icon:Search} as const,...navigationTabs.slice(1),
])
const tocList=ref<HTMLElement>()
const directoryEntries=computed<BookChapter[]>(()=>{
  if(isPdf.value&&pdf.value?.outline.length)return pdf.value.outline.map(item=>({index:item.page-1,title:item.title,depth:item.depth}))
  if(book.value?.navigation?.length)return book.value.navigation
  return online?book.value?.chapters.filter(c=>!c.missing)||[]:book.value?.chapters||[]
})
const sectionOffsets=ref(new Map<string,number>())
const archivedChapters=computed(()=>online?book.value?.chapters.filter(c=>c.missing&&normalize(c.title).includes(normalize(tocSearch.value)))||[]:[])
const activeEntry=computed(()=>{
  if(book.value?.navigation?.length){
    let active:BookChapter|undefined,best=-1
    for(const item of directoryEntries.value){
      if(item.index!==chapter.value)continue
      const offset=item.fragment?sectionOffsets.value.get(item.fragment):0
      if(offset!==undefined&&offset<=currentPosition.offset&&offset>=best){active=item;best=offset}
    }
    return active
  }
  if(!isPdf.value)return directoryEntries.value.find(item=>item.index===chapter.value)
  return directoryEntries.value.reduce<(typeof directoryEntries.value)[number]|undefined>((closest,item)=>
    item.index<page.value&&(!closest||item.index>closest.index)?item:closest,undefined)
})
const collapsedVolumes=ref(new Set<number>())
const volumes=computed(()=>{
  const map=new Map<number,number>()
  if(book.value?.navigation?.length)return map
  let start=-1
  for(const item of directoryEntries.value){
    if(/^(第\s*[一二三四五六七八九十百千零〇两\d]+\s*卷|卷[一二三四五六七八九十百千零〇两\d]+)/.test(item.title))start=item.index
    if(start>=0)map.set(item.index,start)
  }
  return map
})
function foldVolume(index:number){
  if(collapsedVolumes.value.has(index))collapsedVolumes.value.delete(index)
  else collapsedVolumes.value.add(index)
}
watch([activeEntry,showLeft,tocSearch],()=>{
  const volume=activeEntry.value&&volumes.value.get(activeEntry.value.index)
  if(volume!==undefined&&!tocSearch.value)collapsedVolumes.value.delete(volume)
})
const markedChapters=computed(()=>new Set(book.value?.bookmarks.map(item=>item.chapter)))
const filteredChapters=computed(()=>{
  const query=tocSearch.value.normalize('NFKC').trim().toLocaleLowerCase()
  return query?directoryEntries.value.filter(item=>item.title.normalize('NFKC').toLocaleLowerCase().includes(query)||String(item.index+1)===query):directoryEntries.value.filter(item=>{
    const volume=volumes.value.get(item.index)
    return volume===undefined||volume===item.index||!collapsedVolumes.value.has(volume)
  })
})
function findChapter(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||!tocList.value)return
  const items=Array.from(tocList.value.querySelectorAll<HTMLButtonElement>('button:not(.reader-volume):enabled'))
  if(!items.length)return
  const input=event.target instanceof HTMLInputElement
  const current=items.indexOf(event.target as HTMLButtonElement)
  if(input&&event.key==='Enter'){
    const number=tocSearch.value.normalize('NFKC').trim()
    const entry=/^[0-9]+$/.test(number)?filteredChapters.value.find(c=>c.index===Number(number)-1):undefined
    const row=entry?items[filteredChapters.value.indexOf(entry)]:items[0]
    if(row&&(items.length===1||entry))row.click()
    else row?.focus()
  }else if(input||current>=0){
    const next=input?items.find(button=>button.hasAttribute('aria-current'))||items[0]:
      items[current+(event.key==='ArrowUp'?-1:1)]
    if(next)next.focus()
    else if(current===0)leftPane.value?.querySelector<HTMLInputElement>('.book-side-input')?.focus()
  }else return
  event.preventDefault()
}
// 只移动目录的滚动容器。靠近首尾时由浏览器钳位，正文仍停在原来的行或页。
function revealCurrentChapter(){
  const list=tocList.value, row=list?.querySelector<HTMLElement>('[aria-current="location"]')
  if(!list||!row||tocSearch.value.trim())return
  list.scrollTop+=row.getBoundingClientRect().top-list.getBoundingClientRect().top-list.clientHeight*.35
}
watch([tocList,activeEntry,tocSearch],revealCurrentChapter,{flush:'post'})
watch(tocList,(list,_,onCleanup)=>{
  if(!list)return
  const observer=new ResizeObserver(revealCurrentChapter)
  observer.observe(list)
  onCleanup(()=>observer.disconnect())
},{flush:'post'})
async function openCurrentChapter(){
  if(left.value!=='toc'||!showLeft.value){await setLeft('toc');return}
  tocSearch.value=''
  await nextTick()
  revealCurrentChapter()
}
const canGoBack=computed(()=>chapter.value>0&&!currentChapter.value?.missing)
const canGoForward=computed(()=>chapter.value+1<(book.value?.chapter_count||0))
const firstPosition=computed(()=>!canGoBack.value&&(settings.mode==='scroll'||pageNavigation.atStart))
const lastPosition=computed(()=>!canGoForward.value&&(settings.mode==='scroll'||pageNavigation.atEnd))
const sourceHtml=computed(()=>{
  let html=settings.style==='original'?(content.value?.original_html||content.value?.html):content.value?.html
  if(book.value?.format!=='txt'&&!online)return html||''
  if(settings.style==='original'&&html){
    // 保留作者用连续空行隔开的场景，不把每段之间的单个空行再叠加到个人段距上。
    html=html.replace(/(?:<p><\/p><span hidden aria-hidden="true">(?:&#1[03];)+<\/span>){2,}(?=<p>[ \t\u3000\u00a0]*\S)/g,
      (group,at)=>at>0?group.replace('<p>','<p class="book-scene-break">'):group)
  }
  if(settings.style==='original'&&settings.align==='default'&&settings.indent){
    // 已排好段首的原文保留空格、数量和偏移，只去掉软件额外的两字缩进。
    return (html||'').replace(/<p>(?=[ \t]*[\u3000\u00a0])/g,'<p class="book-source-indent">')
  }
  // 隐藏 TXT 自带的段首空白，保留原文本节点，使个人排版不会叠加缩进或改变原文偏移。
  return (html||'').replace(/<p>([ \t\u3000\u00a0]+)/g,(_,spaces:string)=>'<p><span hidden aria-hidden="true">'+spaces+'</span>')
})
const chapterHtml=computed(()=>{
  // 只给纯文字短段和单图段做排版标记，不改文本节点、行内小图和书内锚点。
  const html=sourceHtml.value
  if(settings.style==='original'&&content.value?.original_css)return html
  return html.replace(/<p>(\s*<img\b[^>]*>\s*)<\/p>/gi,'<p class="book-illustration">$1</p>')
    .replace(/<p>(?=[^<]{1,88}<\/p>)/g,'<p class="book-short-prose">')
})
// 仅拆分有明确分隔的章序。空格和标点仍属于原题，不改动目录、复制和定位用的文本。
const heading=computed(()=>{
  const title=content.value?.title||''
  const prefix=title.match(/^(?:第\s*[〇零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟0-9０-９]+\s*[章节卷回部篇]|(?:chapter|part|book)\s+(?:\d{1,5}|[ivxlcdm]{1,10}))(?=\s+\S|[：:、·]\s*\S)[：:、·]?/iu)?.[0]||''
  const name=title.slice(prefix.length)
  return {prefix,name,separated:/[：:、·]$/.test(prefix)||/^\s*[：:、·]/.test(name)}
})
const titleOnly=computed(()=>book.value?.format==='txt'&&!!content.value&&!content.value.text.trim())
const imageChapter=computed(()=>book.value?.format==='epub'&&!!content.value&&!content.value.text.trim()&&chapterHtml.value.includes('<img'))
const imageStatus=ref<'loading'|'failed'|'ready'>('ready')
const canReadChapter=computed(()=>!imageChapter.value||!!currentImage.value)
const showChapterHeading=computed(()=>{
  if(imageChapter.value&&settings.mode==='page')return false
  if(book.value?.format!=='epub'||!content.value?.title)return true
  const html=settings.style==='original'?(content.value.original_html||content.value.html):content.value.html
  const document=new DOMParser().parseFromString(html||'','text/html'),heading=document.body.querySelector('h1,h2,h3,h4,h5,h6')
  const normalize=(value:string)=>value.replace(/\s+/g,'')
  const title=normalize(content.value.title),first=normalize(heading?.textContent||'')
  return !(first&&first===title&&normalize(document.body.textContent||'').startsWith(first))
})
// 快捷入口沿用书刊字体和已有的系统字族标识，不要求授权扫描字体目录。
const printFaces=[
  {id:'default',label:'宋体',family:'"Songti SC",SimSun,STSong,serif'},
  {id:'system:KaiTi',label:'楷体',family:'KaiTi,"楷体",serif'},
  {id:'system:SimHei',label:'黑体',family:'SimHei,"黑体",sans-serif'},
]
const quickFonts=computed(()=>printFaces.filter(face=>face.id==='default'||!localFonts.value.length||
  localFonts.value.some(font=>font.value===face.id)))
function applyPrintFace(value:string){
  if(scopeBusy.value)return
  cancelPendingFontChoice()
  settings.font=value
}
const readerFontOptions=computed(()=>{
  const installed=localFonts.value.map(({value,label})=>{
    const name=value==='default'?'SimSun':value.slice(7)
    const compact=label.endsWith('（'+name+'）')?label.slice(0,-name.length-2):label
    return {value,label:compact,description:compact.includes(name)?'':name}
  })
  if(!installed.some(font=>font.value==='default'))installed.unshift({value:'default',label:'默认书刊字体',description:'SimSun'})
  const saved=storedReaderSystemFont(settings.font)
  if(saved&&!installed.some(font=>font.value===saved.value))installed.push({value:saved.value,label:saved.label,description:'已保存的系统字体'})
  if(settings.font!=='default'&&!saved&&!fontList.value.some(font=>font.id===settings.font)){
    installed.push({value:settings.font,label:'原导入字体不可用',description:'暂用默认书刊字体，保留原选择'})
  }
  return [...installed,...fontList.value.map(font=>({value:font.id,label:font.name,description:'已导入字体'}))]
})
const fontStyle=computed(()=>localFonts.value.find(font=>font.value===settings.font)?.family||storedReaderSystemFont(settings.font)?.family||fontFamilies[settings.font]||'"Songti SC",SimSun,STSong,serif')
const pageClass=computed(()=>['book-paper','theme-'+settings.theme,'margin-'+settings.margin,'vertical-'+settings.verticalMargin,{'is-paged':settings.mode==='page','book-prose':book.value?.format==='txt'||online,'book-custom-style':settings.style==='custom','image-chapter':imageChapter.value,'reader-colors':book.value?.format==='epub'&&(palette.value.dark||!!settings.inkColor||!!settings.paperColor),'has-personal-alignment':settings.align!=='default'}])
const contentStyle=computed(()=>({'--reader-font':fontStyle.value,'--reader-weight':settings.fontWeight,'--reader-size':readingSize.value+'px','--reader-line':settings.lineHeight,'--reader-width':settings.width+'px','--reader-letter':settings.letterSpacing+'px','--reader-paragraph':(settings.paragraphSpacing*settings.lineHeight)+'em','--reader-indent':settings.indent?'2em':'0','--reader-align':settings.align==='default'?'start':settings.align}))
const currentPosition=reactive({chapter:0,offset:0,page:1,zoom:1,scroll:0,pdf_x:undefined as number|undefined,pdf_y:undefined as number|undefined})
const fullscreen=ref(false),bookmarkBusy=ref(false),sessionSeconds=ref(0),seekPreview=ref<number|null>(null)
const currentImage=ref<ImageAnchor>()
const bookmarkUnavailable=computed(()=>bookmarkBusy.value||chapterLoading.value||
  (isPdf.value?!pdfReadable.value:!content.value||!canReadChapter.value))
// 进入未加载的图片区域后暂停计时，离开时仍可提交本章最后一处可见的插图位置。
let hasImagePosition=false
// 等图时把用户刚移到的视口和上次真正可读的位置分开。只有后者能写入阅读记录。
let pendingImageScroll:number|undefined
function sampleImage(){
  currentImage.value=readImage()
  if(currentImage.value)hasImagePosition=true
}
const currentBookmark=computed(()=>book.value?.bookmarks.find(mark=>
  bookmarkAt(mark,isPdf.value?page.value-1:chapter.value,isPdf.value?0:currentPosition.offset,currentImage.value)))
const locationSaved=computed(()=>!!book.value&&book.value.state.chapter===currentPosition.chapter&&book.value.state.offset===currentPosition.offset&&book.value.state.scroll===currentPosition.scroll&&book.value.state.page===currentPosition.page&&book.value.state.zoom===currentPosition.zoom&&book.value.state.pdf_x===currentPosition.pdf_x&&book.value.state.pdf_y===currentPosition.pdf_y)
// 原书排版可能含隐藏的缩进字符。与保存位置相同，按渲染的文本节点计数。
const chapterLength=ref(0)
// 切章或切换原文排版时重算。滚动取首尾位置只需查当前文字节点，不必逐帧扫描整章。
const textStarts=new WeakMap<Text,number>()
watch([chapterHtml,body],()=>{
  let length=0
  if(content.value?.text.trim())for(const node of nodes()){
    textStarts.set(node,length)
    length+=node.length
  }
  chapterLength.value=length
  // 原书的彩色批注在夜读时沿用读者选择的墨色，以细点线保留强调，灰黑正文不作标记。
  if(book.value?.format==='epub')body.value?.querySelectorAll<HTMLElement>('[style*="color"]').forEach(el=>{
    const rgb=toHexColor(el.style.color).slice(1).match(/../g)?.map(v=>parseInt(v,16))
    if(rgb&&Math.max(...rgb)-Math.min(...rgb)>=40)el.classList.add('book-source-emphasis')
  })
  syncImages()
},{flush:'post'})
const livePercent=computed(()=>{
  if(currentChapter.value?.missing)return book.value?.progress||0
  const count=book.value?.chapter_count||0
  const within=chapterLength.value?Math.min(1,currentPosition.offset/chapterLength.value):currentPosition.scroll
  return count?Math.min(100,100*(chapter.value+within)/count):0
})
const shownPercent=computed(()=>seekPreview.value??livePercent.value)
const shownChapter=computed(()=>seekPreview.value===null?chapter.value:chapterAtPercent(seekPreview.value).index)
const progressLabel=computed(()=>{
  if(!readerExtras.chapter)return preciseProgress(shownPercent.value)
  const current=chapterLength.value?currentPosition.offset/chapterLength.value:currentPosition.scroll
  const fraction=seekPreview.value===null?current:chapterAtPercent(seekPreview.value).fraction
  return '本章 '+preciseProgress(Math.min(100,100*fraction))
})
const shownTitle=computed(()=>book.value?.chapters[shownChapter.value]?.title||chapterTitle.value)
function chapterAtPercent(percent:number){
  const count=book.value?.chapter_count||0,position=Math.max(0,Math.min(100,percent))*count/100
  const index=Math.min(Math.floor(position),Math.max(0,count-1))
  return {index,fraction:position-index}
}
// 预览会替换章名、页数和提示。拖动期间固定轨道宽度，避免同一个指针位置对应不同进度。
const seekWidth=ref(0)
function previewProgress(event:Event){
  const slider=event.target as HTMLInputElement
  if(seekPreview.value===null)seekWidth.value=slider.getBoundingClientRect().width
  seekPreview.value=slider.valueAsNumber
}
function finishPreview(){
  // 拖回起点时浏览器不会再发 change。等松手触发的 change 读完滑块值再清除预览。
  requestAnimationFrame(()=>{if(!chapterLoading.value)seekPreview.value=null})
}
async function seekToPercent(event:Event){
  const target=chapterAtPercent((event.target as HTMLInputElement).valueAsNumber)
  const origin=positionReady&&(!imageChapter.value||hasImagePosition)?currentPlace():undefined
  try{
    if(!await goTo(target.index,0,target.fraction))return
    if(origin)rememberPlace(origin)
    else nextPlaces.value=[]
  }finally{seekPreview.value=null}
}
const desktopWindow=window.__TAURI__?.window?.getCurrentWindow()
let readerOwnsFullscreen=false,fullscreenAction:Promise<void>|null=null
function fullscreenChanged(){if(!desktopWindow)fullscreen.value=Boolean(document.fullscreenElement?.classList.contains('book-reader'))}
async function setReaderFullscreen(toggle:boolean,reader?:HTMLElement|null):Promise<void>{
  if(fullscreenAction){
    if(toggle)return
    // 离开阅读时等待正在进行的窗口切换，再归还本阅读器进入的全屏状态。
    await fullscreenAction.catch(()=>{});return setReaderFullscreen(false)
  }
  if(!toggle&&!readerOwnsFullscreen&&!document.fullscreenElement?.classList.contains('book-reader'))return
  const anchor=body.value&&scroll.value?layoutAnchor():null
  const action=(async()=>{
    try{
      if(desktopWindow){
        const enable=toggle&&!(await desktopWindow.isFullscreen())
        await desktopWindow.setFullscreen(enable)
        readerOwnsFullscreen=enable;fullscreen.value=enable
      }else if(document.fullscreenElement?.classList.contains('book-reader')){
        await document.exitFullscreen()
      }else if(toggle){
        if(!reader?.requestFullscreen||!document.fullscreenEnabled)throw new Error()
        await reader.requestFullscreen()
      }
    }catch{throw new Error(toggle?'未能切换阅读全屏，请重试。':'未能退出阅读全屏，请重试。')}
    finally{if(anchor&&!disposed){await nextTick();restoreAnchor(anchor)}}
  })()
  fullscreenAction=action
  try{await action}finally{fullscreenAction=null}
}
function toggleFullscreen(event:MouseEvent){
  const reader=(event.currentTarget as HTMLElement).closest<HTMLElement>('.book-reader')
  void setReaderFullscreen(true,reader).catch(e=>{error.value=fail(e)})
}

const measuredCharacters=ref(0),measuredSeconds=ref(0)
let sampleStart:{offset:number;time:number}|null=null,lastForwardInput=0
const remainingTime=computed(()=>{
  if(!measuredSeconds.value||!chapterLength.value)return '估算中'
  const left=Math.max(0,chapterLength.value-currentPosition.offset)
  return '约 '+Math.ceil(left*measuredSeconds.value/measuredCharacters.value/60)+' 分钟'
})
function resetReadingSample(){sampleStart=null;lastForwardInput=0}
function watchReadingInput(event:WheelEvent|KeyboardEvent){
  const target=event.target as Element|null
  if(event.ctrlKey||event.metaKey||event.altKey||event.shiftKey||chapterLoading.value||!scroll.value)return
  if(event instanceof WheelEvent){
    if(!target||!scroll.value.contains(target)||Math.abs(event.deltaX)>Math.abs(event.deltaY))return
    if(event.deltaY<=0){resetReadingSample();return}
  }else{
    if(target!==document.body&&!scroll.value.contains(target)||target?.closest('button,input,textarea,select,[contenteditable="true"]'))return
    if(['ArrowUp','PageUp'].includes(event.key)){resetReadingSample();return}
    if(!['ArrowDown','PageDown'].includes(event.key))return
  }
  const now=performance.now()
  if(!sampleStart||now-lastForwardInput>60000)sampleStart={offset:currentPosition.offset,time:now}
  lastForwardInput=now
}
watch(()=>currentPosition.offset,(offset,previous)=>{
  if(!sampleStart)return
  const now=performance.now()
  if(restoring||chapterLoading.value||offset<previous||now-lastForwardInput>1500){resetReadingSample();return}
  const seconds=(now-sampleStart.time)/1000,characters=offset-sampleStart.offset
  if(seconds<15||characters<50)return
  // 快速浏览的位移不参与估算。合并同一会话内的有效样本，翻章后可继续使用。
  if(characters/seconds<=25){measuredCharacters.value+=characters;measuredSeconds.value+=seconds}
  sampleStart={offset,time:now}
},{flush:'sync'})
watch([settings,left,right,chapterLoading,readerWidth],resetReadingSample,{flush:'sync'})
let saveTimer:ReturnType<typeof setTimeout>|undefined,settingsTimer:ReturnType<typeof setTimeout>|undefined,activityTimer:ReturnType<typeof setInterval>|undefined
let settingsVersion=0,sequence=0,restoring=false,disposed=false,positionRevision=0,savedRevision=0,writing:Promise<void>|null=null,pendingSeconds=0,lastActivity=Date.now(),lastTick=Date.now()
// 收起全局预览会立刻恢复单书。两种作用范围各保留最后一份未落盘的调整，写入失败也不互相覆盖。
const pendingSettings=new Map<string|null,ReaderSettings>()
let settingsWriting:Promise<void>|null=null
// 是否显示加载动画与是否已恢复到可读位置是两件事。详情、排版和首屏都就绪才计时。
let openSequence=0,positionReady=false
function beginReading(){
  if(positionReady||disposed||conflict.value)return
  positionReady=true
  lastActivity=lastTick=Date.now()
  if(restartRequested&&isPdf.value){
    restartRequested=false
    void nextTick(async()=>{
      if(disposed||!positionReady)return
      await beginRound('reread')
      if(!disposed&&journeyError.value)roundAlert.value=journeyError.value
    })
  }
}
const activeSeconds:number[]=[]
type StateWrite={active_seconds?:number[];base_revision?:number;pdf_x?:number;pdf_y?:number;chapter_id?:string;anchor?:Passage;generation:string;request_id:string;session_id:string;chapter:number;offset:number;chapter_length:number;page:number;zoom:number;scroll:number;duration_seconds:number}
let pendingWrite:{payload:StateWrite;revision:number}|null=null
const pendingKey=(generation=props.generation)=>`inkdesk.book-state-pending.v1:${encodeURIComponent(generation)}:${encodeURIComponent(props.bookId)}`
const stateRequestId=()=>globalThis.crypto?.randomUUID?.()||('state-'+Date.now()+'-'+Math.random().toString(36).slice(2))
function storePending(payload:StateWrite,remaining=0,remainingActivity?:number[]){
  try{
    const record=remaining?{...payload,remaining_seconds:remaining,remaining_activity:remainingActivity}:payload
    localStorage.setItem(pendingKey(payload.generation),JSON.stringify(record))
  }catch{throw new Error('无法保存阅读记录恢复信息，请检查本机存储后重试。')}
}
function clearPending(requestId:string,generation=props.generation){try{const key=pendingKey(generation),value=localStorage.getItem(key);if(value&&JSON.parse(value).request_id===requestId)localStorage.removeItem(key)}catch{ /* 已确认的旧恢复记录可在下次打开时安全重放。 */ }}
type PositionConflict={current:BookPosition&{revision:number};pending:StateWrite;remaining:number;remainingActivity?:number[];pdf:boolean}
const conflict=ref<PositionConflict|null>(null)
function describePosition(position:BookPosition|StateWrite,pdf:boolean){
  if(pdf)return '第 '+position.page+' 页，页内 '+(position.pdf_y===undefined?Math.round(position.scroll)+' 像素':Math.round(position.pdf_y*100)+'%')+(position.pdf_x===undefined?'':'，横向中心 '+Math.round(position.pdf_x*100)+'%')
  const at=position.offset?'，偏移 '+position.offset+' 字符':position.scroll?'，章内 '+Math.round(position.scroll*100)+'%':'，章首'
  return '第 '+(position.chapter+1)+' 章'+at
}
async function sendPosition(payload:StateWrite,remaining=0,remainingActivity?:number[]){
  try{
    const saved=await api<BookPosition>(path()+'/state',payload)
    if(!remaining)clearPending(payload.request_id,payload.generation)
    return saved
  }catch(e){
    const info=e instanceof ApiError&&e.status===409?e.detail as {code?:string;current?:BookPosition&{revision:number};format?:string}:null
    if(!online&&!disposed&&info?.code==='reading_conflict'&&info.current&&Number.isSafeInteger(info.current.revision)){
      // 409 已确认本次没有落库，才可把等待期间继续阅读的位置和秒数并入待核对记录。
      let pending=payload
      if(positionReady&&book.value){
        const total=payload.duration_seconds+pendingSeconds
        remaining=Math.max(0,total-60)
        pending={...payload,...currentPosition,chapter_length:isPdf.value?0:chapterLength.value,duration_seconds:Math.min(60,total)}
        const activity=[...(payload.active_seconds||[]),...activeSeconds]
        if(activity.length===total){
          pending.active_seconds=activity.slice(0,60)
          remainingActivity=activity.slice(60)
        }else delete pending.active_seconds
        storePending(pending,remaining,remainingActivity)
        pendingSeconds=0;activeSeconds.length=0
      }
      positionReady=false
      conflict.value={current:info.current,pending,remaining,remainingActivity,pdf:info.format==='pdf'}
    }
    throw e
  }
}
async function recoverPending(){
  let raw:string|null
  try{raw=localStorage.getItem(pendingKey())}catch{throw new Error('无法读取阅读记录恢复信息，请检查本机存储。')}
  if(!raw)return
  let payload:StateWrite,remaining=0,remainingActivity:number[]|undefined
  try{
    const stored=JSON.parse(raw) as StateWrite&{remaining_seconds?:number;remaining_activity?:number[]}
    remaining=online?0:stored.remaining_seconds??0
    remainingActivity=online?undefined:stored.remaining_activity
    if(remainingActivity&&(!Array.isArray(remainingActivity)||remainingActivity.length!==remaining||!remainingActivity.every(Number.isSafeInteger)))throw new Error()
    if(!Number.isSafeInteger(remaining)||remaining<0)throw new Error()
    if(!stored||stored.generation!==props.generation||typeof stored.request_id!=='string'||!stored.request_id||typeof stored.session_id!=='string'||!stored.session_id||
      ![stored.chapter,stored.offset,stored.page,stored.zoom,stored.scroll,stored.chapter_length,stored.duration_seconds].every(Number.isFinite))throw new Error()
    for(const at of [stored.pdf_x,stored.pdf_y])if(at!==undefined&&(!Number.isFinite(at)||at<0||at>1))throw new Error()
    // 只重放接口允许的写入字段，兼容早期错误快照中多出的只读 updated_at。
    payload={generation:stored.generation,request_id:stored.request_id,session_id:stored.session_id,chapter:stored.chapter,...(online?{chapter_id:stored.chapter_id,anchor:stored.anchor,active_seconds:stored.active_seconds}:{base_revision:stored.base_revision,pdf_x:stored.pdf_x,pdf_y:stored.pdf_y,active_seconds:stored.active_seconds}),offset:stored.offset,page:stored.page,zoom:stored.zoom,scroll:stored.scroll,chapter_length:stored.chapter_length,duration_seconds:stored.duration_seconds}
  }catch{throw new Error('阅读记录恢复信息无效，已保留原记录，请检查后重试。')}
  // 单次接口最多计 60 秒。每次先持久化下一段，再提交，重启后仍由回执保证只计一次。
  while(true){
    let saved:BookPosition
    try{saved=await sendPosition(payload,remaining,remainingActivity)}
    catch(e){
      if(online||!(e instanceof ApiError)||(e.detail as {code?:string})?.code!=='invalid_reading_position')throw e
      // 服务端明确拒写才隔离，断网和结果未知仍沿用原请求编号核对。
      const key=pendingKey(),record=localStorage.getItem(key)
      if(!record||JSON.parse(record).request_id!==payload.request_id)throw e
      localStorage.setItem(key+'.invalid',record)
      clearPending(payload.request_id)
      notice.value='待恢复位置超出正文范围，已保留异常记录，继续使用上次有效位置。'
      return
    }
    if(!remaining||disposed)return
    const seconds=Math.min(60,remaining)
    remaining-=seconds
    payload={...payload,request_id:stateRequestId(),base_revision:saved.revision,duration_seconds:seconds,active_seconds:remainingActivity?.splice(0,seconds)}
    storePending(payload,remaining,remainingActivity)
  }
}
let resizeObserver:ResizeObserver|undefined,lastWidth=0,lastHeight=0
type ViewAnchor={offset:number;top:number;image?:ImageAnchor;start?:boolean}
let viewAnchor:ViewAnchor|null=null,restoreRevision=0
let chapterEndScroll:number|null=null
// 程序对齐后的 scroll 有时晚于下一帧。章节末屏的摘录可能不在视线采样点，
// 不能把同一落点再按屏幕中心换算一次，否则同一摘录会显示不同百分比。
let alignedTextScroll:number|undefined
const path=()=>novelPath(props.bookId)
const stableChapter=(index:number)=>online?{chapter_id:book.value?.chapters[index]?.id}:{}
const currentChapter=computed(()=>book.value?.chapters[chapter.value])
const addingChapter=ref(false)
async function downloadCurrent(){
  const id=currentChapter.value?.id
  if(!id||addingChapter.value)return
  addingChapter.value=true
  try{
    const {queued}=await api<{queued:number}>('/online-books/downloads/queue',{generation:props.generation,book_id:props.bookId,scope:'selected',ids:[id]})
    notice.value=queued?'已加入下载队列，可在书架的下载管理中查看。':'本章已下载或正在排队。'
  }catch(e){error.value=fail(e)}finally{addingChapter.value=false}
}
let openedReported=false
async function reportOpened(){if(quiet||reviewing.value||openedReported||!canReadChapter.value)return;openedReported=true;try{await api(path()+'/open',{generation:props.generation});emit('changed')}catch(e){error.value=fail(e)}}
const fail=(e:unknown)=>e instanceof ApiError&&conflict.value&&e.status===409?'':e instanceof Error?e.message:'操作未完成，请重试。'
function active(){lastActivity=Date.now()}
async function checkAssistant(){if(right.value==='assistant')await props.assistantBeforeClose?.()}
async function setRight(panel:'settings'|'assistant'){
  if(online&&panel==='assistant')return
  try{
    if(right.value==='assistant')await checkAssistant()
    if(right.value===panel){dismissPanel('right');return}
    rememberPanelTrigger('right')
    if(isPdf.value?window.innerWidth<1000:availableWidth.value<1100||textGutter.value*2<leftReserve+reserveRight(panel))left.value=null
    right.value=panel
    focusOpenPanel('right')
  }catch(e){error.value=fail(e)}
}
async function closeAssistant(){try{await checkAssistant();dismissPanel('right')}catch(e){error.value=fail(e)}}
async function setLeft(panel:'toc'|'bookmarks'|'notes'|'search'|'sessions'){
  try{
    if(left.value===panel&&showLeft.value){dismissPanel('left');return}
    const narrow=isPdf.value?window.innerWidth<1000:singlePanel.value
    if(narrow&&right.value==='assistant')await checkAssistant()
    rememberPanelTrigger('left')
    if(narrow)right.value=null
    left.value=panel
    if(panel==='toc')tocSearch.value=''
    if(panel==='notes')void loadRelatedNotes()
    if(panel==='sessions'){void loadSessions();void loadJourney()}
    focusOpenPanel('left')
  }catch(e){error.value=fail(e)}
}
function openTextSearch(){
  if(left.value==='search'&&showLeft.value)focusOpenPanel('left')
  else void setLeft('search')
}
let relatedLoad=0
const relatedBusy=ref(false),relatedError=ref('')
async function loadRelatedNotes(){
  if(online||left.value!=='notes')return
  const current=++relatedLoad
  relatedBusy.value=true;relatedError.value=''
  try{
    const items=await api<MaterialItem[]>('/workbench/books/'+encodeURIComponent(props.bookId)+'/notes')
    if(!disposed&&current===relatedLoad)relatedNotes.value=items
  }catch(e){if(!disposed&&current===relatedLoad)relatedError.value=fail(e)}
  finally{if(!disposed&&current===relatedLoad)relatedBusy.value=false}
}
async function loadSessions(){try{sessions.value=(await api<{items:typeof sessions.value}>(path()+'/sessions')).items}catch(e){error.value=fail(e)}}
async function loadFont(font:BookFont){
  if(fontFamilies[font.id])return
  const family='InkDeskBookFont'+font.id.replace(/[^a-zA-Z0-9]/g,'')
  const face=new FontFace(family,'url('+JSON.stringify(font.url)+')')
  await face.load()
  if(disposed||fontFamilies[font.id])return
  // 重新读取字体列表可能让当前字体从后备字形换回原字形。以下载完成时的阅读位置为准。
  const anchor=settings.font===font.id&&body.value&&!loading.value&&!scopeBusy.value&&!chapterLoading.value?layoutAnchor():undefined
  documentFonts.add(face)
  bodyFonts.push(face)
  fontFamilies[font.id]=family
  if(anchor)await nextTick(()=>restoreAnchor(anchor))
}
async function loadSystemFonts(requestAccess=false){
  if(systemFontBusy.value)return
  systemFontBusy.value=true;systemFontError.value=''
  try{const fonts=await readerSystemFonts(requestAccess);if(!disposed)localFonts.value=fonts}
  catch(e){if(!disposed)systemFontError.value=fail(e)}
  finally{if(!disposed)systemFontBusy.value=false}
}
type SettingsResponse={settings:Partial<ReaderSettings>;global_settings:Partial<ReaderSettings>;book_settings:Partial<ReaderSettings>|null}
// 分开保存原始覆盖字段和合并后的显示值。撤销首次单书调整应恢复继承关系。
const rawSettings=ref<Partial<ReaderSettings>>({}),bookStyle=ref<Partial<ReaderSettings>>({})
const hasBookStyle=computed(()=>Object.keys(bookStyle.value).length>0)
const previousStyles=ref<Partial<Record<'book'|'global',Partial<ReaderSettings>>>>({})
function rememberStyle(){
  if(right.value==='settings'&&!previousStyles.value[scope.value])previousStyles.value[scope.value]={...rawSettings.value}
}
watch(right,panel=>{
  if(panel!=='settings'){previousStyles.value={};return}
  rememberStyle()
})
const canRestoreStyle=computed(()=>{
  const initial=previousStyles.value[scope.value]
  return initial!==undefined&&JSON.stringify(initial)!==JSON.stringify(rawSettings.value)
})
async function loadSettings(saved?:SettingsResponse){
  const suffix=scope.value==='book'?'?book_id='+encodeURIComponent(props.bookId):''
  const response=saved||await api<SettingsResponse>('/books/settings'+suffix)
  if(disposed)return
  const single=scope.value==='book',value=single?response.settings:response.global_settings||response.settings
  rawSettings.value={...(single?response.book_settings:value)}
  if(single)bookStyle.value=rawSettings.value
  Object.assign(settings,defaultReaderSettings,value||{})
  if(![400,500,600,700].includes(settings.fontWeight))settings.fontWeight=400
  if(!['compact','standard','wide'].includes(settings.verticalMargin))settings.verticalMargin='standard'
  // 未选过字体的新书优先使用本机思源宋体。已保存的宋体、系统字族和导入字体均按原标识加载。
  if(!value?.font&&localFonts.value.some(font=>font.value==='system:Noto Serif SC'))settings.font='system:Noto Serif SC'
  rememberStyle()
  await resolveSavedFont()
}
async function resolveSavedFont(){
  if(isPdf.value||settings.font==='default'||localFonts.value.some(font=>font.value===settings.font))return
  if(storedReaderSystemFont(settings.font)){
    if(localFonts.value.length)notice.value='这台设备未找到保存的系统字体，暂用系统后备字体，原选择已保留。'
    return
  }
  const font=fontList.value.find(item=>item.id===settings.font)
  if(font){
    try{await loadFont(font)}catch{if(!disposed&&settings.font===font.id)notice.value='保存的导入字体无法加载，暂用默认书刊字体，原选择已保留。'}
  }else notice.value=(fontListFailed.value?'导入字体列表读取失败':'保存的导入字体不存在')+'，暂用默认书刊字体，原选择已保留。'
}
async function reloadFontList(){
  if(fontBusy.value||scopeBusy.value)return
  fontBusy.value=true
  try{
    const {items}=await api<{items:BookFont[]}>('/books/fonts')
    if(disposed)return
    fontList.value=items;attachReaderFonts(items);fontListFailed.value=false
    await resolveSavedFont()
  }catch{if(!disposed)notice.value='暂时无法读取导入字体，可稍后再试。'}
  finally{fontBusy.value=false}
}

/** 只在阅读器内使用读者已导入的原版工具栏字形，不修改正文所选字体。 */
function attachReaderFonts(items:BookFont[]){
  const styles=[
    ['Montserrat-Regular','ReaderLatin','100 500'],
    ['Montserrat-Bold','ReaderLatin','600 900'],
    ['Alibaba-PuHuiTi-Medium','ReaderHans','100 500'],
    ['Alibaba-PuHuiTi-Bold','ReaderHans','600 900']
  ]
  for(const [name,family,weight] of styles){
    const font=items.find(item=>item.name===name)
    if(!font||toolbarFonts.some(face=>face.family===family&&face.weight===weight))continue
    const face=new FontFace(family,'url('+JSON.stringify(font.url)+')',{weight,display:'swap'})
    toolbarFonts.push(face)
    documentFonts.add(face)
  }
}
const documentFonts=document.fonts as FontFaceSet & Pick<Set<FontFace>,'add'|'delete'>
const toolbarFonts:FontFace[]=[],bodyFonts:FontFace[]=[]
onBeforeUnmount(()=>{for(const face of [...toolbarFonts,...bodyFonts])documentFonts.delete(face)})
let initialPdfPlace:Lookup|undefined
async function load(choice?:'saved'|'pending'){
  const attempt=++openSequence
  const active=()=>!disposed&&attempt===openSequence
  loading.value=true;positionReady=false;error.value='';roundAlert.value='';initialPdfPlace=undefined;pdfReadable.value=false
  roundSaveError.value=''
  const decision=conflict.value
  conflict.value=null;book.value=null;content.value=null
  failedNavigation.value=null;viewAnchor=null;currentImage.value=undefined;hasImagePosition=false;pendingImageScroll=undefined
  try{
    if(decision&&choice==='saved')clearPending(decision.pending.request_id)
    if(decision&&choice==='pending'){
      // 若应答再次丢失，重开时必须能用同一个请求编号和相同基准核对回执。
      storePending({...decision.pending,base_revision:decision.current.revision},decision.remaining,decision.remainingActivity)
    }
    if(!quiet&&!reviewing.value)await recoverPending()
    if(!active())return
    // 书籍详情决定能否开书。导入字体暂不可用时保留原选择，允许单独重读。
    const [detail,fonts,saved]=await Promise.all([
      api<BookDetail>(path()),api<{items:BookFont[]}>('/books/fonts').catch(()=>null),
      api<SettingsResponse>('/books/settings?book_id='+encodeURIComponent(props.bookId))
    ])
    if(!active())return
    const savedPosition={...detail.state}
    if(detail.format!=='pdf')await loadSystemFonts()
    if(!active())return
    book.value=detail;fontListFailed.value=!fonts;fontList.value=fonts?.items||[]
    attachReaderFonts(fontList.value)
    scope.value=saved.book_settings&&Object.keys(saved.book_settings).length?'book':'global'
    await loadSettings(saved)
    if(!active())return
    Object.assign(currentPosition,{chapter:savedPosition.chapter,offset:savedPosition.offset,page:savedPosition.page,zoom:savedPosition.zoom,scroll:savedPosition.scroll,pdf_x:savedPosition.pdf_x,pdf_y:savedPosition.pdf_y})
    const requested=online&&props.initialSourceChapter?detail.chapters.find(c=>c.id===props.initialSourceChapter):undefined
    if(online&&props.initialSourceChapter&&!requested){
      error.value='当前书源目录已变化，请从目录重新选择章节。'
      left.value='toc';return
    }
    const target=requested?requested.index+1:props.initialSourcePage&&props.initialSourcePage>=1&&props.initialSourcePage<=detail.chapter_count?props.initialSourcePage:null
    chapter.value=target&&detail.format!=='pdf'?target-1:savedPosition.chapter||0
    page.value=target&&detail.format==='pdf'?target:savedPosition.page||1
    Object.assign(pdfState,{page:page.value,updated_at:savedPosition.updated_at,zoom:savedPosition.zoom||1,scroll:target?0:savedPosition.scroll||0,pdf_x:target?undefined:savedPosition.pdf_x,pdf_y:target?undefined:savedPosition.pdf_y})
    loading.value=false
    // PDF 只有在 PdfReader 绘制并定位成功后才发出 state。
    if(detail.format==='pdf'){
      // 书签跳到当前页页首也会改变横向观察点，要能返回之前放大的局部。
      if(target&&(target!==savedPosition.page||savedPosition.scroll||props.initialAnnotation||
        savedPosition.pdf_x!==undefined||savedPosition.pdf_y!==undefined)){
        initialPdfPlace={chapter:savedPosition.page-1,offset:0,top:0,scroll:savedPosition.scroll,
          pdf:{page:savedPosition.page,zoom:savedPosition.zoom,scroll:savedPosition.scroll,pdf_x:savedPosition.pdf_x,pdf_y:savedPosition.pdf_y}}
      }
      return
    }
    if(restartRequested){
      restartRequested=false
      // 从书桌发起时直接试开第一章。旧章断网、下架或插图未就绪，不影响保存原来的落点。
      if(await beginRound('reread',savedPosition)||!active())return
      const reason=journeyError.value
      await load()
      if(reason&&!disposed)roundAlert.value=reason
      return
    }
    if(online&&detail.chapters[chapter.value]?.missing){
      if(!detail.chapters[chapter.value].downloaded){
        notice.value='《'+detail.chapters[chapter.value].title+'》已从原站移除且无可读缓存。原位置和笔记已保留，请从目录另选章节。'
        left.value='toc';return
      }
      notice.value='这是原站已移除的离线章节。可从目录返回当前正文。'
    }
    const landed=await loadChapter(chapter.value,target?(props.initialSourceOffset||0):savedPosition.offset||0,
      undefined,false,target?{image:props.initialImage}:savedPosition)
    if(!landed||!active())return
    beginReading()
    if(document.activeElement===document.body&&!panelOpen.value)scroll.value?.focus({preventScroll:true})
    if(target){
      if(props.initialSourceFragment)revealFragment(props.initialSourceFragment)
      if(savedPosition.chapter!==chapter.value||savedPosition.offset!==currentPosition.offset||savedPosition.scroll!==currentPosition.scroll){
        rememberPlace({chapter:savedPosition.chapter,...stableChapter(savedPosition.chapter),
          offset:savedPosition.offset,scroll:savedPosition.scroll,top:42,anchor:savedPosition.anchor})
      }
      currentPosition.chapter=chapter.value;currentPosition.page=page.value;positionRevision++
      if(props.initialAnnotation?.quote){const range=rangeAt(currentPosition.offset,props.initialAnnotation.quote);if(range)flash(range)}
    }
    await reportOpened()
  }catch(e){
    if(active()){book.value=null;if(!conflict.value)error.value=fail(e)}
  }finally{if(active())loading.value=false}
}
type ChapterLanding={scroll?:number;top?:number;anchor?:Passage;image?:ImageAnchor}
const failedNavigation=ref<{index:number;offset:number;fraction?:number;place:ChapterLanding;message:string}|null>(null)
// 打开时原句无法核对，当前画面只供查阅。停留、重排或直接退出均不覆盖旧锚点。
const unconfirmed=ref(false)
function adoptPosition(){
  unconfirmed.value=false
  positionRevision++
  notice.value='已从此处续读'
  void flush(false).catch(e=>{error.value=fail(e)})
}
async function loadChapter(index:number,offset=0,fraction?:number,savePrevious=false,place:ChapterLanding={}){
  const {image,top=42,anchor}=place
  let savedScroll=place.scroll??0
  const request=++sequence
  chapterLoading.value=true
  try{
    if(savePrevious)await flush(false)
    if(disposed||request!==sequence)return false
    const stable=stableChapter(index).chapter_id
    const suffix=stable?'?chapter_id='+encodeURIComponent(stable):''
    const response=index===content.value?.index?content.value:await api<ChapterContent>(path()+'/chapters/'+index+suffix)
    if(disposed||request!==sequence)return false
    if(failedNavigation.value?.message===error.value)error.value=''
    roundAlert.value=''
    if(notice.value===rereadNotice)notice.value=''
    failedNavigation.value=null
    selection.value=null
    highlights?.delete('book-location')
    viewAnchor=null;currentImage.value=undefined;hasImagePosition=false;pendingImageScroll=undefined
    chapter.value=index
    content.value=response
    currentPosition.chapter=index
    await nextTick()
    if(disposed||request!==sequence)return false
    const length=chapterLength.value
    if(book.value?.navigation?.length){
      const positions=new Map<string,number>()
      if(body.value){
        const walker=document.createTreeWalker(body.value,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT)
        let node:Node|null,pos=0
        while((node=walker.nextNode())){
          if(node instanceof Text){pos+=node.length;continue}
          const name=(node as HTMLElement).dataset.anchor
          if(name&&!positions.has(name))positions.set(name,pos)
        }
      }
      sectionOffsets.value=positions
    }
    if(online&&savePrevious)notice.value=currentChapter.value?.missing?'正在查阅历史离线章节，当前目录的阅读进度不变。':''
    let ambiguous=false
    if(online&&anchor){
      const match=locatePassage(response.text,anchor,offset)
      if(match===undefined){
        ambiguous=true
        notice.value='原站正文有变化，未能唯一匹配原句。请核对位置，原笔记仍保留。'
      }
      else if(match!==offset){offset=match;notice.value='原站正文有变化，已按原句恢复阅读位置。'}
    }
    if(fraction===undefined&&offset>length){
      offset=0;savedScroll=0;ambiguous=true
      notice.value='记录位置已超出本章范围，已回到章首，请重新定位。'
    }
    // 全图、空白章节没有可用的文字锚点，scroll 保存章内比例。文字章沿用字符偏移。
    currentPosition.scroll=length?0:Math.max(0,Math.min(1,offset<0?1:image?.scroll??fraction??savedScroll))
    const target=fraction===undefined?offset:Math.round(Math.max(0,Math.min(1,fraction))*length)
    const landing=offset<0||fraction===1||length>0&&target>=length?'end':target===0?'start':undefined
    if(!body.value||!scroll.value)throw new Error('阅读区域尚未就绪，请重新打开章节。')
    restoreAnchor({offset:landing==='end'?length:Math.min(length,Math.max(0,target)),top,image},landing)
    unconfirmed.value=online&&!savePrevious&&ambiguous
    if(unconfirmed.value)notice.value=''
    boundaryDirection=0;keyBoundaryDirection=0;lastChapterInputAt=Date.now()
    return true
  }catch(e){
    if(request===sequence&&!disposed){
      const message=fail(e)
      // 试读开篇失败时只允许重试整轮，不挂上普通切章的错误和重试入口。
      if(stagingRound){
        roundAlert.value=message
        return false
      }
      failedNavigation.value={index,offset,fraction,place,message}
      error.value=message
    }
    return false
  }finally{if(request===sequence)chapterLoading.value=false}
}
function nodes(){const result:Text[]=[];if(!body.value)return result;const walker=document.createTreeWalker(body.value,NodeFilter.SHOW_TEXT);let next:Node|null;while((next=walker.nextNode()))if(!(next.parentElement?.closest('style,script')))result.push(next as Text);return result}
function offsetFor(node:Node,offset:number){
  if(!body.value||!body.value.contains(node))return 0
  if(node instanceof Text){
    const start=textStarts.get(node)
    if(start!==undefined)return start+Math.min(offset,node.length)
  }
  const all=nodes();let count=0
  if(node.nodeType===Node.TEXT_NODE){for(const item of all){if(item===node)return count+Math.min(offset,item.length);count+=item.length}return 0}
  const boundary=document.createRange();boundary.setStart(node,offset);boundary.collapse(true)
  for(const item of all){if(boundary.comparePoint(item,item.length)>0)break;count+=item.length}
  return count
}
function pageWidth(host:HTMLElement){return body.value?.parentElement?.getBoundingClientRect().width||Math.max(1,host.clientWidth)}
function textViewport(host:HTMLElement){
  const frame=host.getBoundingClientRect()
  if(settings.mode==='scroll'&&body.value){
    const column=body.value.getBoundingClientRect()
    return new DOMRect(column.left,frame.top,column.width,frame.height)
  }
  if(settings.mode!=='page')return frame
  const width=pageWidth(host)
  return new DOMRect(frame.left+(frame.width-width)/2,frame.top,width,frame.height)
}
// 只在程序恢复位置时对齐首行，不干预手动滚动。靠近章尾时，缩减等量留白，仍用实际滚动尽头判断翻章。
function revealFirstLine(el:HTMLElement,frame:DOMRect,target:Range,all:Text[]){
  const column=body.value?.parentElement
  if(!column||el.scrollTop<1||imageChapter.value)return
  const caret=document.caretRangeFromPoint?.(frame.left+frame.width/2,frame.top+1)
  if(!caret||!body.value?.contains(caret.startContainer)||!(caret.startContainer instanceof Text))return
  // 混排 EPUB 仅在普通文字行上对齐，表格、图注及预格式内容沿用原始布局。
  const epub=book.value?.format==='epub'
  if(epub&&caret.startContainer.parentElement?.closest('table,figure,pre,svg'))return
  const row=caret.getBoundingClientRect()
  if(row.top>=frame.top-1||row.bottom<=frame.top+1)return
  const shift=Math.ceil(frame.top-row.top)+2
  if(target.getBoundingClientRect().bottom+shift>frame.bottom-2)return
  if(el.scrollTop+el.clientHeight>=el.scrollHeight-2){
    if(epub||parseFloat(getComputedStyle(column).paddingBottom)<shift+2)return
    for(let i=all.length-1;i>=0;i--){
      const node=all[i],end=node.data.trimEnd().length
      if(!end||node.parentElement?.closest('[hidden]'))continue
      const last=document.createRange()
      last.setStart(node,end);last.collapse(true)
      const tail=last.getBoundingClientRect()
      if(!tail.height||tail.bottom+shift>frame.bottom-2)return
      column.style.setProperty('--reader-end-trim',shift+'px')
      el.scrollTop=el.scrollHeight
      return
    }
    return
  }
  el.scrollTop-=shift
}
function restoreAnchor(anchor:ViewAnchor,landing?:'start'|'end'){
  if(!body.value||!scroll.value)return;restoring=true;const revision=++restoreRevision,offset=anchor.offset
  if(!landing&&anchor.start)landing='start'
  // 每次重排从未调整的页尾开始，避免反复打开排版面板时累计位移。
  const column=body.value.parentElement
  if(column?.style.getPropertyValue('--reader-end-trim')&&(landing!=='end'||chapterLoading.value))column.style.removeProperty('--reader-end-trim')
  const all=chapterLength.value?nodes():[];let remaining=Math.max(0,offset),target:Text|null=null,index=0
  for(const node of all){if(remaining<node.length||(remaining===node.length&&node===all.at(-1))){target=node;index=remaining;break}remaining-=node.length}
  // 短段末尾与后面的换行符共用同一 UTF-16 偏移。换行符被隐藏时，
  // 用前一段末尾的光标还原视线，不能跳过原句去定位下一段。
  if(target&&index===0&&/^[\r\n]+$/.test(target.data)){
    const previous=all[all.indexOf(target)-1]
    if(previous&&!previous.parentElement?.closest('[hidden]')){
      target=previous
      index=previous.length
    }
  }
  if(target?.parentElement?.closest('[hidden]')){
    const at=all.indexOf(target)
    const visible=all.slice(at+1).find(node=>!node.parentElement?.closest('[hidden]'))||
      all.slice(0,at).reverse().find(node=>!node.parentElement?.closest('[hidden]'))
    if(visible){index=all.indexOf(visible)>at?0:visible.length;target=visible}
  }
  if(target){
    const range=document.createRange(),host=textViewport(scroll.value)
    range.setStart(target,index)
    range.collapse(true)
    const rect=range.getBoundingClientRect()
    if(settings.mode==='page'){const width=host.width,absolute=scroll.value.scrollLeft+rect.left-host.left;scroll.value.scrollLeft=landing==='start'?0:landing==='end'?scroll.value.scrollWidth:Math.max(0,Math.floor(absolute/width)*width)}
    else if(landing)scroll.value.scrollTop=landing==='start'?0:scroll.value.scrollHeight
    else scroll.value.scrollTop+=rect.top-host.top-Math.min(anchor.top,Math.max(0,host.height-rect.height-2))
    viewAnchor={offset,top:range.getBoundingClientRect().top-scroll.value.getBoundingClientRect().top}
    if(settings.mode==='scroll'&&(!landing||landing==='end'&&chapterLoading.value))revealFirstLine(scroll.value,host,range,all)
  }else if(!chapterLength.value){
    const host=scroll.value,paged=settings.mode==='page'
    const result=pendingImageScroll===undefined&&anchor.image&&alignImage(body.value,host,textViewport(host),paged,anchor.image)
    if(result==='aligned'){
      currentPosition.scroll=imageScroll(host)
    }else{
      const fraction=pendingImageScroll??currentPosition.scroll
      if(result==='missing')notice.value='书签图片无法读取，已按章节比例定位。'
      if(paged){
        const width=pageWidth(host),lastPage=Math.max(0,Math.round(host.scrollWidth/width)-1)
        host.scrollLeft=Math.round(fraction*lastPage)*width
      }else host.scrollTop=fraction*(host.scrollHeight-host.clientHeight)
    }
    const image=result==='missing'?undefined:anchor.image
    viewAnchor={offset:0,top:0,image}
    sampleImage()
  }else{scroll.value.scrollTop=landing==='end'?scroll.value.scrollHeight:0;scroll.value.scrollLeft=landing==='end'?scroll.value.scrollWidth:0}
  const landed=settings.mode==='page'?scroll.value.scrollLeft:scroll.value.scrollTop
  chapterEndScroll=landing==='end'?landed:null
  alignedTextScroll=chapterLength.value?landed:undefined
  currentPosition.offset=offset
  syncPageNavigation()
  positionSelectionToolbar()
  requestAnimationFrame(()=>{
    if(revision!==restoreRevision)return
    restoring=false
    // 初始化或重排的这一帧内也可能发生真实滚动。只忽略程序自己对齐的那一次。
    const host=scroll.value
    if(host&&(imageChapter.value&&pendingImageScroll!==undefined||(settings.mode==='page'?host.scrollLeft:host.scrollTop)!==landed)){
      alignedTextScroll=undefined
      markPosition()
      if(positionReady&&canReadChapter.value)void reportOpened()
    }
    updateAnalysisOffset()
  })
}
function imageScroll(host:HTMLElement){
  const paged=settings.mode==='page'
  const extent=paged?host.scrollWidth-host.clientWidth:host.scrollHeight-host.clientHeight
  return extent>0?Math.min(1,Math.max(0,(paged?host.scrollLeft:host.scrollTop)/extent)):0
}
function readImage(){
  if(book.value?.format!=='epub'||chapterLength.value||!body.value||!scroll.value)return
  return visibleImage(body.value,textViewport(scroll.value),imageScroll(scroll.value))
}
function readAnchor():ViewAnchor{
  if(!body.value||!scroll.value)return {offset:currentPosition.offset,top:42}
  if(chapterLength.value&&(settings.mode==='page'?scroll.value.scrollLeft:scroll.value.scrollTop)<1)return {offset:0,top:0,start:true}
  const rect=textViewport(scroll.value),x=Math.min(rect.right-15,Math.max(rect.left+15,rect.left+rect.width/2)),y=rect.top+Math.min(90,rect.height/3)
  const doc=document as Document&{caretRangeFromPoint?:(x:number,y:number)=>Range|null;caretPositionFromPoint?:(x:number,y:number)=>{offsetNode:Node;offset:number}|null}
  const anchorFor=(node:Node,index:number)=>{const range=document.createRange();range.setStart(node,index);range.collapse(true);return {offset:offsetFor(node,index),top:range.getBoundingClientRect().top-rect.top}}
  const range=doc.caretRangeFromPoint?.(x,y);if(range&&body.value.contains(range.startContainer)&&!range.startContainer.parentElement?.closest('[hidden]'))return anchorFor(range.startContainer,range.startOffset)
  const pos=doc.caretPositionFromPoint?.(x,y);if(pos&&body.value.contains(pos.offsetNode)&&!pos.offsetNode.parentElement?.closest('[hidden]'))return anchorFor(pos.offsetNode,pos.offset)
  // 缩进、插图和分栏留白可能没有插入点。在命中可见行的段落内二分，不能把跨屏长段退回段首。
  const probe=document.createRange(),paged=settings.mode==='page'
  for(const node of nodes()){
    if(!node.length||node.parentElement?.closest('[hidden]'))continue
    probe.selectNodeContents(node)
    const box=probe.getBoundingClientRect()
    if(box.bottom<=rect.top+1||box.top>=rect.bottom||box.right<=rect.left||box.left>=rect.right)continue
    let lo=0,hi=node.length-1
    while(lo<hi){
      const mid=(lo+hi)>>>1
      probe.setStart(node,mid);probe.setEnd(node,mid+1)
      const line=probe.getBoundingClientRect()
      if(paged?line.right<=rect.left:line.bottom<=rect.top+1)lo=mid+1
      else hi=mid
    }
    probe.setStart(node,lo);probe.setEnd(node,lo+1)
    const hit=probe.getBoundingClientRect()
    if(hit.height&&hit.bottom>rect.top&&hit.top<rect.bottom&&hit.right>rect.left&&hit.left<rect.right)return anchorFor(node,lo)
  }
  return viewAnchor||{offset:currentPosition.offset,top:42}
}
function layoutAnchor():ViewAnchor{
  const anchor=viewAnchor||readAnchor(),host=scroll.value
  const start=!!host&&!!chapterLength.value&&anchor.offset===0&&host.scrollTop<1&&host.scrollLeft<1
  viewAnchor={...anchor,start};currentPosition.offset=anchor.offset
  restoring=true;restoreRevision++
  return {...viewAnchor}
}
function windowResized(){if(!body.value||!scroll.value)return;const anchor=layoutAnchor();void nextTick(()=>restoreAnchor(anchor))}
function captureOffset(){return (viewAnchor||readAnchor()).offset}
function syncImages(){
  const images=imageChapter.value&&body.value?Array.from(body.value.querySelectorAll('img')):[]
  imageStatus.value=images.some(img=>img.complete&&!img.naturalWidth)?'failed':images.some(img=>!img.complete)?'loading':'ready'
}
function retryImages(){
  scroll.value?.focus({preventScroll:true})
  body.value?.querySelectorAll('img').forEach(img=>{
    if(img.complete&&!img.naturalWidth)img.src=img.src
  })
  syncImages()
}
let mediaFrame=0
function chapterMediaLoaded(event:Event){
  if(!body.value?.contains(event.target as Node)||mediaFrame)return
  const element=body.value
  mediaFrame=requestAnimationFrame(()=>{
    mediaFrame=0
    if(disposed||element!==body.value)return
    syncImages()
    alignChapterMedia()
  })
}
function alignChapterMedia(){
  const host=scroll.value
  if(host&&!chapterLength.value){
    if(pendingImageScroll!==undefined)markPosition()
    else restoreAnchor(viewAnchor||{offset:0,top:0})
    if(positionReady&&canReadChapter.value)void reportOpened()
    return
  }
  if(host&&chapterEndScroll!==null){
    const position=settings.mode==='page'?host.scrollLeft:host.scrollTop
    // 上一章的插图可能稍后撑开正文。读者仍停在原落点时跟随到新的章尾。
    if(Math.abs(position-chapterEndScroll)<2){restoreAnchor({offset:currentPosition.offset,top:42},'end');return}
    chapterEndScroll=null
  }
  // 混排 EPUB 在文字上方补齐插图后，以加载前最后读到的字为准。用户已滚动时由 markPosition 更新。
  if(host&&viewAnchor&&viewAnchor.offset>0&&!chapterLoading.value){restoreAnchor(viewAnchor);return}
  syncPageNavigation()
}
function syncPageNavigation(){
  const host=scroll.value
  // 目录跳到最后一章并不等于到达末屏。滚动、分页和短章按实际可见范围判断。
  nearChapterEnd.value=!!host&&host.clientHeight>0&&host.scrollTop+host.clientHeight>=host.scrollHeight-2
  const finalChapter=content.value&&chapter.value+1===book.value?.chapter_count
  endVisible.value=!!(finalChapter&&host&&host.clientHeight&&host.scrollTop+host.clientHeight>=host.scrollHeight-2)
  if(!host||settings.mode!=='page'){Object.assign(pageNavigation,{page:1,total:1,atStart:true,atEnd:true});return}
  const width=pageWidth(host)
  pageNavigation.total=Math.max(1,Math.round(host.scrollWidth/width))
  pageNavigation.page=Math.min(pageNavigation.total,Math.round(host.scrollLeft/width)+1)
  pageNavigation.atStart=host.scrollLeft<=2
  pageNavigation.atEnd=host.scrollLeft+width>=host.scrollWidth-2
  nearChapterEnd.value=pageNavigation.atEnd
  endVisible.value=!!finalChapter&&pageNavigation.atEnd
}
// 手动滚动不吸附位置。只处理上下边缘的残行，避免整页蒙版让 WebView2 文字发灰。
const clippedLine=ref<HTMLElement>(),clippedStart=ref<HTMLElement>()
function updateClippedLine(frame:DOMRect){
  const end=clippedLine.value,start=clippedStart.value,chapterRoot=body.value?.parentElement,surface=readingSurface.value
  if(!end||!start||!chapterRoot||!surface)return
  const rowAt=(y:number)=>{
    const caret=document.caretRangeFromPoint?.(frame.left+frame.width/2,y)
    return caret&&caret.startContainer instanceof Text&&chapterRoot.contains(caret.startContainer)?caret.getBoundingClientRect():null
  }
  const first=rowAt(frame.top+1),last=nearChapterEnd.value?null:rowAt(frame.bottom-1)
  // 字框会落在小数像素上，边界相差不足半像素时保留完整行。
  const above=first&&first.top<frame.top-.5&&first.bottom>frame.top?first.bottom-frame.top:0
  const below=last&&last.bottom>frame.bottom+.5&&last.top<frame.bottom?frame.bottom-last.top:0
  // 以实际文字列为准。滚动条占宽会让文字列和外层纸面的中心相差数像素。
  const left=frame.left-surface.getBoundingClientRect().left
  start.style.left=end.style.left=(left-4)+'px'
  start.style.width=end.style.width=(frame.width+8)+'px'
  start.style.height=above?Math.ceil(above+1)+'px':'0px'
  end.style.height=below?Math.ceil(below+1)+'px':'0px'
}
function updateAnalysisOffset(currentOffset=readAnchor().offset){
  const host=scroll.value;if(!host||!body.value)return
  const rect=textViewport(host),doc=document as Document&{caretRangeFromPoint?:(x:number,y:number)=>Range|null}
  const range=doc.caretRangeFromPoint?.(rect.right-50,rect.bottom-20)
  updateClippedLine(rect)
  if(range&&body.value.contains(range.startContainer))analysisOffset.value=Math.max(currentOffset,offsetFor(range.startContainer,range.startOffset))
  else analysisOffset.value=currentOffset
  if(host.scrollTop+host.clientHeight>=host.scrollHeight-3&&settings.mode==='scroll')analysisOffset.value=content.value?.text.length||analysisOffset.value
}
function readingScrolled(){
  const host=scroll.value
  if(host&&alignedTextScroll!==undefined&&(settings.mode==='page'?host.scrollLeft:host.scrollTop)===alignedTextScroll)return
  alignedTextScroll=undefined
  markPosition()
}
function markPosition(advanceAtEnd=false){
  syncPageNavigation();positionSelectionToolbar()
  const host=scroll.value
  if(imageChapter.value&&!restoring){
    sampleImage()
    if(positionReady&&host&&!loading.value&&!chapterLoading.value){
      pendingImageScroll=currentImage.value?undefined:imageScroll(host)
    }
  }
  if(!canReadChapter.value||!positionReady||!host||restoring||loading.value||chapterLoading.value||!book.value)return
  if(lastWidth&&lastHeight&&(Math.abs(host.offsetWidth-lastWidth)>1||Math.abs(host.offsetHeight-lastHeight)>1))return
  const reachedBottom=settings.mode==='scroll'&&host.scrollHeight>host.clientHeight+2&&host.scrollTop+host.clientHeight>=host.scrollHeight-2
  if(!chapterLength.value){
    const paged=settings.mode==='page'
    const extent=paged?host.scrollWidth-host.clientWidth:host.scrollHeight-host.clientHeight
    const pixels=paged?host.scrollLeft:host.scrollTop
    const fraction=advanceAtEnd||reachedBottom?1:extent>2?Math.min(1,Math.max(0,pixels/extent)):currentPosition.scroll
    if(!imageChapter.value)currentImage.value=readImage()
    viewAnchor={offset:0,top:0,image:currentImage.value}
    if(currentPosition.scroll===fraction)return
    currentPosition.scroll=fraction
  }else if(chapter.value===book.value.chapter_count-1&&(advanceAtEnd||reachedBottom)){
    if(currentPosition.offset===chapterLength.value&&viewAnchor?.offset===chapterLength.value)return
    // 末屏使用真实的正文末尾偏移，进度、书签和重新打开都能回到同一位置。
    restoreAnchor({offset:chapterLength.value,top:42},'end')
  }else{
    viewAnchor=readAnchor()
    currentPosition.offset=viewAnchor.offset
    updateAnalysisOffset(viewAnchor.offset)
  }
  currentPosition.chapter=chapter.value
  positionRevision++;clearTimeout(saveTimer)
  saveTimer=setTimeout(()=>{void flush(false).catch(e=>{error.value=fail(e)})},900)
}
function setPdfReadable(value:boolean){
  if(pdfReadable.value===value)return
  pdfReadable.value=value
  lastTick=Date.now()
}
function pdfPosition(value:ReaderPosition){
  if(disposed||loading.value||!isPdf.value||conflict.value)return
  beginReading()
  if(initialPdfPlace){rememberPlace(initialPdfPlace);initialPdfPlace=undefined}
  void reportOpened()
  Object.assign(pdfState,value);page.value=value.page
  Object.assign(currentPosition,{page:value.page,zoom:value.zoom,scroll:value.scroll,pdf_x:value.pdf_x,pdf_y:value.pdf_y})
  positionRevision++;clearTimeout(saveTimer);saveTimer=setTimeout(()=>{void flush(false).catch(e=>{error.value=fail(e)})},900)
}
function dismissFinish(){
  if(finishing.value)return
  finishDismissed.value=true
  finishDialog.value?.close()
}
async function finishBook(){
  const current=book.value
  if(!current||!offerFinish.value||finishing.value)return
  finishing.value=true
  finishError.value=''
  const group=joinFinished.value?finishedGroup.value:null
  try{
    if(!isPdf.value)markPosition(true)
    await flush(false)
    if(disposed)return
    if(online)await api(path()+'/finish',{generation:props.generation,catalog_id:current.catalog_id})
    else await api('/books/organize',{generation:props.generation,book_ids:[current.id],action:'status',status:'read',group_ids:group?[group.id]:[]})
    current.status='read'
    if(group)current.group_ids.push(group.id)
    finishDialog.value?.close()
    notice.value=group?'已标为已读，并加入「已读完」分组。':'已标为已读。'
    emit('changed')
  }catch(e){
    finishError.value=fail(e)
    if(online&&e instanceof ApiError&&(e.detail as {code?:string})?.code==='catalog_changed'){
      try{
        const fresh=await api<BookDetail>(path())
        if(disposed||book.value!==current)return
        const previous=current.chapters[chapter.value]?.id
        const same=fresh.chapters.find(c=>c.id===previous)
        if(!same||!content.value)return
        book.value=fresh
        chapter.value=currentPosition.chapter=content.value.index=same.index
        content.value.title=same.title
        results.value=[];activeResult.value=-1;searchFinished.value=false;failedNavigation.value=null
        finishDialog.value?.close()
        notice.value='目录已更新，仍停在原章。请从目录选择要继续阅读的章节。'
        tocSearch.value='';left.value='toc'
        await nextTick()
        syncPageNavigation();emit('changed')
      }catch(refreshError){finishError.value+=' '+fail(refreshError)}
    }
  }
  finally{finishing.value=false}
}
function pdfSelection(value:ReaderSelection|null){selection.value=value?{quote:value.quote,offset:value.offset,chapter:value.page-1,pdf_anchor:value.pdf_anchor}:null}
const explainingSelection=ref(false)
const showSelectionActions=computed(()=>modal.value!=='annotation'&&(right.value!=='assistant'||!drawerOpen.value&&!explainingSelection.value))
function explainSelection(){
  explainingSelection.value=true
  if(right.value!=='assistant')void setRight('assistant')
  else rightPane.value?.querySelector<HTMLTextAreaElement>('.compose textarea')?.focus({preventScroll:true})
}
function clearSelection(){selection.value=null;window.getSelection()?.removeAllRanges()}
function positionSelectionToolbar(){
  const panel=selectionToolbar.value?.$el as HTMLElement|undefined,host=readingSurface.value,viewport=scroll.value,picked=window.getSelection()
  if(!panel||!host||!viewport||!picked?.rangeCount||!body.value?.contains(picked.anchorNode))return
  const surface=host.getBoundingClientRect(),paper=textViewport(viewport),rects=Array.from(picked.getRangeAt(0).getClientRects()).filter(rect=>rect.width&&rect.bottom>paper.top&&rect.top<paper.bottom&&rect.right>paper.left&&rect.left<paper.right)
  if(!rects.length){panel.style.visibility='hidden';return}panel.style.visibility=''
  const first=rects[0],last=rects.at(-1)!,width=panel.offsetWidth,height=panel.offsetHeight
  const minTop=paper.top-surface.top+8,maxTop=Math.max(minTop,paper.bottom-surface.top-height-8)
  const above=first.top-surface.top-height-8,below=last.bottom-surface.top+8
  const navBox=leftPane.value?.getBoundingClientRect()
  const minX=navBox&&!notesRight.value?Math.max(8,navBox.right-surface.left+8):8
  const rightBox=notesRight.value?navBox:rightPane.value?.getBoundingClientRect()
  const limit=rightBox&&rightBox.top<paper.bottom&&rightBox.bottom>paper.top?rightBox.left:surface.right
  const maxX=Math.min(surface.right,limit)-surface.left-width-8
  selectionToolbarPosition.left=Math.max(minX,Math.min((first.left+first.right)/2-surface.left-width/2,maxX))+'px'
  const heading=viewport.querySelector('.book-chapter > h1')?.getBoundingClientRect()
  const crossesTitle=heading&&heading.bottom>above+surface.top&&heading.top<above+height+surface.top
  const useBelow=above<minTop||crossesTitle&&below<=maxTop
  selectionToolbarPosition.top=Math.max(minTop,Math.min(useBelow?below:above,maxTop))+'px'
}
watch(selection,value=>{
  explainingSelection.value=false
  if(!value)highlights?.delete('book-selection')
  else void nextTick(positionSelectionToolbar)
})
watch([showLeft,right,()=>panelLayout.value.shift],()=>{positionSelectionToolbar();updateAnalysisOffset()},{flush:'post'})
function selectionChanged(event:MouseEvent){
  if((event.target as Element)?.closest?.('.book-selection-actions'))return
  const picked=window.getSelection();if(!picked||picked.isCollapsed||!body.value?.contains(picked.anchorNode)||!body.value.contains(picked.focusNode)){if(event.target instanceof Node&&body.value?.contains(event.target))selection.value=null;return}
  // 用原始 Range 取出段落间保留的 CRLF 等字符，避免浏览器复制格式替换为双换行后无法再定位。
  const range=picked.getRangeAt(0),raw=range.toString(),quote=raw.trim()
  if(!quote){selection.value=null;return}
  // 浮条获得键盘焦点后，仍让读者看到摘录的原文范围。
  if(highlights)highlights.set('book-selection',new Highlight(range.cloneRange()))
  selection.value={quote,offset:offsetFor(range.startContainer,range.startOffset)+raw.length-raw.trimStart().length,chapter:chapter.value}
}
async function copySelection(){if(selection.value)try{await navigator.clipboard.writeText(selection.value.quote);notice.value='选文已复制。'}catch{error.value='复制失败，请手动复制选文。'}}
async function flush(checkClosing=true){
  if(checkClosing&&starting.value)throw new Error('正在保存原位置，请稍后再离开。')
  if(checkClosing&&positionReady&&isPdf.value)pdf.value?.publishPosition()
  if(checkClosing&&scopeBusy.value)throw new Error('正在切换或恢复排版，请稍后再离开。')
  if(checkClosing&&finishing.value)throw new Error('正在保存读完状态，请稍后再离开。')
  clearTimeout(saveTimer)
  if(checkClosing&&(annotationBusy.value||bookmarkBusy.value))throw new Error('正在保存阅读标记，请稍后再离开。')
  if(checkClosing&&reselecting.value)throw new Error('请先完成重新选文或返回原心得。')
  if(checkClosing&&modal.value==='annotation'&&hasNoteChanges())throw new Error('心得尚未保存，请先保存或取消。')
  if(checkClosing)await checkAssistant()
  if(checkClosing&&searchBusy.value&&!searchId.value)throw new Error('正在启动搜索，请稍候再离开。')
  if(checkClosing&&searchBusy.value&&searchId.value)await cancelSearch()
  await saveSettings()
  if(quiet||reviewing.value||stagingRound||!positionReady||unconfirmed.value||conflict.value||(imageChapter.value&&!hasImagePosition))return
  if(writing){await writing;if(positionRevision!==savedRevision||pendingSeconds)await flush(checkClosing);return}
  if(!book.value||online&&!content.value||!pendingWrite&&positionRevision===savedRevision&&!pendingSeconds)return
  if(!pendingWrite){
    const seconds=Math.min(60,pendingSeconds)
    pendingSeconds-=seconds
    const request_id=stateRequestId()
    pendingWrite={revision:positionRevision,payload:{
      generation:props.generation,request_id,session_id:sessionId,
      ...currentPosition,...stableChapter(currentPosition.chapter),
      ...(online?{anchor:passage(content.value!.text,currentPosition.offset)}:{base_revision:book.value.state.revision??0}),
      active_seconds:seconds?activeSeconds.splice(0,seconds):undefined,
      chapter_length:isPdf.value?0:chapterLength.value,duration_seconds:seconds,
    }}
  }
  const current=pendingWrite
  saving.value=true
  const operation=(async()=>{
    try{
      storePending(current.payload)
      const saved=await sendPosition(current.payload)
      if(pendingWrite===current)pendingWrite=null
      savedRevision=current.revision
      roundSaveError.value=''
      if(book.value){
        const p=current.payload
        const historical=online&&book.value.chapters[p.chapter]?.missing
        if(!historical||book.value.state.chapter===p.chapter)book.value.state=online?{chapter:p.chapter,offset:p.offset,page:p.page,zoom:p.zoom,scroll:p.scroll,updated_at:new Date().toISOString()}:saved
        const position=isPdf.value?p.page:p.chapter+(p.chapter_length?p.offset/p.chapter_length:Math.min(1,p.scroll))
        if(!historical)book.value.progress=Math.min(100,Math.max(0,100*position/Math.max(1,book.value.chapter_count)))
      }
      emit('changed')
    }finally{saving.value=false}
  })()
  writing=operation;try{await operation}finally{if(writing===operation)writing=null}
  if(pendingWrite||positionRevision!==savedRevision||pendingSeconds)await flush(checkClosing)
}
async function reviewConflict(){
  // 正在阅读时遇到冲突，先执行与退出相同的笔记、助手和排版保护。
  try{
    await flush()
    if(!conflict.value||disposed)return
    pendingWrite=null;pendingSeconds=0;activeSeconds.length=0;activeRemainderMs=0
    positionRevision=savedRevision;error.value=''
    book.value=null;content.value=null
  }catch(e){error.value=fail(e)}
}
async function goBack(){try{await flush();await setReaderFullscreen(false);emit('back')}catch(e){error.value=fail(e)}}
const switchingSource=ref(false)
async function requestSourceChange(){
  if(!online||switchingSource.value||loading.value||moving.value||chapterLoading.value)return
  switchingSource.value=true
  try{
    await flush()
    await setReaderFullscreen(false)
    if(!disposed)emit('switchSource')
  }catch(e){error.value=fail(e)}
  finally{switchingSource.value=false}
}
async function goTo(index:number,offset=0,fraction?:number,place:ChapterLanding={}){
  if(!book.value||loading.value||conflict.value||index<0||index>=book.value.chapters.length)return false
  if(scopeBusy.value){notice.value='正在调整排版，请稍后再跳转。';return false}
  if(online&&book.value.chapters[index].missing&&!book.value.chapters[index].downloaded){
    notice.value='原站已移除此章且无可读缓存。书签与摘录仍保留在本机。'
    return false
  }
  if(!await loadChapter(index,offset,fraction,true,place))return false
  // 转去其他章节或书签后，下一次查找应从新位置返回。此前的位置仍在查阅历史中。
  searchOrigin.value=undefined;activeResult.value=-1
  if(!positionReady){beginReading();void reportOpened()}
  positionRevision++
  clearTimeout(saveTimer)
  saveTimer=setTimeout(()=>{void flush(false).catch(e=>{error.value=fail(e)})},900)
  return true
}
type Lookup=ViewAnchor&{lookup?:boolean;beforeReread?:boolean;chapter:number;chapter_id?:string;scroll:number;anchor?:Passage;pdf?:ReaderPosition}
type Journey={id:string;action:'reread'|'review'|'place';stamp:string;location:Partial<BookPosition>&{chapter_id?:string;completed?:boolean}}
// 重读失败有自己的生命周期，重试不能顺带清掉进度、字体或笔记的错误。
const roundAlert=ref(''),roundSaveError=ref('')
const rereadNotice='已从头重读，原位置保存在阅读记录中。'
const timeline=ref<Journey[]>([]),journeyError=ref(''),sessionTab=ref<'places'|'time'>('places')
const temporaryPlace=ref<Lookup>()
const journeyPath='/books/'+encodeURIComponent(props.bookId)+'/journey'
function placeFromRecord(item:Journey):Lookup{
  const p=item.location
  return {chapter:p.chapter??0,chapter_id:p.chapter_id,top:0,scroll:p.scroll??0,offset:p.offset??0,
    pdf:isPdf.value?{page:p.page||1,scroll:p.scroll||0,zoom:p.zoom||1,pdf_x:p.pdf_x,pdf_y:p.pdf_y}:undefined}
}
async function loadJourney(){
  const request=++journeyVersion
  journeyError.value=''
  try{
    const data=await api<{items:Journey[]}>(journeyPath,{generation:props.generation})
    if(request===journeyVersion&&!disposed)timeline.value=data.items
  }catch{if(request===journeyVersion)journeyError.value='未能读取位置记录，请重试。'}
}
let journeyVersion=0
function rememberHere(){
 if(!positionReady||chapterLoading.value||loading.value)return
 temporaryPlace.value=currentPlace()
 notice.value='暂存了当前位置'
}
async function jumpPlace(place:Lookup){
 if(!positionReady||chapterLoading.value||moving.value||starting.value)return
 await revisit(true,place)
}
async function retryRoundSave(){
 if(!roundSaveError.value||saving.value||starting.value||conflict.value)return
 try{
   await flush(false)
   if(disposed||conflict.value||pendingWrite||roundSaveError.value)return
   notice.value='阅读进度已保存'
   if(!panelOpen.value)scroll.value?.focus({preventScroll:true})
 }catch(e){roundSaveError.value=fail(e)}
}
let uncertainRound:{key:string;id:string}|undefined
async function beginRound(action:'reread'|'review',opening?:BookPosition){
 if(starting.value||quiet||reviewing.value||!book.value||chapterLoading.value||conflict.value||unconfirmed.value||
   !opening&&(!positionReady||currentChapter.value?.missing||!canReadChapter.value))return
 starting.value=true
 if(notice.value===rereadNotice)notice.value=''
 roundAlert.value=''
 journeyError.value=''
 try{
  if(!opening){
    if(isPdf.value)pdf.value?.publishPosition()
    else markPosition()
    positionRevision++
    await flush(false)
  }
  if(disposed||conflict.value||unconfirmed.value||pendingWrite||!book.value)return
  const saved=opening??(online?(await api<BookDetail>(path())).state:book.value.state)
  if(!saved.updated_at||saved.chapter!==currentPosition.chapter||saved.offset!==currentPosition.offset){
   journeyError.value='当前进度尚未保存，未开始新一轮。';return
  }
  const origin:Lookup=opening?{chapter:saved.chapter,...stableChapter(saved.chapter),offset:saved.offset,
    scroll:saved.scroll,top:42,anchor:saved.anchor}:currentPlace()
  const key=[action,saved.chapter,saved.offset,saved.page,origin.chapter_id].join('/')
  const id=uncertainRound?.key===key?uncertainRound.id:stateRequestId()
  const back=async()=>{
   if(disposed||opening)return
   const restored=origin.pdf?await pdf.value?.goTo(origin.pdf.page,undefined,origin.pdf):await returnToPlace(origin)
   if(!restored){
    reviewing.value=true
    rememberPlace(origin)
    journeyError.value='未能返回原位置，已暂停保存进度，请重新打开本书。'
   }
  }
  // 试开开篇时禁止自动保存。打不开不计次，进度与读完状态保持原样。
  if(action==='reread'){
   stagingRound=true
   const ready=isPdf.value?await pdf.value?.goTo(1):await goTo(0,0,0)
   if(!ready){
    // 切章重试会沿用旧会话，只能重试完整的重读流程。
    failedNavigation.value=null
    if(chapter.value!==origin.chapter||origin.pdf)await back()
    journeyError.value||='未能打开开篇，原位置已保留。'
    return
   }
   if(imageChapter.value){
    const first=body.value?.querySelector('img')
    try{await first?.decode()}catch{}
    if(disposed)return
    sampleImage()
    if(!first?.naturalWidth||!currentImage.value){
     await back()
     journeyError.value||='开篇插图暂时无法显示，原位置已保留。'
     return
    }
   }
  }
  try{
   await api(journeyPath+'/start',{generation:props.generation,action,entry_id:id,updated_at:saved.updated_at})
  }catch(e){
   // 回执中断时先向本机核对。仍无法确认则按原请求编号重试，不能重复计算重读次数。
   const uncertain=e instanceof ApiError&&(!e.responseComplete||Number(e.status)>=500)
   if(uncertain)uncertainRound={id,key}
   const confirmed=uncertain&&await api<{items:Journey[]}>(journeyPath,{generation:props.generation})
     .then(result=>result.items.some(row=>row.id===id&&row.action===action)).catch(()=>false)
   if(!confirmed){
    if(stagingRound)await back()
    if(!journeyError.value)journeyError.value=fail(e)
    return
   }
  }
  if(disposed)return
  uncertainRound=undefined
  sessionId=id
  temporaryPlace.value=origin
  reviewing.value=action==='review'
  if(reviewing.value){
   dismissPanel('left')
   notice.value='已进入回顾。退出本书后，将保留回顾前的位置。'
  }else{
   stagingRound=false
   book.value.status='reading'
   finishDismissed.value=false
   sessionSeconds.value=0
   rememberPlace({...origin,beforeReread:true})
   positionRevision++
   // 先等新位置写入。提前收起侧栏会把焦点移入仍被锁定的正文，成功提示也会早于可操作的时刻。
   try{
     await flush(false)
     notice.value=rereadNotice
   }catch(e){
     // 重读已经登记。留在开篇，用原请求重试进度。书桌入口也无需重新开书和恢复一次。
     roundSaveError.value=fail(e)
   }finally{dismissPanel('left')}
  }
  void loadJourney()
  return true
 }catch(e){journeyError.value=fail(e);roundAlert.value=journeyError.value}
 finally{stagingRound=false;starting.value=false}
}
const historyKey='inkdesk.reader.return.'+props.generation+':'+props.bookId
const previousPlaces=ref<Lookup[]>([]),nextPlaces=ref<Lookup[]>([])
try{
  const stored=quiet||reviewing.value?[]:JSON.parse(localStorage.getItem(historyKey)||'[]',(key,value)=>key==='anchor'?undefined:value)
  if(Array.isArray(stored))previousPlaces.value=stored.filter(p=>Number.isInteger(p?.chapter)&&Number.isFinite(p.offset)&&Number.isFinite(p.top)&&Number.isFinite(p.scroll)&&(!p.pdf||Number.isInteger(p.pdf.page)&&Number.isFinite(p.pdf.scroll)&&p.pdf.zoom>=.25&&p.pdf.zoom<=4)).slice(-30)
}catch{}
function savePlaces(){
  if(quiet||reviewing.value)return
  // 查阅历史中的短原文只用于本次阅读，不再向浏览器存储写入正文。
  try{localStorage.setItem(historyKey,JSON.stringify(previousPlaces.value.filter(p=>!p.lookup),(key,value)=>key==='anchor'?undefined:value))}
  catch{error.value='无法在本机保留跳转历史，当前阅读位置仍会正常保存。'}
}
function currentPlace():Lookup{
  const anchor=isPdf.value?{offset:0,top:0}:viewAnchor||readAnchor()
  return {...(insideLookup?{lookup:true}:{}),chapter:chapter.value,...stableChapter(chapter.value),...anchor,scroll:currentPosition.scroll,
    anchor:online&&content.value?passage(content.value.text,anchor.offset):undefined,pdf:pdf.value?.position()}
}
function rememberPlace(place:Lookup){
  const list=previousPlaces.value
  if(JSON.stringify(list.at(-1))!==JSON.stringify(place))list.push(place)
  if(list.length>30)list.shift()
  nextPlaces.value=[];savePlaces()
}
function rememberPdf(origin:ReaderPosition){rememberPlace({...currentPlace(),scroll:origin.scroll,pdf:origin})}
const moving=ref(false)
function placeIndex(dest:Lookup){
  return online&&dest.chapter_id?book.value?.chapters.find(c=>c.id===dest.chapter_id)?.index:dest.chapter
}
function placeTitle(text:string,dest?:Lookup){
  if(!dest)return text
  const index=placeIndex(dest)
  const label=dest.pdf?'第 '+dest.pdf.page+' 页':index!==undefined&&book.value?.chapters[index]?.title
  return label?text+' · '+label:text
}
const backText=computed(()=>previousPlaces.value.at(-1)?.beforeReread?'回到重读前':searchOrigin.value?'上一处':'回到查阅前')
const backTitle=computed(()=>placeTitle(backText.value+'（Alt + ←）',previousPlaces.value.at(-1)))
async function returnToPlace(dest:Lookup){
  const index=placeIndex(dest)
  if(index===undefined){notice.value='跳转记录对应的章节已失效。';return false}
  return goTo(index,dest.offset,undefined,dest)
}
// 书中查阅摘录、关联笔记和书签前先结清原处。返回栈保留查阅属性，前进也不写进度。
let insideLookup=false
async function startLookup(){
  if(quiet||reviewing.value)return true
  if(unconfirmed.value){notice.value='请先核对当前进度，再回看书签或摘录。';return false}
  if(!positionReady||conflict.value||starting.value||!book.value)return false
  if(isPdf.value)pdf.value?.publishPosition()
  try{await flush(false)}
  catch(e){error.value=fail(e);return false}
  if(disposed||pendingWrite||conflict.value||unconfirmed.value||!positionReady)return false
  insideLookup=true
  reviewing.value=true
  return true
}
const resumeBlocked=computed(()=>moving.value||starting.value||saving.value||bookmarkUnavailable.value||!!unconfirmed.value||!!conflict.value)
async function continueHere(){
  if(quiet||!reviewing.value||!positionReady||resumeBlocked.value)return
  try{
    // 直接回顾不自动恢复旧写入。有遗留记录时不能用当前画面覆盖它。
    if(localStorage.getItem(pendingKey())){notice.value='还有待恢复的阅读记录，请先从书架继续阅读，核对原位置。';return}
    if(isPdf.value)pdf.value?.publishPosition()
    if(imageChapter.value&&!hasImagePosition){notice.value='等插图显示后再续读。';return}
    insideLookup=false
    reviewing.value=false
    if(!isPdf.value&&!panelOpen.value)scroll.value?.focus({preventScroll:true})
    positionRevision++
    await flush(false)
    if(disposed||conflict.value||pendingWrite||unconfirmed.value)return
    await reportOpened()
    notice.value='已从此处续读'
  }catch(e){error.value=fail(e)}
}
async function revisit(back=true,explicit?:Lookup){
  const from=back?previousPlaces.value:nextPlaces.value,to=back?nextPlaces.value:previousPlaces.value
  const dest=explicit??from.at(-1)
  if(!dest||moving.value||chapterLoading.value)return
  const collapseRight=!isPdf.value&&drawerOpen.value
  const close=collapseRight||!!left.value
  if((collapseRight||isPdf.value&&close)&&right.value==='assistant'){
    try{await checkAssistant()}catch(e){error.value=fail(e);return}
  }
  const current=currentPlace()
  moving.value=true
  try{
    if(dest.lookup&&!await startLookup())return
    if(dest.pdf){
      if(!await pdf.value?.goTo(dest.pdf.page,undefined,dest.pdf))return
    }else if(!await returnToPlace(dest))return
    if(dest.pdf&&notice.value===rereadNotice)notice.value=''
    if(insideLookup&&!dest.lookup){
      reviewing.value=false
      insideLookup=false
    }
    if(explicit)rememberPlace(current)
    else{from.pop();to.push(current);savePlaces()}
    if(close){
      left.value=null
      if(collapseRight)right.value=null
      await nextTick()
    }
    if(!isPdf.value&&!drawerOpen.value)scroll.value?.focus({preventScroll:true})
  }finally{moving.value=false}
}
let highlightTimer:number
function rangeAt(offset:number,quote:string,all=nodes()):Range|null{
  const range=document.createRange()
  let remaining=offset,started=false
  for(const node of all){
    if(!started){
      if(remaining>=node.length){remaining-=node.length;continue}
      range.setStart(node,remaining);started=true;remaining+=quote.length
    }
    if(remaining<=node.length){
      range.setEnd(node,remaining)
      const actual=range.toString()
      return actual===quote?range:null
    }
    remaining-=node.length
  }
  return null
}
function flash(range:Range){
  if(!CSS.highlights)return
  highlights.set('book-location',new Highlight(range));clearTimeout(highlightTimer)
  highlightTimer=window.setTimeout(()=>highlights.delete('book-location'),5500)
}
const visibleNotes=new Map<BookAnnotation,Range>()
function showNotes(){
  visibleNotes.clear()
  if(!CSS.highlights)return
  highlights.delete('book-notes')
  if(!body.value||!book.value||!readerExtras.marks)return
  const all=nodes()
  for(const item of book.value.annotations){
    if(item.chapter!==chapter.value)continue
    const pos=online&&content.value?locatePassage(content.value.text,{before:'',after:item.quote},item.offset):item.offset
    if(pos===undefined)continue
    const range=rangeAt(pos,item.quote,all)
    if(range)visibleNotes.set(item,range)
  }
  highlights.set('book-notes',new Highlight(...visibleNotes.values()))
}
watch([body,chapter,chapterHtml,()=>book.value?.annotations,()=>readerExtras.marks],showNotes,{flush:'post',deep:true})
function activateLink(event:KeyboardEvent){
  const link=(event.target as Element).closest<HTMLElement>('a[data-chapter]')
  if(link){event.preventDefault();link.click()}
}
function clickText(event:MouseEvent){
  const link=(event.target as Element).closest<HTMLElement>('a[data-chapter]')
  if(link){
    event.preventDefault();event.stopPropagation()
    void jumpFromSidebar(Number(link.dataset.chapter),0,'',link.dataset.fragment)
    return
  }
  if(!readerExtras.marks||!window.getSelection()?.isCollapsed||annotationBusy.value)return
  for(const [item,range] of visibleNotes){
    if(Array.from(range.getClientRects()).some(r=>event.clientX>=r.left&&event.clientX<=r.right&&event.clientY>=r.top&&event.clientY<=r.bottom)){
      event.stopPropagation();editNote(item);return
    }
  }
}
function revealFragment(fragment:string){
  const target=Array.from(body.value?.querySelectorAll<HTMLElement>('[data-anchor]')||[]).find(n=>n.dataset.anchor===fragment)
  if(!target){notice.value='已打开对应章节，未找到该脚注或小节。';return}
  const range=document.createRange()
  range.selectNodeContents(target)
  restoreAnchor({offset:offsetFor(range.startContainer,range.startOffset),top:64})
  if(scroll.value&&settings.mode==='scroll')scroll.value.scrollTop+=target.getBoundingClientRect().top-scroll.value.getBoundingClientRect().top-64
  flash(range)
}
const searchOrigin=ref<Lookup>(),activeResult=ref(-1)
const searchBackTitle=computed(()=>placeTitle('回到查找前',searchOrigin.value))
// 改词先隐藏上次命中标记，仍保留旧词的选中项和查找起点。
watch(searchEdited,edited=>{
  if(!edited||activeResult.value<0)return
  clearTimeout(highlightTimer);highlights?.delete('book-location')
})
watch([activeResult,left,searchEdited],()=>{
  if(left.value==='search'&&activeResult.value>=0)leftPane.value?.querySelector('.book-result-list button[aria-current]')?.scrollIntoView({block:'nearest'})
},{flush:'post'})
async function returnFromSearch(){
  const dest=searchOrigin.value
  if(!dest||moving.value||chapterLoading.value)return
  const current=currentPlace()
  moving.value=true
  try{
    if(!await returnToPlace(dest))return
    rememberPlace(current)
    dismissPanel('left')
  }finally{moving.value=false}
}
function stepResult(step:1|-1){
  const count=results.value.length
  if(!count||moving.value||chapterLoading.value||searchEdited.value)return
  const from=activeResult.value<0&&step===-1?0:activeResult.value
  chooseResult((from+step+count)%count)
}
function chooseResult(index:number){
  if(searchEdited.value)return
  const item=results.value[index]
  if(item)void jumpFromSidebar(item.chapter,item.offset,resultParts(item)[1],undefined,true,item.continued,index)
}
async function jumpFromSidebar(index:number,offset=0,source:string|BookAnnotation|BookMark|null='',fragment?:string,fromSearch=false,continued=false,resultIndex=-1){
  if(moving.value||chapterLoading.value)return
  const quote=typeof source==='string'?source:source?.quote
  const close=drawerOpen.value
  if(close&&right.value==='assistant'){
    try{await checkAssistant()}catch(e){error.value=fail(e);return}
  }
  const origin=currentPlace()
  if(typeof source!=='string'&&!quiet&&!reviewing.value){
    moving.value=true
    try{if(!await startLookup())return}
    finally{moving.value=false}
  }
  if(isPdf.value){
    const mark=source&&typeof source!=='string'&&'body' in source?source:undefined
    if(await pdf.value?.goTo(index+1,quote?{quote,mark}:undefined)){
      rememberPlace(origin)
      if(left.value&&!(left.value==='notes'&&mark&&quote))dismissPanel('left')
    }
    return
  }
  const image=source&&typeof source!=='string'&&'image_anchor' in source?source.image_anchor:undefined
  const beforeSearch=searchOrigin.value||origin
  if(!await goTo(index,offset,undefined,{image}))return
  rememberPlace(origin)
  if(fromSearch){
    searchOrigin.value=beforeSearch
    activeResult.value=resultIndex
    // 切章会等待上一处进度写入。等待期间已改词时，不抢走输入焦点或重绘旧词。
    if(searchEdited.value)return
  }
  if(close){
    left.value=null;right.value=null
    await nextTick()
  }
  if(right.value!=='assistant')scroll.value?.focus({preventScroll:true})
  if(fragment)revealFragment(fragment)
  else if(quote){
    if(online&&content.value&&!fromSearch){
      const found=locatePassage(content.value.text,{before:'',after:quote},offset)
      if(found!==undefined&&found!==offset){
        offset=found
        restoreAnchor({offset,top:42})
      }
    }
    const range=rangeAt(offset,continued?quote.slice(0,Math.max(0,chapterLength.value-offset)):quote)
    if(continued)notice.value='已定位到匹配起点，其余文字在下一段。'
    if(range)flash(range)
    else notice.value='已回到记录位置，未找到完整原句，请对照正文核对。'
  }
}
async function jump(pageNumber:number,offset=0,mark?:BookAnnotation){
  // 关联笔记只定位到章节或页码时没有精确标记，也属于查阅。
  await jumpFromSidebar(Math.max(0,pageNumber-1),offset,mark??null)
}
function movePage(delta:number){
  const host=scroll.value
  if(settings.mode==='page'&&host){
    syncPageNavigation()
    if(delta<0&&pageNavigation.atStart&&canGoBack.value){void goTo(chapter.value-1,-1);return}
    if(delta>0&&pageNavigation.atEnd&&canGoForward.value){void goTo(chapter.value+1);return}
    host.scrollBy({left:delta*pageWidth(host),behavior:'instant'})
  }else if(delta<0&&canGoBack.value)void goTo(chapter.value-1)
  else if(delta>0&&canGoForward.value)void goTo(chapter.value+1)
}
let lastWheelAt=0,lastWheelPageAt=0,boundaryDirection=0,keyBoundaryDirection=0,lastChapterInputAt=0
let wheelCrossDirection=0
function inputBoundary(delta:number,fresh:boolean){
  const canMove=delta<0?canGoBack.value:canGoForward.value
  if(delta>0&&!canMove){markPosition(true);return}
  if(settings.chapterBoundary!=='next'||!canMove)return
  if(fresh&&Date.now()-lastChapterInputAt>800){lastChapterInputAt=Date.now();boundaryDirection=0;keyBoundaryDirection=0;void goTo(chapter.value+delta,delta<0?-1:0)}
}
function readingWheel(event:WheelEvent){
  const host=scroll.value;if(!host||event.defaultPrevented||event.ctrlKey||event.metaKey||Math.abs(event.deltaX)>Math.abs(event.deltaY)||!event.deltaY)return
  active();const now=Date.now(),delta=event.deltaY>0?1:-1,fresh=now-lastWheelAt>240;lastWheelAt=now
  if(chapterLoading.value||restoring){event.preventDefault();return}
  if(settings.mode==='page'){
    event.preventDefault();syncPageNavigation()
    const edge=delta<0?pageNavigation.atStart:pageNavigation.atEnd
    if(edge){inputBoundary(delta,fresh&&boundaryDirection===delta);boundaryDirection=delta;return}
    boundaryDirection=0
    if(now-lastWheelPageAt>280){lastWheelPageAt=now;host.scrollBy({left:delta*pageWidth(host),behavior:'instant'})}
    return
  }
  // 一次手势只跨一个章界。余下的惯性不能卷走新章开头或上一章末尾。
  if(!fresh&&wheelCrossDirection===delta){event.preventDefault();return}
  wheelCrossDirection=0
  const edge=delta<0?host.scrollTop<=1:host.scrollTop+host.clientHeight>=host.scrollHeight-2
  if(!edge)return
  event.preventDefault()
  const target=chapter.value+delta
  if(currentChapter.value?.missing)return
  if(delta>0&&target===book.value?.chapter_count){markPosition(true);return}
  if(settings.scrollChapterBoundary==='stop'||target<0||target>=(book.value?.chapter_count||0))return
  wheelCrossDirection=delta
  void goTo(target,delta<0?-1:0).then(opened=>{if(!opened)wheelCrossDirection=0})
}
function readerKey(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||starting.value||curtainOpen.value)return
  if(removeNoteDialog.value?.open||finishDialog.value?.open)return
  if(event.key==='F9'&&immersive.value&&!event.ctrlKey&&!event.metaKey&&!event.altKey&&!event.shiftKey&&
      !document.querySelector('dialog[open],[aria-modal=true],:popover-open')&&
      !(event.target as Element)?.closest('input,textarea,select,[contenteditable=true],[role=textbox]')){
    event.preventDefault()
    if(!event.repeat)enlargeTemporarily()
    return
  }
  if((event.key==='F8'||event.altKey&&['ArrowUp','ArrowDown'].includes(event.key))
    &&immersive.value&&!modal.value&&!operationsOpen.value&&!curtainOpen.value&&!panelOpen.value&&!event.ctrlKey&&!event.metaKey
    &&!document.querySelector('dialog[open],[aria-modal=true],:popover-open')
    &&!(event.target as Element)?.closest('input,textarea,select,[contenteditable=true],[role=textbox]')){
    if(event.key==='F8'&&!event.altKey){
      event.preventDefault()
      if(!event.repeat)toggleGuide(event.shiftKey)
      return
    }
    if(ruler.value&&event.altKey&&!event.shiftKey&&['ArrowUp','ArrowDown'].includes(event.key)){
      // 选字时暂停移动，也要阻止 WebView 将同一按键解释为滚动正文。
      event.preventDefault()
      if(!selection.value&&!chapterLoading.value)ruler.value.nudge(event.key==='ArrowUp'?-1:1)
      return
    }
  }
  if(event.key==='Escape'&&(event.target as HTMLElement)?.matches('.book-side-input')){
    const field=left.value==='toc'?tocSearch:left.value==='bookmarks'?bookmarkQuery:noteQuery
    event.preventDefault()
    if(field.value)field.value=''
    else dismissPanel('left')
    return
  }
  if(modal.value==='annotation'&&event.key==='Escape'){event.preventDefault();cancelAnnotation();return}
  if(book.value&&!loading.value&&!modal.value&&!document.querySelector('[aria-modal="true"],:popover-open')&&!(event.target as HTMLElement)?.closest('textarea,[contenteditable=true],.book-reader-assistant')){
    if(event.altKey&&['ArrowLeft','ArrowRight'].includes(event.key)&&!(event.target as HTMLElement)?.closest('input,select,[role=combobox]')){
      event.preventDefault();if(!event.repeat)void revisit(event.key==='ArrowLeft');return
    }
    if(!isPdf.value&&event.key==='F3'&&!event.altKey&&!event.ctrlKey&&!event.metaKey){
      event.preventDefault()
      if(searchEdited.value||!results.value.length)openTextSearch()
      else if(!event.repeat)stepResult(event.shiftKey?-1:1)
      return
    }
    if(!isPdf.value&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'){
      event.preventDefault()
      openTextSearch()
      return
    }
  }
  if(operationsOpen.value&&event.key==='Escape'){operationsOpen.value=false;return}
  if(event.key==='Escape'&&(left.value||right.value)&&!event.defaultPrevented&&!modal.value&&!document.querySelector('[aria-modal="true"],:popover-open')){
    dismissDrawer();event.preventDefault();return
  }
  if(scroll.value?.closest('[inert]')||document.querySelector('[aria-modal="true"]'))return
  if(event.key==='Escape'&&!event.defaultPrevented&&!modal.value&&!document.querySelector(':popover-open')&&(readerOwnsFullscreen||fullscreenAction||document.fullscreenElement?.classList.contains('book-reader'))){
    event.preventDefault();void setReaderFullscreen(false).catch(e=>{error.value=fail(e)});return
  }
  if(!['ArrowUp','ArrowDown','PageUp','PageDown'].includes(event.key)||event.defaultPrevented||event.isComposing||event.ctrlKey||event.altKey||event.metaKey||event.shiftKey||isPdf.value||loading.value||chapterLoading.value||restoring||modal.value)return
  const target=event.target as Element|null,focused=document.activeElement
  if(target?.closest('input,textarea,select,button,[contenteditable="true"],[role="listbox"],[role="dialog"],.book-reader-sidebar,.book-reader-assistant,.book-operation-popover')||focused?.closest('.book-reader-sidebar,.book-reader-assistant,.book-operation-popover')||operationsOpen.value)return
  const host=scroll.value;if(!host||getComputedStyle(host).visibility==='hidden')return
  active();event.preventDefault()
  const delta=event.key==='ArrowUp'||event.key==='PageUp'?-1:1
  if(settings.mode==='page'){
    syncPageNavigation();const edge=delta<0?pageNavigation.atStart:pageNavigation.atEnd
    if(edge){inputBoundary(delta,!event.repeat&&keyBoundaryDirection===delta);keyBoundaryDirection=delta}else{keyBoundaryDirection=0;host.scrollBy({left:delta*pageWidth(host),behavior:'instant'})}
    return
  }
  const edge=delta<0?host.scrollTop<=1:host.scrollTop+host.clientHeight>=host.scrollHeight-2
  if(edge){inputBoundary(delta,!event.repeat&&keyBoundaryDirection===delta);keyBoundaryDirection=delta;return}
  keyBoundaryDirection=0
  const line=parseFloat(getComputedStyle(body.value||host).lineHeight)||readingSize.value*settings.lineHeight
  // 大字、小窗或底部排版面板打开时，翻动一屏也要留足接续被截行的空间。
  const pageStep=Math.min(host.clientHeight*.9,Math.max(host.clientHeight/2,host.clientHeight-line))
  const step=event.key.startsWith('Page')||settings.arrowStep==='page'?pageStep:settings.arrowStep==='half'?host.clientHeight*.5:line*settings.arrowLines
  host.scrollBy({top:delta*step,behavior:'instant'})
}
function readerPointer(event:PointerEvent){active();if(!(event.target as Element)?.closest('.book-operation-popover,.book-operations-trigger'))operationsOpen.value=false}
async function addBookmark(){
  if(!book.value||bookmarkUnavailable.value)return
  const pos=isPdf.value?page.value-1:chapter.value,offset=isPdf.value?0:captureOffset()
  // 滚动事件可能仍在等待下一帧。先从当前视口取图，再显示会改变正文高度的反馈条。
  const image=readImage()
  if(image){
    currentImage.value=image
    viewAnchor={offset:0,top:0,image}
    if(currentPosition.scroll!==image.scroll){currentPosition.scroll=image.scroll;positionRevision++}
  }else if(!chapterLength.value&&body.value?.querySelector('img')){
    notice.value='当前位置没有可定位的插图，请等待图片加载或移到可见的图片。'
    return
  }
  if(book.value.bookmarks.some(mark=>bookmarkAt(mark,pos,offset,image))){notice.value='当前位置已有书签。';return}
  bookmarkBusy.value=true
  try{
    const text=body.value?.textContent||''
    const start=Math.min(offset,Math.max(0,text.length-35))
    const excerpt=Array.from(text.slice(start,start+140).replace(/^[\udc00-\udfff]/,'').replace(/\s+/g,' ').trim()).slice(0,35).join('')
    const title=isPdf.value?'第 '+page.value+' 页':Array.from(chapterTitle.value).slice(0,145).join('')+(image?' · 第 '+(image.index+1)+' 图':excerpt?' · '+excerpt:'')
    const mark=await api<BookMark>(path()+'/bookmarks',{generation:props.generation,chapter:pos,...stableChapter(pos),offset,title,image_anchor:image,
      ...(online?{quote:passage(text,offset)?.after||''}:{})})
    if(!book.value.bookmarks.some(item=>item.id===mark.id))book.value.bookmarks.push(mark)
    if(!isPdf.value&&chapter.value===pos&&captureOffset()===offset)currentPosition.offset=offset
    notice.value='已添加书签。'
  }catch(e){error.value=fail(e)}finally{bookmarkBusy.value=false}
}
const bookmarkQuery=ref('')
const matchingBookmarks=computed(()=>{
  const term=normalize(bookmarkQuery.value)
  const rows=book.value?.bookmarks||[]
  if(!term)return rows
  return rows.filter(item=>normalize([item.title,item.quote,bookmarkSource(item),String(item.chapter+1)].join(' ')).includes(term))
})
function bookmarkSource(item:BookMark){
  const title=book.value?.chapters[item.chapter]?.title||'第 '+(item.chapter+1)+' 章'
  if(item.title===title||item.title.startsWith(title+' · '))return ''
  return title
}
const undoMark=ref<BookMark>(),annotationBusy=ref(false),annotationError=ref('')
const noteDraft=ref<BookSelection>(),noteId=ref(''),noteQuery=ref(''),removeNote=ref<BookAnnotation>()
const removeNoteDialog=ref<HTMLDialogElement>(),noteDialog=ref<HTMLDialogElement>()
const noteTerm=computed(()=>normalize(noteQuery.value))
const matchingNotes=computed(()=>book.value?.annotations.filter(item=>!noteTerm.value||
  normalize([item.quote,item.body,book.value?.chapters[item.chapter]?.title].join(' ')).includes(noteTerm.value))||[])
const matchingRelated=computed(()=>relatedNotes.value.filter(item=>!noteTerm.value||normalize(item.title).includes(noteTerm.value)))
let undoTimer:number,noteTimer:number,noteRequest=''
watch(notice,value=>{
  clearTimeout(noteTimer)
  if(value)noteTimer=window.setTimeout(()=>{notice.value=''},value.length<=12?2400:8000)
})
async function deleteBookmark(item:BookMark){
  if(bookmarkBusy.value)return
  bookmarkBusy.value=true
  try{
    await api(path()+'/bookmarks/'+encodeURIComponent(item.id)+'/delete',{generation:props.generation})
    if(book.value)book.value.bookmarks=book.value.bookmarks.filter(mark=>mark.id!==item.id)
    undoMark.value=item;clearTimeout(undoTimer)
    undoTimer=window.setTimeout(()=>{undoMark.value=undefined},10000)
  }catch(e){error.value=fail(e)}finally{bookmarkBusy.value=false}
}
async function restoreBookmark(){
  const item=undoMark.value
  if(!book.value||!item||bookmarkBusy.value)return
  clearTimeout(undoTimer)
  bookmarkBusy.value=true
  try{
    const {title,chapter,offset,image_anchor}=item
    if(!book.value.bookmarks.some(mark=>bookmarkAt(mark,chapter,offset,image_anchor))){
      const mark=await api<BookMark>(path()+'/bookmarks',{generation:props.generation,title,chapter,...stableChapter(chapter),offset,image_anchor,...(online?{quote:item.quote}:{})})
      book.value.bookmarks.push(mark)
    }
    undoMark.value=undefined;notice.value='已恢复书签。'
  }catch(e){error.value=fail(e)}finally{bookmarkBusy.value=false}
}
const confirmDiscardNote=ref(false)
const pendingNoteExit=ref<()=>void>()
let originalNoteBody=''
const reselecting=ref(false),canReselect=ref(false)
const existingQuote=computed(()=>{
  const picked=selection.value
  if(!picked)return
  return book.value?.annotations.find(item=>item.chapter===picked.chapter&&item.offset===picked.offset&&
    item.quote===picked.quote&&item.pdf_anchor?.occurrence===picked.pdf_anchor?.occurrence)
})
function annotationSource(item:BookSelection){
  return isPdf.value?'第 '+(item.chapter+1)+' 页':book.value?.chapters[item.chapter]?.title||'正文'
}
function showAnnotation(){
  modal.value='annotation'
  void nextTick(()=>{
    if(!noteDialog.value?.open)noteDialog.value?.showModal()
    noteDialog.value?.querySelector('textarea')?.focus({preventScroll:true})
  })
}
const extraCharacters=computed(()=>selection.value&&selection.value.quote.length>20000?
  Math.max(0,Array.from(selection.value.quote).length-20000):0)
function reselectQuote(){
  reselecting.value=true
  noteDialog.value?.close();modal.value=null
  clearSelection()
}
function returnToDraft(){
  reselecting.value=false
  notice.value=''
  showAnnotation()
}
function editNote(item?:BookAnnotation,quick=false){
  if(quick&&reselecting.value){returnToDraft();return}
  if(!item&&existingQuote.value){
    if(reselecting.value){notice.value='这段原文已有摘录，请重新选文或返回原心得。';return}
    item=existingQuote.value
  }
  const source=item||selection.value
  if(!source||annotationBusy.value)return
  if(item&&reselecting.value){returnToDraft();return}
  if(!item&&extraCharacters.value){
    notice.value='每次最多摘录 20,000 个字符。请减少 '+extraCharacters.value.toLocaleString()+' 个字符或分段摘录，仍可复制全文。'
    return
  }
  noteDraft.value={quote:source.quote,offset:source.offset,chapter:source.chapter,pdf_anchor:source.pdf_anchor}
  if(!reselecting.value){
    noteId.value=item?.id||'';annotationBody.value=item?.body||''
    originalNoteBody=annotationBody.value
  }
  reselecting.value=false;canReselect.value=false;confirmDiscardNote.value=false
  noteRequest=crypto.randomUUID();annotationError.value=''
  notice.value=''
  if(quick&&!item)void saveAnnotation(true)
  else showAnnotation()
}
function hasNoteChanges(){
  return annotationBody.value!==originalNoteBody||!!annotationError.value
}
function continueAnnotation(){
  pendingNoteExit.value=undefined
  confirmDiscardNote.value=false
  void nextTick(()=>noteDialog.value?.querySelector('textarea')?.focus())
}
function confirmNoteClose(exit?:()=>void){
  pendingNoteExit.value=exit
  confirmDiscardNote.value=true
  void nextTick(()=>noteDialog.value?.querySelector<HTMLButtonElement>('footer button')?.focus())
}
// 原生关闭请求必须在当前模态框内给出选择。页面级通知会被它盖住。
function guardNoteExit(exit:()=>void){
  if(reselecting.value)returnToDraft()
  if(modal.value!=='annotation'||!hasNoteChanges())return false
  if(!annotationBusy.value)confirmNoteClose(exit)
  return true
}
function cancelAnnotation(){
  if(annotationBusy.value)return
  if(confirmDiscardNote.value){continueAnnotation();return}
  if(hasNoteChanges())confirmNoteClose()
  else closeAnnotation()
}
function discardAnnotation(){
  const exit=pendingNoteExit.value
  closeAnnotation()
  exit?.()
}
function closeAnnotation(){
  noteDialog.value?.close();modal.value=null;noteDraft.value=undefined;annotationBody.value='';noteId.value=''
  pendingNoteExit.value=undefined;confirmDiscardNote.value=false;originalNoteBody='';annotationError.value=''
  void nextTick(positionSelectionToolbar)
}
async function saveAnnotation(quick=false){
  if(!book.value||!noteDraft.value||annotationBusy.value)return
  const originalSelection=selection.value
  annotationBusy.value=true;annotationError.value=''
  try{
    const data={generation:props.generation,body:annotationBody.value}
    const url=path()+'/annotations'
    const item=noteId.value
      ?await api<BookAnnotation>(url+'/'+encodeURIComponent(noteId.value)+'/edit',data)
      :await api<BookAnnotation>(url,{...data,...noteDraft.value,...stableChapter(noteDraft.value.chapter),request_id:noteRequest})
    const list=book.value.annotations,index=list.findIndex(row=>row.id===item.id)
    if(index<0)list.push(item)
    // 追更可能已在前方插章。当前阅读器仍使用打开时的目录，编辑笔记不改变它所属的章节。
    else list[index]=online?{...item,chapter:list[index].chapter}:item
    const exit=pendingNoteExit.value
    const cleared=originalNoteBody&&!item.body
    closeAnnotation()
    if(originalSelection===selection.value)clearSelection()
    notice.value=item.body?'摘录与心得已保存。':cleared?'已清除心得，保留原文摘录。':'已保存摘录。'
    if(exit)void nextTick(exit)
    if(quick&&!isPdf.value&&!panelOpen.value)scroll.value?.focus({preventScroll:true})
  }catch(e){
    annotationError.value=fail(e)
    canReselect.value=!noteId.value&&e instanceof ApiError&&e.status===422
    if(pendingNoteExit.value)continueAnnotation()
    if(quick)showAnnotation()
  }finally{annotationBusy.value=false}
}
async function rememberQuote(id:string,location:PdfLocation){
  const detail=book.value
  if(!detail||!isPdf.value||annotationBusy.value)return
  annotationBusy.value=true
  try{
    const saved=await api<BookAnnotation>(path()+'/annotations/'+encodeURIComponent(id)+'/edit',
      {generation:props.generation,...location})
    const index=detail.annotations.findIndex(item=>item.id===id)
    if(index>=0)detail.annotations[index]=saved
    notice.value='已记住摘录位置。'
  }catch{
    error.value='未能确认摘录位置是否已保存。请重新打开书籍核对，笔记正文不受影响。'
  }finally{annotationBusy.value=false}
}
function requestDeleteNote(item:BookAnnotation){
  removeNote.value=item;annotationError.value='';removeNoteDialog.value?.showModal()
}
async function deleteAnnotation(){
  const item=removeNote.value
  if(!item||annotationBusy.value)return
  annotationBusy.value=true;annotationError.value=''
  try{
    await api(path()+'/annotations/'+encodeURIComponent(item.id)+'/delete',{generation:props.generation})
    if(book.value)book.value.annotations=book.value.annotations.filter(row=>row.id!==item.id)
    removeNoteDialog.value?.close();removeNote.value=undefined
  }catch(e){annotationError.value=fail(e)}finally{annotationBusy.value=false}
}
async function exportNotes(){
  const current=book.value
  if(!current?.annotations.length)return
  notice.value=''
  const escaped=(s:string)=>s.replace(/([\\\x60*_[\]<>#!|])/g,'\\$1')
  const body=['# '+escaped(current.title)+' · 阅读摘录',...current.annotations.map(item=>{
    const source=isPdf.value?'第 '+(item.chapter+1)+' 页':(current.chapters[item.chapter]?.title||'正文')+' · 第 '+(item.offset+1)+' 字符'
    return ['## '+escaped(source),'> '+escaped(item.quote).replace(/\n/g,'\n> '),escaped(item.body)].filter(Boolean).join('\n\n')
  })].join('\n\n')
  const filename=current.title.replace(/[<>:"/\\|?*\u0000-\u001f]/g,'_').slice(0,90)+'-阅读摘录.md'
  try{
    if(window.__TAURI__){
      const saved=await native<string|null>('save_markdown_export',{filename,body})
      notice.value=saved?'本书摘录已保存为「'+saved.split(/[\\/]/).pop()+'」。':'已取消导出。'
      return
    }else{
      const url=URL.createObjectURL(new Blob([body],{type:'text/markdown;charset=utf-8'})),link=document.createElement('a')
      link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
    }
    notice.value='已发起本书摘录下载，请在浏览器中查看。'
  }catch(e){error.value=fail(e)}
}
function resultParts({quote,offset}:{quote:string;offset:number}){
  // 本地与离线检索均最多截取命中前 32 个 Unicode 码点。正文 offset 和切片索引则为 UTF-16。
  const chars=Array.from(quote),index=Math.min(offset,chars.slice(0,32).join('').length)
  // 后端按 Unicode 不区分大小写检索。回到正文时校验命中处的实际字符，避免二次大小写转换改掉字形或长度。
  const hit=Array.from(quote.slice(index)).slice(0,Array.from(searched.value).length).join('')
  return [quote.slice(0,index),hit,quote.slice(index+hit.length)]
}
const searchLocked=computed(()=>searchBusy.value||chapterLoading.value||moving.value)
function searchHere(current:boolean){
  if(inChapter.value===current||searchLocked.value)return
  inChapter.value=current
  leftPane.value?.querySelector<HTMLInputElement>('.book-search-form input')?.focus()
  if(search.value.trim())void doSearch()
}
function matchesInChapter(text:string,query:string,index:number){
  // 使用正文原始 UTF-16 位置，截取前后文时按码点计数，不拆开扩展汉字。
  const literal=query.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')
  const found:typeof results.value=[]
  for(const hit of text.matchAll(new RegExp(literal,'giu'))){
    const offset=hit.index!,end=offset+hit[0].length
    const before=Array.from(text.slice(Math.max(0,offset-64),offset)).slice(-32).join('')
    const after=Array.from(text.slice(end,end+96)).slice(0,48).join('')
    found.push({chapter:index,offset,quote:before+hit[0]+after})
    if(found.length===100)break
  }
  return found
}
async function doSearch(){
  if(!search.value.trim()||searchLocked.value)return
  clearTimeout(highlightTimer);highlights?.delete('book-location')
  searched.value=search.value.trim()
  searchedChapter.value=inChapter.value?chapter.value:undefined
  activeResult.value=-1
  searchBusy.value=true;searchFinished.value=false;searchId.value='';searchProgress.value={completed:0,total:0};searchSkipped.value=[];results.value=[];error.value=''
  try{
    if(inChapter.value){
      results.value=matchesInChapter(content.value?.text||'',searched.value,chapter.value)
      searchFinished.value=true
      return
    }
    if(online){
      const {items}=await api<{items:{chapter_id:string;offset:number;quote:string}[]}>(path()+'/search?q='+encodeURIComponent(searched.value))
      const indices=new Map(book.value?.chapters.map(item=>[item.id,item.index]))
      results.value=items.flatMap(item=>{
        const index=indices.get(item.chapter_id)
        return index===undefined?[]:[{chapter:index,offset:item.offset,quote:item.quote}]
      })
      searchFinished.value=true
      return
    }
    const started=await api<{id:string}>(path()+'/search/start',{generation:props.generation,query:searched.value})
    searchId.value=started.id
    if(disposed){await cancelSearch();return}
    // 短书通常在首次查询后立即完成，长书逐步恢复原有查询间隔。
    let interval=80
    while(!disposed&&searchId.value===started.id){
      const result=await api<{status:string;items:typeof results.value;completed:number;total:number;error:string;skipped?:string[]}>(path()+'/search/'+encodeURIComponent(started.id))
      results.value=result.items;searchSkipped.value=result.skipped||[];searchProgress.value={completed:result.completed,total:result.total}
      if(['done','paused','failed'].includes(result.status)){searchFinished.value=true;if(result.status==='failed')error.value=result.error||'搜索未完成。';if(result.status==='paused')notice.value='搜索已取消，已找到的结果保留。';break}
      await new Promise(resolve=>setTimeout(resolve,interval))
      interval=Math.min(700,interval*3)
    }
  }catch(e){error.value=fail(e)}finally{searchBusy.value=false}
}
async function cancelSearch(){if(!searchId.value||searchCancelling.value)return;searchCancelling.value=true;try{await api(path()+'/search/'+encodeURIComponent(searchId.value)+'/cancel',{generation:props.generation})}finally{searchCancelling.value=false}}
async function requestCancelSearch(){try{await cancelSearch()}catch(e){error.value=fail(e)}}
async function importFont(){if(fontBusy.value||scopeBusy.value)return;try{const path=await native<string|null>('pick_font_file');if(!path)return;fontBusy.value=true;const font=await api<BookFont>('/books/fonts',{generation:props.generation,path});await loadFont(font);fontList.value=(await api<{items:BookFont[]}>('/books/fonts')).items;fontPreview.value=font;modal.value='font-preview';await nextTick();fontDialog.value?.showModal();fontPreviewInput.value?.focus()}catch(e){error.value=fail(e)}finally{fontBusy.value=false}}
function applyPreviewFont(){if(scopeBusy.value||!fontPreview.value||!fontFamilies[fontPreview.value.id])return;cancelPendingFontChoice();settings.font=fontPreview.value.id;fontDialog.value?.close();modal.value=null;fontPreview.value=null;notice.value='已应用所选阅读字体。';void nextTick(()=>fontImportButton.value?.focus())}
function cancelPreviewFont(){fontDialog.value?.close();modal.value=null;fontPreview.value=null;void nextTick(()=>fontImportButton.value?.focus())}
async function fontChanged(event:Event){
  if(scopeBusy.value)return
  const control=event.target as HTMLSelectElement,requested=control.value,version=cancelPendingFontChoice()
  if(requested==='default'||localFonts.value.some(font=>font.value===requested)){settings.font=requested;return}
  const font=fontList.value.find(item=>item.id===requested)
  if(!font){control.value=settings.font;error.value='所选字体不可用，已保留之前的字体。';return}
  pendingFontChoice.value=requested
  try{
    await loadFont(font)
    if(!disposed&&version===fontChoiceVersion)settings.font=requested
  }catch{
    if(!disposed&&version===fontChoiceVersion)error.value='字体无法加载，已保留之前的字体。'
  }finally{if(version===fontChoiceVersion)pendingFontChoice.value=null}
}
async function saveSettings(){
  clearTimeout(settingsTimer)
  if(settingsWriting)await settingsWriting
  if(!pendingSettings.size)return
  if(!settingsWriting){
    settingsWriting=(async()=>{
      while(pendingSettings.size){
        const [book_id,value]=pendingSettings.entries().next().value!
        await api('/books/settings',{generation:props.generation,book_id,settings:value})
        if(pendingSettings.get(book_id)===value)pendingSettings.delete(book_id)
      }
    })().finally(()=>{settingsWriting=null})
  }
  await settingsWriting
}
function changedSettings(){
  if(loading.value||scopeBusy.value)return
  const anchor=layoutAnchor(),v=++settingsVersion;clearTimeout(settingsTimer)
  if(!isPdf.value)void nextTick(()=>restoreAnchor(anchor))
  rawSettings.value={...settings}
  if(scope.value==='book')bookStyle.value=rawSettings.value
  pendingSettings.set(scope.value==='book'?props.bookId:null,{...settings})
  settingsTimer=setTimeout(async()=>{try{await saveSettings()}catch(e){if(v===settingsVersion)error.value=fail(e)}},600)
}
async function switchScope(value:'global'|'book',replace?:Partial<ReaderSettings>){
  if(scopeBusy.value||scope.value===value&&!replace)return
  if(moving.value||chapterLoading.value){notice.value='正在切换章节，请稍后再调整排版。';return}
  const previous=scope.value,anchor=layoutAnchor()
  cancelPendingFontChoice();scopeBusy.value=true
  try{
    await saveSettings()
    const saved=replace?await api<SettingsResponse>('/books/settings',{
      generation:props.generation,book_id:value==='book'?props.bookId:null,settings:replace
    }):undefined
    scope.value=value
    await loadSettings(saved);await nextTick();restoreAnchor(anchor)
    if(replace)notice.value=value==='book'&&!hasBookStyle.value?'本书已恢复跟随全局设置。':'已恢复之前的排版。'
  }catch(e){scope.value=previous;restoreAnchor(anchor);error.value=fail(e)}finally{scopeBusy.value=false}
}
function restoreStyle(){
  const initial=previousStyles.value[scope.value]
  if(initial&&canRestoreStyle.value)void switchScope(scope.value,initial)
}
async function applyLayout(layout:ReaderSettings){
  if(scopeBusy.value)return
  const version=cancelPendingFontChoice()
  const font=fontList.value.find(f=>f.id===layout.font)
  try{
    if(font)await loadFont(font)
    if(disposed||scopeBusy.value||version!==fontChoiceVersion)return
    if(layout.font!=='default'&&!font&&!localFonts.value.some(f=>f.value===layout.font))throw new Error()
    Object.assign(settings,layout)
  }catch{if(!disposed&&version===fontChoiceVersion)error.value='此排版使用的字体不可用，请重新选择字体。'}
}
function resetSettings(){if(scopeBusy.value)return;cancelPendingFontChoice();Object.assign(settings,defaultReaderSettings)}
watch(()=>[settings.mode,settings.chapterBoundary,settings.scrollChapterBoundary],()=>{boundaryDirection=0;keyBoundaryDirection=0;wheelCrossDirection=0;lastWheelAt=0})
// 有本书专属排版时，全局调整仅在设置面板中预览。关闭、Esc 和切换工具走同一路径。
async function endStylePreview(){
  const anchor=layoutAnchor(),global=rawSettings.value
  cancelPendingFontChoice();scopeBusy.value=true
  scope.value='book'
  try{
    // 与后端相同，全局值作底，本书仅覆盖确实存在的字段。关闭时不再等待第二次读库。
    await loadSettings({global_settings:global,book_settings:bookStyle.value,settings:{...global,...bookStyle.value}})
    await nextTick();if(!disposed)restoreAnchor(anchor)
  }finally{scopeBusy.value=false}
  if(!disposed)void saveSettings().catch(e=>{if(!disposed)error.value='全局排版尚未保存，已恢复本书显示。'+fail(e)})
}
let previewEnded=false
watch([right,operationsOpen,scopeBusy,chapterLoading,moving],([side,ops,busy,opening,turning],[old,oldOps])=>{
  if(side==='settings'||ops){previewEnded=false;return}
  if(old==='settings'||oldOps)previewEnded=true
  if(!previewEnded||busy||opening||turning||disposed)return
  previewEnded=false
  if(scope.value==='global'&&hasBookStyle.value)void endStylePreview()
})
watch(settings,changedSettings,{deep:true})
watch(scroll,element=>{
  resizeObserver?.disconnect();lastWidth=0;lastHeight=0
  if(!element||typeof ResizeObserver==='undefined')return
  resizeObserver=new ResizeObserver(()=>{
    // 排版预览会缩窄读区，侧栏决策始终使用未缩窄的窗口宽度，避免来回触发重排。
    const width=element.offsetWidth,height=element.offsetHeight
    const preview=panelLayout.value.preview
    readerWidth.value=readingSurface.value?.parentElement?.clientWidth||width
    if(preview!==panelLayout.value.preview)return
    if((!lastWidth&&settings.mode==='page'||lastWidth&&lastHeight&&(width!==lastWidth||height!==lastHeight))&&!loading.value&&!chapterLoading.value){
      const anchor=layoutAnchor()
      void nextTick(()=>restoreAnchor(anchor))
    }
    lastWidth=width;lastHeight=height
  })
  resizeObserver.observe(element,{box:'border-box'})
})
watch(curtainOpen,hidden=>{
  lastTick=Date.now()
  if(!hidden)lastActivity=lastTick
},{flush:'sync'})
watch([canReadChapter,titleOnly],()=>{lastTick=Date.now()},{flush:'sync'})
let activeRemainderMs=0
function activityTick(){
  if(readerExtras.clock)clockTime.value=new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})
  const now=Date.now()
  if(!quiet&&!reviewing.value&&!starting.value&&!curtainOpen.value&&!unconfirmed.value&&positionReady&&canReadChapter.value&&!titleOnly.value&&!loading.value&&!chapterLoading.value&&(!isPdf.value||pdfReadable.value)&&document.visibilityState==='visible'&&document.hasFocus()&&now-lastActivity<60000){
    activeRemainderMs+=Math.max(0,Math.min(10000,now-lastTick))
    const elapsed=Math.floor(activeRemainderMs/1000)
    activeRemainderMs-=elapsed*1000;pendingSeconds+=elapsed;sessionSeconds.value+=elapsed
    const end=Math.floor((now-activeRemainderMs)/1000)
    for(let i=elapsed;i>0;i--)activeSeconds.push(end-i)
  }
  lastTick=now
  if(positionReady&&pendingSeconds>=30){positionRevision++;void flush(false).catch(e=>{error.value=fail(e)})}
}
onMounted(()=>{
  void load();activityTimer=setInterval(activityTick,1000)
  window.addEventListener('pointerdown',readerPointer);window.addEventListener('keydown',readerKey);window.addEventListener('wheel',active,{passive:true});window.addEventListener('resize',windowResized)
  document.addEventListener('fullscreenchange',fullscreenChanged)
  window.addEventListener('wheel',watchReadingInput,{passive:true,capture:true});window.addEventListener('keydown',watchReadingInput,true)
  window.addEventListener('blur',resetReadingSample);window.addEventListener('pointerdown',resetReadingSample)
})
onBeforeUnmount(()=>{
  if(desktopWindow&&(readerOwnsFullscreen||fullscreenAction))void setReaderFullscreen(false).catch(e=>console.error(fail(e)))
  cancelAnimationFrame(mediaFrame)
  clearTimeout(highlightTimer);clearTimeout(undoTimer);clearTimeout(noteTimer)
  highlights?.delete('book-location');highlights?.delete('book-notes');highlights?.delete('book-selection')
  document.removeEventListener('fullscreenchange',fullscreenChanged)
  window.removeEventListener('wheel',watchReadingInput,true);window.removeEventListener('keydown',watchReadingInput,true)
  window.removeEventListener('blur',resetReadingSample);window.removeEventListener('pointerdown',resetReadingSample)
})
onBeforeUnmount(()=>{disposed=true;openSequence++;resizeObserver?.disconnect();clearTimeout(saveTimer);clearTimeout(settingsTimer);clearInterval(activityTimer);window.removeEventListener('pointerdown',readerPointer);window.removeEventListener('keydown',readerKey);window.removeEventListener('wheel',active);window.removeEventListener('resize',windowResized);if(positionRevision!==savedRevision||pendingSeconds||pendingSettings||pendingWrite)void flush(false).catch(()=>{})})
defineExpose({flush,jump,guardNoteExit})
</script>

<template>
<section class="book-reader" :aria-busy="starting" :inert="starting" :class="[{'folio-notes':notesRight,'notes-quiet':notesRight&&!moreNotes,'book-immersive':immersive,'compact-reading-tools':reviewing&&!quiet||offerFinish||reserveFinish,'reader-preview':panelLayout.preview&&right==='settings','reader-assistant-preview':panelLayout.preview&&right==='assistant','reader-note-preview':panelLayout.preview&&notesRight,'reader-night':immersive&&palette.dark,'reader-day':immersive&&!palette.dark,'reader-pdf':isPdf,'tools-open':toolsOpen,'panel-open':panelOpen,'drawer-open':drawerOpen,'reader-flat-paper':!settings.paperShadow,'reader-dimmed':settings.brightness<100},'reader-theme-'+settings.theme]" :style="{...(isPdf?{}:{...themeStyle,...panelStyle}),'--reader-width':settings.width+'px','--top-tools-height':topToolsHeight+'px','--bottom-tools-height':bottomToolsHeight+'px'}" @mouseup="selectionChanged" @pointerenter="trackToolEdge" @pointermove="trackToolEdge" @pointerleave="pointerAtTools=false" @keydown.capture="revealKeyboardTools">
  <header ref="topTools" :inert="!toolsOpen" :aria-hidden="!toolsOpen||undefined" class="book-reader-toolbar" data-tauri-drag-region>
    <div class="book-reader-identity">
      <button class="book-tool" :data-tooltip="isPdf?(backLabel||'返回书架'):undefined" :title="isPdf?undefined:backLabel||'返回书架'" :aria-label="backLabel||'返回书架'" @click="goBack"><ArrowLeft/><span>{{backLabel||'返回书架'}}</span></button>
      <span v-if="reviewing" class="quiet-label" title="正在回顾，退出后保留回顾前的进度">回顾</span>
      <button v-if="reviewing&&!quiet" class="book-tool review-continue" aria-label="从此处续读" title="从当前画面开始更新阅读进度" :disabled="resumeBlocked" @click="continueHere"><span>从此处</span>续读</button>
      <span v-if="isPdf&&briefNotice" class="reader-brief-feedback" role="status">{{notice}}</span>
      <span v-if="quiet&&!reviewing" class="quiet-label" title="本次阅读不更新进度、时长与阅读记录">无痕</span>
      <template v-if="immersive">
        <span class="book-toolbar-separator" aria-hidden="true"/>
        <strong class="book-toolbar-title" v-reader-title="online&&book?.source_name?book.title+' · '+book.source_name:book?.title">{{book?.title?.startsWith('《')?book.title:'《'+book?.title+'》'}}<template v-if="online"> · {{book?.source_name}}</template></strong>
        <span v-if="shownTitle&&shownTitle!==book?.title" class="book-toolbar-chapter" v-reader-title="shownTitle">{{shownTitle}}</span>
        <button v-if="online&&book&&!loading" :disabled="switchingSource||moving||chapterLoading" class="book-tool" title="换源 · 保留当前阅读位置" aria-label="换源" @click="requestSourceChange"><ArrowLeftRight/></button>
        <button v-if="online&&book?.allow_download&&book.source_enabled&&!currentChapter?.missing&&!currentChapter?.downloaded" :disabled="addingChapter||chapterLoading" class="book-tool" title="下载当前章节" aria-label="下载当前章节" @click="downloadCurrent"><Download/></button>
        <button class="book-tool" :class="{active:currentBookmark}" :disabled="bookmarkUnavailable" :title="currentBookmark?'当前位置已有书签':'添加当前位置书签'" :aria-label="currentBookmark?'当前位置已有书签':'添加当前位置书签'" :aria-pressed="!!currentBookmark" @click="addBookmark"><component :is="currentBookmark?BookmarkCheck:BookmarkPlus"/></button>
        <button class="book-tool" :title="fullscreen?'退出全屏':'全屏阅读'" :aria-label="fullscreen?'退出全屏':'全屏阅读'" :aria-pressed="fullscreen" @click="toggleFullscreen"><component :is="fullscreen?Minimize:Maximize"/></button>
        <div v-if="!quiet&&!reviewing" class="book-reading-time" :title="book?.title"><span v-if="readerExtras.clock">{{clockTime}}</span><span v-else>本次阅读 {{Math.floor(sessionSeconds/60)}} 分钟</span><span title="根据本次持续阅读的速度估算">本章剩余 {{remainingTime}}</span></div>
      </template>
      <template v-else><span class="book-toolbar-separator"></span><strong v-reader-title="book?.title">{{book?.title||(conflict?'核对阅读位置':'阅读书籍')}}</strong><span class="books-muted">{{book?.author}}</span></template>
    </div>
    <nav v-if="book&&!loading&&(previousPlaces.length||nextPlaces.length)" class="book-reader-tools book-travel" aria-label="查阅历史">
      <button v-if="previousPlaces.length" class="book-tool" :title="backTitle" :aria-label="backText" :disabled="moving||chapterLoading" @click="revisit()"><CornerUpLeft/><span>{{backText}}</span></button>
      <button v-if="nextPlaces.length" class="book-tool" title="前进（Alt + →）" aria-label="前进" :disabled="moving" @click="revisit(false)"><ChevronRight/></button>
    </nav>
    <div v-if="isPdf" ref="pdfToolTarget" class="book-pdf-dock"/>
    <nav v-if="book&&!loading" class="book-reader-tools book-quick-nav" aria-label="书籍工具">
      <button v-if="isPdf" class="book-tool" :class="{active:currentBookmark}" :disabled="bookmarkUnavailable" :title="currentBookmark?'当前位置已有书签':'添加当前位置书签'" :aria-label="currentBookmark?'当前位置已有书签':'添加当前位置书签'" :aria-pressed="!!currentBookmark" @click="addBookmark"><component :is="currentBookmark?BookmarkCheck:BookmarkPlus"/></button>
      <button v-if="offerFinish&&toolsOpen" class="book-tool active book-finish-trigger" title="已到末尾，标为已读" aria-label="标为已读" @click="finishDialog?.showModal()"><Check/>标为已读</button>
      <button v-for="tab in quickTabs" :key="tab.key" class="book-tool" :class="{active:showLeft&&left===tab.key}" :aria-expanded="showLeft&&left===tab.key"
        :aria-label="tab.label" :title="tab.key==='search'?(online?'搜索已下载章节':'全书搜索'):tab.label" @click="setLeft(tab.key)">
        <component :is="tab.icon"/><span v-if="tab.key!=='sessions'">{{tab.key==='notes'?'笔记':tab.label}}</span>
      </button>
    </nav>
    <div class="book-reader-tools book-window-tools">
      <template v-if="book&&!loading">
        <button v-if="!isPdf" class="book-tool guide-control" :class="{selected:guideMode!=='off'}" :aria-pressed="guideMode!=='off'"
          aria-label="阅读尺" aria-keyshortcuts="F8" title="阅读尺　F8 开关，Alt + ↑ ↓ 移动" @click="toggleGuide()"><Ruler/><span>阅读尺</span></button>
        <button v-if="!isPdf&&guideMode!=='off'" class="book-tool guide-control" :class="{selected:guideMode==='fixed'}" :aria-pressed="guideMode==='fixed'"
          aria-label="固定阅读尺" aria-keyshortcuts="Shift+F8" :title="(guideMode==='fixed'?'跟随鼠标':'固定阅读尺高度')+'　Shift + F8'" @click="toggleGuide(true)"><Pin/></button>
        <button v-if="!isPdf" class="book-tool book-operations-trigger" :class="{selected:operationsOpen}" :aria-expanded="operationsOpen" aria-label="阅读操作" title="阅读操作" @click="operationsOpen=!operationsOpen"><MousePointer2/></button>
        <button v-if="!isPdf" class="book-tool" :class="{selected:right==='settings'}" :aria-expanded="right==='settings'" aria-label="排版" title="阅读选项 · 排版" @click="setRight('settings')"><CaseSensitive/><span>排版</span></button>
        <button v-if="!online" class="book-tool" :class="{selected:right==='assistant'}" :aria-expanded="right==='assistant'" aria-label="阅读助手" title="阅读助手" @click="setRight('assistant')"><MessageCircle/><span>阅读助手</span></button>
      </template>
      <div v-if="isPdf" ref="pdfViewTarget" class="book-pdf-view"/>
      <slot name="window-controls"/>
    </div>
  </header>
  <ReaderMarginTools v-if="immersive&&!toolsOpen&&book" :online="online" :reviewing="reviewing" :back-label="backLabel||'返回书架'" :title="book.title" :marked="!!currentBookmark"
    :guide-mode="guideMode" @guide="toggleGuide"
    :can-return="!!previousPlaces.length" :return-label="searchOrigin?'回到查找前':backText" :return-title="searchOrigin?searchBackTitle:backTitle" :busy="moving||chapterLoading"
    @back="goBack" @return="searchOrigin?returnFromSearch():revisit()" @browse="setLeft" @settings="setRight('settings')" @tools="showReadingTools"/>
  <dialog ref="finishDialog" class="book-finish-dialog" aria-label="确认读完" @cancel.prevent="dismissFinish" @keydown.stop>
    <h2>读完这本书了吗？</h2>
    <p>确认后将《{{book?.title}}》标为已读，保留阅读记录和笔记。</p>
    <label v-if="finishedGroup"><input v-model="joinFinished" type="checkbox" :disabled="finishing">同时加入「已读完」分组</label>
    <p v-if="finishError" role="alert">{{finishError}}</p>
    <footer><button :disabled="finishing" @click="dismissFinish">暂不标记</button><button class="primary" :disabled="finishing||!offerFinish" @click="finishBook">{{finishing?'正在保存…':'确认读完'}}</button></footer>
  </dialog>
  <div v-if="conflict&&book" class="books-alert" role="alert">
    <span>另有已保存的阅读进度。本次待确认位置已留在本机，核对后再继续阅读。</span>
    <button @click="reviewConflict">核对阅读位置</button>
  </div>
  <div v-if="(error||roundAlert)&&(content||loading||!book||isPdf||chapterLoading)" class="books-alert" role="alert"><span>{{error||roundAlert}}</span><button v-if="content&&failedNavigation?.message===error" :disabled="chapterLoading" @click="goTo(failedNavigation.index,failedNavigation.offset,failedNavigation.fraction,failedNavigation.place)">重试切章</button><button class="book-feedback-close" aria-label="关闭错误提示" title="关闭提示" @click="error?error='':roundAlert=''"><X/></button></div>
  <div v-else-if="roundSaveError&&!conflict" class="books-alert" role="alert">
    <span>重读前的位置已保留。新进度未能确认。{{roundSaveError}}</span>
    <button :disabled="saving||starting" @click="retryRoundSave">{{saving?'正在保存…':'重试保存进度'}}</button>
    <button class="book-feedback-close" aria-label="关闭错误提示" title="关闭提示" @click="roundSaveError=''"><X/></button>
  </div>
  <div v-if="reselecting" class="book-reader-notice" role="status">心得已保留，重新选取原文后点击“用这段原文”。<button @click="returnToDraft">返回原心得</button></div>
  <div v-if="undoMark" class="book-reader-notice" role="status"><span>已移除书签</span><button :disabled="bookmarkBusy" @click="restoreBookmark">撤销</button><button class="book-feedback-close" aria-label="关闭撤销提示" :disabled="bookmarkBusy" @click="undoMark=undefined"><X/></button></div>
  <div v-if="unconfirmed" class="book-reader-notice book-status-float" role="status">
    <span>原文有变化，无法确认上次位置。原进度已保留。</span>
    <button @click="adoptPosition">从这里继续</button>
  </div>
  <div v-else-if="starting&&!loading" class="book-reader-notice book-status-float" role="status">正在核对阅读位置…</div>
  <div v-else-if="notice&&(!briefNotice||!toolsOpen)" :class="{'book-brief-status':briefNotice}" class="book-reader-notice book-status-float" role="status"><span>{{notice}}</span><button v-if="!briefNotice" class="book-feedback-close" aria-label="关闭提示" title="关闭提示" @click="notice=''"><X/></button></div>
  <div v-if="loading" class="books-empty book-reader-loading" role="status">正在打开书籍…</div>
  <div v-else-if="conflict&&!book" class="books-empty reading-choice" role="region" aria-label="核对阅读位置">
    <strong>从哪里继续阅读？</strong>
    <span>书库已保存 · {{describePosition(conflict.current,conflict.pdf)}}</span>
    <span>本机待恢复 · {{describePosition(conflict.pending,conflict.pdf)}} · 未计入 {{conflict.pending.duration_seconds+conflict.remaining}} 秒</span>
    <span class="books-muted">继续已保存位置会放弃这条本机记录。使用待恢复位置会更新书库并补记时长。也可先{{backLabel||'返回书架'}}，稍后核对。</span>
    <div class="books-empty-actions">
      <button class="primary" @click="load('saved')">继续已保存位置</button>
      <button @click="load('pending')">使用待恢复位置</button>
    </div>
  </div>
  <div v-else-if="!book" class="books-empty"><strong>暂时无法打开书籍</strong><button @click="load()">重新打开</button></div>
  <main v-else-if="book" class="book-reader-main">
    <div v-if="drawerOpen" class="book-drawer-shade" aria-hidden="true" @click="dismissBackdrop"></div>
    <aside v-if="showLeft" ref="leftPane" class="book-reader-sidebar book-reader-left" :class="{'book-notes-right':notesRight}" tabindex="-1" aria-label="书籍导航">
      <header class="book-nav-summary" :class="{'book-nav-compact':left!=='toc'}">
        <strong v-if="left==='search'" class="book-nav-caption">{{online?'搜索离线正文':'书中搜索'}}</strong>
        <template v-else-if="left==='toc'">
          <Cover class="book-nav-cover" :book="book"/>
          <div class="book-nav-identity">
            <strong :title="book.title">{{book.title}}</strong><span v-if="book.author" :title="book.author">{{book.author}}</span>
            <small :title="book.source_name"><template v-if="online">{{book.source_name}} · </template>已读 {{Math.floor(book.duration_seconds/60)}} 分钟</small>
          </div>
        </template>
        <strong v-else class="book-nav-caption clip" :title="book.title">{{notesRight?'读书笔记':book.title}}</strong>
        <button v-if="notesRight" class="book-nav-search" aria-label="展开笔记工具" :title="moreNotes?'收起更多操作':'搜索与导出笔记、显示全部阅读工具'" :aria-expanded="moreNotes" @click="moreNotes=!moreNotes"><Ellipsis/></button>
        <button v-if="!isPdf&&left!=='search'&&!notesRight" class="book-nav-search" :aria-label="online?'搜索离线正文':'全书搜索'" :title="online?'搜索离线正文':'全书搜索'" @click="openTextSearch"><Search/></button>
        <button class="book-nav-close" aria-label="收起书籍导航" title="收起" @click="dismissPanel('left')"><X/></button>
      </header>
      <nav v-if="left!=='search'&&!notesRight" class="book-nav-tabs" aria-label="书籍导航栏目">
        <button v-for="tab in navigationTabs" :key="tab.key" :aria-pressed="left===tab.key" @click="tab.key==='toc'?openCurrentChapter():left!==tab.key&&setLeft(tab.key)">{{tab.label}}</button>
      </nav>
      <template v-if="left==='toc'">
        <input v-model="tocSearch" class="book-side-input" type="search" :placeholder="isPdf?'搜索目录':'搜索章节'" aria-label="搜索章节" @keydown.enter="findChapter" @keydown.down="findChapter">
        <div ref="tocList" class="book-side-list book-chapter-list" aria-label="章节列表" @keydown.up="findChapter" @keydown.down="findChapter">
          <template v-for="(item,index) in filteredChapters" :key="isPdf||book.navigation?.length?index:item.index">
          <button v-if="!isPdf&&!tocSearch&&volumes.get(item.index)===item.index" class="reader-volume" :aria-expanded="!collapsedVolumes.has(item.index)" @click="foldVolume(item.index)">{{collapsedVolumes.has(item.index)?'展开':'收起'}}本卷</button>
          <button :class="{active:item===activeEntry}" :aria-current="item===activeEntry?'location':undefined" @click="jumpFromSidebar(item.index,0,'',item.fragment)">
            <span :style="item.depth?{paddingLeft:Math.min(item.depth,4)*12+'px'}:undefined" :title="book.chapters[item.index]?.error">{{item.title}}</span>
            <small><Bookmark v-if="markedChapters.has(item.index)" aria-label="有书签"/>{{book.chapters[item.index]?.error?'无法读取':online&&book.chapters[item.index]?.downloaded?'离线':item===activeEntry?'在读':item.index+1}}</small>
          </button>
          </template>
          <div v-if="archivedChapters.length" class="book-side-heading">历史章节 · 不计入进度</div>
          <button v-for="item in archivedChapters" :key="item.id" :disabled="!item.downloaded" :aria-current="item.index===chapter?'location':undefined" @click="jumpFromSidebar(item.index)">
            <span>{{item.title}}</span><small>{{item.downloaded?'离线可读':item.damaged?'缓存损坏':'无缓存'}}</small>
          </button>
          <div v-if="!filteredChapters.length&&!archivedChapters.length" class="book-side-empty">没有匹配的条目。<button v-if="tocSearch" @click="tocSearch=''">清除搜索</button></div>
        </div>
      </template>
      <template v-else-if="left==='bookmarks'">
        <input v-if="book.bookmarks.length" v-model="bookmarkQuery" type="search" class="book-side-input" aria-label="搜索书签"
          :placeholder="isPdf?'按页码或书签名搜索':'按章节、书签名或原文搜索'">
        <button class="book-side-add bookmark-add" :disabled="bookmarkUnavailable" @click="addBookmark">＋ 添加当前位置</button>
        <div v-if="!book.bookmarks.length" class="book-side-empty">还没有书签。添加当前位置，稍后可以直接回到这里。</div>
        <div v-else class="book-side-list">
          <div v-if="!matchingBookmarks.length" class="book-side-empty">没有匹配的书签。<button @click="bookmarkQuery=''">清空查找</button></div>
          <div v-for="item in matchingBookmarks" :key="item.id" class="book-side-entry">
            <button title="回到原文，不改进度" @click="jumpFromSidebar(item.chapter,item.offset,item)">
              {{item.title}}
              <small v-if="!isPdf&&!item.image_anchor&&bookmarkSource(item)" class="book-mark-position">{{bookmarkSource(item)}}</small>
            </button>
            <button title="删除书签" aria-label="删除书签" :disabled="bookmarkBusy" @click="deleteBookmark(item)"><X/></button>
          </div>
        </div>
      </template>
      <template v-else-if="left==='notes'">
        <input v-show="!notesRight||moreNotes" v-model="noteQuery" type="search" class="book-side-input" aria-label="搜索本书摘录" placeholder="搜索摘录、心得、章节或笔记名"/>
        <div class="book-side-list">
          <div v-show="!notesRight||moreNotes" class="book-side-heading">摘录 · {{matchingNotes.length}}
            <button class="note-export" aria-label="导出全部摘录为 Markdown" title="导出全部摘录为 Markdown"
              :disabled="!book.annotations.length" @click="exportNotes"><Download/>导出全部</button>
          </div>
          <div v-if="!matchingNotes.length" class="book-side-empty">{{noteQuery?'没有匹配的摘录。':'选中正文后，可直接摘录或写心得。'}}</div>
          <div v-for="item in matchingNotes" :key="item.id" class="book-side-entry book-note-entry">
            <button title="回到原文，不改进度" @click="jumpFromSidebar(item.chapter,item.offset,item)">
              <strong>{{item.quote}}</strong><small v-if="item.body">{{item.body}}</small>
              <span class="book-note-source" :title="annotationSource(item)">{{annotationSource(item)}} · {{date(item.created_at,'date')}}</span>
            </button>
            <button title="编辑心得" aria-label="编辑心得" @click="editNote(item)"><Highlighter/></button>
            <button title="删除摘录" aria-label="删除摘录" @click="requestDeleteNote(item)"><X/></button>
          </div>
          <template v-if="!online">
            <div v-if="!notesRight||relatedBusy||relatedError||matchingRelated.length" class="book-side-heading">关联笔记<span v-if="!relatedBusy&&!relatedError"> · {{matchingRelated.length}}</span></div>
            <div v-if="relatedBusy" class="book-side-empty" role="status">正在读取关联笔记…</div>
            <div v-else-if="relatedError" class="book-side-empty" role="alert">{{relatedError}} <button @click="leftPane?.focus({preventScroll:true});loadRelatedNotes()">重试读取笔记</button></div>
            <div v-else-if="!matchingRelated.length&&!notesRight" class="book-side-empty">{{noteTerm?'没有匹配的笔记。':'暂无关联笔记。'}}</div>
            <template v-else>
              <button v-for="item in matchingRelated" :key="item.id" @click="emit('open-material',item.id,book)"><strong>{{item.title}}</strong><small>{{date(item.updated_at,'date')}}</small></button>
            </template>
          </template>
        </div>
      </template>
      <template v-else-if="left==='sessions'">
        <div class="journey-tabs">
          <button :aria-pressed="sessionTab==='places'" @click="sessionTab='places'">位置与重读</button>
          <button :aria-pressed="sessionTab==='time'" @click="sessionTab='time'">阅读时长</button>
        </div>
        <div v-if="sessionTab==='places'" class="book-side-list journey-list">
          <div class="journey-actions">
            <button @click="rememberHere" :disabled="starting||chapterLoading||!canReadChapter">暂记此处</button>
            <button v-if="temporaryPlace" @click="jumpPlace(temporaryPlace)" :disabled="starting||moving">回到暂存处</button>
          </div>
          <template v-if="!quiet&&!reviewing">
            <div class="journey-actions">
              <button :disabled="starting||chapterLoading||!!conflict||!!unconfirmed||!!currentChapter?.missing" @click="beginRound('reread')">从头重读</button>
              <button :disabled="starting||chapterLoading||!!conflict||!!unconfirmed||!!currentChapter?.missing" @click="beginRound('review')">临时回顾</button>
            </div>
            <small>重读会保存原位置并另计次数。回顾时可自由翻阅，退出后续读进度不变。</small>
          </template>
          <small v-else>{{reviewing?'正在回顾，退出后保留原进度。':'无痕阅读不记录新的位置。'}}</small>
          <p v-if="journeyError" role="alert">{{journeyError}} <button @click="loadJourney">重新读取</button></p>
          <div class="book-side-heading">最近位置</div>
          <div v-if="!timeline.length" class="book-side-empty">从新版首次保存阅读位置开始记录。旧记录只有时长时，可以在「阅读时长」查看。</div>
          <button v-for="item in timeline" :key="item.action+item.id" :disabled="starting||moving||chapterLoading" @click="jumpPlace(placeFromRecord(item))">
            <strong>{{placeTitle(item.action==='reread'?(item.location.completed?'已读完 · 重读前':'重读前'):item.action==='review'?'回顾前':'读至',placeFromRecord(item))}}</strong>
            <small>{{date(item.stamp,'full')}}</small>
          </button>
        </div>
        <div v-else-if="!sessions.length" class="book-side-empty">暂无计时记录。</div>
        <div v-else class="book-side-list"><div v-for="item in sessions" :key="item.id" class="book-side-entry"><span>{{date(item.started_at,'full')}}<small>{{item.duration_seconds<60?item.duration_seconds+' 秒':'约 '+Math.floor(item.duration_seconds/60)+' 分钟'}}</small></span></div></div>
      </template>
      <template v-else>
        <form class="book-search-form" @submit.prevent="doSearch">
          <input v-model="search" type="search" :placeholder="inChapter?'搜索本章内容':online?'只搜索已下载的章节':'搜索书中内容'" aria-label="搜索书中内容">
          <button :disabled="searchLocked||!search.trim()" aria-label="搜索" title="搜索"><Search/></button>
          <div class="book-search-scope" role="group" aria-label="搜索范围">
            <button type="button" :aria-pressed="!inChapter" :disabled="searchLocked" @click="searchHere(false)">{{online?'离线章节':'全书'}}</button>
            <button type="button" :aria-pressed="inChapter" :disabled="searchLocked||!content?.text" @click="searchHere(true)">本章</button>
            <small v-if="!searchEdited&&results.length" title="F3 下一处，Shift+F3 上一处，首尾循环">F3 循环查找</small>
          </div>
        </form>
        <div v-if="searchBusy" class="book-side-empty" role="status">
          <template v-if="searchEdited">上次搜索尚未结束。</template>
          <template v-else>正在搜索<span v-if="searchProgress.total"> {{searchProgress.completed}} / {{searchProgress.total}} 章</span>…</template>
          <button v-if="!online" :disabled="searchCancelling||!searchId" @click="requestCancelSearch">取消</button>
        </div>
        <div v-if="searchOrigin||results.length&&!searchEdited" class="book-search-pager">
          <span v-if="!searchEdited" aria-live="polite" :title="results.length>=100?'最多显示前 100 处命中':undefined">{{activeResult<0?(results.length>=100?'前 100 处':'共 '+results.length+' 处'):(activeResult+1)+' / '+results.length}}</span>
          <button v-if="searchOrigin" :title="searchBackTitle" :disabled="moving||chapterLoading" @click="returnFromSearch">回到查找前</button>
          <template v-if="!searchEdited&&results.length">
            <button aria-label="上一个结果" aria-keyshortcuts="Shift+F3" title="上一个结果（Shift+F3，首尾循环）" :disabled="moving||chapterLoading" @click="stepResult(-1)"><ChevronLeft/></button>
            <button aria-label="下一个结果" aria-keyshortcuts="F3" title="下一个结果（F3，首尾循环）" :disabled="moving||chapterLoading" @click="stepResult(1)"><ChevronRight/></button>
          </template>
        </div>
        <div v-if="!searchEdited" class="book-side-list book-result-list">
          <small v-if="results.length>=100" class="search-limit">仅显示前 100 处，试试更具体的关键词。</small>
          <small v-if="!online&&!results.length&&!searchFinished" class="muted">查找结果仅保留到本次阅读结束。</small>
          <details v-if="searchSkipped.length" class="book-side-empty">
            <summary>搜索不完整，已跳过 {{searchSkipped.length}} 章</summary>
            <div v-for="(reason,i) in searchSkipped" :key="i">{{reason}}</div>
          </details>
          <button v-for="(item,i) in results" :key="i" :aria-current="activeResult===i?'location':undefined" @click="chooseResult(i)">
            <strong>{{book.chapters[item.chapter]?.title||'正文'}}</strong>
            <small><template v-for="(part,j) in resultParts(item)" :key="j"><mark v-if="j===1">{{part}}</mark><template v-else>{{part}}</template></template></small>
          </button>
          <div v-if="!results.length&&!searchBusy" class="book-side-empty">{{searchFinished?(searchSkipped.length?'已搜索的章节中没有匹配内容。':'没有找到匹配内容。'):'输入关键词查找正文。'}}</div>
        </div>
        <div v-else-if="!searchBusy" class="book-side-empty">{{search.trim()?'按回车搜索。':'输入关键词查找正文。'}}</div>
      </template>
      <button v-if="!isPdf&&previousPlaces.length&&left!=='search'" class="book-nav-return"
        :title="backTitle" :disabled="moving||chapterLoading" @click="revisit()"><CornerUpLeft/>{{backText}}的正文</button>
    </aside>
    <div v-if="isPdf" class="book-pdf-host">
      <PdfReader ref="pdf" :view-target="pdfViewTarget" :tool-target="pdfToolTarget" :selected="selection" :fullscreen="fullscreen" @toggle-fullscreen="toggleFullscreen" :initial-annotation="initialAnnotation" @lookup="rememberPdf" :book-directory-open="showLeft&&left==='toc'" @toggle-book-directory="setLeft('toc')" :url="'/api/books/'+encodeURIComponent(book.id)+'/file'" :title="book.title" :initial-state="pdfState" @readable="setPdfReadable" @end-visible="endVisible=$event" @state="pdfPosition" @selection="pdfSelection" @reveal-quote="left==='notes'&&dismissPanel('left')" @anchor="rememberQuote"/>
      <ReaderSelectionActions v-if="selection" v-show="showSelectionActions" class="book-pdf-selection"
        :busy="annotationBusy" :online="online" :excess="extraCharacters" :reselecting="reselecting" :duplicate="!!existingQuote"
        @save="editNote(undefined,true)" @write="editNote()" @copy="copySelection" @clear="clearSelection" @explain="explainSelection"/>
    </div>
    <div v-else ref="readingSurface" class="book-reading-surface" :class="'theme-'+settings.theme" @click="togglePaperTools">
      <div ref="scroll" :inert="drawerOpen" :class="pageClass" :style="contentStyle" tabindex="0" aria-label="书籍正文" @wheel="readingWheel" @scroll="readingScrolled" @load.capture="chapterMediaLoaded" @error.capture="chapterMediaLoaded">
        <article v-if="content" class="book-chapter" :aria-busy="chapterLoading">
          <h1 v-if="showChapterHeading" :key="chapter" :aria-label="content.title" :class="{'long-heading':heading.name.trim().length>18}"><span v-if="heading.prefix" class="book-chapter-number" :class="{'with-separator':heading.separated}">{{heading.prefix}}</span><span class="book-chapter-name">{{heading.name}}</span></h1>
          <div v-if="settings.style==='original'&&content.original_css" v-html="'<style>'+content.original_css+'</style>'"></div>
          <div ref="body" class="book-chapter-text book-epub-content" :class="{'keep-short':readingSize<=30}" @click="clickText" @keydown.enter="activateLink" v-html="chapterHtml"></div>
          <div v-if="titleOnly" class="book-title-only" @click.stop>
            <span>本章只有标题</span>
            <button v-if="canGoForward" :disabled="chapterLoading||saving" @click="goTo(chapter+1)">继续读下一章<ChevronRight aria-hidden="true"/></button>
          </div>
        </article>
        <div v-else-if="chapterLoading" class="books-empty">正在打开章节…</div>
        <div v-else class="chapter-unavailable" @click.stop>
          <Unplug aria-hidden="true"/>
          <strong>本章暂时无法读取</strong>
          <span v-if="error" class="books-alert" role="alert">{{error}}</span>
          <span v-else>{{currentChapter?.title}}</span>
          <button v-if="!currentChapter?.missing||currentChapter?.downloaded" class="primary" @click="load()">重新打开章节</button>
          <div>
            <button v-if="online" @click="openCurrentChapter">从当前目录选择章节</button>
            <button v-if="online" :disabled="switchingSource||moving" @click="requestSourceChange">尝试其他书源</button>
            <button v-else-if="book.chapters.length>1" @click="setLeft('toc')">选择其他章节</button>
            <button :title="backLabel||'返回书架'" :aria-label="'关闭本书并'+(backLabel||'返回书架')" @click="goBack">{{backLabel||'返回书架'}}</button>
          </div>
        </div>
      </div>
      <ReadingRuler v-if="guideMode!=='off'&&scroll&&body&&content&&!imageChapter&&!titleOnly" ref="ruler"
        :host="scroll" :text="body" :viewport="textViewport" :fixed="guideMode==='fixed'"
        :shift="panelLayout.shift" :mode="settings.mode"
        :paused="!!selection||!!modal||chapterLoading||drawerOpen||curtainOpen" :line-height="readingSize*settings.lineHeight" :chapter="chapter"/>
      <template v-if="settings.mode==='scroll'&&(book.format==='txt'||online)">
        <div ref="clippedLine" class="book-clipped-line" :hidden="!!selection||chapterLoading" aria-hidden="true"></div>
        <div ref="clippedStart" class="book-clipped-line at-start" :hidden="!!selection||chapterLoading" aria-hidden="true"></div>
      </template>
      <div v-if="imageChapter&&(imageStatus==='failed'||!canReadChapter&&imageStatus==='loading')" class="book-image-state" :class="{'partial-image':canReadChapter}" role="status" @click.stop>
        <template v-if="imageStatus==='failed'">{{canReadChapter?'部分插图未加载':'插图暂时无法显示'}}<button @click="retryImages">重新加载插图</button></template>
        <template v-else>正在加载插图…</template>
      </div>
      <ReaderSelectionActions v-if="selection" v-show="showSelectionActions" ref="selectionToolbar" :inert="drawerOpen" :style="selectionToolbarPosition"
        :busy="annotationBusy" :online="online" :excess="extraCharacters" :reselecting="reselecting" :duplicate="!!existingQuote"
        @save="editNote(undefined,true)" @write="editNote()" @copy="copySelection" @clear="clearSelection" @explain="explainSelection"/>
      <div v-if="readerExtras.line&&!toolsOpen" class="book-focus-line" :style="{width:livePercent+'%'}" aria-hidden="true"></div>
      <div v-if="!toolsOpen" class="book-resting-footer">
        <button class="book-resting-position" :title="shownTitle+' · 定位当前章节'" @click.stop="openCurrentChapter">
          <span>{{shownTitle}}</span><template v-if="reviewing||quiet"><i aria-hidden="true"></i><span>{{reviewing?'回顾':'无痕'}} · 不改进度</span></template>
          <i aria-hidden="true"></i><span v-if="waitingForChapter" role="status">正在打开章节…</span><span v-else>{{endVisible?(book.status==='read'?'已读完':progressLabel+' · 末页'):progressLabel}}</span>
          <template v-if="settings.mode==='page'"><i aria-hidden="true"></i>{{pageNavigation.page}} / {{pageNavigation.total}} 页</template>
        </button>
        <button v-if="reviewing&&!quiet" class="book-resting-next" :disabled="resumeBlocked"
          title="从当前画面开始更新阅读进度" @click.stop="continueHere">从此处续读</button>
        <button v-if="nearChapterEnd&&canGoForward&&!panelOpen" class="book-resting-next" :disabled="chapterLoading||saving"
          :title="'下一章 · '+book.chapters[chapter+1].title" aria-label="阅读下一章" @click.stop="goTo(chapter+1)">下一章<ChevronRight/></button>
        <button v-else-if="offerFinish" class="book-resting-next book-finish-trigger" title="保留当前位置，标记全书已读" @click.stop="finishDialog?.showModal()"><Check/>标为已读</button>
      </div>
      <nav ref="bottomTools" :inert="!toolsOpen" :aria-hidden="!toolsOpen||undefined" class="book-page-actions" aria-label="阅读导航">
        <button class="book-nav-arrow" :disabled="chapterLoading||saving||firstPosition" :title="settings.mode==='page'?'上一页':'上一章'" :aria-label="settings.mode==='page'?'上一页':'上一章'" @click="movePage(-1)"><ChevronLeft/><span v-if="notesRight&&!moreNotes">{{settings.mode==='page'?'上一页':'上一章'}}</span></button>
        <button v-if="settings.mode==='page'" class="book-chapter-arrow" :disabled="chapterLoading||saving||!canGoBack" title="上一章" aria-label="上一章" @click="goTo(chapter-1)"><ChevronsLeft/></button>
        <div class="book-progress-controls">
          <input class="book-progress-slider" type="range" min="0" max="100" step="0.1" :value="shownPercent"
            :style="{'--book-percent':shownPercent+'%',flex:seekPreview===null?undefined:'0 0 '+seekWidth+'px'}"
            :disabled="chapterLoading" aria-label="全书阅读进度"
            :aria-valuetext="(seekPreview===null?'':'预览，')+preciseProgress(shownPercent)+'，'+shownTitle"
            @input="previewProgress" @change="seekToPercent" @pointerup="finishPreview" @pointercancel="seekPreview=null" @blur="seekPreview=null">
          <span class="book-progress-percent" :title="readerExtras.chapter?'按当前阅读位置估算本章进度':endVisible&&seekPreview===null?'已显示末页，百分比按当前阅读位置计算。读完后可单独标记已读':'按章节和当前位置估算全书进度，读完后可单独标记'">{{progressLabel}}</span>
          <span v-if="notesRight&&!moreNotes&&(reviewing||quiet)" class="book-note-mode">{{reviewing?'回顾':'无痕'}} · 不改进度</span>
          <span v-if="seekPreview!==null" class="book-seek-preview">
            预览<span class="clip">{{shownTitle}}</span><span>{{shownChapter+1}} / {{book.chapter_count}} 章</span>
          </span>
          <template v-else>
            <button class="book-location-button" :title="shownTitle+' · 定位当前章节'" :aria-expanded="left==='toc'" :aria-label="'目录 · '+shownTitle" @click="openCurrentChapter">
              <List/><span class="book-location-title">{{shownTitle}}</span><span v-if="waitingForChapter" role="status">正在打开章节…</span><span v-else-if="book.chapters[shownChapter]?.missing">历史章节</span><span v-else>{{shownChapter+1}} / {{book.chapter_count}} 章</span>
            </button>
            <span v-if="settings.mode==='page'" class="book-page-count">{{pageNavigation.page}} / {{pageNavigation.total}} 页</span>
            <button v-if="nearChapterEnd&&canGoForward" class="book-next-teaser" tabindex="-1" :title="'下一章 · '+book.chapters[chapter+1].title" :disabled="chapterLoading||saving" @click="goTo(chapter+1)">下一章 · {{book.chapters[chapter+1].title}}</button>
            <button v-if="briefNotice&&toolsOpen" class="book-save-feedback" title="关闭提示" aria-label="关闭提示" @click="notice=''"><span role="status">{{notice}}</span></button>
            <span v-else-if="reviewing||quiet" class="book-footer-save">不改进度</span>
            <span v-else class="book-footer-save" :title="searchOrigin?'进度会随阅读位置更新。'+searchBackTitle:'本机阅读位置'"><Check v-if="locationSaved&&!saving&&!conflict"/>{{conflict?'待核对':saving?'正在保存…':currentChapter?.missing&&!locationSaved?'历史查阅':locationSaved?'已保存':'待保存'}}</span>
          </template>
        </div>
        <button v-if="settings.mode==='page'" class="book-chapter-arrow" :disabled="chapterLoading||saving||chapter+1>=book.chapter_count" title="下一章" aria-label="下一章" @click="goTo(chapter+1)"><ChevronsRight/></button>
        <button class="book-nav-arrow" :disabled="chapterLoading||saving||lastPosition" :title="nearChapterEnd&&canGoForward?'下一章 · '+book.chapters[chapter+1].title:settings.mode==='page'?'下一页':'下一章'" :aria-label="settings.mode==='page'?'下一页':'下一章'" :aria-description="nearChapterEnd&&canGoForward?book.chapters[chapter+1].title:undefined" @click="movePage(1)"><span v-if="notesRight&&!moreNotes">{{settings.mode==='page'?'下一页':'下一章'}}</span><ChevronRight/></button>
      </nav>
    </div>
    <aside v-if="right==='settings'&&!isPdf" ref="rightPane" class="book-reader-sidebar book-reader-settings reader-options" tabindex="-1" aria-label="阅读选项">
      <ReaderOptions :settings="settings" :scope="scope" :busy="scopeBusy" :has-book-style="hasBookStyle" :can-restore="canRestoreStyle"
        :themes="themes" :palette="palette" :color-notice="colorNotice" :capacity="columnWidth?lineCapacity:undefined" :temporary-size="temporarySize" @enlarge="enlargeTemporarily"
        @close="dismissPanel('right')" @scope="switchScope" @theme="selectReaderTheme" @adjust="Object.assign(settings,$event)"
        @restore="restoreStyle" @reset="resetSettings" @follow="switchScope('book',{})">
        <template #font>
          <div class="book-setting-label"><label>阅读字体</label><button ref="fontImportButton" :disabled="fontBusy||scopeBusy" @click="importFont">导入字体</button></div>
          <div v-if="quickFonts.length>1" class="books-segments reader-print-faces" role="group" aria-label="常用字体">
            <button v-for="face in quickFonts" :key="face.id" type="button" :style="{fontFamily:face.family}" :disabled="scopeBusy"
              :class="{active:settings.font===face.id}" :aria-pressed="settings.font===face.id"
              :title="face.id==='default'||localFonts.length?face.label:face.label+' · 本机未安装时使用替代字体'"
              @click="applyPrintFace(face.id)">{{face.label}}</button>
          </div>
          <AppSelect :model-value="pendingFontChoice??settings.font" label="阅读字体" :options="readerFontOptions" :disabled="scopeBusy" searchable search-placeholder="搜索中文或英文字体名" count-label=" 种字体" @change="fontChanged"/>
          <small v-if="systemFontBusy" class="book-settings-help" role="status">正在读取本机字体…</small>
          <div v-if="systemFontError||!localFonts.length&&!systemFontBusy" class="book-system-font-status"><small class="book-settings-help" role="status">{{systemFontError||'读取本机字体后，可搜索和预览系统字族。'}}</small><button :disabled="systemFontBusy||scopeBusy" @click="loadSystemFonts(true)">{{systemFontError?'重新读取':'读取系统字体'}}</button></div>
          <div v-if="fontListFailed" class="book-system-font-status"><small class="book-settings-help" role="status">导入字体列表暂不可用。</small><button :disabled="fontBusy||scopeBusy" @click="rightPane?.focus({preventScroll:true});reloadFontList()">重读字体列表</button></div>
        </template>
        <template #sample>
          <p class="book-font-sample" aria-label="阅读字体示例" :style="{fontFamily:fontStyle,fontWeight:settings.fontWeight,lineHeight:settings.lineHeight,fontSize:settings.fontSize+'px',letterSpacing:settings.letterSpacing+'px'}">清风拂过书页。<br>《春晓》 · Aa 0123</p>
        </template>
        <template #display>
          <small class="book-settings-help">以下偏好适用于所有书籍。</small>
          <div class="reader-extra-options">
            <label><input type="checkbox" v-model="readerExtras.line">专注时显示细进度条</label>
            <label><input type="checkbox" v-model="readerExtras.chapter">显示本章进度</label>
            <label><input type="checkbox" v-model="readerExtras.clock">显示时钟</label>
            <label><input type="checkbox" v-model="readerExtras.marks">标出正文中的摘录</label>
          </div>
        </template>
        <template #layouts>
          <form class="reader-layout-form" @submit.prevent="saveLayout"><input v-model="layoutName" maxlength="20" placeholder="组合名称，如夜间" aria-label="排版组合名称"><button :disabled="!layoutName.trim()">{{customLayouts.some(l=>l.name===layoutName.trim())?'覆盖':'保存'}}</button></form>
          <div v-for="layout in customLayouts" :key="layout.name" class="reader-layout-item">
            <button class="reader-option-action" :disabled="scopeBusy" @click="applyLayout(layout.settings)">{{layout.name}}</button>
            <button type="button" class="icon" :aria-label="'删除排版组合 '+layout.name" title="删除此组合" @click="removeLayout(layout.name)"><X/></button>
          </div>
        </template>
      </ReaderOptions>
    </aside>
    <aside v-if="right==='assistant'" ref="rightPane" class="book-reader-assistant" tabindex="-1" aria-label="阅读助手"><slot name="assistant" :refreshNotes="loadRelatedNotes" :book="book" :chapter="chapter" :page="page" :offset="analysisOffset" :selection="selection" :clearSelection="clearSelection" :initial-intent="initialAssistantIntent" :jump="jump" :close="closeAssistant"><div class="book-side-empty">阅读助手正在准备中。</div></slot></aside>
  </main>
  <section v-if="operationsOpen&&!isPdf" class="book-operation-popover" :aria-busy="scopeBusy" :inert="scopeBusy" role="region" aria-label="阅读操作与按键行为" @keydown.esc.stop="operationsOpen=false">
    <header><strong><Settings2/> 阅读操作与按键行为</strong><button aria-label="关闭阅读操作设置" title="关闭" @click="operationsOpen=false"><X/></button></header>
    <label>阅读翻页方式</label><div class="books-segments"><button :class="{active:settings.mode==='scroll'}" :aria-pressed="settings.mode==='scroll'" @click="settings.mode='scroll'">连续滚动</button><button :class="{active:settings.mode==='page'}" :aria-pressed="settings.mode==='page'" @click="settings.mode='page'">分页翻页</button></div>
    <fieldset v-if="settings.mode==='scroll'" class="book-boundary-options">
      <legend>滚轮到达章首或章末时</legend>
      <label class="book-operation-radio"><input v-model="settings.scrollChapterBoundary" name="reader-scroll-boundary" type="radio" value="next">继续滚动进入相邻章</label>
      <label class="book-operation-radio"><input v-model="settings.scrollChapterBoundary" name="reader-scroll-boundary" type="radio" value="stop">停留在本章</label>
    </fieldset>
    <fieldset class="book-boundary-options">
      <legend>{{settings.mode==='page'?'分页滚轮和键盘到达章节边界时':'键盘到达章节边界时'}}</legend>
      <label class="book-operation-radio"><input v-model="settings.chapterBoundary" name="reader-key-page-boundary" type="radio" value="stop">停留在本章</label>
      <label class="book-operation-radio"><input v-model="settings.chapterBoundary" name="reader-key-page-boundary" type="radio" value="next">再次操作进入相邻章</label>
    </fieldset>
    <template v-if="settings.mode==='scroll'">
      <label>↑ / ↓ 键滚动方式</label><div class="books-segments"><button v-for="option in [{id:'lines',label:'按行滚动'},{id:'half',label:'半屏滚动'},{id:'page',label:'整屏滚动'}] as const" :key="option.id" :class="{active:settings.arrowStep===option.id}" :aria-pressed="settings.arrowStep===option.id" @click="settings.arrowStep=option.id">{{option.label}}</button></div>
      <div v-if="settings.arrowStep==='lines'" class="book-operation-lines"><span>按键单次步进</span><div><button aria-label="减少滚动行数" :disabled="settings.arrowLines<=1" @click="settings.arrowLines--">−</button><strong>{{settings.arrowLines}} 行</strong><button aria-label="增加滚动行数" :disabled="settings.arrowLines>=20" @click="settings.arrowLines++">＋</button></div></div>
    </template>
    <p v-else class="book-settings-help">分页时，↑ / ↓ 和 Page Up / Page Down 每次翻一页。</p>
    <div class="book-operation-scope"><span>应用范围</span><div class="books-segments small"><button :disabled="scopeBusy" :class="{active:scope==='global'}" :aria-pressed="scope==='global'" @click="switchScope('global')">全部书籍</button><button :disabled="scopeBusy" :class="{active:scope==='book'}" :aria-pressed="scope==='book'" @click="switchScope('book')">仅本书</button></div></div>
    <p>Ctrl + F 查找正文，Alt + ← 返回原处，Alt + → 前进。输入时按键优先操作当前控件。</p>
  </section>
  <dialog ref="noteDialog" class="book-finish-dialog book-note-dialog" aria-labelledby="note-heading" @cancel.prevent="cancelAnnotation" @click.self="cancelAnnotation">
    <section v-if="modal==='annotation'">
      <header><h2 id="note-heading">{{noteId?'编辑心得':'写心得'}}</h2><button aria-label="关闭" :disabled="annotationBusy" @click="cancelAnnotation"><X/></button></header>
      <div v-if="noteDraft" class="book-note-source">{{book?.title}} · {{annotationSource(noteDraft)}}</div>
      <blockquote>{{noteDraft?.quote}}</blockquote>
      <label>心得（可选）<textarea v-model="annotationBody" @input="confirmDiscardNote=false;pendingNoteExit=undefined" autofocus rows="4" maxlength="100000" :disabled="annotationBusy" placeholder="写下你的想法"></textarea></label>
      <p v-if="annotationError" role="alert">{{annotationError}} <button v-if="canReselect&&!confirmDiscardNote" :disabled="annotationBusy" @click="reselectQuote">保留心得并重新选文</button></p>
      <template v-if="confirmDiscardNote">
        <p role="alert">{{pendingNoteExit?'心得尚未保存。退出光猫阅读前要保存这次修改吗？':'心得尚未保存，确定放弃本次修改？'}}</p>
        <footer>
          <button :disabled="annotationBusy" @click="continueAnnotation">继续编辑</button>
          <button :disabled="annotationBusy" @click="discardAnnotation">{{pendingNoteExit?'放弃并退出':'放弃修改'}}</button>
          <button v-if="pendingNoteExit" class="primary" :disabled="annotationBusy" @click="saveAnnotation()">{{annotationBusy?'保存中…':'保存并退出'}}</button>
        </footer>
      </template>
      <footer v-else><button :disabled="annotationBusy" @click="cancelAnnotation">取消</button><button class="primary" :disabled="annotationBusy" @click="saveAnnotation()">{{annotationBusy?'保存中…':annotationBody.trim()?'保存心得':'保存摘录'}}</button></footer>
    </section>
  </dialog>
  <dialog ref="removeNoteDialog" class="book-finish-dialog book-note-dialog" aria-label="确认删除摘录" @cancel.prevent="!annotationBusy&&removeNoteDialog?.close()">
    <h2>删除这条摘录和心得？</h2>
    <blockquote>{{removeNote?.quote}}</blockquote><p v-if="removeNote?.body">{{removeNote.body}}</p>
    <p>删除后无法撤销。</p><p v-if="annotationError" role="alert">{{annotationError}}</p>
    <footer><button autofocus :disabled="annotationBusy" @click="removeNoteDialog?.close()">取消</button><button :disabled="annotationBusy" @click="deleteAnnotation">确认删除</button></footer>
  </dialog>
  <dialog v-if="modal==='font-preview'&&fontPreview" ref="fontDialog" class="books-modal-backdrop book-font-preview-backdrop" aria-label="预览阅读字体" aria-modal="true" @cancel.prevent="cancelPreviewFont" @click.self="cancelPreviewFont" @keydown.stop><section class="books-modal books-edit-dialog book-font-preview"><header><div><h2>预览阅读字体</h2><p>{{fontPreview.name}} · 确认后应用到{{scope==='book'?'本书':'全部书籍'}}</p></div><button aria-label="关闭" @click="cancelPreviewFont"><X/></button></header><label><span class="book-font-preview-label"><span>预览文字</span><small>字重 {{settings.fontWeight}} · {{settings.fontSize}} 像素</small></span><textarea ref="fontPreviewInput" v-model="fontSample" rows="4" :style="{fontFamily:fontFamilies[fontPreview.id],fontWeight:settings.fontWeight,fontSize:settings.fontSize+'px',lineHeight:settings.lineHeight,letterSpacing:settings.letterSpacing+'px'}" aria-label="预览文字"></textarea></label><p class="book-font-preview-hint">当前仅预览效果，确认后才更新阅读字体。</p><footer><button @click="cancelPreviewFont">取消</button><button class="primary" :disabled="scopeBusy" @click="applyPreviewFont">应用字体</button></footer></section></dialog>
</section>
</template>

<style scoped>
.book-reader .book-paper .book-chapter-text :deep(p.book-illustration){text-indent:0}
.book-chapter-text :deep(.book-illustration img){display:block;margin-inline:auto}
/* 保留足够版心时，让短段整体换页；窄栏或超大字号仍可自然拆分段落。 */
@container (min-width:600px) and (min-height:460px){
 .book-paper.is-paged .book-chapter-text.keep-short :deep(p.book-short-prose){break-inside:avoid-column}
}
.book-finish-dialog {width:min(380px,92vw);font:inherit;padding:22px;border:1px solid var(--ui-line);border-radius:var(--radius-control);background:var(--ui-control);color:var(--ui-ink);overflow-wrap:anywhere}
.book-finish-dialog::backdrop {background:rgb(0 0 0 / 25%)}
.book-finish-dialog h2 {font-size:1.25em;margin:0}
.book-finish-dialog p {color:var(--ui-muted);line-height:1.65}
.book-finish-dialog label,.book-finish-dialog footer {display:flex;flex-direction:row;align-items:center;gap:8px}
.book-finish-dialog label {margin-top:14px}
.book-finish-dialog footer {justify-content:end;margin-top:20px}
.book-finish-dialog.book-note-dialog {width:min(560px,92vw)}
.book-finish-dialog.book-note-dialog label {display:block}
.book-note-dialog footer {flex-wrap:wrap}
.book-note-dialog footer button {white-space:nowrap}
.book-reader-settings .reader-extra-options label {flex-direction:row;justify-content:flex-start;align-items:center}
.book-reader-settings .reader-extra-options input[type=checkbox] {width:14px;height:14px;flex:none;margin:0}
.book-finish-trigger {white-space:nowrap}
.reading-choice { overflow: auto; gap: 12px; padding: 24px; line-height: 1.65; }
.reading-choice strong { font-size: 20px; }
.reading-choice .books-muted { max-width: 32em; text-align: center; }
.reading-choice .books-empty-actions { flex-wrap: wrap; }
.book-font-sample { margin: 0; color: var(--ui-ink); font-size: 19px; line-height: 1.5; }
.book-system-font-status { display: grid; gap: 6px; }
.book-system-font-status > button { justify-self: start; }
</style>
