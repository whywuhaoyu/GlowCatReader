<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,reactive,ref,watch} from 'vue'
import {ArrowLeft,Bookmark,BookmarkCheck,Check,ChevronLeft,ChevronRight,ChevronsLeft,ChevronsRight,Clock3,Copy,Download,Highlighter,List,Maximize,MessageCircle,Minimize,MousePointer2,Search,Settings2,X} from 'lucide-vue-next'
import {locatePassage,novelPath,passage} from '../online'
import {api,native} from '../api'
import type {ReaderPosition,ReaderSelection} from '../pdf_reader'
import type {BookDetail,BookAnnotation,BookFont,BookGroup,BookMark,BookSelection,ChapterContent,Passage,ReaderSettings} from '../book_types'
import type {MaterialItem} from '../material_types'
import {normalize} from '../book_shelf'
import {date} from '../types'
import {defaultReaderSettings} from '../book_types'
import {contrastRatio,readerThemes,toHexColor,type ReaderTheme} from '../reader_themes'
import {readerSystemFonts,storedReaderSystemFont,type ReaderSystemFont} from '../reader_fonts'
import PdfReader from './PdfReader.vue'
import AppSelect from './AppSelect.vue'
import '../reader-polish.css'
import '../reader-tools.css'
import '../reader-navigation.css'
import '../reader-options.css'

const props=defineProps<{bookId:string;generation:string;groups?:BookGroup[];initialSourcePage?:number;initialSourceChapter?:string;initialSourceOffset?:number;initialSourceQuote?:string;initialAssistantIntent?:'question'|'outline'|'draft';assistantBeforeClose?:()=>Promise<void>}>()
const emit=defineEmits<{back:[];changed:[];'open-material':[id:string]}>()
const online=props.bookId.startsWith('web-')
const failedCover=ref('')
const highlights=CSS.highlights as HighlightRegistry & Pick<Map<string,Highlight>,'set'|'delete'>
const book=ref<BookDetail|null>(null),content=ref<ChapterContent|null>(null),chapter=ref(0),page=ref(1),pdfState=reactive<ReaderPosition>({page:1,zoom:1,scroll:0})
const left=ref<'toc'|'bookmarks'|'notes'|'search'|'sessions'|null>(null),right=ref<'settings'|'assistant'|null>(!online&&props.initialAssistantIntent?'assistant':null),scope=ref<'global'|'book'>('global')
const optionTabs=[{id:'theme',label:'主题'},{id:'layout',label:'排版'},{id:'font',label:'字体'},{id:'more',label:'更多'}] as const
const settingsTab=ref<typeof optionTabs[number]['id']>('theme')
const settings=reactive<ReaderSettings>({...defaultReaderSettings}),fontList=ref<BookFont[]>([]),fontFamilies=reactive<Record<string,string>>({})
const selectedTheme=computed(()=>readerThemes.find(theme=>theme.id===settings.theme)||readerThemes[0])
const themeStyle=computed(()=>{
  const theme=selectedTheme.value, paper=settings.paperColor||theme.paper
  let ink=theme.ink as string
  if(settings.paperColor&&!(ink.startsWith('#')&&contrastRatio(paper,ink)>=4.5)){
    ink=contrastRatio(paper,'#111111')>contrastRatio(paper,'#ffffff')?'#111111':'#ffffff'
  }
  return {'--reader-paper':paper,'--reader-ink':settings.inkColor||ink,'--reader-brightness':settings.brightness/100}
})
const paperChoices=[['白色','#ffffff'],['浅灰','#eeefed'],['夜色','#232624'],['暖黄','#ebd9bb'],['浅绿','#c6e6cf']]
const inkChoices=[['墨黑','#191919'],['灰白','#f1f2ed'],['褐色','#55412f'],['深绿','#254335'],['藏青','#233954']]
const colorNotice=ref('')
function selectReaderTheme(theme:ReaderTheme){
  Object.assign(settings,{theme,paperColor:'',inkColor:''})
  colorNotice.value=''
}
const localFonts=ref<ReaderSystemFont[]>([])
const systemFontBusy=ref(false),systemFontError=ref('')
const pendingFontChoice=ref<string|null>(null)
const scopeBusy=ref(false)
let fontChoiceVersion=0
function cancelPendingFontChoice(){pendingFontChoice.value=null;return ++fontChoiceVersion}
const scroll=ref<HTMLElement>(),body=ref<HTMLElement>(),pdf=ref<InstanceType<typeof PdfReader>>(),selection=ref<BookSelection|null>(null)
const readingSurface=ref<HTMLElement>(),selectionToolbar=ref<HTMLElement>(),selectionToolbarPosition=reactive({left:'8px',top:'8px'})
watch([themeStyle,readingSurface,scroll],()=>{
  const surface=readingSurface.value, text=scroll.value
  colorNotice.value=''
  if(!surface||!text||!settings.inkColor)return
  const paper=toHexColor(getComputedStyle(surface,'::before').backgroundColor)
  const ink=toHexColor(getComputedStyle(text).color)
  if(paper&&ink&&contrastRatio(paper,ink)<4.5)colorNotice.value='当前文字与背景颜色接近，阅读时可能不易分辨。'
},{flush:'post'})
const readerWidth=ref(0)
const operationsOpen=ref(false),analysisOffset=ref(0)
const readerExtras=reactive({line:false,clock:false,chapter:false,marks:true})
const clockTime=ref('')
const customLayouts=ref<{name:string;settings:ReaderSettings}[]>([])
import {syncPreference} from '../preferences_sync'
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
  try{localStorage.setItem('inkdesk.reading.layouts',JSON.stringify(list));syncPreference('inkdesk.reading.layouts',list);customLayouts.value=list;layoutName.value=''}
  catch{error.value='本机无法保存排版组合。'}
}
function removeLayout(name:string){
  const list=customLayouts.value.filter(item=>item.name!==name)
  try{localStorage.setItem('inkdesk.reading.layouts',JSON.stringify(list));syncPreference('inkdesk.reading.layouts',list);customLayouts.value=list}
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
const loading=ref(true),chapterLoading=ref(false),error=ref(''),notice=ref(''),saving=ref(false),search=ref(''),tocSearch=ref(''),results=ref<{chapter:number;offset:number;quote:string}[]>([])
const modal=ref<'annotation'|'font-preview'|null>(null),annotationBody=ref(''),fontBusy=ref(false),searchBusy=ref(false)
const fontPreview=ref<BookFont|null>(null),fontSample=ref('阅读是一场缓慢而持久的积累。\n山河远阔，人间烟火。\n0123456789')
const fontImportButton=ref<HTMLButtonElement>(),fontPreviewInput=ref<HTMLTextAreaElement>()
const searchId=ref(''),searchProgress=ref({completed:0,total:0}),searchFinished=ref(false),searchCancelling=ref(false)
const relatedNotes=ref<MaterialItem[]>([]),sessions=ref<{id:string;started_at:string;updated_at:string;duration_seconds:number}[]>([])
const sessionId=globalThis.crypto?.randomUUID?.()||('reading-'+Date.now()+'-'+Math.random().toString(36).slice(2))
const isPdf=computed(()=>book.value?.format==='pdf'),chapterTitle=computed(()=>book.value?.chapters.find(item=>item.index===chapter.value)?.title||'正文')
const immersive=computed(()=>!!book.value&&!isPdf.value&&!loading.value)
const leftPane=ref<HTMLElement>(),rightPane=ref<HTMLElement>()
const panelTriggers:{left?:HTMLElement;right?:HTMLElement}={}
let lastPanel:'left'|'right'='right'
const singlePanel=computed(()=>(readerWidth.value||window.innerWidth)<1000)
const showLeft=computed(()=>!!left.value&&!(immersive.value&&singlePanel.value&&right.value))
const drawerOpen=computed(()=>{
  if(!immersive.value)return false
  const inset=settings.mode==='page'?44:settings.margin==='wide'?64:settings.margin==='compact'?24:44
  const gutter=((readerWidth.value||window.innerWidth)-settings.width-88)/2+inset-8
  return !!((showLeft.value&&gutter<220)||(right.value&&gutter<(right.value==='assistant'?310:256)))
})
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
    const focusTarget=close||pane
    focusTarget?.focus({preventScroll:true})
  })
}
function dismissPanel(side:'left'|'right'){
  if(side==='left')left.value=null
  else right.value=null
  if(immersive.value)void nextTick(()=>{const trigger=panelTriggers[side];(trigger?.isConnected?trigger:topTools.value?.querySelector<HTMLElement>('button'))?.focus({preventScroll:true})})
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
const panelOpen=computed(()=>!!(left.value||right.value||operationsOpen.value||modal.value||notice.value||error.value))
const nearChapterEnd=ref(false)
const endVisible=ref(false),finishDismissed=ref(false),finishDialog=ref<HTMLDialogElement>()
const finishing=ref(false),finishError=ref(''),joinFinished=ref(false)
const finishedGroup=computed(()=>online?undefined:props.groups?.find(group=>group.name==='已读完'&&!book.value?.group_ids.includes(group.id)))
const offerFinish=computed(()=>endVisible.value&&!finishDismissed.value&&book.value?.status!=='read'&&!loading.value&&!chapterLoading.value)
const toolsOpen=computed(()=>!immersive.value||panelOpen.value||toolsPinned.value||pointerAtTools.value||offerFinish.value)
function trackToolEdge(event:PointerEvent){
  if(!immersive.value||event.pointerType==='touch'||event.buttons)return
  const target=event.target as Element,rect=(event.currentTarget as HTMLElement).getBoundingClientRect()
  pointerAtTools.value=!!target.closest('.book-reader-toolbar,.book-page-actions')||event.clientY-rect.top<=28||rect.bottom-event.clientY<=28
}
function togglePaperTools(event:MouseEvent){
  if(event.detail>1||panelOpen.value||!window.getSelection()?.isCollapsed)return
  const target=event.target as Element
  if(!target.closest('.book-paper')||target.closest('a,button,input,select,textarea,video,audio'))return
  pointerAtTools.value=false
  toolsPinned.value=!toolsPinned.value
}
function revealKeyboardTools(event:KeyboardEvent){
  if(immersive.value&&event.key==='Tab')toolsPinned.value=true
  if(event.key==='Escape'&&immersive.value&&!panelOpen.value){
    toolsPinned.value=false
    pointerAtTools.value=false
    if((event.target as Element).closest('.book-reader-toolbar,.book-page-actions'))scroll.value?.focus({preventScroll:true})
  }
}
const navigationTabs=[
  {key:'toc',label:'目录',icon:List}, {key:'bookmarks',label:'书签',icon:Bookmark},
  {key:'notes',label:'摘录与笔记',icon:Highlighter}, {key:'sessions',label:'阅读记录',icon:Clock3},
] as const
const tocList=ref<HTMLElement>()
const directoryEntries=computed(()=>{
  if(isPdf.value&&pdf.value?.outline.length)return pdf.value.outline.map(item=>({index:item.page-1,title:item.title}))
  return book.value?.chapters||[]
})
const activeEntry=computed(()=>{
  if(!isPdf.value)return directoryEntries.value.find(item=>item.index===chapter.value)
  return directoryEntries.value.reduce<(typeof directoryEntries.value)[number]|undefined>((closest,item)=>
    item.index<page.value&&(!closest||item.index>closest.index)?item:closest,undefined)
})
const collapsedVolumes=ref(new Set<number>())
const volumes=computed(()=>{
  const map=new Map<number,number>()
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
const filteredChapters=computed(()=>{
  const query=tocSearch.value.trim().toLocaleLowerCase()
  return query?directoryEntries.value.filter(item=>item.title.toLocaleLowerCase().includes(query)||String(item.index+1)===query):directoryEntries.value.filter(item=>{
    const volume=volumes.value.get(item.index)
    return volume===undefined||volume===item.index||!collapsedVolumes.value.has(volume)
  })
})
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
const firstPosition=computed(()=>chapter.value===0&&(settings.mode==='scroll'||pageNavigation.atStart))
const lastPosition=computed(()=>chapter.value+1>=(book.value?.chapters.length||0)&&(settings.mode==='scroll'||pageNavigation.atEnd))
const chapterHtml=computed(()=>{
  const html=settings.style==='original'?(content.value?.original_html||content.value?.html):content.value?.html
  if((book.value?.format!=='txt'&&!online)||settings.style==='original'&&settings.align==='default'&&settings.indent)return html||''
  // 隐藏 TXT 自带的段首空白，保留原文本节点，使个人排版不会叠加缩进或改变原文偏移。
  return (html||'').replace(/<p>([ \t\u3000\u00a0]+)/g,(_,spaces:string)=>'<p><span hidden aria-hidden="true">'+spaces+'</span>')
})
const showChapterHeading=computed(()=>{
  if(book.value?.format!=='epub'||!content.value?.title)return true
  const html=settings.style==='original'?(content.value.original_html||content.value.html):content.value.html
  const document=new DOMParser().parseFromString(html||'','text/html'),heading=document.body.querySelector('h1,h2,h3,h4,h5,h6')
  const normalize=(value:string)=>value.replace(/\s+/g,'')
  const title=normalize(content.value.title),first=normalize(heading?.textContent||'')
  return !(first&&first===title&&normalize(document.body.textContent||'').startsWith(first))
})
const readerFontOptions=computed(()=>{
  const installed=localFonts.value.map(({value,label})=>({value,label,description:value==='default'?'SimSun':value.slice(7)}))
  if(!installed.some(font=>font.value==='default'))installed.unshift({value:'default',label:'默认书刊字体',description:'SimSun'})
  const saved=storedReaderSystemFont(settings.font)
  if(saved&&!installed.some(font=>font.value===saved.value))installed.push({value:saved.value,label:saved.label,description:'已保存的系统字体'})
  return [...installed,...fontList.value.map(font=>({value:font.id,label:font.name,description:'已导入字体'}))]
})
const fontStyle=computed(()=>localFonts.value.find(font=>font.value===settings.font)?.family||storedReaderSystemFont(settings.font)?.family||fontFamilies[settings.font]||'"Songti SC",SimSun,STSong,serif')
const pageClass=computed(()=>['book-paper','theme-'+settings.theme,'margin-'+settings.margin,{'is-paged':settings.mode==='page','book-custom-style':settings.style==='custom','has-personal-alignment':settings.align!=='default'}])
const contentStyle=computed(()=>({'--reader-font':fontStyle.value,'--reader-size':settings.fontSize+'px','--reader-line':settings.lineHeight,'--reader-width':settings.width+'px','--reader-letter':settings.letterSpacing+'px','--reader-paragraph':(settings.paragraphSpacing*settings.lineHeight)+'em','--reader-indent':settings.indent?'2em':'0','--reader-align':settings.align==='default'?'start':settings.align}))
const currentPosition=reactive({chapter:0,offset:0,page:1,zoom:1,scroll:0})
const fullscreen=ref(false),bookmarkBusy=ref(false),sessionSeconds=ref(0),seekPreview=ref<number|null>(null)
const currentBookmark=computed(()=>book.value?.bookmarks.find(mark=>mark.chapter===(isPdf.value?page.value-1:chapter.value)&&mark.offset===(isPdf.value?0:currentPosition.offset)))
const locationSaved=computed(()=>!!book.value&&book.value.state.chapter===currentPosition.chapter&&book.value.state.offset===currentPosition.offset&&book.value.state.scroll===currentPosition.scroll)
// 原书排版可能含隐藏的缩进字符。与保存位置相同，按渲染的文本节点计数。
const chapterLength=ref(0)
watch([chapterHtml,body],()=>{chapterLength.value=content.value?.text.trim()?nodes().reduce((total,node)=>total+node.length,0):0},{flush:'post'})
const livePercent=computed(()=>{
  const count=book.value?.chapter_count||0
  const within=chapterLength.value?Math.min(1,currentPosition.offset/chapterLength.value):currentPosition.scroll
  return count?Math.min(100,100*(chapter.value+within)/count):0
})
const shownPercent=computed(()=>seekPreview.value??livePercent.value)
const shownChapter=computed(()=>seekPreview.value===null?chapter.value:chapterAtPercent(seekPreview.value).index)
const shownTitle=computed(()=>book.value?.chapters[shownChapter.value]?.title||chapterTitle.value)
function chapterAtPercent(percent:number){
  const count=book.value?.chapters.length||0,position=Math.max(0,Math.min(100,percent))*count/100
  const index=Math.min(Math.floor(position),Math.max(0,count-1))
  return {index,fraction:position-index}
}
async function seekToPercent(event:Event){
  const percent=(event.target as HTMLInputElement).valueAsNumber
  const target=chapterAtPercent(percent)
  try{await goTo(target.index,0,target.fraction)}finally{seekPreview.value=null}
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
let pendingSettings:{book_id:string|null;settings:ReaderSettings}|null=null,settingsWriting:Promise<void>|null=null
type StateWrite={chapter_id?:string;anchor?:Passage;generation:string;request_id:string;session_id:string;chapter:number;offset:number;chapter_length:number;page:number;zoom:number;scroll:number;duration_seconds:number}
let pendingWrite:{payload:StateWrite;revision:number}|null=null
const pendingKey=(generation=props.generation)=>`inkdesk.book-state-pending.v1:${encodeURIComponent(generation)}:${encodeURIComponent(props.bookId)}`
function storePending(payload:StateWrite){try{localStorage.setItem(pendingKey(payload.generation),JSON.stringify(payload))}catch{throw new Error('无法保存阅读记录恢复信息，请检查本机存储后重试。')}}
function clearPending(requestId:string,generation=props.generation){try{const key=pendingKey(generation),value=localStorage.getItem(key);if(value&&JSON.parse(value).request_id===requestId)localStorage.removeItem(key)}catch{ /* 已确认的旧恢复记录可在下次打开时安全重放。 */ }}
async function recoverPending(){
  let raw:string|null
  try{raw=localStorage.getItem(pendingKey())}catch{throw new Error('无法读取阅读记录恢复信息，请检查本机存储。')}
  if(!raw)return
  let payload:StateWrite
  try{
    const stored=JSON.parse(raw) as StateWrite
    if(!stored||stored.generation!==props.generation||typeof stored.request_id!=='string'||!stored.request_id||typeof stored.session_id!=='string'||!stored.session_id||
      ![stored.chapter,stored.offset,stored.page,stored.zoom,stored.scroll,stored.chapter_length,stored.duration_seconds].every(Number.isFinite))throw new Error()
    // 只重放接口允许的写入字段，兼容早期错误快照中多出的只读 updated_at。
    payload={generation:stored.generation,request_id:stored.request_id,session_id:stored.session_id,chapter:stored.chapter,...(online?{chapter_id:stored.chapter_id,anchor:stored.anchor}:{}),offset:stored.offset,page:stored.page,zoom:stored.zoom,scroll:stored.scroll,chapter_length:stored.chapter_length,duration_seconds:stored.duration_seconds}
  }catch{throw new Error('阅读记录恢复信息无效，已保留原记录，请检查后重试。')}
  await api(path()+'/state',payload);clearPending(payload.request_id)
}
let resizeObserver:ResizeObserver|undefined,lastWidth=0,lastHeight=0
type ViewAnchor={offset:number;top:number}
let viewAnchor:ViewAnchor|null=null,restoreRevision=0
let chapterEndScroll:number|null=null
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
async function reportOpened(){if(openedReported)return;openedReported=true;try{await api(path()+'/open',{generation:props.generation});emit('changed')}catch(e){error.value=fail(e)}}
const fail=(e:unknown)=>e instanceof Error?e.message:'操作未完成，请重试。'
function active(){lastActivity=Date.now()}
async function checkAssistant(){if(right.value==='assistant')await props.assistantBeforeClose?.()}
async function setRight(panel:'settings'|'assistant'){
  if(online&&panel==='assistant')return
  try{
    if(right.value==='assistant')await checkAssistant()
    if(right.value===panel){dismissPanel('right');return}
    rememberPanelTrigger('right')
    if(isPdf.value?window.innerWidth<1000:singlePanel.value)left.value=null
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
    if(panel==='sessions')void loadSessions()
    focusOpenPanel('left')
  }catch(e){error.value=fail(e)}
}
let relatedLoad=0
async function loadRelatedNotes(){
  if(online||left.value!=='notes')return
  const current=++relatedLoad
  try{
    const items=await api<MaterialItem[]>('/workbench/books/'+encodeURIComponent(props.bookId)+'/notes')
    if(!disposed&&current===relatedLoad)relatedNotes.value=items
  }catch(e){if(!disposed&&current===relatedLoad)error.value=fail(e)}
}
async function loadSessions(){try{sessions.value=(await api<{items:typeof sessions.value}>(path()+'/sessions')).items}catch(e){error.value=fail(e)}}
async function loadFont(font:BookFont){
  if(fontFamilies[font.id])return
  const family='InkDeskBookFont'+font.id.replace(/[^a-zA-Z0-9]/g,'')
  const face=new FontFace(family,'url('+JSON.stringify(font.url)+')')
  await face.load();documentFonts.add(face);fontFamilies[font.id]=family
}
async function loadSystemFonts(requestAccess=false){
  if(systemFontBusy.value)return
  systemFontBusy.value=true;systemFontError.value=''
  try{const fonts=await readerSystemFonts(requestAccess);if(!disposed)localFonts.value=fonts}
  catch(e){if(!disposed)systemFontError.value=fail(e)}
  finally{if(!disposed)systemFontBusy.value=false}
}
async function loadSettings(){
  const suffix=scope.value==='book'?'?book_id='+encodeURIComponent(props.bookId):''
  const response=await api<{settings:Partial<ReaderSettings>;global_settings:Partial<ReaderSettings>;book_settings:Partial<ReaderSettings>|null}>('/books/settings'+suffix)
  if(disposed)return
  const value=scope.value==='book'?response.settings:response.global_settings||response.settings
  Object.assign(settings,defaultReaderSettings,value||{})
  if(isPdf.value||settings.font==='default'||localFonts.value.some(font=>font.value===settings.font))return
  if(storedReaderSystemFont(settings.font)){
    if(localFonts.value.length)notice.value='这台设备未找到保存的系统字体，暂用系统后备字体，原选择已保留。'
    return
  }
  const font=fontList.value.find(item=>item.id===settings.font)
  if(font){
    try{await loadFont(font);return}catch{if(disposed)return;notice.value='保存的导入字体无法加载，已使用默认书刊字体。'}
  }else{notice.value='保存的导入字体不存在，已使用默认书刊字体。'}
  settings.font='default'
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
const toolbarFonts:FontFace[]=[]
onBeforeUnmount(()=>{for(const face of toolbarFonts)documentFonts.delete(face)})
async function load(){
  loading.value=true;error.value=''
  try{
    await recoverPending()
    const [detail,fonts]=await Promise.all([api<BookDetail>(path()),api<{items:BookFont[]}>('/books/fonts')])
    if(detail.format!=='pdf')await loadSystemFonts()
    book.value=detail;fontList.value=fonts.items
    attachReaderFonts(fonts.items)
    const saved=await api<{book_settings:Partial<ReaderSettings>}>('/books/settings?book_id='+encodeURIComponent(props.bookId))
    scope.value=saved.book_settings&&Object.keys(saved.book_settings).length?'book':'global';await loadSettings()
    Object.assign(currentPosition,{chapter:detail.state.chapter,offset:detail.state.offset,page:detail.state.page,zoom:detail.state.zoom,scroll:detail.state.scroll})
    const requested=online&&props.initialSourceChapter?detail.chapters.find(c=>c.id===props.initialSourceChapter):undefined
    if(online&&props.initialSourceChapter&&!requested)throw Error('当前书源目录已变化，请从目录重新选择章节。')
    const target=requested?requested.index+1:props.initialSourcePage&&props.initialSourcePage>=1&&props.initialSourcePage<=detail.chapter_count?props.initialSourcePage:null
    chapter.value=target&&detail.format!=='pdf'?target-1:detail.state.chapter||0;page.value=target&&detail.format==='pdf'?target:detail.state.page||1
    Object.assign(pdfState,{page:page.value,zoom:detail.state.zoom||1,scroll:target?0:detail.state.scroll||0})
    loading.value=false
    if(detail.format!=='pdf'&&!await loadChapter(chapter.value,target?(props.initialSourceOffset||0):detail.state.offset||0,undefined,false,target?0:detail.state.scroll,target?undefined:detail.state.anchor))return
    if(detail.format!=='pdf'&&content.value&&!error.value)await reportOpened()
    if(target&&detail.format!=='pdf'){currentPosition.chapter=chapter.value;currentPosition.page=page.value;currentPosition.offset=props.initialSourceOffset||0;currentPosition.scroll=0;positionRevision++
      if(props.initialSourceQuote){const range=rangeAt(currentPosition.offset,props.initialSourceQuote);if(range)flash(range)}}
  }catch(e){error.value=fail(e)}finally{loading.value=false;lastTick=Date.now()}
}
const failedNavigation=ref<{index:number;offset:number;fraction?:number;message:string}|null>(null)
async function loadChapter(index:number,offset=0,fraction?:number,savePrevious=false,savedScroll=0,anchor?:Passage){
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
    failedNavigation.value=null
    selection.value=null
    highlights?.delete('book-location')
    viewAnchor=null
    chapter.value=index
    content.value=response
    currentPosition.chapter=index
    await nextTick()
    if(disposed||request!==sequence)return false
    const length=chapterLength.value
    if(online&&anchor){
      const match=locatePassage(response.text,anchor,offset)
      if(match===undefined)notice.value='原站正文有变化，未能唯一匹配原句。请核对位置，原笔记仍保留。'
      else if(match!==offset){offset=match;notice.value='原站正文有变化，已按原句恢复阅读位置。'}
    }
    // 全图、空白章节没有可用的文字锚点，scroll 保存章内比例。文字章沿用字符偏移。
    currentPosition.scroll=length?0:Math.max(0,Math.min(1,offset<0?1:fraction??savedScroll))
    const target=fraction===undefined?offset:Math.round(Math.max(0,Math.min(1,fraction))*length)
    const landing=offset<0||fraction===1||length>0&&target>=length?'end':target===0?'start':undefined
    restoreAnchor({offset:landing==='end'?length:Math.min(length,Math.max(0,target)),top:42},landing)
    boundaryDirection=0;keyBoundaryDirection=0;lastChapterInputAt=Date.now()
    return true
  }catch(e){
    if(request===sequence&&!disposed){
      const message=fail(e)
      failedNavigation.value={index,offset,fraction,message}
      error.value=message
    }
    return false
  }finally{if(request===sequence)chapterLoading.value=false}
}
function nodes(){const result:Text[]=[];if(!body.value)return result;const walker=document.createTreeWalker(body.value,NodeFilter.SHOW_TEXT);let next:Node|null;while((next=walker.nextNode()))if(!(next.parentElement?.closest('style,script')))result.push(next as Text);return result}
function offsetFor(node:Node,offset:number){
  if(!body.value||!body.value.contains(node))return 0
  const all=nodes();let count=0
  if(node.nodeType===Node.TEXT_NODE){for(const item of all){if(item===node)return count+Math.min(offset,item.length);count+=item.length}return 0}
  const boundary=document.createRange();boundary.setStart(node,offset);boundary.collapse(true)
  for(const item of all){if(boundary.comparePoint(item,item.length)>0)break;count+=item.length}
  return count
}
function pageWidth(host:HTMLElement){return body.value?.parentElement?.getBoundingClientRect().width||Math.max(1,host.clientWidth)}
function textViewport(host:HTMLElement){
  const frame=host.getBoundingClientRect()
  if(settings.mode!=='page')return frame
  const width=pageWidth(host)
  return new DOMRect(frame.left+(frame.width-width)/2,frame.top,width,frame.height)
}
function restoreAnchor(anchor:ViewAnchor,landing?:'start'|'end'){
  if(!body.value||!scroll.value)return;restoring=true;const revision=++restoreRevision,offset=anchor.offset
  const all=chapterLength.value?nodes():[];let remaining=Math.max(0,offset),target:Text|null=null,index=0
  for(const node of all){if(remaining<node.length||(remaining===node.length&&node===all.at(-1))){target=node;index=remaining;break}remaining-=node.length}
  if(target?.parentElement?.closest('[hidden]')){const at=all.indexOf(target);const visible=all.slice(at+1).find(node=>!node.parentElement?.closest('[hidden]'))||all.slice(0,at).reverse().find(node=>!node.parentElement?.closest('[hidden]'));if(visible){index=all.indexOf(visible)>at?0:visible.length;target=visible}}
  if(target){const range=document.createRange();range.setStart(target,index);range.collapse(true);const rect=range.getBoundingClientRect(),host=textViewport(scroll.value)
    if(settings.mode==='page'){const width=host.width,absolute=scroll.value.scrollLeft+rect.left-host.left;scroll.value.scrollLeft=landing==='start'?0:landing==='end'?scroll.value.scrollWidth:Math.max(0,Math.floor(absolute/width)*width)}
    else if(landing)scroll.value.scrollTop=landing==='start'?0:scroll.value.scrollHeight
    else scroll.value.scrollTop+=rect.top-host.top-anchor.top
    viewAnchor={offset,top:range.getBoundingClientRect().top-scroll.value.getBoundingClientRect().top}
  }else if(!chapterLength.value){
    const host=scroll.value
    if(settings.mode==='page'){
      const width=pageWidth(host),lastPage=Math.max(0,Math.round(host.scrollWidth/width)-1)
      host.scrollLeft=Math.round(currentPosition.scroll*lastPage)*width
    }
    else host.scrollTop=currentPosition.scroll*(host.scrollHeight-host.clientHeight)
    viewAnchor={offset:0,top:0}
  }else{scroll.value.scrollTop=landing==='end'?scroll.value.scrollHeight:0;scroll.value.scrollLeft=landing==='end'?scroll.value.scrollWidth:0}
  chapterEndScroll=landing==='end'?(settings.mode==='page'?scroll.value.scrollLeft:scroll.value.scrollTop):null
  currentPosition.offset=offset
  syncPageNavigation()
  positionSelectionToolbar()
  requestAnimationFrame(()=>{if(revision===restoreRevision){restoring=false;updateAnalysisOffset()}})
}
function readAnchor():ViewAnchor{
  if(!body.value||!scroll.value)return {offset:currentPosition.offset,top:42}
  const rect=textViewport(scroll.value),x=Math.min(rect.right-15,Math.max(rect.left+15,rect.left+rect.width/2)),y=rect.top+Math.min(90,rect.height/3)
  const doc=document as Document&{caretRangeFromPoint?:(x:number,y:number)=>Range|null;caretPositionFromPoint?:(x:number,y:number)=>{offsetNode:Node;offset:number}|null}
  const anchorFor=(node:Node,index:number)=>{const range=document.createRange();range.setStart(node,index);range.collapse(true);return {offset:offsetFor(node,index),top:range.getBoundingClientRect().top-rect.top}}
  const range=doc.caretRangeFromPoint?.(x,y);if(range&&body.value.contains(range.startContainer)&&!range.startContainer.parentElement?.closest('[hidden]'))return anchorFor(range.startContainer,range.startOffset)
  const pos=doc.caretPositionFromPoint?.(x,y);if(pos&&body.value.contains(pos.offsetNode)&&!pos.offsetNode.parentElement?.closest('[hidden]'))return anchorFor(pos.offsetNode,pos.offset)
  for(const node of nodes()){if(node.parentElement?.closest('[hidden]'))continue;const range=document.createRange();range.selectNodeContents(node);const r=range.getBoundingClientRect();if(r.bottom>rect.top+10&&r.top<rect.bottom&&r.right>rect.left&&r.left<rect.right)return anchorFor(node,0)}
  return viewAnchor||{offset:currentPosition.offset,top:42}
}
function layoutAnchor(){const anchor=viewAnchor||readAnchor();viewAnchor={...anchor};currentPosition.offset=anchor.offset;restoring=true;restoreRevision++;return {...anchor}}
function windowResized(){if(!body.value||!scroll.value)return;const anchor=layoutAnchor();void nextTick(()=>restoreAnchor(anchor))}
function captureOffset(){return (viewAnchor||readAnchor()).offset}
function chapterMediaLoaded(){
  const host=scroll.value
  if(host&&!chapterLength.value){restoreAnchor({offset:0,top:0});return}
  if(host&&chapterEndScroll!==null){
    const position=settings.mode==='page'?host.scrollLeft:host.scrollTop
    // 上一章的插图可能稍后撑开正文。读者仍停在原落点时跟随到新的章尾。
    if(Math.abs(position-chapterEndScroll)<2){restoreAnchor({offset:currentPosition.offset,top:42},'end');return}
    chapterEndScroll=null
  }
  syncPageNavigation()
}
function syncPageNavigation(){
  const host=scroll.value
  // 目录跳到最后一章并不等于到达末屏。滚动、分页和短章按实际可见范围判断。
  nearChapterEnd.value=!!host&&host.clientHeight>0&&host.scrollTop+host.clientHeight>=host.scrollHeight-2
  const finalChapter=content.value&&chapter.value+1===book.value?.chapters.length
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
function updateAnalysisOffset(currentOffset=readAnchor().offset){
  const host=scroll.value;if(!host||!body.value)return
  const rect=textViewport(host),doc=document as Document&{caretRangeFromPoint?:(x:number,y:number)=>Range|null}
  const range=doc.caretRangeFromPoint?.(rect.right-50,rect.bottom-20)
  if(range&&body.value.contains(range.startContainer))analysisOffset.value=Math.max(currentOffset,offsetFor(range.startContainer,range.startOffset))
  else analysisOffset.value=currentOffset
  if(host.scrollTop+host.clientHeight>=host.scrollHeight-3&&settings.mode==='scroll')analysisOffset.value=content.value?.text.length||analysisOffset.value
}
function markPosition(advanceAtEnd=false){
  syncPageNavigation();positionSelectionToolbar()
  const host=scroll.value
  if(!host||restoring||loading.value||chapterLoading.value||!book.value)return
  if(lastWidth&&lastHeight&&(Math.abs(host.offsetWidth-lastWidth)>1||Math.abs(host.offsetHeight-lastHeight)>1))return
  const reachedBottom=settings.mode==='scroll'&&host.scrollHeight>host.clientHeight+2&&host.scrollTop+host.clientHeight>=host.scrollHeight-2
  if(!chapterLength.value){
    const paged=settings.mode==='page'
    const extent=paged?host.scrollWidth-host.clientWidth:host.scrollHeight-host.clientHeight
    const pixels=paged?host.scrollLeft:host.scrollTop
    const fraction=advanceAtEnd||reachedBottom?1:extent>2?Math.min(1,Math.max(0,pixels/extent)):currentPosition.scroll
    if(currentPosition.scroll===fraction)return
    currentPosition.scroll=fraction
  }else if(chapter.value===book.value.chapters.length-1&&(advanceAtEnd||reachedBottom)){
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
function pdfPosition(value:ReaderPosition){
  void reportOpened()
  const viewport=pdf.value?.$el.querySelector('.pdf-scroll') as HTMLElement|null
  endVisible.value=!!(value.page===book.value?.chapter_count&&viewport&&value.scroll+viewport.clientHeight>=viewport.scrollHeight-2)
  Object.assign(pdfState,value);page.value=value.page
  Object.assign(currentPosition,{page:value.page,zoom:value.zoom,scroll:value.scroll})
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
    if(online)await api(path()+'/finish',{generation:props.generation})
    else await api('/books/organize',{generation:props.generation,book_ids:[current.id],action:'status',status:'read',group_ids:group?[group.id]:[]})
    current.status='read'
    if(group)current.group_ids.push(group.id)
    finishDialog.value?.close()
    notice.value=group?'已标为已读，并加入「已读完」分组。':'已标为已读。'
    emit('changed')
  }catch(e){finishError.value=fail(e)}
  finally{finishing.value=false}
}
function pdfSelection(value:ReaderSelection|null){selection.value=value?{quote:value.quote,offset:0,chapter:value.page-1}:null}
function clearSelection(){selection.value=null;window.getSelection()?.removeAllRanges()}
function positionSelectionToolbar(){
  const panel=selectionToolbar.value,host=readingSurface.value,viewport=scroll.value,picked=window.getSelection()
  if(!panel||!host||!viewport||!picked?.rangeCount||!body.value?.contains(picked.anchorNode))return
  const surface=host.getBoundingClientRect(),paper=textViewport(viewport),rects=Array.from(picked.getRangeAt(0).getClientRects()).filter(rect=>rect.width&&rect.bottom>paper.top&&rect.top<paper.bottom&&rect.right>paper.left&&rect.left<paper.right)
  if(!rects.length){panel.style.visibility='hidden';return}panel.style.visibility=''
  const first=rects[0],last=rects.at(-1)!,width=panel.offsetWidth,height=panel.offsetHeight
  const minTop=paper.top-surface.top+8,maxTop=Math.max(minTop,paper.bottom-surface.top-height-8)
  const above=first.top-surface.top-height-8,below=last.bottom-surface.top+8
  selectionToolbarPosition.left=Math.max(8,Math.min((first.left+first.right)/2-surface.left-width/2,surface.width-width-8))+'px'
  selectionToolbarPosition.top=Math.max(minTop,Math.min(above>=minTop?above:below,maxTop))+'px'
}
watch(selection,()=>{void nextTick(positionSelectionToolbar)})
function selectionChanged(event:MouseEvent){
  const picked=window.getSelection();if(!picked||picked.isCollapsed||!body.value?.contains(picked.anchorNode)||!body.value.contains(picked.focusNode)){if(event.target instanceof Node&&body.value?.contains(event.target))selection.value=null;return}
  const raw=picked.toString(),quote=raw.trim();if(!quote)return
  const range=picked.getRangeAt(0);selection.value={quote,offset:offsetFor(range.startContainer,range.startOffset)+raw.length-raw.trimStart().length,chapter:chapter.value}
}
async function copySelection(){if(selection.value)try{await navigator.clipboard.writeText(selection.value.quote);notice.value='选文已复制。'}catch{error.value='复制失败，请手动复制选文。'}}
async function flush(checkClosing=true){
  if(checkClosing&&finishing.value)throw new Error('正在保存读完状态，请稍后再离开。')
  clearTimeout(saveTimer)
  if(checkClosing&&(annotationBusy.value||bookmarkBusy.value))throw new Error('正在保存阅读标记，请稍后再离开。')
  if(checkClosing&&modal.value==='annotation'&&(annotationBody.value.trim()||noteId.value))throw new Error('摘录笔记尚未保存，请先保存或取消。')
  if(checkClosing)await checkAssistant()
  if(checkClosing&&searchBusy.value&&!searchId.value)throw new Error('正在启动搜索，请稍候再离开。')
  if(checkClosing&&searchBusy.value&&searchId.value)await cancelSearch()
  await saveSettings()
  if(writing){await writing;if(positionRevision!==savedRevision||pendingSeconds)await flush(checkClosing);return}
  if(!book.value||online&&!content.value||!pendingWrite&&positionRevision===savedRevision&&!pendingSeconds)return
  if(!pendingWrite){const seconds=Math.min(60,pendingSeconds);pendingSeconds-=seconds;const request_id=globalThis.crypto?.randomUUID?.()||('state-'+Date.now()+'-'+Math.random().toString(36).slice(2));pendingWrite={revision:positionRevision,payload:{generation:props.generation,request_id,session_id:sessionId,chapter:currentPosition.chapter,...stableChapter(currentPosition.chapter),...(online?{anchor:passage(content.value!.text,currentPosition.offset)}:{}),offset:currentPosition.offset,page:currentPosition.page,zoom:currentPosition.zoom,scroll:currentPosition.scroll,chapter_length:isPdf.value?0:chapterLength.value,duration_seconds:seconds}}}
  const current=pendingWrite;saving.value=true
  const operation=(async()=>{try{storePending(current.payload);await api(path()+'/state',current.payload);clearPending(current.payload.request_id,current.payload.generation);if(pendingWrite===current)pendingWrite=null;savedRevision=current.revision;if(book.value){const p=current.payload;book.value.state={chapter:p.chapter,offset:p.offset,page:p.page,zoom:p.zoom,scroll:p.scroll,updated_at:new Date().toISOString()};const position=isPdf.value?p.page:p.chapter+(p.chapter_length?p.offset/p.chapter_length:Math.min(1,p.scroll));book.value.progress=Math.min(100,Math.max(0,100*position/Math.max(1,book.value.chapter_count)))}emit('changed')}finally{saving.value=false}})()
  writing=operation;try{await operation}finally{if(writing===operation)writing=null}
  if(pendingWrite||positionRevision!==savedRevision||pendingSeconds)await flush(checkClosing)
}
async function goBack(){try{await flush();await setReaderFullscreen(false);emit('back')}catch(e){error.value=fail(e)}}
async function goTo(index:number,offset=0,fraction?:number){
  if(!book.value||index<0||index>=book.value.chapters.length)return false
  if(!await loadChapter(index,offset,fraction,true))return false
  positionRevision++
  clearTimeout(saveTimer)
  saveTimer=setTimeout(()=>{void flush(false).catch(e=>{error.value=fail(e)})},900)
  return true
}
type Lookup={chapter:number;chapter_id?:string;offset:number;top:number;scroll:number;pdf?:ReaderPosition}
const historyKey='inkdesk.reader.return.'+props.generation+':'+props.bookId
const previousPlaces=ref<Lookup[]>([]),nextPlaces=ref<Lookup[]>([])
try{
  const stored=JSON.parse(localStorage.getItem(historyKey)||'[]')
  if(Array.isArray(stored))previousPlaces.value=stored.filter(p=>Number.isInteger(p?.chapter)&&Number.isFinite(p.offset)&&Number.isFinite(p.top)&&Number.isFinite(p.scroll)&&(!p.pdf||Number.isInteger(p.pdf.page)&&Number.isFinite(p.pdf.scroll)&&p.pdf.zoom>=.25&&p.pdf.zoom<=4)).slice(-30)
}catch{}
function savePlaces(){
  try{localStorage.setItem(historyKey,JSON.stringify(previousPlaces.value))}
  catch{error.value='无法在本机保留跳转历史，当前阅读位置仍会正常保存。'}
}
function currentPlace():Lookup{
  const anchor=isPdf.value?{offset:0,top:0}:viewAnchor||readAnchor()
  return {chapter:chapter.value,...stableChapter(chapter.value),...anchor,scroll:currentPosition.scroll,pdf:pdf.value?.position()}
}
function rememberPlace(place:Lookup){
  const list=previousPlaces.value
  if(JSON.stringify(list.at(-1))!==JSON.stringify(place))list.push(place)
  if(list.length>30)list.shift()
  nextPlaces.value=[];savePlaces()
}
function rememberPdf(origin:ReaderPosition){rememberPlace({...currentPlace(),scroll:origin.scroll,pdf:origin})}
const moving=ref(false)
async function revisit(back=true){
  const from=back?previousPlaces.value:nextPlaces.value,to=back?nextPlaces.value:previousPlaces.value
  const dest=from.at(-1)
  if(!dest||moving.value||chapterLoading.value)return
  const current=currentPlace()
  moving.value=true
  try{
    if(dest.pdf){
      if(!await pdf.value?.goTo(dest.pdf.page,'',dest.pdf))return
    }else{
      const index=online&&dest.chapter_id?book.value?.chapters.find(c=>c.id===dest.chapter_id)?.index:dest.chapter
      if(index===undefined){notice.value='跳转记录对应的章节已失效。';return}
      if(!await goTo(index,dest.offset))return
      currentPosition.scroll=dest.scroll
      restoreAnchor(dest)
    }
    from.pop();to.push(current);savePlaces()
  }finally{moving.value=false}
}
let highlightTimer:number
function rangeAt(offset:number,quote:string,insensitive=false,all=nodes()):Range|null{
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
      return (insensitive?actual.toLowerCase()===quote.toLowerCase():actual===quote)?range:null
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
    const range=rangeAt(pos,item.quote,false,all)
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
async function jumpFromSidebar(index:number,offset=0,quote='',fragment?:string,fromSearch=false){
  if(moving.value||chapterLoading.value)return
  const close=drawerOpen.value
  if(close&&right.value==='assistant'){
    try{await checkAssistant()}catch(e){error.value=fail(e);return}
  }
  const origin=currentPlace()
  if(isPdf.value){
    if(await pdf.value?.goTo(index+1,quote))rememberPlace(origin)
    return
  }
  if(!await goTo(index,offset))return
  rememberPlace(origin)
  if(close){
    left.value=null;right.value=null
    await nextTick()
    scroll.value?.focus({preventScroll:true})
  }
  if(fragment){
    const target=Array.from(body.value?.querySelectorAll<HTMLElement>('[data-anchor]')||[]).find(n=>n.dataset.anchor===fragment)
    if(target){
      const range=document.createRange();range.selectNodeContents(target)
      restoreAnchor({offset:offsetFor(range.startContainer,range.startOffset),top:64})
      if(scroll.value&&settings.mode==='scroll')scroll.value.scrollTop+=target.getBoundingClientRect().top-scroll.value.getBoundingClientRect().top-64
      flash(range)
    }else notice.value='已打开对应章节，未找到该脚注。'
  }else if(quote){
    if(online&&content.value&&!fromSearch){
      const found=locatePassage(content.value.text,{before:'',after:quote},offset)
      if(found!==undefined&&found!==offset){
        offset=found
        restoreAnchor({offset,top:42})
      }
    }
    const range=rangeAt(offset,quote,fromSearch)
    if(range)flash(range)
    else notice.value='已回到记录位置，未找到完整原句，请对照正文核对。'
  }
}
async function jump(pageNumber:number,offset=0){await jumpFromSidebar(Math.max(0,pageNumber-1),offset)}
function movePage(delta:number){if(settings.mode==='page'&&scroll.value){const atStart=scroll.value.scrollLeft<=2,atEnd=scroll.value.scrollLeft+pageWidth(scroll.value)>=scroll.value.scrollWidth-3;if(delta<0&&atStart&&chapter.value>0){void goTo(chapter.value-1,-1);return}if(delta>0&&atEnd&&chapter.value+1<(book.value?.chapters.length||0)){void goTo(chapter.value+1);return}scroll.value.scrollBy({left:delta*pageWidth(scroll.value),behavior:'smooth'})}else if(delta<0&&chapter.value>0)void goTo(chapter.value-1);else if(delta>0&&chapter.value+1<(book.value?.chapters.length||0))void goTo(chapter.value+1)}
let lastWheelAt=0,lastWheelPageAt=0,boundaryDirection=0,keyBoundaryDirection=0,lastChapterInputAt=0
let wheelCrossDirection=0
function inputBoundary(delta:number,fresh:boolean){
  const canMove=delta<0?chapter.value>0:chapter.value+1<(book.value?.chapters.length||0)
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
  const edge=delta<0?host.scrollTop<=1:host.scrollTop+host.clientHeight>=host.scrollHeight-2
  if(!edge){wheelCrossDirection=0;return}
  event.preventDefault()
  const target=chapter.value+delta
  // 一屏以内的短章两端重合，触摸板同一次惯性滚动只跨过一个边界。
  if(wheelCrossDirection===delta&&!fresh&&host.scrollHeight<=host.clientHeight+2)return
  if(delta>0&&target===book.value?.chapters.length){markPosition(true);return}
  if(settings.scrollChapterBoundary==='stop'||target<0||target>=(book.value?.chapters.length||0))return
  wheelCrossDirection=delta
  void goTo(target,delta<0?-1:0).then(opened=>{if(!opened)wheelCrossDirection=0})
}
function readerKey(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing)return
  if(removeNoteDialog.value?.open||finishDialog.value?.open)return
  if(event.key==='Escape'&&left.value==='notes'&&noteQuery.value&&(event.target as HTMLElement)?.matches('.book-side-input')){
    event.preventDefault();noteQuery.value='';return
  }
  if(modal.value==='annotation'&&event.key==='Escape'){event.preventDefault();cancelAnnotation();return}
  if(!modal.value&&!document.querySelector('[aria-modal="true"],:popover-open')&&!(event.target as HTMLElement)?.closest('textarea,[contenteditable=true],.book-reader-assistant')){
    if(event.altKey&&['ArrowLeft','ArrowRight'].includes(event.key)){
      event.preventDefault();if(!event.repeat)void revisit(event.key==='ArrowLeft');return
    }
    if(!isPdf.value&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'){
      event.preventDefault()
      if(left.value!=='search'||!showLeft.value)void setLeft('search')
      void nextTick(()=>{const field=leftPane.value?.querySelector<HTMLInputElement>('.book-search-form input');field?.focus();field?.select()})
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
  const line=parseFloat(getComputedStyle(body.value||host).lineHeight)||settings.fontSize*settings.lineHeight
  const step=event.key.startsWith('Page')||settings.arrowStep==='page'?host.clientHeight*.9:settings.arrowStep==='half'?host.clientHeight*.5:line*settings.arrowLines
  host.scrollBy({top:delta*step,behavior:'instant'})
}
function readerPointer(event:PointerEvent){active();if(!(event.target as Element)?.closest('.book-operation-popover,.book-operations-trigger'))operationsOpen.value=false}
async function addBookmark(){
  if(!book.value||bookmarkBusy.value||chapterLoading.value)return
  const pos=isPdf.value?page.value-1:chapter.value,offset=isPdf.value?0:captureOffset()
  if(book.value.bookmarks.some(mark=>mark.chapter===pos&&mark.offset===offset)){notice.value='当前位置已有书签。';return}
  bookmarkBusy.value=true
  try{
    const text=body.value?.textContent||''
    const excerpt=text.slice(Math.min(offset,Math.max(0,text.length-35))).replace(/\s+/g,' ').trim().slice(0,35)
    const title=isPdf.value?'第 '+page.value+' 页':chapterTitle.value.slice(0,145)+(excerpt?' · '+excerpt:'')
    const mark=await api<BookMark>(path()+'/bookmarks',{generation:props.generation,chapter:pos,...stableChapter(pos),offset,title,
      ...(online?{quote:passage(text,offset)?.after||''}:{})})
    book.value.bookmarks.push(mark);notice.value='已添加书签。'
  }catch(e){error.value=fail(e)}finally{bookmarkBusy.value=false}
}
const undoMark=ref<BookMark>(),annotationBusy=ref(false),annotationError=ref('')
const noteDraft=ref<BookSelection>(),noteId=ref(''),noteQuery=ref(''),removeNote=ref<BookAnnotation>()
const removeNoteDialog=ref<HTMLDialogElement>(),noteDialog=ref<HTMLDialogElement>()
const noteTerm=computed(()=>normalize(noteQuery.value))
const matchingNotes=computed(()=>book.value?.annotations.filter(item=>!noteTerm.value||
  normalize([item.quote,item.body,book.value?.chapters[item.chapter]?.title].join(' ')).includes(noteTerm.value))||[])
const matchingRelated=computed(()=>relatedNotes.value.filter(item=>!noteTerm.value||normalize(item.title).includes(noteTerm.value)))
let undoTimer:number,noteTimer:number,noteRequest=''
const searched=ref('')
watch(notice,value=>{
  clearTimeout(noteTimer)
  if(value)noteTimer=window.setTimeout(()=>{notice.value=''},8000)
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
    const {title,chapter,offset}=item
    if(!book.value.bookmarks.some(mark=>mark.chapter===chapter&&mark.offset===offset)){
      const mark=await api<BookMark>(path()+'/bookmarks',{generation:props.generation,title,chapter,...stableChapter(chapter),offset,...(online?{quote:item.quote}:{})})
      book.value.bookmarks.push(mark)
    }
    undoMark.value=undefined;notice.value='已恢复书签。'
  }catch(e){error.value=fail(e)}finally{bookmarkBusy.value=false}
}
const confirmDiscardNote=ref(false)
let originalNoteBody=''
function editNote(item?:BookAnnotation){
  const source=item||selection.value
  if(!source||annotationBusy.value)return
  noteDraft.value={quote:source.quote,offset:source.offset,chapter:source.chapter}
  noteId.value=item?.id||'';annotationBody.value=item?.body||''
  originalNoteBody=annotationBody.value;confirmDiscardNote.value=false
  noteRequest=crypto.randomUUID();annotationError.value=''
  modal.value='annotation';void nextTick(()=>noteDialog.value?.showModal())
}
function cancelAnnotation(){
  if(annotationBusy.value)return
  if(confirmDiscardNote.value){confirmDiscardNote.value=false;return}
  if(annotationBody.value!==originalNoteBody||annotationError.value){confirmDiscardNote.value=true;return}
  closeAnnotation()
}
function closeAnnotation(){
  noteDialog.value?.close();modal.value=null;noteDraft.value=undefined;annotationBody.value='';noteId.value=''
  confirmDiscardNote.value=false;originalNoteBody='';annotationError.value=''
}
async function saveAnnotation(){
  if(!book.value||!noteDraft.value||annotationBusy.value)return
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
    annotationBusy.value=false;closeAnnotation();clearSelection();notice.value='已保存摘录。'
  }catch(e){annotationError.value=fail(e)}finally{annotationBusy.value=false}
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
  const escaped=(s:string)=>s.replace(/([\\\x60*_[\]<>#!|])/g,'\\$1')
  const body=['# '+escaped(current.title)+' · 阅读摘录',...current.annotations.map(item=>{
    const source=isPdf.value?'第 '+(item.chapter+1)+' 页':(current.chapters[item.chapter]?.title||'正文')+' · 第 '+(item.offset+1)+' 字符'
    return ['## '+escaped(source),'> '+escaped(item.quote).replace(/\n/g,'\n> '),escaped(item.body)].filter(Boolean).join('\n\n')
  })].join('\n\n')
  const filename=current.title.replace(/[<>:"/\\|?*\u0000-\u001f]/g,'_').slice(0,90)+'-阅读摘录.md'
  try{
    if(window.__TAURI__){
      if(!await native<string|null>('save_markdown_export',{filename,body}))return
    }else{
      const url=URL.createObjectURL(new Blob([body],{type:'text/markdown;charset=utf-8'})),link=document.createElement('a')
      link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
    }
    notice.value='已导出本书全部摘录。'
  }catch(e){error.value=fail(e)}
}
function resultParts(quote:string){
  const q=searched.value,index=quote.toLowerCase().indexOf(q.toLowerCase())
  return index<0?[quote]:[quote.slice(0,index),quote.slice(index,index+q.length),quote.slice(index+q.length)]
}
async function doSearch(){
  if(!search.value.trim()||searchBusy.value)return
  searched.value=search.value.trim()
  searchBusy.value=true;searchFinished.value=false;searchId.value='';searchProgress.value={completed:0,total:0};results.value=[];error.value=''
  try{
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
    const started=await api<{id:string}>(path()+'/search/start',{generation:props.generation,query:search.value.trim()})
    searchId.value=started.id
    if(disposed){await cancelSearch();return}
    while(!disposed&&searchId.value===started.id){
      const result=await api<{status:string;items:typeof results.value;completed:number;total:number;error:string}>(path()+'/search/'+encodeURIComponent(started.id))
      results.value=result.items;searchProgress.value={completed:result.completed,total:result.total}
      if(['done','paused','failed'].includes(result.status)){searchFinished.value=true;if(result.status==='failed')error.value=result.error||'搜索未完成。';if(result.status==='paused')notice.value='搜索已取消，已找到的结果保留。';break}
      await new Promise(resolve=>setTimeout(resolve,700))
    }
  }catch(e){error.value=fail(e)}finally{searchBusy.value=false}
}
async function cancelSearch(){if(!searchId.value||searchCancelling.value)return;searchCancelling.value=true;try{await api(path()+'/search/'+encodeURIComponent(searchId.value)+'/cancel',{generation:props.generation})}finally{searchCancelling.value=false}}
async function requestCancelSearch(){try{await cancelSearch()}catch(e){error.value=fail(e)}}
async function importFont(){if(fontBusy.value||scopeBusy.value)return;try{const path=await native<string|null>('pick_font_file');if(!path)return;fontBusy.value=true;const font=await api<BookFont>('/books/fonts',{generation:props.generation,path});await loadFont(font);fontList.value=(await api<{items:BookFont[]}>('/books/fonts')).items;fontPreview.value=font;modal.value='font-preview';await nextTick();fontPreviewInput.value?.focus()}catch(e){error.value=fail(e)}finally{fontBusy.value=false}}
function applyPreviewFont(){if(scopeBusy.value||!fontPreview.value||!fontFamilies[fontPreview.value.id])return;cancelPendingFontChoice();settings.font=fontPreview.value.id;modal.value=null;fontPreview.value=null;notice.value='已应用所选阅读字体。';void nextTick(()=>fontImportButton.value?.focus())}
function cancelPreviewFont(){modal.value=null;fontPreview.value=null;void nextTick(()=>fontImportButton.value?.focus())}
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
  if(settingsWriting){await settingsWriting;if(pendingSettings)await saveSettings();return}
  if(!pendingSettings)return
  const value=pendingSettings;pendingSettings=null
  const operation=(async()=>{try{await api('/books/settings',{generation:props.generation,...value})}catch(e){if(!pendingSettings)pendingSettings=value;throw e}})()
  settingsWriting=operation;try{await operation}finally{if(settingsWriting===operation)settingsWriting=null}
  if(pendingSettings)await saveSettings()
}
function changedSettings(){
  if(loading.value||scopeBusy.value)return
  const anchor=layoutAnchor(),v=++settingsVersion;clearTimeout(settingsTimer)
  if(!isPdf.value)void nextTick(()=>restoreAnchor(anchor))
  pendingSettings={book_id:scope.value==='book'?props.bookId:null,settings:{...settings}}
  settingsTimer=setTimeout(async()=>{try{await saveSettings()}catch(e){if(v===settingsVersion)error.value=fail(e)}},600)
}
async function switchScope(value:'global'|'book',follow=false){
  if(scopeBusy.value||scope.value===value&&!follow)return
  const previous=scope.value,anchor=layoutAnchor()
  cancelPendingFontChoice();scopeBusy.value=true
  try{
    await saveSettings()
    if(follow)await api('/books/settings',{generation:props.generation,book_id:props.bookId,settings:{}})
    scope.value=value
    await loadSettings();await nextTick();restoreAnchor(anchor)
    if(follow)notice.value='本书已恢复跟随全局设置。'
  }catch(e){scope.value=previous;restoreAnchor(anchor);error.value=fail(e)}finally{scopeBusy.value=false}
}
async function applyLayout(layout:ReaderSettings){
  if(scopeBusy.value)return
  cancelPendingFontChoice()
  const font=fontList.value.find(f=>f.id===layout.font)
  try{
    if(font)await loadFont(font)
    if(layout.font!=='default'&&!font&&!localFonts.value.some(f=>f.value===layout.font))throw new Error()
    Object.assign(settings,layout)
  }catch{error.value='此排版使用的字体不可用，请重新选择字体。'}
}
function resetSettings(){if(scopeBusy.value)return;cancelPendingFontChoice();Object.assign(settings,defaultReaderSettings)}
watch(()=>[settings.mode,settings.chapterBoundary,settings.scrollChapterBoundary],()=>{boundaryDirection=0;keyBoundaryDirection=0;wheelCrossDirection=0;lastWheelAt=0})
watch(settings,changedSettings,{deep:true})
watch(scroll,element=>{
  resizeObserver?.disconnect();lastWidth=0;lastHeight=0
  if(!element||typeof ResizeObserver==='undefined')return
  resizeObserver=new ResizeObserver(()=>{
    // 版芯宽度固定时，窗口两侧留白仍会变化；侧栏判断使用整个阅读视口。
    const width=element.offsetWidth,height=element.offsetHeight
    readerWidth.value=width
    if((!lastWidth&&settings.mode==='page'||lastWidth&&lastHeight&&(width!==lastWidth||height!==lastHeight))&&!loading.value&&!chapterLoading.value){
      const anchor=layoutAnchor();void nextTick(()=>restoreAnchor(anchor))
    }
    lastWidth=width;lastHeight=height
  })
  resizeObserver.observe(element,{box:'border-box'})
})
let activeRemainderMs=0
function activityTick(){
  if(readerExtras.clock)clockTime.value=new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})
  const now=Date.now()
  if(!loading.value&&document.visibilityState==='visible'&&document.hasFocus()&&now-lastActivity<60000){
    activeRemainderMs+=Math.max(0,Math.min(10000,now-lastTick))
    const elapsed=Math.floor(activeRemainderMs/1000)
    activeRemainderMs-=elapsed*1000;pendingSeconds+=elapsed;sessionSeconds.value+=elapsed
  }
  lastTick=now
  if(pendingSeconds>=30){positionRevision++;void flush(false).catch(e=>{error.value=fail(e)})}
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
  clearTimeout(highlightTimer);clearTimeout(undoTimer);clearTimeout(noteTimer)
  highlights?.delete('book-location');highlights?.delete('book-notes')
  document.removeEventListener('fullscreenchange',fullscreenChanged)
  window.removeEventListener('wheel',watchReadingInput,true);window.removeEventListener('keydown',watchReadingInput,true)
  window.removeEventListener('blur',resetReadingSample);window.removeEventListener('pointerdown',resetReadingSample)
})
onBeforeUnmount(()=>{disposed=true;resizeObserver?.disconnect();clearTimeout(saveTimer);clearTimeout(settingsTimer);clearInterval(activityTimer);window.removeEventListener('pointerdown',readerPointer);window.removeEventListener('keydown',readerKey);window.removeEventListener('wheel',active);window.removeEventListener('resize',windowResized);if(positionRevision!==savedRevision||pendingSeconds||pendingSettings||pendingWrite)void flush(false).catch(()=>{})})
defineExpose({flush,jump})
</script>

<template>
<section class="book-reader" :class="[{'book-immersive':immersive,'tools-open':toolsOpen,'panel-open':panelOpen,'drawer-open':drawerOpen,'reader-flat-paper':!settings.paperShadow,'reader-dimmed':settings.brightness<100},'reader-theme-'+settings.theme]" :style="{...themeStyle,'--reader-width':settings.width+'px','--top-tools-height':topToolsHeight+'px','--bottom-tools-height':bottomToolsHeight+'px'}" @mouseup="selectionChanged" @pointermove="trackToolEdge" @pointerleave="pointerAtTools=false" @keydown.capture="revealKeyboardTools">
  <header ref="topTools" class="book-reader-toolbar" data-tauri-drag-region>
    <div class="book-reader-identity">
      <button class="book-tool" title="返回书架" aria-label="返回书架" @click="goBack"><ArrowLeft/><span v-if="!immersive">返回书架</span></button>
      <template v-if="immersive">
        <strong class="book-toolbar-title" :title="book?.title">{{book?.title}}<template v-if="online"> · {{book?.source_name}}</template></strong>
        <button v-if="online&&book?.allow_download&&book.source_enabled&&!currentChapter?.missing&&!currentChapter?.downloaded" :disabled="addingChapter||chapterLoading" class="book-tool" title="下载当前章节" aria-label="下载当前章节" @click="downloadCurrent"><Download/></button>
        <button class="book-tool" :class="{active:currentBookmark}" :disabled="bookmarkBusy||chapterLoading" :title="currentBookmark?'当前位置已有书签':'添加当前位置书签'" aria-label="添加当前位置书签" @click="addBookmark"><component :is="currentBookmark?BookmarkCheck:Bookmark"/></button>
        <button class="book-tool" :title="fullscreen?'退出全屏':'全屏阅读'" :aria-label="fullscreen?'退出全屏':'全屏阅读'" :aria-pressed="fullscreen" @click="toggleFullscreen"><component :is="fullscreen?Minimize:Maximize"/></button>
        <div class="book-reading-time" :title="book?.title"><span v-if="readerExtras.clock">{{clockTime}}</span><span v-else>本次阅读 {{Math.floor(sessionSeconds/60)}} 分钟</span><span title="根据本次持续阅读的速度估算">本章剩余 {{remainingTime}}</span></div>
      </template>
      <template v-else><span class="book-toolbar-separator"></span><strong>{{book?.title||'阅读书籍'}}</strong><span class="books-muted">{{book?.author}}</span></template>
    </div>
    <nav v-if="previousPlaces.length||nextPlaces.length" class="book-reader-tools book-travel" aria-label="查阅历史">
      <button v-if="previousPlaces.length" class="book-tool" title="返回原阅读位置（Alt + ←）" aria-label="返回原阅读位置" :disabled="moving" @click="revisit()"><ChevronLeft/><span>返回原处</span></button>
      <button v-if="nextPlaces.length" class="book-tool" title="前进（Alt + →）" aria-label="前进" :disabled="moving" @click="revisit(false)"><ChevronRight/></button>
    </nav>
    <nav class="book-reader-tools book-quick-nav" aria-label="书籍工具">
      <button v-if="offerFinish" class="book-tool active book-finish-trigger" title="已到末尾，标为已读" aria-label="标为已读" @click="finishDialog?.showModal()"><Check/>标为已读</button>
      <button v-for="tab in navigationTabs" :key="tab.key" class="book-tool" :class="{active:left===tab.key}" :aria-expanded="showLeft&&left===tab.key" :aria-label="tab.label" :title="tab.label" @click="setLeft(tab.key)">
        <component :is="tab.icon"/><span v-if="tab.key==='toc'">目录</span>
      </button>
      <button v-if="!isPdf" class="book-tool" :class="{active:left==='search'}" :aria-expanded="left==='search'" aria-label="搜索" :title="online?'搜索已下载章节':'全书搜索'" @click="setLeft('search')"><Search/></button>
    </nav>
    <div class="book-reader-tools book-window-tools">
      <button v-if="!isPdf" class="book-tool book-operations-trigger" :class="{selected:operationsOpen}" :aria-expanded="operationsOpen" aria-label="阅读操作" title="阅读操作" @click="operationsOpen=!operationsOpen"><MousePointer2/></button>
      <button v-if="!isPdf" class="book-tool" :class="{selected:right==='settings'}" :aria-expanded="right==='settings'" aria-label="排版" title="阅读选项 · 排版" @click="setRight('settings')"><Settings2/><span>排版</span></button>
      <button v-if="!online" class="book-tool" :class="{selected:right==='assistant'}" :aria-expanded="right==='assistant'" aria-label="阅读助手" title="阅读助手" @click="setRight('assistant')"><MessageCircle/><span>阅读助手</span></button><slot name="window-controls"/>
    </div>
  </header>
  <dialog ref="finishDialog" class="book-finish-dialog" aria-label="确认读完" @cancel.prevent="dismissFinish" @keydown.stop>
    <h2>读完这本书了吗？</h2>
    <p>确认后将《{{book?.title}}》标为已读，保留阅读记录和笔记。</p>
    <label v-if="finishedGroup"><input v-model="joinFinished" type="checkbox" :disabled="finishing">同时加入「已读完」分组</label>
    <p v-if="finishError" role="alert">{{finishError}}</p>
    <footer><button :disabled="finishing" @click="dismissFinish">暂不标记</button><button class="primary" :disabled="finishing||!offerFinish" @click="finishBook">{{finishing?'正在保存…':'确认读完'}}</button></footer>
  </dialog>
  <div v-if="error" class="books-alert" role="alert"><span>{{error}}</span><button v-if="content&&failedNavigation?.message===error" :disabled="chapterLoading" @click="goTo(failedNavigation.index,failedNavigation.offset,failedNavigation.fraction)">重试切章</button><button class="book-feedback-close" aria-label="关闭错误提示" title="关闭提示" @click="error=''"><X/></button></div>
  <div v-if="undoMark" class="book-reader-notice" role="status"><span>已移除书签</span><button :disabled="bookmarkBusy" @click="restoreBookmark">撤销</button></div>
  <div v-else-if="notice" class="book-reader-notice" role="status"><span>{{notice}}</span><button class="book-feedback-close" aria-label="关闭提示" title="关闭提示" @click="notice=''"><X/></button></div>
  <div v-if="loading" class="books-empty book-reader-loading">正在打开书籍…</div>
  <div v-else-if="!book" class="books-empty"><strong>暂时无法打开书籍</strong><button @click="load">重新打开</button></div>
  <main v-else-if="book" class="book-reader-main">
    <div v-if="drawerOpen" class="book-drawer-shade" aria-hidden="true" @click="dismissBackdrop"></div>
    <aside v-if="showLeft" ref="leftPane" class="book-reader-sidebar book-reader-left" tabindex="-1" aria-label="书籍导航">
      <header class="book-nav-summary">
        <div class="book-nav-cover" aria-hidden="true">
          <img v-if="book.cover_url&&book.cover_url!==failedCover" :src="book.cover_url" alt="" @error="failedCover=book.cover_url!"><span v-else>{{book.title}}</span>
        </div>
        <div class="book-nav-identity">
          <strong :title="book.title">{{book.title}}</strong><span v-if="book.author" :title="book.author">{{book.author}}</span>
          <small :title="book.source_name"><template v-if="online">{{book.source_name}} · </template>已读 {{Math.floor(book.duration_seconds/60)}} 分钟</small>
          <button v-if="!isPdf" class="book-nav-search" :aria-expanded="left==='search'" @click="setLeft('search')"><Search/>{{online?'搜索离线正文':'全书搜索'}}</button>
        </div>
        <button class="book-nav-close" aria-label="收起书籍导航" title="收起" @click="dismissPanel('left')"><X/></button>
      </header>
      <nav class="book-nav-tabs" aria-label="书籍导航栏目">
        <button v-for="tab in navigationTabs" :key="tab.key" :aria-pressed="left===tab.key" @click="tab.key==='toc'?openCurrentChapter():left!==tab.key&&setLeft(tab.key)">{{tab.label}}</button>
      </nav>
      <template v-if="left==='toc'">
        <input v-model="tocSearch" class="book-side-input" type="search" :placeholder="isPdf?'搜索目录':'搜索章节'" aria-label="搜索章节">
        <div ref="tocList" class="book-side-list book-chapter-list" aria-label="章节列表">
          <template v-for="(item,index) in filteredChapters" :key="isPdf?index:item.index">
          <button v-if="!isPdf&&!tocSearch&&volumes.get(item.index)===item.index" class="reader-volume" :aria-expanded="!collapsedVolumes.has(item.index)" @click="foldVolume(item.index)">{{collapsedVolumes.has(item.index)?'展开':'收起'}}本卷</button>
          <button :class="{active:item===activeEntry}" :aria-current="item===activeEntry?'location':undefined" @click="jumpFromSidebar(item.index)">
            <span>{{item.title}}</span><small>{{online&&book.chapters[item.index]?.downloaded?'离线 · ':''}}{{item.index+1}}</small>
          </button>
          </template>
          <div v-if="!filteredChapters.length" class="book-side-empty">没有匹配的条目。</div>
        </div>
      </template>
      <template v-else-if="left==='bookmarks'">
        <button class="book-side-add" @click="addBookmark">＋ 添加当前位置</button>
        <div v-if="!book.bookmarks.length" class="book-side-empty">还没有书签。</div>
        <div v-else class="book-side-list">
          <div v-for="item in book.bookmarks" :key="item.id" class="book-side-entry">
            <button @click="jumpFromSidebar(item.chapter,item.offset,item.quote)">{{item.title}}<small v-if="!isPdf">章内位置 {{item.offset+1}}</small></button>
            <button aria-label="删除书签" :disabled="bookmarkBusy" @click="deleteBookmark(item)"><X/></button>
          </div>
        </div>
      </template>
      <template v-else-if="left==='notes'">
        <input v-model="noteQuery" type="search" class="book-side-input" aria-label="搜索本书摘录" placeholder="搜索摘录、心得、章节或笔记名"/>
        <button class="book-side-add" :disabled="!book.annotations.length" @click="exportNotes">导出全部摘录为 Markdown</button>
        <div class="book-side-list">
          <div class="book-side-heading">阅读摘录 · {{matchingNotes.length}}</div>
          <div v-if="!matchingNotes.length" class="book-side-empty">{{noteQuery?'没有匹配的摘录。':'选中正文后可保存摘录。'}}</div>
          <div v-for="item in matchingNotes" :key="item.id" class="book-side-entry book-note-entry">
            <button @click="jumpFromSidebar(item.chapter,item.offset,item.quote)"><strong>{{item.quote}}</strong><small>{{item.body}}</small></button>
            <button aria-label="编辑心得" @click="editNote(item)"><Highlighter/></button>
            <button aria-label="删除摘录" @click="requestDeleteNote(item)"><X/></button>
          </div>
          <div v-if="!online" class="book-side-heading">关联笔记 · {{matchingRelated.length}}</div>
          <div v-if="!online&&!matchingRelated.length" class="book-side-empty">{{noteTerm?'没有匹配的笔记。':'暂无关联笔记。'}}</div>
          <button v-for="item in matchingRelated" :key="item.id" @click="emit('open-material',item.id)"><strong>{{item.title}}</strong><small>{{date(item.updated_at,'date')}}</small></button>
        </div>
      </template>
      <template v-else-if="left==='sessions'"><div v-if="!sessions.length" class="book-side-empty">暂无阅读记录。</div><div v-else class="book-side-list"><div v-for="item in sessions" :key="item.id" class="book-side-entry"><span>{{date(item.started_at,'full')}}<small>阅读约 {{Math.floor(item.duration_seconds/60)}} 分钟</small></span></div></div></template>
      <template v-else><form class="book-search-form" @submit.prevent="doSearch"><input v-model="search" :placeholder="online?'只搜索已下载的章节':'搜索书中内容'" aria-label="搜索书中内容"><button :disabled="searchBusy">搜索</button></form><div v-if="searchBusy" class="book-side-empty">正在搜索<span v-if="searchProgress.total"> {{searchProgress.completed}} / {{searchProgress.total}} 章</span>… <button v-if="!online" :disabled="searchCancelling||!searchId" @click="requestCancelSearch">取消</button></div><div class="book-side-list book-result-list"><button v-for="(item,i) in results" :key="i" @click="jumpFromSidebar(item.chapter,item.offset,searched,undefined,true)"><strong>{{book.chapters.find(c=>c.index===item.chapter)?.title||'正文'}}</strong><small><template v-for="(part,j) in resultParts(item.quote)" :key="j"><mark v-if="j===1">{{part}}</mark><template v-else>{{part}}</template></template></small></button><div v-if="!results.length&&!searchBusy" class="book-side-empty">{{searchFinished?'没有找到匹配内容。':'输入关键词并搜索。'}}</div><div v-if="results.length>=100" class="book-side-empty">最多显示 100 条结果，请缩小搜索范围。</div></div></template>
    </aside>
    <div v-if="isPdf" class="book-pdf-host"><PdfReader ref="pdf" :initial-quote="initialSourceQuote" @lookup="rememberPdf" :book-directory-open="showLeft&&left==='toc'" @toggle-book-directory="setLeft('toc')" :url="'/api/books/'+encodeURIComponent(book.id)+'/file'" :title="book.title" :initial-state="pdfState" @state="pdfPosition" @selection="pdfSelection"/><div v-if="selection" class="book-pdf-selection book-selection-actions"><button @click="editNote()">添加摘录</button><button @click="copySelection">复制</button><button @click="right!=='assistant'&&setRight('assistant')">解释选文</button></div></div>
    <div v-else ref="readingSurface" class="book-reading-surface" :class="'theme-'+settings.theme" @click="togglePaperTools">
      <div ref="scroll" :inert="drawerOpen" :class="pageClass" :style="contentStyle" tabindex="0" aria-label="书籍正文" @wheel="readingWheel" @scroll="markPosition()" @load.capture="chapterMediaLoaded" @error.capture="chapterMediaLoaded">
        <article v-if="content" class="book-chapter" :aria-busy="chapterLoading"><h1 v-if="showChapterHeading">{{content.title}}</h1><div v-if="settings.style==='original'&&content.original_css" v-html="'<style>'+content.original_css+'</style>'"></div><div ref="body" class="book-chapter-text book-epub-content" @click="clickText" @keydown.enter="activateLink" v-html="chapterHtml"></div></article>
        <div v-else-if="chapterLoading" class="books-empty">正在打开章节…</div>
        <div v-else class="books-empty"><button @click="load">重新打开章节</button></div>
      </div>
      <div v-if="selection" ref="selectionToolbar" :inert="drawerOpen" class="book-selection-actions" :style="selectionToolbarPosition" role="toolbar" aria-label="选文操作" @mousedown.prevent><button @click="editNote()"><Highlighter/>添加摘录</button><button @click="copySelection"><Copy/>复制</button><button v-if="!online" @click="right!=='assistant'&&setRight('assistant')"><MessageCircle/>解释选文</button><button class="book-selection-close" aria-label="取消选文" title="取消选文" @click="clearSelection"><X/></button></div>
      <div v-if="readerExtras.line&&!toolsOpen" class="book-focus-line" :style="{width:livePercent+'%'}" aria-hidden="true"></div>
      <nav ref="bottomTools" class="book-page-actions" aria-label="阅读导航">
        <button class="book-nav-arrow" :disabled="chapterLoading||saving||firstPosition" :title="settings.mode==='page'?'上一页':'上一章'" :aria-label="settings.mode==='page'?'上一页':'上一章'" @click="movePage(-1)"><ChevronLeft/></button>
        <button v-if="settings.mode==='page'" class="book-chapter-arrow" :disabled="chapterLoading||saving||chapter===0" title="上一章" aria-label="上一章" @click="goTo(chapter-1)"><ChevronsLeft/></button>
        <div class="book-progress-controls">
        <input class="book-progress-slider" type="range" min="0" max="100" step="0.1" :value="shownPercent" :style="{'--book-percent':shownPercent+'%'}" :disabled="chapterLoading" aria-label="全书阅读进度" :aria-valuetext="shownPercent.toFixed(1)+'%，'+shownTitle" @input="seekPreview=($event.target as HTMLInputElement).valueAsNumber" @change="seekToPercent" @pointercancel="seekPreview=null" @blur="seekPreview=null">
        <span class="book-progress-percent" :title="readerExtras.chapter?'本章进度':'全书进度'">{{readerExtras.chapter?'本章 '+Math.min(100,100*(chapterLength?currentPosition.offset/chapterLength:currentPosition.scroll)).toFixed(1)+'%':shownPercent.toFixed(1)+'%'}}</span>
        <button class="book-location-button" :title="shownTitle+' · 定位当前章节'" :aria-expanded="left==='toc'" :aria-label="'目录 · '+shownTitle" @click="openCurrentChapter">
          <List/><span class="book-location-title">{{shownTitle}}</span><span>{{shownChapter+1}} / {{book.chapters.length}} 章</span>
        </button>
        <span v-if="settings.mode==='page'&&seekPreview===null" class="book-page-count">{{pageNavigation.page}} / {{pageNavigation.total}} 页</span>
        <button v-if="nearChapterEnd&&book.chapters[chapter+1]&&seekPreview===null" class="book-next-teaser" :title="'下一章 · '+book.chapters[chapter+1].title" :disabled="chapterLoading||saving" @click="goTo(chapter+1)">下一章 · {{book.chapters[chapter+1].title}}</button>
        <span class="book-footer-save" title="本机阅读位置"><Check v-if="locationSaved&&!saving"/>{{saving?'正在保存…':locationSaved?'已保存':'待保存'}}</span>
        </div>
        <button v-if="settings.mode==='page'" class="book-chapter-arrow" :disabled="chapterLoading||saving||chapter+1>=book.chapter_count" title="下一章" aria-label="下一章" @click="goTo(chapter+1)"><ChevronsRight/></button>
        <button class="book-nav-arrow" :disabled="chapterLoading||saving||lastPosition" :title="nearChapterEnd&&book.chapters[chapter+1]?'下一章 · '+book.chapters[chapter+1].title:settings.mode==='page'?'下一页':'下一章'" :aria-label="settings.mode==='page'?'下一页':'下一章'" @click="movePage(1)"><ChevronRight/></button>
      </nav>
    </div>
    <aside v-if="right==='settings'&&!isPdf" ref="rightPane" class="book-reader-sidebar book-reader-settings reader-options" tabindex="-1" aria-label="阅读选项">
      <header><strong>阅读选项</strong><button aria-label="收起排版" title="收起阅读选项" @click="dismissPanel('right')"><X/></button></header>
      <nav class="reader-option-tabs" aria-label="阅读选项分类">
        <button v-for="tab in optionTabs" :key="tab.id" :aria-pressed="settingsTab===tab.id" @click="settingsTab=tab.id">{{tab.label}}</button>
      </nav>
      <div :key="settingsTab" class="book-settings-content" :aria-busy="scopeBusy" :inert="scopeBusy">
        <template v-if="settingsTab==='theme'">
          <div class="book-setting-label"><label>背景颜色</label><button v-if="settings.paperColor" @click="settings.paperColor=''">恢复底色</button></div>
          <div class="reader-color-row" role="group" aria-label="背景颜色">
            <button v-for="[name,color] in paperChoices" :key="color" class="reader-color-dot" :style="{backgroundColor:color}" :aria-label="'背景颜色：'+name" :aria-pressed="themeStyle['--reader-paper']===color" :title="name" @click="settings.paperColor=color"></button>
            <label class="reader-color-picker" title="自选背景颜色">＋<input type="color" aria-label="自选背景颜色" :value="toHexColor(themeStyle['--reader-paper'])||'#ffffff'" @change="settings.paperColor=($event.target as HTMLInputElement).value"></label>
          </div>
          <div class="book-setting-label"><label>文字颜色</label><button v-if="settings.inkColor" @click="settings.inkColor=''">恢复墨色</button></div><div class="reader-color-row" role="group" aria-label="文字颜色">
            <button v-for="[name,color] in inkChoices" :key="color" class="reader-color-dot" :style="{backgroundColor:color}" :aria-label="'文字颜色：'+name" :aria-pressed="themeStyle['--reader-ink']===color" :title="name" @click="settings.inkColor=color"></button>
            <label class="reader-color-picker" title="自选文字颜色">＋<input type="color" aria-label="自选文字颜色" :value="toHexColor(themeStyle['--reader-ink'])||'#191919'" @change="settings.inkColor=($event.target as HTMLInputElement).value"></label>
          </div>
          <small v-if="colorNotice" class="book-settings-help" role="status">{{colorNotice}}</small>
          <label>主题</label><div class="reader-preset-grid" role="group" aria-label="阅读主题">
            <button v-for="theme in readerThemes" :key="theme.id" :style="{backgroundColor:theme.paper,color:theme.ink}" :aria-pressed="settings.theme===theme.id&&!settings.paperColor&&!settings.inkColor" @click="selectReaderTheme(theme.id)">{{theme.label}}</button>
          </div>
          <div class="book-setting-label"><label for="reader-brightness">阅读亮度</label><span>{{settings.brightness}}%</span></div>
          <input id="reader-brightness" v-model.number="settings.brightness" type="range" min="30" max="100" step="1">
          <label class="book-check"><span>书页阴影</span><input v-model="settings.paperShadow" type="checkbox"></label>
        </template>
        <template v-else-if="settingsTab==='layout'">
          <label>阅读翻页方式</label><div class="books-segments"><button :class="{active:settings.mode==='scroll'}" @click="settings.mode='scroll'">滚动阅读</button><button :class="{active:settings.mode==='page'}" @click="settings.mode='page'">分页翻页</button></div>
          <div class="book-setting-label"><label>行间距</label><span>{{settings.lineHeight}} 倍</span></div><div class="book-choice"><button v-for="n in [1.5,1.7,1.9,2.2]" :key="n" :class="{active:settings.lineHeight===n}" @click="settings.lineHeight=n">{{n}}</button></div>
          <div class="book-setting-label"><label for="reader-paragraph">段间距</label><span>{{settings.paragraphSpacing}} 行</span></div><input id="reader-paragraph" v-model.number="settings.paragraphSpacing" type="range" min="0" max="2" step="0.1">
          <div class="book-setting-label"><label for="reader-width">版芯宽度</label><span>{{settings.width}} 像素</span></div><input id="reader-width" v-model.number="settings.width" type="range" min="480" max="960" step="20">
          <label>页边留白</label><div class="books-segments"><button v-for="choice in [{id:'compact',label:'紧凑'},{id:'standard',label:'标准'},{id:'wide',label:'宽松'}] as const" :key="choice.id" :class="{active:settings.margin===choice.id}" @click="settings.margin=choice.id">{{choice.label}}</button></div>
          <label>文字对齐</label><AppSelect v-model="settings.align" label="文字对齐" :options="[{value:'default',label:'书籍默认'},{value:'left',label:'左对齐'},{value:'justify',label:'两端对齐'}]"/>
          <label class="book-check"><span>首行缩进 <small>段落开头空出 2 个字符</small></span><input v-model="settings.indent" type="checkbox"></label>
        </template>
        <template v-else-if="settingsTab==='font'">
          <div class="book-setting-label"><label>字号大小</label><span>{{settings.fontSize}} 像素</span></div><div class="book-stepper" role="group" aria-label="阅读字号"><button aria-label="减小字号" :disabled="settings.fontSize<=13" @click="settings.fontSize=Math.max(13,settings.fontSize-1)">−</button><span>{{settings.fontSize}}</span><button aria-label="增大字号" :disabled="settings.fontSize>=60" @click="settings.fontSize=Math.min(60,settings.fontSize+1)">＋</button></div>
          <div class="book-setting-label"><label for="reader-letter">字距</label><span>{{settings.letterSpacing}} 像素</span></div><input id="reader-letter" v-model.number="settings.letterSpacing" type="range" min="0" max="10" step="1">
          <div class="book-setting-label"><label>阅读字体</label><button ref="fontImportButton" :disabled="fontBusy||scopeBusy" @click="importFont">导入字体</button></div>
          <AppSelect :model-value="pendingFontChoice??settings.font" label="阅读字体" :options="readerFontOptions" :disabled="scopeBusy" searchable search-placeholder="搜索中文或英文字体名" count-label=" 种字体" @change="fontChanged"/>
          <small v-if="systemFontBusy" class="book-settings-help" role="status">正在读取本机字体…</small>
          <small v-else-if="localFonts.length" class="book-settings-help">本机可用 {{localFonts.length}} 个字族</small>
          <div v-if="systemFontError||!localFonts.length&&!systemFontBusy" class="book-system-font-status"><small class="book-settings-help" role="status">{{systemFontError||'读取本机字体后，可搜索和预览系统字族。'}}</small><button :disabled="systemFontBusy||scopeBusy" @click="loadSystemFonts(true)">{{systemFontError?'重新读取':'读取系统字体'}}</button></div>
          <p class="book-font-sample" aria-label="阅读字体示例" :style="{fontFamily:fontStyle,fontSize:settings.fontSize+'px',letterSpacing:settings.letterSpacing+'px'}">山间来信，清风拂过书页。<br>Aa Bb 0123456789</p>
        </template>
        <template v-else>
          <label>应用范围</label><div class="books-segments"><button :class="{active:scope==='global'}" @click="switchScope('global')">全部书籍</button><button :class="{active:scope==='book'}" @click="switchScope('book')">仅本书</button></div>
          <label>排版来源</label><div class="books-segments"><button :class="{active:settings.style==='original'}" @click="settings.style='original'">尊重原书</button><button :class="{active:settings.style==='custom'}" @click="settings.style='custom'">使用我的排版</button></div>
          <button v-if="scope==='book'" class="reader-option-action" @click="switchScope('book',true)">跟随全局</button>
          <label>显示偏好</label>
          <div class="reader-extra-options">
            <label><input type="checkbox" v-model="readerExtras.line">专注时显示细进度条</label>
            <label><input type="checkbox" v-model="readerExtras.chapter">显示本章进度</label>
            <label><input type="checkbox" v-model="readerExtras.clock">显示时钟</label>
            <label><input type="checkbox" v-model="readerExtras.marks">标出正文中的摘录</label>
          </div>
          <label>常用排版</label>
          <form class="reader-layout-form" @submit.prevent="saveLayout"><input v-model="layoutName" maxlength="20" placeholder="组合名称，如夜间" aria-label="排版组合名称"><button :disabled="!layoutName.trim()">{{customLayouts.some(l=>l.name===layoutName.trim())?'覆盖':'保存'}}</button></form>
          <div v-for="layout in customLayouts" :key="layout.name" class="reader-layout-item" style="display:flex;gap:6px;align-items:center">
            <button class="reader-option-action" style="flex:1" :disabled="scopeBusy" @click="applyLayout(layout.settings)">{{layout.name}}</button>
            <button type="button" class="icon" :aria-label="'删除排版组合 '+layout.name" title="删除此组合" @click="removeLayout(layout.name)"><X/></button>
          </div>
          <button class="reader-option-action" @click="resetSettings">恢复默认</button>
        </template>
      </div>
      <footer role="status">{{scopeBusy?'正在读取排版设置…':(scope==='book'?'仅本书':'全部书籍')+' · 设置自动保存到本机'}}</footer>
    </aside>
    <aside v-if="right==='assistant'" ref="rightPane" class="book-reader-assistant" tabindex="-1" aria-label="阅读助手"><slot name="assistant" :refreshNotes="loadRelatedNotes" :book="book" :chapter="chapter" :page="page" :offset="analysisOffset" :selection="selection" :initial-intent="initialAssistantIntent" :jump="jump" :close="closeAssistant"><div class="book-side-empty">阅读助手正在准备中。</div></slot></aside>
  </main>
  <section v-if="operationsOpen&&!isPdf" class="book-operation-popover" :aria-busy="scopeBusy" :inert="scopeBusy" role="region" aria-label="阅读操作与按键行为" @keydown.esc.stop="operationsOpen=false">
    <header><strong><Settings2/> 阅读操作与按键行为</strong><button aria-label="关闭阅读操作设置" title="关闭" @click="operationsOpen=false"><X/></button></header>
    <label>阅读翻页方式</label><div class="books-segments"><button :class="{active:settings.mode==='scroll'}" @click="settings.mode='scroll'">连续滚动</button><button :class="{active:settings.mode==='page'}" @click="settings.mode='page'">分页翻页</button></div>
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
    <label>↑ / ↓ 键滚动方式</label><div class="books-segments"><button v-for="option in [{id:'lines',label:'按行滚动'},{id:'half',label:'半屏滚动'},{id:'page',label:'整屏滚动'}] as const" :key="option.id" :class="{active:settings.arrowStep===option.id}" @click="settings.arrowStep=option.id">{{option.label}}</button></div>
    <div v-if="settings.arrowStep==='lines'" class="book-operation-lines"><span>按键单次步进</span><div><button aria-label="减少滚动行数" :disabled="settings.arrowLines<=1" @click="settings.arrowLines--">−</button><strong>{{settings.arrowLines}} 行</strong><button aria-label="增加滚动行数" :disabled="settings.arrowLines>=20" @click="settings.arrowLines++">＋</button></div></div>
    <div class="book-operation-scope"><span>应用范围</span><div class="books-segments small"><button :disabled="scopeBusy" :class="{active:scope==='global'}" @click="switchScope('global')">全部书籍</button><button :disabled="scopeBusy" :class="{active:scope==='book'}" @click="switchScope('book')">仅本书</button></div></div>
    <p>Ctrl + F 查找正文，Alt + ← 返回原处，Alt + → 前进。输入时按键优先操作当前控件。</p>
  </section>
  <dialog ref="noteDialog" class="book-finish-dialog book-note-dialog" aria-label="保存摘录" @cancel.prevent="cancelAnnotation" @click.self="cancelAnnotation">
    <section v-if="modal==='annotation'">
      <header><h2>{{noteId?'编辑心得':'保存摘录'}}</h2><button aria-label="关闭" :disabled="annotationBusy" @click="cancelAnnotation"><X/></button></header>
      <blockquote>{{noteDraft?.quote}}</blockquote>
      <label>笔记（可选）<textarea v-model="annotationBody" @input="confirmDiscardNote=false" autofocus rows="4" maxlength="100000" :disabled="annotationBusy" placeholder="写下你的想法"></textarea></label>
      <p v-if="annotationError" role="alert">{{annotationError}}</p>
      <template v-if="confirmDiscardNote">
        <p role="alert">心得尚未保存，确定放弃本次修改？</p>
        <footer><button @click="confirmDiscardNote=false">继续编辑</button><button @click="closeAnnotation">放弃修改</button></footer>
      </template>
      <footer v-else><button :disabled="annotationBusy" @click="cancelAnnotation">取消</button><button class="primary" :disabled="annotationBusy" @click="saveAnnotation">{{annotationBusy?'保存中…':'保存摘录'}}</button></footer>
    </section>
  </dialog>
  <dialog ref="removeNoteDialog" class="book-finish-dialog book-note-dialog" aria-label="确认删除摘录" @cancel.prevent="!annotationBusy&&removeNoteDialog?.close()">
    <h2>删除这条摘录和心得？</h2>
    <blockquote>{{removeNote?.quote}}</blockquote><p v-if="removeNote?.body">{{removeNote.body}}</p>
    <p>删除后无法撤销。</p><p v-if="annotationError" role="alert">{{annotationError}}</p>
    <footer><button autofocus :disabled="annotationBusy" @click="removeNoteDialog?.close()">取消</button><button :disabled="annotationBusy" @click="deleteAnnotation">确认删除</button></footer>
  </dialog>
  <div v-if="modal==='font-preview'&&fontPreview" class="books-modal-backdrop book-font-preview-backdrop" @click.self="cancelPreviewFont" @keydown.esc.stop.prevent="cancelPreviewFont"><section class="books-modal books-edit-dialog book-font-preview" role="dialog" aria-modal="true" aria-label="预览阅读字体"><header><div><h2>预览阅读字体</h2><p>{{fontPreview.name}} · 确认后应用到{{scope==='book'?'本书':'全部书籍'}}</p></div><button aria-label="关闭" @click="cancelPreviewFont"><X/></button></header><label><span class="book-font-preview-label"><span>预览文字</span><small>常规体 · {{settings.fontSize}} 像素</small></span><textarea ref="fontPreviewInput" v-model="fontSample" rows="4" :style="{fontFamily:fontFamilies[fontPreview.id],fontSize:settings.fontSize+'px',lineHeight:settings.lineHeight}" aria-label="预览文字"></textarea></label><p class="book-font-preview-hint">当前仅预览效果，确认后才更新阅读字体。</p><footer><button @click="cancelPreviewFont">取消</button><button class="primary" :disabled="scopeBusy" @click="applyPreviewFont">应用字体</button></footer></section></div>
</section>
</template>

<style scoped>
.book-finish-dialog {width:min(380px,92vw);font:inherit;padding:22px;border:1px solid var(--ui-line);border-radius:var(--radius-control);background:var(--ui-control);color:var(--ui-ink);overflow-wrap:anywhere}
.book-finish-dialog::backdrop {background:rgb(0 0 0 / 25%)}
.book-finish-dialog h2 {font-size:1.25em;margin:0}
.book-finish-dialog p {color:var(--ui-muted);line-height:1.65}
.book-finish-dialog label,.book-finish-dialog footer {display:flex;flex-direction:row;align-items:center;gap:8px}
.book-finish-dialog label {margin-top:14px}
.book-finish-dialog footer {justify-content:end;margin-top:20px}
.book-finish-dialog.book-note-dialog {width:min(480px,92vw)}
.book-finish-dialog.book-note-dialog label {display:block}
.book-reader-settings .reader-extra-options label {flex-direction:row;justify-content:flex-start;align-items:center}
.book-reader-settings .reader-extra-options input[type=checkbox] {width:14px;height:14px;flex:none;margin:0}
.book-finish-trigger {white-space:nowrap}
.book-font-sample { margin: 0; color: var(--ui-ink); font-size: 19px; line-height: 1.5; }
.book-system-font-status { display: grid; gap: 6px; }
.book-system-font-status > button { justify-self: start; }
</style>
