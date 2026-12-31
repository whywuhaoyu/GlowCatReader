<script setup lang="ts">
import {vReaderTitle} from '../reader_title'
import {adoptPicture,asComicCover,savedChoice} from '../cover_design'
import {computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowReactive, watch} from 'vue'
import {ArrowLeft, ArrowLeftRight, Crop, BookOpen, Bookmark, BookmarkCheck, ChevronDown, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Check, GalleryHorizontalEnd, GalleryVerticalEnd, Image as ImageIcon, List, Maximize, Minimize, Minus, Pin, Plus, RectangleVertical, RotateCw, Settings2, Trash2, Undo2, WandSparkles, X} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import {curtainOpen,quietReading} from '../privacy'
import {adjacent, comicPageCaption, canReadPage,canReadChapter, chapterMatcher, chapterNotice, clamp, defaults, comicReaderPreferences, setComicMode, setComicFit, measure, nearby, pageKey, pictureSize, spread, type Chapter, type Fit, type Layout, type Page, type Picture, type Preferences} from '../comic_pages'

type Half='left'|'right'
type Mark={half?:Half;id:string;chapter_id:string;page:number;offset:number;note:string}
const props=defineProps<{review?:boolean;backLabel?:string;comic:any;generation:string;startChapter?:string;startPage?:number;startOffset?:number;startHalf?:Half}>()
const privateReading=quietReading.value
const reviewing=ref(!!props.review)
const quiet=computed(()=>privateReading||reviewing.value)
const generation=props.generation
const emit=defineEmits<{close:[]}>()
// #序号以原目录为准，不受暂时没有可读画页的章节影响。
const chapters=reactive<(Chapter&{originalIndex:number})[]>(props.comic.chapters
  .map((c:Chapter,originalIndex:number)=>({...c,originalIndex})).filter((c:Chapter)=>c.page_count>0||c.missing||c.revised))
const byId=new Map(chapters.map((c,i)=>[c.id,i]))
const chapterFor=(id:string)=>chapters[byId.get(id)??-1]
const currentCount=chapters.filter(c=>!c.missing).length
const initial=props.comic.progress||{}
const chapterIndex=byId.get(props.startChapter||initial.chapter_id)??chapters.findIndex(c=>!c.missing&&canReadChapter(c))
const resume=!props.startChapter&&props.startPage===undefined&&chapters[chapterIndex]?.id===initial.chapter_id
const here=ref<Page>({chapter:chapterIndex,page:clamp(props.startPage??(resume?initial.page||0:0),0,(chapters[chapterIndex]?.page_count||1)-1)})
const offset=ref(clamp(props.startOffset??(resume?initial.offset||0:0),0,1))
const chapter=computed(()=>chapters[here.value.chapter])
// 仅新书和主动恢复默认时采用深石板色，已存的全局及单本背景优先。
const {wideOverrides,...settings}=props.comic.settings||{}
const prefs=reactive<Preferences>(comicReaderPreferences(settings))
type WideRule='whole'|'split'
const overrides=reactive<Record<string,WideRule>>({})
if(wideOverrides&&typeof wideOverrides==='object'){
  for(const [key,value] of Object.entries(wideOverrides)){
    if((value==='whole'||value==='split')&&key.length<=240&&/:\d+$/.test(key))overrides[key]=value
  }
}
const isSecond=(side?:Half)=>side===(prefs.rtl?'left':'right')
const secondHalf=ref(isSecond(resume?initial.half:props.startHalf))
const modes:[Layout,string][]=[['single','单页'],['spread','双页'],['auto','智能'],['strip','纵向连续'],['horizontal','横向连续']]
const shortModes:Record<Layout,string>={single:'单页',spread:'双页',auto:'智能',strip:'纵向',horizontal:'横向'}
const papers=[['深石板',defaults.bg],['纯黑','#000000'],['暖纸色','#faf9f5']]
const otherPapers=[['深炭灰','#181b19'],['深灰','#202123'],['浅灰','#e5e5e5'],['白色','#ffffff'],['浅绿','#c7e5ce']]
const modeIcons={auto:WandSparkles,single:RectangleVertical,strip:GalleryVerticalEnd,spread:BookOpen,horizontal:GalleryHorizontalEnd}
const fits:[Fit,string][]=[['contain','适应窗口'],['width','适应宽度'],['height','适应高度'],['actual','原始尺寸']]
const fitNames:Record<Fit,string>={width:'宽度',height:'高度',contain:'整页',actual:'原图'}
// 普通封面后可能是条漫。按话记住已经读到的长图，避免夹图来回切换排版。
const stripChapters=reactive(new Set<number>())
const mode=computed(()=>prefs.mode==='auto'?(stripChapters.has(here.value.chapter)?'strip':'single'):prefs.mode)
const modeLabel=computed(()=>modes.find(([key])=>key===mode.value)?.[1])
const effectiveFit=computed(()=>prefs.mode==='auto'&&prefs.autoFit?(mode.value==='strip'?'width':'contain'):prefs.fit)
const horizontal=computed(()=>mode.value==='horizontal')
const continuous=computed(()=>horizontal.value||mode.value==='strip')
const reversed=computed(()=>prefs.rtl&&(horizontal.value||mode.value==='spread'))
const root=ref<HTMLElement>(),viewport=ref<HTMLElement>(),directory=ref<HTMLElement>()
const dimensions=reactive({width:1,height:1})
const pictures=shallowReactive(new Map<string,Picture>()),broken=reactive(new Set<string>())
// 尺寸可以预载和复用。保存、计时及加载提示只认此刻挂在画面中的原图。
const renderedPages=reactive(new Set<string>())
const retries=reactive(new Map<string,number>())
const left=ref<'目录'|'书签'|''>(''),right=ref(false),filter=ref(''),status=ref(''),savingError=ref('')
const directoryItems=chapters.map((chapter,index)=>({chapter,index}))
const filteredChapters=computed(()=>{
  if(!filter.value.trim())return directoryItems
  const matches=chapterMatcher(filter.value)
  return directoryItems.filter(({chapter})=>matches(chapter,chapter.originalIndex))
})
const small=ref(window.innerWidth<560),pinned=computed(()=>prefs.pin&&!small.value)
const singleDrawer=()=>window.innerWidth<1120
const isDarkCanvas=computed(()=>{
  const hex=(prefs.bg||'').trim()
  const m=hex.match(/^#([0-9a-f]{6})$/i)
  if(!m)return true
  const n=parseInt(m[1],16)
  const r=(n>>16)&255,g=(n>>8)&255,b=n&255
  return (0.299*r+0.587*g+0.114*b)/255<0.42
})
let clickTimer:ReturnType<typeof setTimeout>|undefined
function onViewportClick(){
  if(moved)return
  clearTimeout(clickTimer)
  clickTimer=setTimeout(()=>{toggleControls()},210)
}
function onViewportDblClick(){
  clearTimeout(clickTimer)
  resetZoom()
}
const pageEntry=ref<HTMLInputElement>(),pageButton=ref<HTMLButtonElement>(),editingPage=ref<string>()
const controls=ref(true),keyboardTools=ref(false)
const shown=computed(()=>controls.value||keyboardTools.value||!!left.value||right.value||!prefs.autoHide||preview.value!==undefined||editingPage.value!==undefined)
const drawerTitle=computed(()=>drafts.size?'书签 · '+drafts.size+' 条待存':'书签')
function toolFocused(event:FocusEvent){
  const target=event.target
  keyboardTools.value=target instanceof HTMLElement&&!!target.closest('.cr-top,.cr-bottom')&&target.matches(':focus-visible')
}
const marks=ref<Mark[]>(props.comic.bookmarks||[]),working=ref(false)
const currentMark=computed(()=>marks.value.find(m=>m.chapter_id===chapter.value?.id&&m.page===here.value.page))
const drafts=reactive(new Map<string,{position:Page;offset:number;half?:Half;note:string}>())
const note=computed({
  get:()=>drafts.get(pageKey(here.value))?.note??currentMark.value?.note??'',
  set:(value:string)=>{
    const key=pageKey(here.value)
    if(value===(currentMark.value?.note||''))drafts.delete(key)
    else{
      const origin=drafts.get(key)??currentMark.value??{offset:offset.value,half:half.value}
      drafts.set(key,{position:{...here.value},offset:origin.offset,half:origin.half,note:value})
    }
  }
})
const exitDialog=ref<HTMLDialogElement>()
const removeDialog=ref<HTMLDialogElement>(),removing=ref<Mark>()
let answerExit:((discard:boolean)=>void)|undefined
function resolveExit(discard:boolean){
  exitDialog.value?.close()
  answerExit?.(discard)
  answerExit=undefined
}
function editDraft(){
  const draft=drafts.values().next().value
  if(!draft)return
  jump(draft.position,draft.offset,true,isSecond(draft.half))
  left.value='书签'
  if(singleDrawer())right.value=false
  void nextTick(()=>root.value?.querySelector('textarea')?.focus())
}
const isWide=(p:Page)=>{const image=pictures.get(pageKey(p));return image&&image.width>image.height||false}
const wideKey=computed(()=>chapter.value?.id+':'+here.value.page)
const wideRule=computed(()=>overrides[wideKey.value])
const splitting=computed(()=>!continuous.value&&prefs.rotation%180===0&&isWide(here.value)&&
  (wideRule.value?wideRule.value==='split':prefs.splitWide))
const half=computed(()=>splitting.value?(secondHalf.value!==prefs.rtl?'right':'left'):undefined)
function setWideRule(rule?:WideRule){
  if(rule)overrides[wideKey.value]=rule
  else delete overrides[wideKey.value]
  secondHalf.value=false
  changed()
}
watch([()=>prefs.rtl,()=>prefs.splitWide,()=>prefs.rotation,mode],([rtl],[oldRtl])=>{
  // 翻页顺序反转时，眼前仍是同一半页。
  secondHalf.value=splitting.value&&rtl!==oldRtl?!secondHalf.value:false
  void nextTick(align)
})
const pages=computed(()=>{
  if(!chapter.value)return []
  if(continuous.value)return nearby(chapters,here.value)
  if(mode.value==='spread')return spread(chapter.value,here.value,prefs.soloCover,isWide)
  return [here.value]
})
const previous=computed(()=>pages.value.length?adjacent(chapters,pages.value[0],-1):null)
const next=computed(()=>pages.value.length?adjacent(chapters,pages.value.at(-1)!,1):null)
const previousChapter=computed(()=>adjacent(chapters,{chapter:here.value.chapter,page:0},-1)?.chapter)
const nextChapter=computed(()=>adjacent(chapters,{chapter:here.value.chapter,page:chapter.value.page_count-1},1)?.chapter)
const firstPage=computed(()=>continuous.value?previousChapter.value===undefined&&!here.value.page:!previous.value&&!(half.value&&secondHalf.value))
const lastPage=computed(()=>(!half.value||secondHalf.value)&&nextChapter.value===undefined&&
  (mode.value==='spread'?pages.value.at(-1)?.page:here.value.page)===chapter.value.page_count-1)
const crossing=ref<Page&{backward?:boolean}>()
const prefetch=computed(()=>{
  if(!chapter.value)return []
  const candidates: (Page|null)[]=continuous.value?[]:[next.value,previous.value]
  // 到达倒数第二页时就准备下一话首屏。不会一次展开整话。
  if(!continuous.value&&next.value?.chapter===here.value.chapter&&next.value.page===chapter.value.page_count-1)
    candidates.unshift(adjacent(chapters,next.value,1))
  if(crossing.value&&![...candidates,...pages.value].some(p=>p&&pageKey(p)===pageKey(crossing.value!)))candidates.push(crossing.value)
  return candidates.filter((p):p is Page=>!!p)
})
const slots=computed(()=>pages.value.map((p,i)=>{
  const key=pageKey(p),meta=pictures.get(key)
  const pair=mode.value==='spread'&&pages.value.length>1
  // 双页只在整页适配时留出纸边。适宽、原图和连续卷轴仍按实际画布测量。
  const inset=pair&&effectiveFit.value==='contain'?Math.min(44,Math.floor(dimensions.height*.08)):0
  const width=pair?Math.max(1,(dimensions.width-prefs.gap-2*inset)/2):dimensions.width
  const height=Math.max(1,dimensions.height-Math.min(inset,Math.floor(dimensions.height*.083)))
  const size=pictureSize(meta,{...prefs,fit:effectiveFit.value},width,height,mode.value,key===pageKey(here.value)?half.value:undefined)
  const divider=prefs.divider&&continuous.value&&p.page===0&&p.chapter>0&&i>0
  return {p,key,size,divider}
}))
const canPan=computed(()=>continuous.value||slots.value.some(({size})=>size.width>dimensions.width||size.height>dimensions.height)
  ||slots.value.length===2&&slots.value[0].size.width+slots.value[1].size.width+prefs.gap>dimensions.width)
const pageLabel=computed(()=>mode.value==='spread'&&pages.value.length>1?
  (pages.value[0].page+1)+'–'+(pages.value[1].page+1):String(here.value.page+1)+(half.value==='left'?' 左':half.value==='right'?' 右':''))
function url(p:Page){
  const attempt=retries.get(pageKey(p))
  return '/api/comics/chapters/'+encodeURIComponent(chapters[p.chapter].id)+'/pages/'+p.page+(attempt?'?retry='+attempt:'')
}
const thumbs=ref(false),batch=ref(0),thumbCount=12
const thumbnailPages=computed(()=>Array.from({length:Math.min(thumbCount,chapter.value.page_count-batch.value*thumbCount)},(_,i)=>i+batch.value*thumbCount))
const unavailable=reactive(new Set<string>())
// 只为工具条当前这一段请求本地缩略图。快速翻页时取消旧队列，始终优先显示原图。
const showReel=computed(()=>!!chapter.value&&prefs.filmstrip&&chapter.value.page_count>1&&!continuous.value)
const reel=computed(()=>{
  if(!showReel.value)return []
  const count=Math.min(chapter.value.page_count,Math.max(8,Math.min(56,Math.floor((dimensions.width-12)/25))))
  const from=clamp(here.value.page-Math.floor(count/2),0,chapter.value.page_count-count)
  return Array.from({length:count},(_,i)=>from+i)
})
const reelReady=reactive(new Set<string>())
watch([reel,()=>chapter.value?.id],(_,__,cleanup)=>{
  const center=here.value.page
  const keys=[...reel.value].sort((a,b)=>Math.abs(a-center)-Math.abs(b-center)).map(i=>thumb(chapter.value.id,i))
  const visible=new Set(keys)
  for(const k of reelReady)if(!visible.has(k))reelReady.delete(k)
  if(!keys.length)return
  let i=0
  const timer=setInterval(()=>{
    let n=0
    while(i<keys.length&&n<3){
      const k=keys[i++]
      if(!reelReady.has(k)&&!unavailable.has(k)){reelReady.add(k);n++}
    }
    if(i===keys.length)clearInterval(timer)
  },95)
  cleanup(()=>clearInterval(timer))
},{immediate:true})
function thumb(id:string,page:number){return '/api/comics/chapters/'+encodeURIComponent(id)+'/pages/'+page+'?thumbnail=1'}
function showPages(enabled:boolean){
  thumbs.value=enabled
  scrollDirectory()
}
const preview=ref<number>(),seek=ref<number>(),previewX=ref(0),dragPage=ref<number>()
let previewTimer:number
function previewAt(event:PointerEvent){
  const box=(event.currentTarget as HTMLElement).getBoundingClientRect()
  const fraction=clamp((event.clientX-box.left-8)/Math.max(1,box.width-16),0,1)
  previewX.value=clamp(event.clientX,70,window.innerWidth-70)
  const value=Math.round((prefs.rtl?1-fraction:fraction)*(chapter.value.page_count-1))
  if(preview.value===value)return
  clearTimeout(previewTimer)
  preview.value=value
  seek.value=undefined
  previewTimer=window.setTimeout(()=>{seek.value=value},95)
}
function endPreview(){
  clearTimeout(previewTimer)
  preview.value=undefined;seek.value=undefined
}
function scrub(event:Event){
  const page=Number((event.target as HTMLInputElement).value)-1
  dragPage.value=undefined
  endPreview()
  lookup({chapter:here.value.chapter,page})
}
function editPage(){
  if(chapter.value.page_count<2)return
  endPreview()
  reveal()
  editingPage.value=String(here.value.page+1)
  void nextTick(()=>pageEntry.value?.select())
}
function cancelPage(){
  editingPage.value=undefined
  void nextTick(()=>pageButton.value?.focus({preventScroll:true}))
}
function submitPage(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  event.preventDefault()
  const value=editingPage.value?.normalize('NFKC').trim()||''
  const number=Number(value)
  if(!/^\d+$/.test(value)||number<1||number>chapter.value.page_count){
    notify('请输入 1 至 '+chapter.value.page_count+' 之间的页码')
    pageEntry.value?.select()
    return
  }
  if(number!==here.value.page+1)lookup({chapter:here.value.chapter,page:number-1})
  cancelPage()
}
watch(()=>here.value.chapter,()=>{editingPage.value=undefined;dragPage.value=undefined;endPreview();batch.value=Math.floor(here.value.page/thumbCount)})
watch(()=>here.value.page,()=>{if(thumbs.value&&left.value==='目录')scrollDirectory()})
const preparing=reactive(new Set<number>()),prepared=new Set<number>(),prepareErrors=reactive(new Map<number,string>())
async function prepare(index:number){
  const record=chapters[index]
  if(!record||record.missing||record.revised||props.comic.source!=='network'||record.downloaded||record.page_count!==1||preparing.has(index)||prepared.has(index))return
  prepareErrors.delete(index)
  preparing.add(index)
  try{
    const result=await api('/comics/network/prepare',{chapter_id:record.id})
    if(!Number.isInteger(result.page_count)||result.page_count<1)throw new Error('当前章节暂无图片')
    record.page_count=result.page_count
    prepared.add(index)
  }catch(e){prepareErrors.set(index,e instanceof Error?e.message:'读取失败，请重试')}
  finally{preparing.delete(index)}
}
watch(()=>[...pages.value,...prefetch.value].map(p=>p.chapter).join(','),()=>{
  for(const i of new Set([...pages.value,...prefetch.value].map(p=>p.chapter)))if(!prepareErrors.has(i))void prepare(i)
},{immediate:true})
watch(()=>pictures.get(pageKey(here.value)),meta=>{
  if(meta&&meta.height/meta.width>=2.1)stripChapters.add(here.value.chapter)
})
function loaded(e:Event,p:Page){
  const image=e.target as HTMLImageElement,key=pageKey(p)
  if(!image.isConnected||!image.naturalWidth)return
  const meta=measure(image,prefs.trim)
  broken.delete(key)
  pictures.set(key,meta)
  unavailable.delete(thumb(chapters[p.chapter].id,p.page))
  if(image.dataset.page===key){
    renderedPages.add(key)
    if(key===pageKey(here.value))changed()
  }
  if(crossing.value&&pageKey(crossing.value)===key)jump(p,0,true,crossing.value.backward)
}
function failed(p:Page){broken.add(pageKey(p))}
function retry(key:string){broken.delete(key);pictures.delete(key);retries.set(key,(retries.get(key)||0)+1)}
const crossError=computed(()=>crossing.value&&(prepareErrors.get(crossing.value.chapter)||
  (broken.has(pageKey(crossing.value))?failureLabel(crossing.value):'')))
function failureLabel(p:Page){
  if(props.comic.source==='network'&&!chapters[p.chapter].downloaded)
    return navigator.onLine?'本话尚未下载，暂时无法从来源加载':'网络已断开，本话尚未下载'
  return '图片未能载入，请检查本地文件'
}
function retryCross(){
  const p=crossing.value
  if(!p)return
  if(prepareErrors.has(p.chapter))void prepare(p.chapter)
  else retry(pageKey(p))
}
function chooseMode(value:Layout){
  setComicMode(prefs,value,stripChapters.has(here.value.chapter))
}
function chooseFit(key:Fit){
  setComicFit(prefs,key)
}
function inlineMode(event:Event){
  chooseMode((event.target as HTMLSelectElement).value as Layout)
  viewport.value?.focus({preventScroll:true})
  reveal()
}
function zoom(step:number,event?:WheelEvent){
  const value=clamp(prefs.zoom+step,20,400)
  if(value===prefs.zoom)return
  rememberZoomPoint(event)
  prefs.zoom=value
}
function resetZoom(){zoom(100-prefs.zoom)}
watch(()=>prefs.trim,enabled=>{
  viewport.value?.querySelectorAll<HTMLImageElement>('img[data-page]').forEach(image=>{
    if(image.complete&&image.naturalWidth)pictures.set(image.dataset.page!,measure(image,enabled))
  })
})
let noticeTimer:number,hideTimer:number
const toolbarFeedback=ref(false)
function notify(value:string,inToolbar=false){
  toolbarFeedback.value=inToolbar
  status.value=value
  clearTimeout(noticeTimer)
  noticeTimer=window.setTimeout(()=>{status.value=''},2800)
}
function reveal(){
  controls.value=true
  clearTimeout(hideTimer)
  hideTimer=window.setTimeout(()=>{
    if(!root.value?.querySelector('.cr-top:hover,.cr-bottom:hover'))controls.value=false
  },2700)
}
function track(event:MouseEvent){
  if(!drag&&!magnifying&&(event.clientY<46||event.clientY>window.innerHeight-44))reveal()
}
function toggleControls(){
  if(!pinned.value&&(left.value||right.value)){left.value='';right.value=false;return}
  if(controls.value)controls.value=false
  else reveal()
}
function scrollDirectory(){
  if(thumbs.value)batch.value=Math.floor(here.value.page/thumbCount)
  void nextTick(()=>directory.value?.querySelector('[aria-current="true"]')?.scrollIntoView({block:'center',inline:'nearest'}))
}
function openOptions(){
  right.value=!right.value
  if(right.value&&singleDrawer())left.value=''
  reveal()
}
function closePanel(name:'目录'|'书签'|'阅读设置'|'',keyboard=false){
  if(name==='阅读设置')right.value=false
  else left.value=''
  reveal()
  void nextTick(()=>{
    const trigger=keyboard?root.value?.querySelector<HTMLButtonElement>('.cr-top button[aria-label="'+name+'"]'):undefined
    const destination=trigger||viewport.value
    destination?.focus({preventScroll:true})
  })
}
function panel(value:'目录'|'书签'){
  left.value=left.value===value?'':value
  filter.value='';thumbs.value=false
  if(singleDrawer()&&left.value)right.value=false
  if(left.value==='目录'){
    scrollDirectory()
    void nextTick(()=>{
      const list=directory.value
      if(list&&list.scrollHeight>list.clientHeight&&!document.activeElement?.closest('input,textarea,select,[contenteditable]'))
        root.value?.querySelector<HTMLInputElement>('.cr-search input')?.focus({preventScroll:true})
    })
  }
  reveal()
}
watch(()=>here.value.chapter,()=>{if(left.value==='目录'&&!filter.value)scrollDirectory()})
function clearFilter(){
  filter.value=''
  root.value?.querySelector<HTMLInputElement>('.cr-search input')?.focus()
}
function cycleChapterMatch(event:KeyboardEvent){
  if(!['F3','ArrowUp','ArrowDown','Home','End'].includes(event.key))return false
  const list=directory.value
  if(!list||!filteredChapters.value.length||event.ctrlKey||event.altKey||event.metaKey)return false
  const index=Array.prototype.indexOf.call(list.children,event.target)
  const search=event.target instanceof HTMLElement&&event.target.matches('.cr-search input')
  const cycle=event.key==='F3'&&filter.value.trim()&&(index>=0||search)
  if(!cycle&&(index<0||event.shiftKey||!['ArrowUp','ArrowDown','Home','End'].includes(event.key)))return false
  const length=filteredChapters.value.length
  const from=index<0&&event.shiftKey?0:index
  const next=cycle?(from+(event.shiftKey?-1:1)+length)%length:
    event.key==='Home'?0:event.key==='End'?length-1:index+(event.key==='ArrowUp'?-1:1)
  event.preventDefault()
  if(next<0)root.value?.querySelector<HTMLInputElement>('.cr-search input')?.focus()
  else if(next<length){
    const target=list.children[next] as HTMLButtonElement
    target.focus({preventScroll:true})
    target.scrollIntoView({block:'nearest',inline:'nearest'})
  }
  return true
}
function searchKey(e:KeyboardEvent){
  if(e.isComposing||e.keyCode===229||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey)return
  const results=filteredChapters.value
  if(e.key==='Enter'&&filter.value.trim()&&results.length===1){
    e.preventDefault()
    openChapter(results[0].index)
  }else if(e.key==='ArrowDown'||e.key==='Enter'){
    e.preventDefault()
    directory.value?.querySelector<HTMLButtonElement>('button')?.focus()
  }
}
watch(filter,value=>{
  if(!value.trim())scrollDirectory()
  else if(directory.value)directory.value.scrollTop=0
})

const activeSeconds:number[]=[]
let tick=0,dirty=false,saveTimer:number
function payload(){
  return {generation,id:props.comic.id,chapter_id:chapter.value.id,page:here.value.page,offset:offset.value,
    ...(half.value?{half:half.value}:{}),settings:{...prefs,...(Object.keys(overrides).length?{wideOverrides:{...overrides}}:{})}}
}
type ProgressBatch=ReturnType<typeof payload>&{request_id:string;seconds:number;active_seconds:number[];finished:boolean}
const batches:ProgressBatch[]=[],syncing=reactive(new Set<string>()),stale=ref(false)
let pending:Promise<void>|undefined
function changed(){
  if(quiet.value||!chapter.value||stale.value)return
  dirty=true
  clearTimeout(saveTimer)
  saveTimer=window.setTimeout(()=>{void savePosition().catch(()=>{})},650)
}
async function drain(){
  while(batches.length){
    const body=batches[0]
    try{await api('/comics/progress',body)}
    catch(e){
      if(e instanceof ApiError&&e.status===400&&/书库代次|数据已恢复或重新载入/.test(e.message)){
        stale.value=true
        savingError.value='书库已切换，旧进度已停止写入。点击重新加载书库'
        return
      }
      savingError.value=e instanceof ApiError&&e.status===400?e.message+'，点击重试':'进度保存失败，点击重试'
      throw Error(savingError.value)
    }
    batches.shift()
    if(body.finished){
      const saved=chapters.find(c=>c.id===body.chapter_id)
      if(saved)saved.is_read=true
      syncing.delete(body.chapter_id)
    }
  }
  savingError.value=''
}
function pageReady(p=here.value){
  const key=pageKey(p)
  return !!chapters[p.chapter]&&renderedPages.has(key)&&!broken.has(key)&&!preparing.has(p.chapter)&&!prepareErrors.has(p.chapter)
}
function canCountTime(){
  return !quiet.value&&!curtainOpen.value&&pageReady()&&!crossing.value&&!exitDialog.value?.open&&!removeDialog.value?.open
}
function persist(finished=false,retry=false,exitArea?:HTMLElement):Promise<void>{
  if(stale.value)return Promise.resolve()
  // 回顾中只重试查阅前已入队的请求，不拿正在回看的半页替换它。
  if(!quiet.value&&(dirty||activeSeconds.length||finished)&&(exitArea?displayedPage(exitArea):pageReady())){
    clearTimeout(saveTimer)
    const body={...payload(),request_id:crypto.randomUUID(),seconds:activeSeconds.length,active_seconds:activeSeconds.splice(0),finished}
    // 队首可能已提交，重试必须原样发送。只合并尚未发送的同话位置，不丢弃跨话完成记录。
    const tail=batches.at(-1)
    if(batches.length>1&&tail&&!tail.finished&&tail.chapter_id===body.chapter_id&&tail.seconds+body.seconds<=60){
      body.seconds+=tail.seconds
      body.active_seconds.unshift(...tail.active_seconds)
      batches.pop()
    }
    batches.push(body)
    if(finished)syncing.add(body.chapter_id)
    dirty=false
  }
  if(pending)return pending
  if(!batches.length||savingError.value&&!retry)return Promise.resolve()
  pending=drain().finally(()=>{pending=undefined})
  return pending
}
function syncPendingScroll(){
  // 滚动位置先于 scroll 事件变化，紧接的跳页或关窗必须读到刚刚看见的画面。
  const el=viewport.value
  if(!scrollFrame&&(!el||distance(el)===measuredDistance))return
  cancelAnimationFrame(scrollFrame);scrollFrame=0
  synchronize()
}
function savePosition(retry=false){
  syncPendingScroll()
  return persist(false,retry)
}
async function flush(){
  if(working.value||removeDialog.value?.open)throw Error('请先完成当前书签操作')
  syncPendingScroll()
  // 每次等回执时都可能再翻页。只追写已显示的新位置，未加载或损坏的图片保留上一笔。
  do{
    await persist(false,true,viewport.value)
    syncPendingScroll()
  }while(!quiet.value&&dirty&&!stale.value&&viewport.value&&displayedPage(viewport.value))
  if(!drafts.size)return
  if(answerExit||!exitDialog.value)throw Error('请先处理未保存的书签备注')
  exitDialog.value.showModal()
  const discard=await new Promise<boolean>(resolve=>{answerExit=resolve})
  if(!discard){editDraft();throw Error('已保留未保存的书签备注')}
}
defineExpose({flush})
async function retryProgress(){
  if(!stale.value)return savePosition(true)
  await flush()
  window.location.reload()
}
watch(prefs,changed)
let leaving=false
async function close(){
  if(leaving)return
  leaving=true
  try{await flush();if(ownsFullscreen||!desktop)await setFullscreen(false);emit('close')}
  catch(e){notify(e instanceof Error?e.message:'保存失败，请重试');leaving=false}
}
async function action(task:()=>Promise<void>,success:string){
  if(working.value)return
  working.value=true
  try{await task();notify(success)}
  catch(e){notify(e instanceof Error?e.message:'操作失败，请重试')}
  finally{working.value=false}
}
function askRemove(mark:Mark){
  if(working.value||removeDialog.value?.open)return
  removing.value={...mark}
  removeDialog.value?.showModal()
}
const canMoveMark=computed(()=>!!currentMark.value&&(
  (currentMark.value.half??undefined)!==half.value||Math.abs(currentMark.value.offset-offset.value)>.001))
function bookmark(remove?:Mark,move=false){
  if(working.value)return
  removeDialog.value?.close()
  const key=pageKey(here.value),draft=drafts.get(key)
  // 每页只有一个签。修改备注不写 half，也不改变原签的页内偏移。
  const origin=move?undefined:currentMark.value??draft
  const body=remove?{generation,id:props.comic.id,remove_id:remove.id,note:remove.note}:
    {generation,id:props.comic.id,chapter_id:chapter.value.id,page:here.value.page,offset:origin?.offset??offset.value,
      ...(!move&&currentMark.value?{}:{half:(origin?origin.half:half.value)??null}),note:note.value}
  return action(async()=>{
    const result=await api('/comics/bookmarks',body)
    marks.value=result.bookmarks
    if(!remove&&draft===drafts.get(key))drafts.delete(key)
  },remove?'已移除书签':move?'已将书签移到当前位置':'书签已保存')
}
const fixedCover=computed(()=>savedChoice(asComicCover(props.comic)).locked)
function setCover(){
  if(fixedCover.value){notify('单本装帧已锁定，请先在封面工坊解锁。');return}
  return action(async()=>{
    await api('/comics/edit',{generation,ids:[props.comic.id],cover_chapter:chapter.value.id,cover_page:here.value.page})
    const warning=await adoptPicture([asComicCover(props.comic)])
    if(warning)throw new Error(warning)
  },'已设为漫画封面')
}
function asDefault(){return action(()=>api('/comics/settings',{generation,reader:{...prefs}}),'已设为默认阅读设置')}

const desktop=window.__TAURI__?.window.getCurrentWindow(),full=ref(false)
// 窗口模式工具静隐时保持画幅不动。全屏静隐时再展开到屏幕边缘。
const reserved=computed(()=>shown.value||!full.value)
let ownsFullscreen=false
function fullscreenChanged(){if(!desktop)full.value=!!root.value&&document.fullscreenElement===root.value}
async function setFullscreen(enable:boolean){
  if(desktop){
    if(enable!==full.value){
      await desktop.setFullscreen(enable)
      ownsFullscreen=full.value=enable
    }
  }else if(enable)await root.value?.requestFullscreen()
  else if(document.fullscreenElement===root.value)await document.exitFullscreen()
}
function toggleFull(){void setFullscreen(!full.value).catch(()=>notify('未能切换全屏，请重试'))}

// 进度始终锚定具体的图片与图内比例。前后页补载、窗口缩放和双页重排时不依赖总滚动条长度。
let scrollFrame=0,measuredDistance=0,aligning=false,alignment=0,lastFinished='',centerCrossAxis=false
function viewportStart(el:HTMLElement){
  const box=el.getBoundingClientRect()
  return horizontal.value?(reversed.value?-box.right:box.left):box.top
}
function pageExtent(el:HTMLElement){return horizontal.value?el.offsetWidth:el.offsetHeight}
function distance(el:HTMLElement){return horizontal.value?Math.abs(el.scrollLeft):el.scrollTop}
function limit(el:HTMLElement){return horizontal.value?el.scrollWidth-el.clientWidth:el.scrollHeight-el.clientHeight}
function setDistance(el:HTMLElement,value:number){
  if(horizontal.value)el.scrollLeft=reversed.value?-value:value
  else el.scrollTop=value
}
// 侧栏始终让出实际空间。长图保持页内进度，放大时也保留垂直于阅读方向的观察点。
let crossCenter:number|undefined
watch([()=>!!left.value,right,reserved],()=>{
  if(centerCrossAxis)return
  syncPendingScroll()
  const el=viewport.value
  if(!el||!pageReady())return
  const extent=horizontal.value?el.scrollHeight:el.scrollWidth
  const visible=horizontal.value?el.clientHeight:el.clientWidth
  crossCenter=extent>visible?((horizontal.value?el.scrollTop:el.scrollLeft)+visible/2)/extent:undefined
})
let zoomPoint:{key:string;x:number;y:number;u:number;v:number}|undefined
function rememberZoomPoint(event?:WheelEvent){
  const el=viewport.value
  if(!el||!pageReady())return
  const area=el.getBoundingClientRect()
  const px=event?.clientX??area.left+area.width/2,py=event?.clientY??area.top+area.height/2
  // 连续和双页模式下，指针所在的画页不一定是记录进度的那一页。
  const hit=document.elementFromPoint(px,py)?.closest<HTMLElement>('.cr-image[data-key]')
  const key=hit&&el.contains(hit)&&hit.dataset.key&&renderedPages.has(hit.dataset.key)?hit.dataset.key:pageKey(here.value)
  const rect=el.querySelector<HTMLElement>('[data-key="'+key+'"]')?.getBoundingClientRect()
  if(!rect?.width||!rect.height)return
  const x=clamp(px,Math.max(area.left,rect.left),Math.min(area.right,rect.right))
  const y=clamp(py,Math.max(area.top,rect.top),Math.min(area.bottom,rect.bottom))
  zoomPoint={key,x:x-area.left,y:y-area.top,u:(x-rect.left)/rect.width,v:(y-rect.top)/rect.height}
}
function align(){
  const el=viewport.value,seq=++alignment
  const target=el?.querySelector<HTMLElement>('[data-key="'+pageKey(here.value)+'"]')
  if(!el||!target)return
  aligning=true
  const point=zoomPoint
  zoomPoint=undefined
  const focus=point&&!centerCrossAxis&&el.querySelector<HTMLElement>('[data-key="'+point.key+'"]')
  if(point&&focus){
    const area=el.getBoundingClientRect(),rect=focus.getBoundingClientRect()
    el.scrollLeft+=rect.left-area.left+point.u*rect.width-point.x
    el.scrollTop+=rect.top-area.top+point.v*rect.height-point.y
    offset.value=clamp((viewportStart(el)-viewportStart(target))/Math.max(1,pageExtent(target)),0,1)
  }else{
    if(centerCrossAxis){
      if(horizontal.value)el.scrollTop=0
      else el.scrollLeft=Math.max(0,(el.scrollWidth-el.clientWidth)/2)
      centerCrossAxis=false
    }
    else if(crossCenter!==undefined){
      if(horizontal.value)el.scrollTop=crossCenter*el.scrollHeight-el.clientHeight/2
      else el.scrollLeft=crossCenter*el.scrollWidth-el.clientWidth/2
    }
    const goal=distance(el)+viewportStart(target)-viewportStart(el)+offset.value*pageExtent(target)
    setDistance(el,clamp(goal,0,Math.max(0,limit(el))))
  }
  crossCenter=undefined
  measuredDistance=distance(el)
  requestAnimationFrame(()=>{
    if(seq!==alignment)return
    aligning=false
    if(focus&&continuous.value||distance(el)!==measuredDistance)synchronize()
  })
}
watch(slots,align,{flush:'post'})
watch([mode,effectiveFit,()=>prefs.rotation],()=>{centerCrossAxis=true})
function unreadTail(){
  if(half.value&&!secondHalf.value)return '本页还有另一半'
  const el=viewport.value,shownPages=mode.value==='spread'?pages.value:[here.value]
  if(!chapter.value||!el||shownPages.at(-1)?.page!==chapter.value.page_count-1)return '本话还有未读页面'
  if(preparing.has(here.value.chapter)||prepareErrors.has(here.value.chapter))return '请等待当前章节加载，或重试'
  const box=el.getBoundingClientRect()
  for(const p of shownPages){
    const key=pageKey(p),node=el.querySelector<HTMLElement>('[data-key="'+key+'"]')
    const img=node?.querySelector('img')
    if(!node||!img?.complete||!img.naturalWidth||broken.has(key)||!pictures.has(key))return '请等待当前图片加载，或重试'
    const bounds=node.getBoundingClientRect()
    if(bounds.bottom>box.bottom+2)return '已是最后一张，还可向下阅读'
    if(prefs.rtl?bounds.left<box.left-2:bounds.right>box.right+2)return '已是最后一张，还可横向阅读'
  }
  return ''
}
function markRead(){
  if(quiet.value||stale.value||!chapter.value||lastFinished===chapter.value.id||syncing.has(chapter.value.id)||unreadTail())return
  lastFinished=chapter.value.id
  void persist(true).catch(()=>{})
}
function setPosition(p:Page,fraction:number,reading=true){
  if(pageKey(p)!==pageKey(here.value)){
    crossing.value=undefined
    // 即使有预载尺寸，跳回的历史页也可能加载失败。先保留上一张可读图。
    if(p.chapter===here.value.chapter&&!pageReady(p)&&(dirty||activeSeconds.length))void persist().catch(()=>{})
  }
  if(here.value.chapter!==p.chapter){
    status.value=''
    if(reading&&nextChapter.value===p.chapter)markRead()
    // 快速跨话又返回时也要写入离开的章节，防抖仅合并同一话内的滚动。
    if(dirty||activeSeconds.length)void persist().catch(()=>{})
    lastFinished=''
  }
  if(pageKey(here.value)!==pageKey(p))here.value=p
  offset.value=clamp(fraction,0,1)
  changed()
}
function synchronize(){
  const el=viewport.value
  if(!el||!chapter.value||aligning&&distance(el)===measuredDistance)return
  measuredDistance=distance(el)
  const items=Array.from(el.querySelectorAll<HTMLElement>('[data-key]'))
  const start=viewportStart(el)
  let i=0
  if(continuous.value)while(i+1<items.length&&viewportStart(items[i+1])<=start+2)i++

  const atEnd=distance(el)>=limit(el)-1
  if(continuous.value&&atEnd&&next.value===null)i=items.length-1
  if(!items[i])return
  const position=continuous.value?pages.value[i]:here.value
  if(position.chapter!==here.value.chapter&&!pictures.has(pageKey(position))){
    crossing.value=position
    align()
    return
  }
  const fraction=(start-viewportStart(items[i]))/Math.max(1,pageExtent(items[i]))
  setPosition(position,fraction)
  if(position.page===chapter.value.page_count-1||mode.value==='spread')markRead()
}
function onScroll(){
  if(!scrollFrame&&!aligning)scrollFrame=requestAnimationFrame(()=>{scrollFrame=0;synchronize()})
}
function jump(p:Page,fraction=0,reading=true,second=false){
  if(!chapters[p.chapter])return
  crossing.value=undefined
  centerCrossAxis=true
  setPosition({chapter:p.chapter,page:clamp(p.page,0,chapters[p.chapter].page_count-1)},fraction,reading)
  secondHalf.value=second
  void nextTick(align)
}
// 只记本次主动查阅前的可读页。翻页不覆盖返回点，跳到相邻话也不代表读完了原话。
const returnPoint=ref<{review:boolean;position:Page;offset:number;horizontal:boolean;half?:Half;cross?:number}>()
function displayedPage(el:HTMLElement){
  if(pageReady())return true
  // 缓存命中时原图可能先于 load 回调可见。只在查阅取点和退出时认实际画面，不扩大计时和读完条件。
  const p=here.value,key=pageKey(p)
  if(!pictures.has(key)||broken.has(key)||preparing.has(p.chapter)||prepareErrors.has(p.chapter))return false
  const frame=el.querySelector<HTMLElement>('.cr-image[data-key="'+key+'"]')
  const image=frame?.querySelector<HTMLImageElement>('img[data-page]')
  if(!frame||!image?.complete||!image.naturalWidth||getComputedStyle(image).visibility!=='visible')return false
  const box=frame.getBoundingClientRect(),area=el.getBoundingClientRect()
  return box.width>0&&box.height>0&&box.left<area.right&&box.right>area.left&&box.top<area.bottom&&box.bottom>area.top
}
function lookup(p:Page,fraction=0,fromPanel=false,side?:Half,review=false){
  if(!canReadChapter(chapters[p.chapter])){notify(chapterNotice(chapters[p.chapter])||'该章节已不可用');return}
  syncPendingScroll()
  const el=viewport.value
  if(el&&displayedPage(el)&&(pageKey(p)!==pageKey(here.value)||fraction!==offset.value||isSecond(side)!==secondHalf.value)){
    const extent=horizontal.value?el.scrollHeight-el.clientHeight:el.scrollWidth-el.clientWidth
    const cross=extent>0?(horizontal.value?el.scrollTop:el.scrollLeft)/extent:undefined
    returnPoint.value={review:reviewing.value,position:{...here.value},offset:offset.value,horizontal:horizontal.value,half:half.value,cross}
  }
  if(review&&!quiet.value){
    if(!el||!displayedPage(el)){notify('请等当前页显示后再回看书签。');return}
    void persist(false,true,el).catch(()=>{})
    reviewing.value=true
  }
  if(fromPanel&&!pinned.value){
    left.value=''
    el?.focus({preventScroll:true})
  }
  jump(p,fraction,false,isSecond(side))
  reveal()
}
function continueHere(){
  if(privateReading||!reviewing.value||stale.value||!pageReady())return
  syncPendingScroll()
  if(!pageReady()||crossing.value)return
  reviewing.value=false
  changed()
  void persist(false,true).then(()=>{if(!savingError.value&&!reviewing.value)notify('已从此处续读',true)}).catch(()=>{})
}
function revisit(){
  const origin=returnPoint.value
  if(!origin)return
  syncPendingScroll()
  returnPoint.value=undefined
  if(!pinned.value)left.value=''
  jump(origin.position,origin.horizontal===horizontal.value?origin.offset:0,false,isSecond(origin.half))
  reviewing.value=origin.review
  void nextTick(()=>{
    const el=viewport.value
    if(!el||pageKey(here.value)!==pageKey(origin.position))return
    if(origin.cross!==undefined&&origin.horizontal===horizontal.value){
      if(horizontal.value)el.scrollTop=origin.cross*(el.scrollHeight-el.clientHeight)
      else el.scrollLeft=origin.cross*(el.scrollWidth-el.clientWidth)
    }
    el.focus({preventScroll:true})
  })
  reveal()
}
function openChapter(i:number){lookup({chapter:i,page:0},0,true)}
function crossTo(p:Page,backward=false){
  if(p.chapter!==here.value.chapter&&!pictures.has(pageKey(p))){
    crossing.value={...p,backward}
    return
  }
  jump(p,0,true,backward)
}
function byChapter(direction:number){
  const i=direction>0?nextChapter.value:previousChapter.value
  if(i!==undefined)crossTo({chapter:i,page:0})
  else if(direction>0&&(mode.value==='spread'?pages.value.at(-1)?.page:here.value.page)===chapter.value.page_count-1)finish()
  else if(direction>0)notify('已经是最后一话')
  else notify('已经是第一话')
}
function finish(){
  const reason=unreadTail()
  if(reason){notify(reason);return}
  markRead()
  if(chapter.value.missing){notify('已读完本话的离线副本');return}
  if(chapters.some(c=>c.revised&&!c.missing&&!canReadChapter(c))){notify('已读到最后一个可阅读章节，改版章节待核对');return}
  const finished=props.comic.completed===1 || (props.comic.completed==null && props.comic.source!=='network')
  notify(finished?'全书完':'已读至最新话')
}
function turn(direction:number){
  if(preparing.has(here.value.chapter)||prepareErrors.has(here.value.chapter)){notify('请等待当前章节加载，或重试');return}
  if(half.value&&secondHalf.value===(direction<0)){
    jump(here.value,0,true,direction>0)
    return
  }
  let destination:Page|null
  if(continuous.value)destination=adjacent(chapters,here.value,direction)
  else destination=direction>0?next.value:previous.value
  if(!destination){
    if(direction>0)finish()
    else notify('已经是第一页')
    return
  }
  if(direction>0&&destination.chapter>here.value.chapter){
    const reason=unreadTail()
    if(reason){notify(reason);return}
    markRead()
  }
  crossTo(destination,direction<0)
}
let lastWheel=0
function pan(delta:number){
  const el=viewport.value
  if(!el)return
  const current=distance(el),end=limit(el)
  if((delta>0&&current<end-1)||(delta<0&&current>1)){
    setDistance(el,clamp(current+delta,0,end));return
  }
  if(Date.now()-lastWheel<230)return
  lastWheel=Date.now()
  turn(Math.sign(delta))
}
function panVertically(delta:number){
  const el=viewport.value
  // 横向连续模式放大后上下键只移动画面，左右键仍按阅读方向翻页。
  if(el&&horizontal.value&&el.scrollHeight>el.clientHeight+1)el.scrollTop+=delta
  else pan(delta)
}
function wheel(e:WheelEvent){
  if(e.ctrlKey){
    e.preventDefault()
    zoom(e.deltaY<0?10:-10,e)
    return
  }
  if(!e.deltaY||e.shiftKey)return
  if(continuous.value&&!horizontal.value){
    const el=viewport.value
    if(el&&(e.deltaY<0?el.scrollTop>0:el.scrollTop<limit(el)-1))return
  }
  e.preventDefault()
  pan(e.deltaY*(e.deltaMode===1?32:e.deltaMode===2?window.innerHeight:1))
}

// 直接取已解码的原图绘制放大区域，不增加图片请求，也不改缩放与进度。
const lens=ref<HTMLCanvasElement>()
let drag:{x:number;y:number;top:number;left:number}|undefined,magnifying=false,moved=false
function mouseDown(e:PointerEvent){
  moved=false
  if(e.pointerType==='touch')return
  const el=viewport.value
  if(!el||!(e.target instanceof Element)||!e.target.closest('.cr-image')||e.target.closest('.cr-placeholder'))return
  if(e.button===0||e.button===1)el.setPointerCapture(e.pointerId)
  if(e.button===1){e.preventDefault();magnifying=true;mouseMove(e)}
  else if(e.button===0)drag={x:e.clientX,y:e.clientY,top:el.scrollTop,left:el.scrollLeft}
}
function mouseMove(e:MouseEvent){
  const el=viewport.value,canvas=lens.value
  if(!el||!canvas)return
  if(drag&&(e.buttons&1)){
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y
    if(Math.hypot(dx,dy)>4)moved=true
    if(moved){el.scrollLeft=drag.left-dx;el.scrollTop=drag.top-dy}
  }
  if(!magnifying)return
  const clip=document.elementFromPoint(e.clientX,e.clientY)?.closest<HTMLElement>('.cr-clip')
  const image=clip?.querySelector('img')
  const ctx=canvas.getContext('2d')
  if(!clip||!image?.naturalWidth||!ctx){canvas.hidden=true;return}
  const rect=clip.getBoundingClientRect(),x=e.clientX,y=e.clientY
  canvas.hidden=false
  canvas.style.left=x+'px';canvas.style.top=y+'px'
  canvas.style.filter='brightness('+prefs.brightness+'%)'
  ctx.clearRect(0,0,432,432)
  ctx.save()
  ctx.translate(216+4*(rect.left+rect.width/2-x),216+4*(rect.top+rect.height/2-y))
  ctx.rotate(prefs.rotation*Math.PI/180)
  ctx.scale(4,4)
  ctx.drawImage(image,image.offsetLeft-clip.offsetWidth/2,image.offsetTop-clip.offsetHeight/2,image.offsetWidth,image.offsetHeight)
  ctx.restore()
}
function releaseMouse(){
  drag=undefined;magnifying=false
  if(lens.value)lens.value.hidden=true
}
function narrowWindow(){
  small.value=window.innerWidth<560
  if(singleDrawer()&&right.value)left.value=''
}
function keyboard(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||curtainOpen.value||!chapter.value||exitDialog.value?.open||removeDialog.value?.open)return
  if(event.key==='Tab'){reveal();return}
  if(event.key==='F11'&&!event.altKey&&!event.metaKey&&!event.ctrlKey){
    event.preventDefault()
    if(!event.repeat)toggleFull()
    return
  }
  const target=event.target instanceof HTMLElement?event.target:null
  if(editingPage.value!==undefined&&event.key==='Escape'){event.preventDefault();cancelPage();return}
  if((event.ctrlKey||event.metaKey)&&!event.altKey&&!event.shiftKey&&event.key.toLowerCase()==='g'
    &&!target?.closest('textarea,[contenteditable]')&&chapter.value.page_count>1){
    event.preventDefault()
    editPage()
    return
  }
  if(left.value==='目录'&&!thumbs.value&&cycleChapterMatch(event))return
  if((event.ctrlKey||event.metaKey)&&!event.altKey&&!event.shiftKey&&event.key.toLowerCase()==='f'&&
    !target?.closest('textarea,[contenteditable]')){
    event.preventDefault()
    if(left.value!=='目录')panel('目录')
    thumbs.value=false
    void nextTick(()=>root.value?.querySelector<HTMLInputElement>('.cr-search input')?.select())
    return
  }
  if(event.key==='Escape'){
    if(left.value==='目录'&&!thumbs.value&&filter.value)clearFilter()
    else if(crossing.value)crossing.value=undefined
    else if(left.value||right.value){
      const closeRight=right.value&&(!left.value||!target?.closest('.cr-left'))
      closePanel(closeRight?'阅读设置':left.value,true)
    }
    else if(full.value)toggleFull()
    else if(shown.value){
      if(target?.closest('.cr-top,.cr-bottom'))viewport.value?.focus({preventScroll:true})
      controls.value=false
    }else reveal()
    event.preventDefault()
    return
  }
  if(event.altKey&&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&event.key==='ArrowLeft'
    &&!target?.closest('input:not([type=range]),textarea,select,[contenteditable]')){
    event.preventDefault()
    if(!event.repeat)revisit()
    return
  }
  if(target?.closest('input,textarea,select,[contenteditable],.cr-drawer'))return
  if(event.key===' '&&event.target instanceof HTMLButtonElement&&event.target.matches(':focus-visible'))return
  const step=(horizontal.value?dimensions.width:dimensions.height)*.85
  const keys:Record<string,()=>void>={
    ArrowLeft:()=>turn(prefs.rtl?1:-1),ArrowRight:()=>turn(prefs.rtl?-1:1),
    ArrowDown:()=>panVertically(96),ArrowUp:()=>panVertically(-96),PageDown:()=>pan(step),PageUp:()=>pan(-step),
    ' ':()=>pan(event.shiftKey?-step:step),Home:()=>jump({chapter:here.value.chapter,page:0}),
    End:()=>jump({chapter:here.value.chapter,page:chapter.value.page_count-1}),
    '+':()=>zoom(10),'=':()=>zoom(10),'-':()=>zoom(-10),'0':resetZoom
  }
  if(keys[event.key]&&!event.altKey&&!event.metaKey){event.preventDefault();keys[event.key]()}
}
let resize:ResizeObserver
onMounted(async()=>{
  reveal()
  window.addEventListener('keydown',keyboard)
  window.addEventListener('mouseup',releaseMouse)
  window.addEventListener('blur',releaseMouse)
  window.addEventListener('resize',narrowWindow)
  document.addEventListener('fullscreenchange',fullscreenChanged)
  if(!viewport.value)return
  if(document.activeElement===document.body)viewport.value.focus({preventScroll:true})
  resize=new ResizeObserver(entries=>{
    const box=entries[0].contentRect
    dimensions.width=Math.max(1,Math.floor(box.width))
    dimensions.height=Math.max(1,Math.floor(box.height))
  })
  resize.observe(viewport.value)
  centerCrossAxis=true
  changed()
  tick=window.setInterval(()=>{
    if(!stale.value&&document.visibilityState==='visible'&&document.hasFocus()&&canCountTime()){
      if(activeSeconds.length<60)activeSeconds.push(Math.floor(Date.now()/1000)-1)
      if(activeSeconds.length>=15)void persist().catch(()=>{})
    }
  },1000)
  if(desktop)full.value=await desktop.isFullscreen().catch(()=>false)
})
onBeforeUnmount(()=>{
  endPreview()
  resolveExit(false)
  resize?.disconnect()
  cancelAnimationFrame(scrollFrame)
  clearTimeout(hideTimer);clearTimeout(noticeTimer);clearTimeout(saveTimer);clearInterval(tick)
  window.removeEventListener('keydown',keyboard)
  window.removeEventListener('mouseup',releaseMouse)
  window.removeEventListener('blur',releaseMouse)
  clearTimeout(clickTimer)
  window.removeEventListener('resize',narrowWindow)
  document.removeEventListener('fullscreenchange',fullscreenChanged)
  if(ownsFullscreen)void setFullscreen(false).catch(()=>{})
  if(!leaving)void persist().catch(()=>{})
})
</script>

<template>
  <section ref="root" class="comic-reader" :class="{'cr-dark-hud':isDarkCanvas,'with-reel':showReel,'cr-open-book':mode==='spread'&&pages.length===2&&!prefs.gap&&effectiveFit==='contain'&&!prefs.rotation}" aria-label="漫画阅读器" :style="{'--cr-bg':prefs.bg}" @mousemove="track" @focusin="toolFocused" @focusout="keyboardTools=false">
    <div v-if="!chapter" class="cr-unavailable">本漫画暂无可阅读的章节。<button :title="backLabel||'返回漫画空间'" @click="close">{{backLabel||'返回漫画空间'}}</button></div>
    <template v-else>
      <div ref="viewport" class="cr-viewport" role="region" aria-label="漫画画面" tabindex="-1" :style="{'--cr-vw':dimensions.width+'px','--cr-vh':dimensions.height+'px'}" :class="{'cr-horizontal':horizontal,'cr-reversed':reversed,'cr-reserved':reserved,'cr-pin-left':left,'cr-pin-right':right,'cr-pan':canPan}"
        @scroll.passive="onScroll" @wheel="wheel" @click="onViewportClick" @dblclick="onViewportDblClick"
        @pointerdown="mouseDown" @pointermove="mouseMove" @pointercancel="releaseMouse" @lostpointercapture="releaseMouse">
        <div class="cr-track" :class="{'cr-column':mode==='strip'}" :style="{gap:prefs.gap+'px'}">
          <template v-for="{p,key,size,divider} in slots" :key="key">
            <div v-if="divider" class="cr-divider"><span>{{chapters[p.chapter].title}}</span></div>
            <div :data-key="key" class="cr-image" :style="{width:size.width+'px',height:size.height+'px'}">
              <div v-if="broken.has(key)" class="cr-placeholder" role="alert" @click.stop @dblclick.stop><ImageIcon/>第 {{p.page+1}} 页 · {{failureLabel(p)}}<button @click="retry(key)">重新加载</button></div>
              <div v-else-if="preparing.has(p.chapter)||prepareErrors.has(p.chapter)" class="cr-placeholder" role="status" @click.stop @dblclick.stop>
                {{prepareErrors.get(p.chapter)||'正在读取目录…'}}<button v-if="prepareErrors.has(p.chapter)" @click="prepare(p.chapter)">重试</button>
              </div>
              <template v-else>
                <span v-if="!renderedPages.has(key)" class="cr-placeholder" role="status">正在加载第 {{p.page+1}} 页…</span>
                <div class="cr-clip" :style="{width:size.clipW+'px',height:size.clipH+'px',transform:'translate(-50%,-50%) rotate('+prefs.rotation+'deg)'}">
                  <div v-for="slice in size.slices" :key="slice" class="cr-slice" :style="{height:(100/size.slices)+'%',filter:prefs.brightness===100?undefined:'brightness('+prefs.brightness+'%)'}">
                    <img :src="url(p)" :data-page="key" :alt="slice===1?chapters[p.chapter].title+' 第 '+(p.page+1)+' 页':''" decoding="async" draggable="false"
                      :fetchpriority="key===pageKey(here)?'high':'low'" :style="{width:size.rawW+'px',height:size.rawH+'px',left:-size.dx+'px',top:-(size.dy+(slice-1)*size.clipH/size.slices)+'px',visibility:pictures.has(key)?'visible':'hidden'}"
                      @vue:before-unmount="slice===1&&renderedPages.delete(key)"
                      @load="slice===1&&loaded($event,p)" @error="failed(p)"/>
                  </div>
                </div>
              </template>
            </div>
          </template>
        </div>
        <template v-for="p in prefetch" :key="pageKey(p)"><img v-if="!preparing.has(p.chapter)&&!prepareErrors.has(p.chapter)" class="cr-prefetch" :src="url(p)" alt="" aria-hidden="true" fetchpriority="low" @load="loaded($event,p)" @error="failed(p)"/></template>
      </div>
      <canvas ref="lens" width="432" height="432" class="cr-lens" hidden aria-hidden="true"/>
      <header class="cr-top" :class="{hidden:!shown}" data-tauri-drag-region @mouseenter="reveal" @mouseleave="controls&&reveal()">
        <div class="cr-nav" data-tauri-drag-region>
          <button :aria-label="backLabel||'返回漫画空间'" :title="backLabel||'返回漫画空间'" @click="close"><ArrowLeft/><span>{{backLabel||'返回漫画空间'}}</span></button>
          <button v-if="returnPoint" class="cr-return" aria-label="返回原处" aria-keyshortcuts="Alt+ArrowLeft"
            :title="'返回 '+chapters[returnPoint.position.chapter].title+' · 第 '+(returnPoint.position.page+1)+' 页（Alt + ←）'" @click="revisit"><Undo2/><span>返回原处</span></button>
          <span v-if="quiet" class="quiet-label" title="本次阅读不更新进度、时长与阅读记录">{{reviewing?'回顾':'无痕'}}</span>
          <button v-if="reviewing&&!privateReading" class="review-continue" title="从当前画面开始更新阅读进度" :disabled="stale||!pageReady()||!!crossing" @click="continueHere">从此处续读</button>
          <span v-if="toolbarFeedback&&status&&!quiet&&!savingError&&!crossing" class="reader-brief-feedback" role="status">{{status}}</span>
        </div>
        <strong class="folio-title" v-reader-title="comic.title+' · '+chapter.title" data-tauri-drag-region>
          <span data-tauri-drag-region>{{comic.title}}</span>
          <small data-tauri-drag-region>{{chapter.missing?'离线副本 · ':chapter.revised?'本机旧版 · ':''}}{{chapter.title}}</small>
        </strong>
        <div class="cr-actions" data-tauri-drag-region>
          <button aria-label="目录" title="目录（Ctrl + F 搜索章节）" aria-keyshortcuts="Control+F" :aria-expanded="left==='目录'" :aria-pressed="left==='目录'" @click="panel('目录')"><BookOpen/><span>目录</span></button>
          <button aria-label="书签" :title="drawerTitle" :aria-expanded="left==='书签'" :aria-pressed="left==='书签'" @click="panel('书签')">
            <component :is="currentMark?BookmarkCheck:Bookmark"/><i v-if="drafts.size" class="cr-drafts">{{drafts.size}}</i>
          </button>
          <button class="cr-direction" aria-label="切换翻页方向" :aria-pressed="prefs.rtl" :title="prefs.rtl?'当前从右到左，切换为从左到右':'当前从左到右，切换为从右到左'" @click="prefs.rtl=!prefs.rtl">
            <ArrowLeftRight/><span>{{prefs.rtl?'从右向左':'从左向右'}}</span>
          </button>
          <button class="cr-tile" aria-label="切换双页" title="双页与单页切换" :aria-pressed="mode==='spread'" @click="chooseMode(mode==='spread'?'single':'spread')"><BookOpen/><span>{{mode==='spread'?'单页':'双页'}}</span></button>
          <button class="cr-tile" aria-label="裁边" title="自动裁去白边" :aria-pressed="prefs.trim" @click="prefs.trim=!prefs.trim"><Crop/><span>裁边</span></button>
          <button class="cr-tile" aria-label="旋转" title="顺时针旋转 90°" @click="prefs.rotation=(prefs.rotation+90)%360"><RotateCw/><span>旋转</span></button>
          <button class="cr-tile cr-cover" aria-label="设为封面" :title="fixedCover?'封面已锁定':'使用这张原图作为漫画封面'" :disabled="fixedCover||working||!pageReady()" @click="setCover"><ImageIcon/><span>设为封面</span></button>
          <button :aria-label="full?'退出全屏':'进入全屏'" aria-keyshortcuts="F11" :title="full?'退出全屏（F11）':'全屏（F11）'" @click="toggleFull">
            <component :is="full?Minimize:Maximize"/>
          </button>
          <button aria-label="阅读设置" title="阅读设置" :aria-pressed="right" :aria-expanded="right" @click="openOptions"><Settings2/></button>
        </div>
      </header>
      <aside v-if="left" class="cr-drawer cr-left" :aria-label="left">
        <div class="cr-head"><strong>{{left}}</strong><span v-if="left==='目录'">{{chapter.missing?'已撤下 · 离线副本':(here.chapter+1)+' / '+currentCount+' 话'}}</span><div class="cr-space"/>
          <button class="cr-pin" :title="prefs.pin?'选话后自动关闭面板':'选话后保留面板'" :aria-label="prefs.pin?'取消固定':'固定面板'" :aria-pressed="prefs.pin" @click="prefs.pin=!prefs.pin"><Pin/></button>
          <button aria-label="关闭左侧栏" title="关闭（Esc）" @click="closePanel(left,$event.detail===0)"><X/></button>
        </div>
        <template v-if="left==='目录'">
          <div class="cr-switch">
            <button :aria-pressed="!thumbs" @click="showPages(false)">章节</button>
            <button :aria-pressed="thumbs" @click="showPages(true)">本话缩略图</button>
          </div>
          <template v-if="thumbs">
            <div class="cr-search cr-batch">
              <button :disabled="batch===0" aria-label="上一组缩略图" @click="batch--"><ChevronLeft/></button>
              <button @click="scrollDirectory">定位当前页</button>
              <button :disabled="(batch+1)*thumbCount>=chapter.page_count" aria-label="下一组缩略图" @click="batch++"><ChevronRight/></button>
            </div>
            <div :key="chapter.id+'-'+batch" ref="directory" class="cr-thumbnails">
              <button v-for="index in thumbnailPages" :key="index" :aria-label="'跳至第 '+(index+1)+' 页'" :aria-current="here.page===index" @click="lookup({chapter:here.chapter,page:index},0,true)">
                <img v-if="!unavailable.has(thumb(chapter.id,index))" :src="thumb(chapter.id,index)" alt="" loading="lazy" @error="unavailable.add(thumb(chapter.id,index))"/>
                <small v-else>{{comic.source==='network'&&!chapter.downloaded?'尚未缓存':'暂无预览'}}</small>
                {{index+1}}
              </button>
            </div>
          </template>
          <template v-else>
            <div class="cr-search"><input v-model="filter" type="search" aria-keyshortcuts="F3 Shift+F3" aria-label="搜索章节" placeholder="输入话数或章名" title="输入话数或章名，输入 # 加序号定位原目录。F3 切换匹配项，回车阅读" @keydown="searchKey"/>
              <button @click="filter='';scrollDirectory()">定位本话</button>
            </div>
            <small v-if="filter.trim()&&filteredChapters.length" class="cr-results" role="status">找到 {{filteredChapters.length}} 话{{filteredChapters.length===1?canReadChapter(filteredChapters[0].chapter)?' · 回车阅读':'':' · F3 下一处'}}</small>
            <div ref="directory" class="cr-list cr-episodes">
              <button v-for="{chapter:c,index} in filteredChapters" :key="c.id" :aria-current="index===here.chapter" :aria-disabled="!canReadChapter(c)" @click="openChapter(index)">
                <span :title="c.title">{{c.title}}</span><small>{{c.missing||c.revised?chapterNotice(c):index===here.chapter?'第 '+(here.page+1)+' 页':c.page_count+' 页'}}</small><small v-if="syncing.has(c.id)">待同步</small><Check v-else-if="c.is_read" aria-label="已读"/>
              </button>
              <div v-if="!filteredChapters.length" class="cr-empty" role="status">
                没有匹配的章节
                <button @click="clearFilter">清空搜索</button>
              </div>
            </div>
          </template>
        </template>
        <template v-else>
          <div class="cr-mark">
            <strong>{{chapter.title}} · {{comicPageCaption(here.page,half)}}</strong>
            <small class="cr-muted" v-if="currentMark">每页保留一个书签。修改备注会保留原位置（{{comicPageCaption(currentMark.page,currentMark.half)}}）。</small>
            <textarea :key="pageKey(here)" v-model="note" :disabled="working" placeholder="添加书签备注（可选）" aria-label="书签备注" maxlength="500" rows="3"/>
            <button :disabled="working||!!currentMark&&!drafts.has(pageKey(here))" class="cr-save" @click="bookmark()">{{currentMark?'更新备注':'添加书签'}}</button>
            <button v-if="canMoveMark" :disabled="working" @click="bookmark(undefined,true)">{{drafts.has(pageKey(here))?'保存备注并移动书签至当前位置':'将书签移到当前位置'}}</button>
            <button v-if="drafts.has(pageKey(here))" :disabled="working" @click="drafts.delete(pageKey(here))">放弃本页草稿</button>
            <button v-else-if="drafts.size" @click="editDraft">返回未保存的备注（{{drafts.size}}）</button>
          </div>
          <div class="cr-list">
            <p v-if="!marks.length" class="cr-muted">暂时没有书签</p>
            <div v-for="m in marks" :key="m.id" class="cr-mark-row">
              <button :disabled="!canReadPage(chapterFor(m.chapter_id),m.page)" title="回看书签，不改进度" @click="lookup({chapter:byId.get(m.chapter_id)??-1,page:m.page},m.offset,true,m.half,true)">
                <img v-if="canReadPage(chapterFor(m.chapter_id),m.page)&&!unavailable.has(thumb(m.chapter_id,m.page))" loading="lazy" :src="thumb(m.chapter_id,m.page)" alt="" @error="unavailable.add(thumb(m.chapter_id,m.page))"/>
                <ImageIcon v-else aria-label="暂无预览"/>
                <span>{{chapterFor(m.chapter_id)?.title}} · {{comicPageCaption(m.page,m.half)}}<small v-if="chapterNotice(chapterFor(m.chapter_id))">{{chapterNotice(chapterFor(m.chapter_id))}}</small><small v-if="m.note">{{m.note}}</small></span>
              </button>
              <button :disabled="working" aria-label="移除书签" @click="askRemove(m)"><Trash2/></button>
            </div>
          </div>
        </template>
      </aside>
      <aside v-if="right" class="cr-drawer cr-right" aria-label="阅读设置">
        <div class="cr-head">
          <strong>漫画阅读设置</strong><div class="cr-space"/>
          <button class="cr-pin" :title="prefs.pin?'点击画面时关闭设置':'点击画面时保留设置'" :aria-label="prefs.pin?'取消固定设置':'固定设置面板'" :aria-pressed="prefs.pin" @click="prefs.pin=!prefs.pin"><Pin/></button>
          <button aria-label="关闭阅读设置" title="关闭（Esc）" @click="closePanel('阅读设置',$event.detail===0)"><X/></button>
        </div>
        <div class="cr-options">
          <section>
            <div class="cr-setting-title"><strong>阅读模式</strong><small v-if="prefs.mode==='auto'">当前为{{modeLabel}}</small></div>
            <div class="cr-values cr-modes" role="group" aria-label="阅读模式">
              <button v-for="[key,name] in modes" :key="key" :title="key==='strip'?'纵向连续 · 适合长条漫画':name" :aria-label="name" :aria-pressed="prefs.mode===key" @click="chooseMode(key)">
                <component :is="modeIcons[key]"/>{{shortModes[key]}}
              </button>
            </div>
            <label v-if="mode==='spread'"><input type="checkbox" v-model="prefs.soloCover"/>封面单独显示</label>
            <label><input type="checkbox" v-model="prefs.filmstrip"/>显示底部缩略图</label>
          </section>
          <section>
            <div class="cr-setting-title"><strong>宽页处理</strong><small>{{isWide(here)?'已识别为宽页':'竖页保持整张'}}</small></div>
            <label><input type="checkbox" v-model="prefs.splitWide"/>按阅读方向拆分宽页</label>
            <small v-if="continuous||prefs.rotation%180">连续滚动或侧转时显示整页。回到单页或双页后恢复设置。</small>
            <template v-else-if="isWide(here)">
              <div class="cr-values" role="group" aria-label="本页例外">
               <button :aria-pressed="!wideRule" @click="setWideRule()">跟随全书</button>
               <button :aria-pressed="wideRule==='whole'" @click="setWideRule('whole')">本页整张</button>
               <button :aria-pressed="wideRule==='split'" @click="setWideRule('split')">本页拆开</button>
              </div>
              <small>{{half?(prefs.rtl?'先右后左':'先左后右')+' · 当前为'+(half==='left'?'左':'右')+'半页':'当前保留跨页画面'}}</small>
            </template>
          </section>
          <section>
            <div class="cr-setting-title"><strong>翻页方向</strong><small v-if="mode==='strip'">上下滚动 · 左右键翻页</small></div>
            <div class="cr-values" role="group" aria-label="翻页方向">
              <button :aria-pressed="!prefs.rtl" @click="prefs.rtl=false">从左向右</button>
              <button :aria-pressed="prefs.rtl" @click="prefs.rtl=true">从右向左</button>
            </div>
          </section>
          <section>
            <div class="cr-setting-title"><strong>页面适配</strong><small v-if="prefs.mode==='auto'&&prefs.autoFit">随画面切换</small></div>
            <div class="cr-values" role="group" aria-label="页面适配">
              <button v-for="[key,name] in fits" :key="key" :title="name" :aria-label="name" :aria-pressed="effectiveFit===key" @click="chooseFit(key)">{{fitNames[key]}}</button>
            </div>
          </section>
          <section>
            <div class="cr-setting-title"><strong>画面背景</strong>
              <label class="cr-color">自定义<input aria-label="自定义背景颜色" type="color" v-model="prefs.bg"/></label>
            </div>
            <div class="cr-values cr-papers" role="group" aria-label="画面背景">
              <button v-for="[name,color] in papers" :key="color" :aria-pressed="prefs.bg?.toLowerCase()===color" @click="prefs.bg=color">
                <i :style="{background:color}"/>{{name}}
              </button>
            </div>
          </section>
          <section>
            <div class="cr-setting-title">
              <strong>缩放</strong>
              <div class="cr-stepper">
                <button aria-label="缩小画面" :disabled="prefs.zoom<=20" @click="zoom(-10)"><Minus/></button>
                <button aria-label="恢复默认缩放" title="恢复 100%" @click="resetZoom">{{prefs.zoom}}%</button>
                <button aria-label="放大画面" :disabled="prefs.zoom>=400" @click="zoom(10)"><Plus/></button>
              </div>
            </div>
            <input :value="prefs.zoom" type="range" min="20" max="400" step="5" aria-label="画面缩放" :aria-valuetext="prefs.zoom+'%'" @input="zoom(Number(($event.target as HTMLInputElement).value)-prefs.zoom)"/>
            <label class="cr-range">亮度<input v-model.number="prefs.brightness" type="range" min="30" max="140"/><span>{{prefs.brightness}}%</span></label>
          </section>
          <section>
            <div class="cr-setting-title"><strong>画幅细节</strong>
              <label v-if="effectiveFit==='width'||effectiveFit==='contain'"><input type="checkbox" v-model="prefs.fixed"/>固定宽度</label>
            </div>
            <label v-if="effectiveFit==='width'||effectiveFit==='contain'" class="cr-range">宽度
              <input v-if="prefs.fixed" v-model.number="prefs.fixedWidth" type="range" min="300" max="2400" step="20" aria-label="固定宽度"/>
              <input v-else v-model.number="prefs.width" type="range" min="25" max="100" aria-label="宽度比例"/>
              <span>{{prefs.fixed?prefs.fixedWidth+' px':prefs.width+'%'}}</span>
            </label>
            <label class="cr-range">间距<input v-model.number="prefs.gap" type="range" min="0" max="40"/><span>{{prefs.gap}} px</span></label>
            <div class="cr-setting-title">
              <label><input type="checkbox" v-model="prefs.trim"/>裁剪白边</label>
              <button @click="prefs.rotation=(prefs.rotation+90)%360"><RotateCw/>顺时针旋转 · {{prefs.rotation}}°</button>
            </div>
            <div class="cr-swatches">
              其他背景
              <button v-for="[name,color] in otherPapers" :key="color" :title="name" :style="{background:color}" :aria-label="name" :aria-pressed="prefs.bg?.toLowerCase()===color" @click="prefs.bg=color"/>
            </div>
          </section>
          <section>
            <strong>阅读操作</strong>
            <label><input type="checkbox" v-model="prefs.autoHide"/>自动隐藏工具栏</label>
            <label><input type="checkbox" v-model="prefs.divider"/>显示跨话分隔</label>
            <button :disabled="fixedCover||working||!pageReady()" @click="setCover"><ImageIcon/>{{fixedCover?'封面已锁定':'用当前页作封面'}}</button>
            <details class="cr-guide">
              <summary>快捷键与鼠标操作</summary>
              <dl>
                <dt>← / →</dt><dd>前后翻页</dd>
                <dt>↑ / ↓</dt><dd>上下滚动</dd>
                <dt>空格</dt><dd>向前阅读一屏</dd>
                <dt>Ctrl + F</dt><dd>搜索章节</dd>
                <dt>Ctrl + G</dt><dd>跳转到指定页</dd>
                <dt>Alt + ←</dt><dd>返回查阅前的位置</dd>
                <dt>Ctrl + 滚轮</dt><dd>缩放指针所在区域</dd>
                <dt>双击</dt><dd>恢复 100% 缩放</dd>
                <dt>左键拖动</dt><dd>移动画面</dd>
                <dt>按住中键</dt><dd>局部放大</dd>
                <dt>F11</dt><dd>切换全屏</dd>
              </dl>
            </details>
          </section>
        </div>
        <div class="cr-defaults">
          <small>{{quiet?'仅本次生效':'本漫画自动保存'}}</small>
          <button title="恢复初始阅读设置" @click="Object.assign(prefs,defaults)">恢复默认</button>
          <button :disabled="working" class="cr-save" @click="asDefault">设为全局默认</button>
        </div>
      </aside>
      <nav v-if="showReel" class="cr-reel" aria-label="本话画页" :class="{hidden:!shown}" :dir="prefs.rtl?'rtl':'ltr'" @mouseenter="reveal" @mouseleave="controls&&reveal()">
        <button v-for="i in reel" :key="chapter.id+':'+i" :aria-label="'转到第 '+(i+1)+' 页'" :title="'第 '+(i+1)+' 页'" :aria-current="pages.some(p=>p.page===i)" @click="lookup({chapter:here.chapter,page:i},0)">
          <img v-if="reelReady.has(thumb(chapter.id,i))&&!unavailable.has(thumb(chapter.id,i))" fetchpriority="low" :src="thumb(chapter.id,i)" alt="" @error="unavailable.add(thumb(chapter.id,i))">
          <span v-else>{{i+1}}</span>
        </button>
      </nav>
      <footer class="cr-bottom" :class="{hidden:!shown,'cr-single-page':chapter.page_count===1}" @mouseenter="reveal" @mouseleave="controls&&reveal()">
        <div class="cr-chapter-nav" :dir="prefs.rtl?'rtl':'ltr'">
          <button v-if="chapters.length>1" :title="previousChapter===undefined?'已是第一话':chapters[previousChapter].title" aria-label="上一话" :disabled="previousChapter===undefined" @click="byChapter(-1)"><ChevronsLeft/><span>上一话</span></button>
          <button class="cr-current" aria-label="定位当前章节" :title="chapter.title" @click="left='';panel('目录')"><List/><span>{{chapter.title}}</span></button>
          <button v-if="chapters.length>1" :title="nextChapter===undefined?'已是最后一话':chapters[nextChapter].title" aria-label="下一话" :disabled="nextChapter===undefined" @click="byChapter(1)"><span>下一话</span><ChevronsRight/></button>
        </div>
        <div class="cr-pagination" :dir="prefs.rtl?'rtl':'ltr'">
          <button v-if="chapter.page_count>1||chapters.length>1||half" :aria-keyshortcuts="prefs.rtl?'ArrowRight':'ArrowLeft'" aria-label="上一页" :title="prefs.rtl?'上一页（→）':'上一页（←）'" :disabled="firstPage" @click="turn(-1)"><ChevronLeft/><span>上一页</span></button>
          <input v-if="chapter.page_count>1" class="cr-seek" aria-label="章节页码" :style="{'--cr-fill':((dragPage??here.page+1)-1)/(chapter.page_count-1)*100+'%'}" :value="dragPage??here.page+1" type="range" min="1" :max="chapter.page_count" :dir="prefs.rtl?'rtl':'ltr'" :aria-valuetext="'第 '+(dragPage??here.page+1)+' 页，共 '+chapter.page_count+' 页'" @input="dragPage=Number(($event.target as HTMLInputElement).value)" @change="scrub"
            @pointermove="previewAt" @pointerenter="previewAt" @pointerleave="endPreview" @pointercancel="dragPage=undefined;endPreview()" @pointerup="endPreview"/>
          <span v-else class="cr-space"/>
          <button v-if="chapter.page_count>1&&editingPage===undefined" ref="pageButton" class="cr-pages" aria-label="跳转到指定页" aria-keyshortcuts="Control+G" title="输入页码跳转（Ctrl + G）" @click="editPage">{{pageLabel}} / {{chapter.page_count}} 页</button>
          <span v-else-if="editingPage!==undefined" class="cr-pages cr-enter-page">
            <input ref="pageEntry" v-model="editingPage" type="text" inputmode="numeric" aria-label="输入页码" autocomplete="off" @keydown.enter="submitPage" @blur="editingPage=undefined"/> / {{chapter.page_count}} 页
          </span>
          <span v-else class="cr-pages">{{pageLabel}} / {{chapter.page_count}} 页</span>
          <button :aria-keyshortcuts="prefs.rtl?'ArrowLeft':'ArrowRight'" aria-label="下一页" :title="lastPage?'读到页尾后完成阅读':prefs.rtl?'下一页（←）':'下一页（→）'" @click="turn(1)"><span>{{lastPage?'读完':'下一页'}}</span><Check v-if="lastPage" class="cr-end"/><ChevronRight v-else/></button>
        </div>
        <div v-if="showReel" class="cr-reel-switch">
          <button aria-label="整页优先" :aria-pressed="!prefs.splitWide" @click="prefs.splitWide=false">整页优先</button>
          <button aria-label="拆分阅读" :aria-pressed="prefs.splitWide" @click="prefs.splitWide=true">拆分阅读</button>
        </div>
        <div class="cr-view-options">
          <div class="cr-quick-modes" role="group" aria-label="快速排版">
            <button aria-label="适宽" :aria-pressed="effectiveFit==='width'" :title="effectiveFit==='width'?'恢复适应窗口':'适应宽度'" @click="chooseFit(effectiveFit==='width'?'contain':'width')">适宽</button>
            <button aria-label="切换单页" title="单页阅读" :aria-pressed="mode==='single'" @click="chooseMode('single')">单页</button>
            <button aria-label="切换条漫" title="纵向连续阅读" :aria-pressed="mode==='strip'" @click="chooseMode('strip')">条漫</button>
          </div>
          <label class="cr-inline-mode" :title="'切换阅读模式 · '+(prefs.mode==='auto'?'智能 · ':'')+modeLabel">
            <component :is="modeIcons[prefs.mode]"/><span>{{prefs.mode==='auto'?'智能 · ':''}}{{modeLabel}}</span><ChevronDown/>
            <select aria-label="切换阅读模式" :value="prefs.mode" @change="inlineMode">
              <option v-for="[key,name] in modes" :key="key" :value="key">{{name}}</option>
            </select>
          </label>
          <div class="cr-zoom">
            <button aria-label="缩小" title="缩小" :disabled="prefs.zoom<=20" @click="zoom(-10)"><Minus/></button>
            <button aria-label="重置缩放" title="恢复 100%" @click="resetZoom">{{prefs.zoom}}%</button>
            <button aria-label="放大" title="放大" :disabled="prefs.zoom>=400" @click="zoom(10)"><Plus/></button>
          </div>
        </div>
      </footer>
      <div v-if="preview!==undefined&&shown" class="cr-preview" :style="{left:previewX+'px'}">
        <img v-if="seek!==undefined&&!unavailable.has(thumb(chapter.id,seek))" :key="seek" :src="thumb(chapter.id,seek)" alt="" @error="unavailable.add(($event.target as HTMLImageElement).getAttribute('src')!)"/>
        <small v-else-if="seek!==undefined">{{comic.source==='network'&&!chapter.downloaded?'尚未缓存':'暂无预览'}}</small>
        第 {{preview+1}} 页
      </div>
      <dialog ref="exitDialog" class="cr-confirm" aria-labelledby="cr-draft-heading" @cancel.prevent="resolveExit(false)">
        <strong id="cr-draft-heading">还有 {{drafts.size}} 条书签备注未保存</strong>
        <p>离开将放弃这些草稿。已保存的书签不会受到影响。</p>
        <div><button autofocus @click="resolveExit(false)">返回编辑</button><button @click="resolveExit(true)">放弃草稿并离开</button></div>
      </dialog>
      <dialog ref="removeDialog" class="cr-confirm" aria-labelledby="cr-remove-heading" @close="removing=undefined">
        <strong id="cr-remove-heading">{{removing?.note?'移除书签和备注？':'移除书签？'}}</strong>
        <p v-if="removing" style="overflow-wrap:anywhere">{{chapterFor(removing.chapter_id)?.title}} · 第 {{removing.page+1}} 页<template v-if="removing.note"><br/>{{removing.note.slice(0,80)}}{{removing.note.length>80?'…':''}}</template></p>
        <div><button autofocus @click="removeDialog?.close()">取消</button><button :disabled="working||!removing" @click="removing&&bookmark(removing)">确认移除</button></div>
      </dialog>
      <button v-if="savingError" class="cr-status" @click="retryProgress().catch(()=>{})">{{savingError}}</button>
      <div v-else-if="crossing" class="cr-status" role="status">
        {{crossError||'正在加载 '+chapters[crossing.chapter].title+'…'}}
        <button v-if="crossError" @click="retryCross">重试</button>
        <button @click="crossing=undefined">取消</button>
      </div>
      <div v-else-if="status&&!toolbarFeedback" class="cr-status" role="status">{{status}}</div>
    </template>
  </section>
</template>
<style scoped>
.comic-reader {
  --bar:52px;--foot:44px;--strip-size:0px;--card:var(--ui-control,#fcfaf6);--line:var(--ui-line,#ddd8d0);
  --panel-left:clamp(276px,28vw,304px);--panel-right:clamp(286px,32vw,320px);
  --rail:var(--card);--selected-ink:var(--cr-accent);
  --ink:var(--ui-ink,#292722);--muted:var(--ui-muted,#776f64);--hover:var(--ui-hover,#eeeae2);
  --cr-accent:var(--ui-accent,#205949);--cr-selected:color-mix(in srgb,var(--cr-accent) 12%,var(--card));
  position:fixed;inset:0;z-index:980;background:var(--cr-bg);color:var(--ink);
  font-size:calc(13px * var(--font-scale,1));line-height:1.45;user-select:none;overflow:hidden;
}
.comic-reader.cr-dark-hud {
  color-scheme:dark;--ui-control:#20262d;--ui-line:#39424d;--ui-ink:#f1f1ed;--ui-muted:#b9c0c8;
  --ui-hover:#2d3531;--ui-accent:#a8d6bf;--ui-focus:var(--ui-accent);--ui-on-accent:#14251e;
  --rail:#1b2026;--cr-selected:#3a4653;--selected-ink:#f2faf5;
}
.comic-reader button {
  display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:30px;min-height:30px;
  height:auto;padding:5px 8px;border-radius:4px;background:transparent;border:0;color:inherit;font:inherit;cursor:pointer;
  white-space:nowrap;
}
.comic-reader button:hover:not(:disabled){background:var(--hover)}
.comic-reader button[aria-pressed=true]{color:var(--selected-ink);background:var(--cr-selected)}
.comic-reader button[aria-pressed=true]:not(:disabled):hover{background:color-mix(in srgb,var(--cr-selected) 86%,var(--cr-accent));color:var(--selected-ink)}
.comic-reader button:disabled{color:var(--ui-muted);cursor:not-allowed}
.comic-reader button:focus-visible{outline:2px solid currentColor;outline-offset:-2px}
.comic-reader button svg,.cr-placeholder svg{width:16px;height:16px;flex:none;stroke-width:1.7}
.comic-reader input[type=range],.comic-reader input[type=checkbox]{accent-color:var(--cr-accent)}
.cr-viewport{
  position:absolute;inset:0;overflow:auto;overscroll-behavior:none;overflow-anchor:none;scrollbar-width:none;
  background:var(--cr-bg);color:#fff;line-height:0;
}
.cr-viewport.cr-reserved{top:var(--bar);bottom:calc(var(--foot) + var(--strip-size))}
.cr-viewport.cr-pin-left{left:var(--panel-left)}
.cr-viewport.cr-pin-right{right:var(--panel-right)}
.cr-pan .cr-clip{cursor:grab}
.cr-pan .cr-clip:active{cursor:grabbing}
.cr-viewport:focus{outline:0}
.cr-viewport:not(.cr-horizontal) .cr-track:not(.cr-column) .cr-image{box-shadow:0 5px 22px #0003;border-radius:1px}
.cr-lens{position:fixed;z-index:6;transform:translate(-50%,-50%);width:216px;height:216px;pointer-events:none;border:2px solid #fff;border-radius:50%;box-shadow:0 4px 24px #0006;background:var(--cr-bg)}
.cr-lens[hidden]{display:none}
.cr-viewport::-webkit-scrollbar{display:none}
.cr-track{display:flex;align-items:center;justify-content:center;width:max-content;height:max-content;min-height:100%;min-width:100%;margin:0;padding:0}
.cr-track.cr-column{flex-direction:column}
.cr-reversed .cr-track{direction:rtl}
.cr-horizontal.cr-reversed{direction:rtl}
.cr-image{display:block;position:relative;flex:none;contain:layout paint;direction:ltr}
.cr-clip{position:absolute;top:50%;left:50%;overflow:hidden}
.cr-slice{position:relative;overflow:hidden;content-visibility:auto}
.cr-image img{display:block;position:absolute;max-width:none;max-height:none;margin:0;pointer-events:none}
.cr-prefetch{display:none}
.cr-divider{display:flex;justify-content:center;align-items:center;flex:none;height:42px;line-height:1.4;font-size:12px}
.cr-divider span{background:var(--rail);color:var(--muted);border-radius:3px;padding:5px 16px}
.cr-horizontal .cr-divider{writing-mode:vertical-rl;height:auto;width:42px}
.cr-horizontal .cr-divider span{padding:16px 5px}
.cr-placeholder,.cr-unavailable{
  display:flex;flex-direction:column;gap:12px;align-items:center;justify-content:center;padding:12px;
  text-align:center;overflow-wrap:anywhere;line-height:1.6;font-size:calc(14px * var(--font-scale,1));color:var(--muted);
  background:var(--card);position:absolute;inset:0
}
.cr-placeholder{position:sticky;inset:0 auto auto 0;width:min(100%,var(--cr-vw));height:min(100%,var(--cr-vh))}
.cr-placeholder svg{color:var(--cr-accent);width:24px;height:24px}
.cr-placeholder button,.cr-unavailable button,.cr-empty button{color:var(--cr-accent);background:var(--cr-selected);padding-inline:14px}
.cr-top,.cr-bottom{
  position:absolute;z-index:4;left:0;right:0;align-items:center;gap:clamp(7px,1vw,16px);
  background:var(--rail);padding-inline:clamp(14px,2.35vw,40px)
}
.cr-top{
  top:0;display:grid;grid-template-columns:auto minmax(0,1fr) auto;
  height:var(--bar);border-bottom:1px solid color-mix(in srgb,var(--line) 36%,transparent)
}
.cr-nav,.cr-actions,.cr-view-options{display:flex;align-items:center;gap:clamp(3px,.65vw,11px);min-width:0}
.cr-nav{padding-right:clamp(5px,1vw,16px);border-right:1px solid color-mix(in srgb,var(--muted) 22%,transparent)}
.cr-actions,.cr-view-options{justify-content:flex-end}
.cr-top button{flex:none}
.cr-top button.cr-return,.cr-top button.review-continue{color:var(--cr-accent)}
.cr-top button.review-continue{
  background:color-mix(in srgb,var(--cr-accent) 9%,transparent);
  border:1px solid color-mix(in srgb,var(--cr-accent) 24%,transparent);
  font-weight:550;white-space:nowrap
}
.cr-top .cr-drafts{font:600 12px/1.25 var(--font-ui);color:var(--selected-ink);font-variant-numeric:tabular-nums}
.cr-top .folio-title{
  min-width:0;display:flex;align-items:baseline;justify-content:flex-start;gap:0;
  font:600 calc(16px * var(--font-scale,1))/1.45 var(--ink-serif);letter-spacing:.025em
}
.cr-top strong span,.cr-top strong small,.cr-current span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:left}
.cr-top strong small{font:inherit;letter-spacing:.02em}
.cr-top strong small::before{content:'·';margin-inline:7px;color:var(--muted)}
.cr-top .folio-title{font:450 calc(21px * var(--font-scale,1))/1.5 var(--font-ui)}
.cr-top strong small{font:400 .67em/1.5 var(--font-ui);color:var(--muted)}
.cr-nav>button:first-child span{white-space:nowrap}
.cr-nav>button:first-child svg{height:24px;width:24px;stroke-width:1.35}
.cr-quick-modes{background:color-mix(in srgb,var(--ink) 5%,transparent);border-radius:4px}
.cr-dark-hud .cr-quick-modes{background:#252c35}
.cr-quick-modes{display:flex;flex:none;padding:2px}
.cr-quick-modes button{min-height:25px;padding:3px 10px;font-weight:500;font-size:.95em;color:var(--muted);border-radius:3px}
.cr-actions .cr-tile,.cr-actions .cr-direction{display:flex;flex-direction:column;gap:3px;font-size:calc(12px * var(--font-scale,1));padding:3px 6px}
.cr-actions :is(.cr-tile,.cr-direction) svg{width:19px;height:19px;stroke-width:1.4}
.cr-actions .cr-tile[aria-pressed=true]{background:transparent;color:var(--cr-accent)}
.cr-top.hidden{transform:translateY(-100%)}
.cr-bottom{
  display:grid;grid-template-columns:minmax(0,1fr) minmax(0,49%) minmax(0,1fr);bottom:0;height:var(--foot);
  border-top:1px solid color-mix(in srgb,var(--line) 36%,transparent);font-variant-numeric:tabular-nums
}
.cr-bottom.hidden{transform:translateY(100%)}
.hidden{opacity:0;pointer-events:none}
.cr-chapter-nav{display:flex;align-items:center;gap:3px;min-width:0}
.cr-bottom .cr-current{min-width:30px;max-width:min(10vw,168px);direction:ltr;color:var(--muted)}
.cr-pagination{display:flex;align-items:center;justify-content:center;min-width:0;gap:inherit}
.cr-single-page .cr-pagination .cr-space{display:none}
.cr-pagination button{flex:none}
.cr-pagination .cr-pages{direction:ltr}
.cr-bottom [dir=rtl]>button:not(.cr-current)>svg:not(.cr-end){transform:scaleX(-1)}
.cr-current>svg{display:none}
.cr-chapter-nav>button:not(.cr-current){flex:none;color:var(--muted)}
.cr-space{flex:1;align-self:stretch}
.cr-inline-mode{
  position:relative;display:inline-flex;flex-direction:row;height:32px;align-items:center;flex:none;gap:6px;
  padding:5px 8px;white-space:nowrap;border-radius:4px;color:var(--muted);cursor:pointer
}
.cr-inline-mode svg{width:16px;height:16px;stroke-width:1.7}
.cr-inline-mode svg:last-of-type{width:13px;height:13px}
.cr-inline-mode:hover{background:var(--hover);color:var(--ink)}
.cr-inline-mode:has(:focus-visible){outline:2px solid var(--ui-focus);outline-offset:-2px}
.cr-inline-mode select{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}
.cr-inline-mode select option{background:var(--card);color:var(--ink)}
.comic-reader input[type=range]{appearance:auto;min-width:0;flex:1;height:22px;width:100%;background:transparent!important;box-shadow:none;border:none;padding:0;cursor:pointer}
.comic-reader input[type=range]:focus-visible{outline:2px solid var(--ui-focus);outline-offset:3px}
@media (forced-colors:none){
  .comic-reader input.cr-seek{appearance:none;--cr-direction:to right}
  .comic-reader input.cr-seek[dir=rtl]{--cr-direction:to left}
  .cr-seek::-webkit-slider-runnable-track{
    height:3px;border-radius:2px;background:linear-gradient(var(--cr-direction),var(--cr-accent) var(--cr-fill),color-mix(in srgb,var(--muted) 38%,transparent) var(--cr-fill))
  }
  .cr-seek::-webkit-slider-thumb{appearance:none;background:var(--cr-accent);height:12px;width:12px;border-radius:50%;margin-top:-4.5px}
}
.cr-zoom{display:flex;align-items:center;border-left:1px solid var(--line);padding-left:7px}
.cr-zoom button:nth-child(2),.cr-stepper button:nth-child(2){min-width:4.4em;font-variant-numeric:tabular-nums}
.cr-bottom .cr-pages{flex:none;min-width:6em;text-align:center;font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--muted)}
.cr-bottom button.cr-pages{color:var(--ink)}
.cr-bottom .cr-enter-page{display:flex;align-items:center;gap:5px}
.cr-enter-page input{width:4em;min-width:0;height:28px;padding:2px 4px;border-radius:5px;border:1px solid var(--cr-accent);background:var(--card);color:var(--ink);font:inherit;text-align:center}
.cr-drawer{
  position:absolute;z-index:3;top:var(--bar);bottom:calc(var(--foot) + var(--strip-size));display:flex;flex-direction:column;
  background:var(--card);overflow:hidden;scrollbar-width:thin;
}
.cr-left{left:0;width:var(--panel-left);border-right:1px solid var(--line)}
.cr-right{right:0;width:var(--panel-right);border-left:1px solid var(--line)}
.cr-drawer :is(.cr-options,.cr-list,.cr-mark,.cr-thumbnails){
  scrollbar-width:thin;scrollbar-color:color-mix(in srgb,var(--muted) 38%,transparent) transparent;
  overscroll-behavior:contain;scroll-padding-block:10px
}
.cr-head,.cr-search{display:flex;align-items:center;gap:5px;padding:10px 12px;border-bottom:1px solid var(--line)}
.cr-head strong{font:600 calc(17px * var(--font-scale,1))/1.4 var(--ink-serif);white-space:nowrap}
.cr-head>span{color:var(--muted);font-size:calc(12px * var(--font-scale,1));margin-left:5px;font-variant-numeric:tabular-nums}
.cr-head>button{flex:none}
.cr-search input:focus,.cr-mark textarea:focus{border-color:var(--ui-focus)}
.cr-search input::placeholder,.cr-mark textarea::placeholder{color:var(--muted);opacity:1}
.cr-empty{display:grid;justify-items:center;gap:10px;padding:32px 10px;color:var(--muted)}
.cr-search input,.cr-mark textarea{min-width:0;width:100%;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:7px 10px;resize:vertical}
.cr-search button{flex:none}
.cr-list,.cr-options{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.cr-list{padding:6px 10px}
.cr-list>button,.cr-mark-row{display:flex;align-items:center;width:100%;padding:12px 8px;border-radius:0;border-bottom:1px solid var(--line);text-align:left;white-space:normal}
.cr-list>button[aria-current=true]{color:var(--selected-ink);background:var(--cr-selected);box-shadow:inset 2px 0 var(--cr-accent);font-weight:600}
.cr-list>button[aria-current=true]:hover{color:var(--cr-accent)}
.cr-list span{flex:1;min-width:0;overflow-wrap:anywhere}
.cr-list small,.cr-options small,.cr-muted{font-size:calc(12px * var(--font-scale,1));color:var(--muted);line-height:1.65}
.cr-list small{display:block;flex:none}
.cr-results{padding:8px 16px 0;color:var(--cr-accent);font-size:12px}
.cr-episodes>button{content-visibility:auto;contain-intrinsic-block-size:auto 44px;overflow-anchor:none}
.cr-episodes>button[aria-disabled=true]{color:var(--muted);cursor:default}
.cr-mark-row button:first-child:disabled{color:var(--muted);opacity:1}
.cr-episodes>button span{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.cr-episodes>button[aria-current=true] small{color:inherit}
.cr-mark-row{padding:5px 0}
.cr-mark-row button:first-child{flex:1;min-width:0;text-align:left;white-space:normal}
.cr-mark-row img{width:36px;height:46px;object-fit:contain;flex:none}
.cr-switch,.cr-batch{display:flex;gap:4px;padding:6px 10px;justify-content:space-between;border-bottom:1px solid var(--line)}
.cr-switch button{flex:1}
.cr-thumbnails{display:grid;flex:1;min-height:0;grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-rows:max-content;align-content:start;overflow-y:auto;padding:8px;gap:4px}
.cr-thumbnails button{display:flex;flex-direction:column;gap:4px;padding:4px;min-width:0}
.cr-thumbnails button[aria-current=true]{color:var(--selected-ink);background:var(--cr-selected);box-shadow:inset 0 0 0 1px var(--cr-accent)}
.cr-thumbnails img,.cr-thumbnails small{width:100%;height:98px;flex:none;object-fit:contain;background:var(--hover);border-radius:4px}
.cr-thumbnails small{display:grid;place-items:center;color:var(--muted)}
.cr-preview{position:absolute;z-index:6;bottom:calc(var(--foot) + var(--strip-size) + 8px);pointer-events:none;display:grid;justify-items:center;gap:5px;background:var(--card);padding:8px;width:128px;transform:translateX(-50%);border-radius:8px;box-shadow:0 4px 22px #0004}
.cr-preview img{width:112px;height:146px;object-fit:contain}
.cr-confirm{background:var(--card);color:var(--ink);border:1px solid var(--line);padding:22px;width:min(390px,90vw);border-radius:7px;box-shadow:0 8px 40px #0004;margin:auto}
.cr-confirm>strong{font:600 18px/1.5 var(--ink-serif)}
.cr-confirm div button:first-child{color:var(--cr-accent)}
.cr-confirm::backdrop{background:#0005}
.cr-confirm p{margin:12px 0 20px;color:var(--muted)}
.cr-confirm div{display:flex;justify-content:flex-end;gap:8px}
.cr-confirm button{border:1px solid var(--line)}
.cr-mark{display:grid;gap:10px;padding:14px;border-bottom:1px solid var(--line);max-height:70%;overflow:auto}
.cr-mark strong{overflow-wrap:anywhere}
.cr-options{padding:0 17px 12px 18px}
.cr-options section{display:flex;flex-direction:column;align-items:stretch;gap:8px;padding-block:13px;border-bottom:1px solid var(--line)}
.cr-options section:last-child{border-bottom:0}
.cr-setting-title,.cr-defaults{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.cr-setting-title strong,.cr-options section>strong{font-weight:550;font-size:calc(14px * var(--font-scale,1))}
.cr-options section>button,.cr-values button,.cr-switch button{min-height:32px;white-space:normal}
.cr-options label{display:flex;flex-direction:row;gap:8px;align-items:center;cursor:pointer;color:var(--muted)}
.cr-options input[type=checkbox]{appearance:auto;width:16px;height:16px;margin:0;padding:0;flex:none}
.cr-options .cr-range span{min-width:4.6em;text-align:right;color:var(--muted);font-size:calc(12px * var(--font-scale,1));font-variant-numeric:tabular-nums}
.cr-options>section>input[type=range]{flex:none;margin:0}
.cr-values,.cr-stepper{
  display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);
  border:1px solid var(--line);border-radius:4px;overflow:hidden
}
.cr-values button,.cr-stepper button{
  min-width:0;gap:4px;padding:4px 2px;border-radius:0;
  color:var(--muted);border-right:1px solid var(--line)
}
.cr-values button:last-child,.cr-stepper button:last-child{border-right:none}
.cr-values.cr-modes button{flex-direction:column;min-height:52px}
.cr-values.cr-modes svg{width:18px;height:18px}
.cr-options .cr-values button[aria-pressed=true]{color:var(--selected-ink);background:var(--cr-selected)}
.cr-values.cr-papers button{min-height:43px;gap:6px}
.cr-papers i{height:20px;width:18px;border:1px solid color-mix(in srgb,var(--muted) 56%,transparent);border-radius:2px;flex:none}
.cr-stepper{grid-auto-columns:30px auto 30px}
.cr-stepper button{min-height:28px;color:var(--ink)}
.cr-stepper button:nth-child(2){font-size:13px}
.cr-options section>button{border:1px solid var(--line)}
.cr-swatches{display:flex;gap:10px;align-items:center;color:var(--muted)}
.cr-swatches button,.cr-color input[type=color]{width:26px;height:26px;min-width:0;min-height:0;border:1px solid var(--line);border-radius:3px;padding:0;overflow:hidden;cursor:pointer}
.cr-swatches button[aria-pressed=true]{outline:2px solid var(--cr-accent);outline-offset:2px}
.cr-swatches button:focus-visible{box-shadow:0 0 0 3px var(--cr-accent)}
.cr-color input[type=color]::-webkit-color-swatch-wrapper{padding:0}
.cr-color input[type=color]::-webkit-color-swatch{border:0}
.cr-defaults{border-top:1px solid var(--line);padding:10px 12px;gap:4px}
.cr-defaults small{margin-right:auto;color:var(--muted);font-size:12px}
.cr-defaults button{font-size:13px;padding-inline:5px}
.cr-defaults button.cr-save,.cr-mark button.cr-save{color:var(--selected-ink);background:var(--cr-selected);font-weight:600;padding-inline:9px}
.cr-defaults button.cr-save:hover,.cr-mark button.cr-save:hover{color:var(--cr-accent)}
.cr-guide{padding-block:2px;color:var(--muted)}
.cr-guide summary{line-height:2.3;cursor:pointer;color:var(--ink)}
.cr-guide summary:focus-visible{outline:2px solid var(--ui-focus);outline-offset:2px}
.cr-guide dl{display:grid;grid-template-columns:auto 1fr;gap:7px 14px;margin-block:12px}
.cr-guide dd{margin:0}
.cr-guide dt{color:var(--ink)}
.cr-status,.comic-reader button.cr-status{
  max-width:min(90vw,620px);overflow-wrap:anywhere;white-space:normal;line-height:1.6;z-index:5;
  position:absolute;bottom:calc(var(--foot) + var(--strip-size) + 12px);left:50%;transform:translateX(-50%);border-radius:5px;
  padding:8px 16px;background:var(--card);color:var(--ink);box-shadow:0 2px 8px #0002;border:1px solid var(--line)
}
.cr-open-book .cr-image:after{content:'';position:absolute;inset:0;pointer-events:none;background:linear-gradient(to left,#07081030,transparent 12%,transparent 98%,#190f1415);border-radius:2px}
.cr-open-book .cr-track:not(.cr-column) .cr-image{box-shadow:0 7px 20px #0003,0 2px 3px #0004}
.cr-open-book .cr-track:not([dir=rtl]) .cr-image:nth-child(2):after,.cr-open-book .cr-reversed .cr-track .cr-image:nth-child(1):after{transform:scaleX(-1)}
.cr-open-book .cr-reversed .cr-track:not(.cr-column) .cr-image:nth-child(2):after{transform:none}
.comic-reader.with-reel{--strip-size:68px;--foot:32px}
.cr-reel{position:absolute;bottom:var(--foot);inset-inline:0;height:39px;display:flex;gap:2px;padding:3px 6px;justify-content:center;background:color-mix(in srgb,var(--rail) 92%,var(--ink));overflow:hidden}
.cr-reel button{display:block;width:23px;min-width:0;max-width:3vw;min-height:0;height:100%;padding:0;color:var(--muted);border:1px solid var(--line);border-radius:0;font-size:10px}
.cr-reel img{display:block;width:100%;height:100%;object-fit:cover;opacity:.86;filter:saturate(.42)}
.cr-reel button[aria-current=true],.cr-reel button:hover{border-color:var(--ink)}
.cr-reel button[aria-current=true] img,.cr-reel button:hover img{opacity:1;filter:none}
.with-reel .cr-bottom{grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);font-size:calc(12px * var(--font-scale,1));padding-inline:10px}
.with-reel .cr-bottom button{padding-block:2px;min-height:26px}
.with-reel .cr-bottom .cr-pagination{position:absolute;bottom:calc(var(--foot) + 39px);left:50%;width:min(56vw,520px);transform:translateX(-50%);height:29px;gap:5px}
.with-reel .cr-bottom .cr-pagination button span{display:none}
.cr-reel-switch{display:flex;justify-content:center}
.cr-reel-switch button{padding:3px 9px}
@media(max-width:1190px){.cr-quick-modes,.cr-actions button.cr-cover{display:none}}
@media(max-width:850px){.cr-actions button.cr-tile{display:none}.cr-reel-switch button{padding-inline:5px}.cr-reel{gap:1px}}
@media(max-height:670px){.cr-actions .cr-tile span,.cr-actions .cr-direction span{display:none}.comic-reader.with-reel{--foot:32px}}
@media(min-width:1600px){
  .cr-bottom{padding-inline:max(32px,calc((100vw - 1510px)/2))}
}
@media(max-width:1179px){
  .cr-nav,.cr-actions,.cr-view-options{gap:3px}
  .cr-nav button,.cr-actions button{padding-inline:7px}
  .cr-chapter-nav>button:not(.cr-current) span{display:none}
  .cr-chapter-nav>.cr-current svg{display:block}
  .cr-top .cr-return span{display:none}
  .cr-bottom{grid-template-columns:minmax(0,1fr) minmax(0,46%) minmax(0,1fr)}
  .cr-view-options .cr-inline-mode{gap:4px;padding-inline:4px}
}
@media(max-width:1050px){
  .cr-inline-mode span{display:none}
  .cr-top .cr-direction span{display:none}
}
@media(max-width:950px){
  .cr-top,.cr-bottom{gap:6px;padding-inline:9px}
  .cr-top .folio-title{font-size:calc(15px * var(--font-scale,1))}
  .cr-top strong small::before{margin-inline:5px}
  .cr-zoom{padding-inline:3px;margin-inline:2px}
  .cr-bottom .cr-current{max-width:14vw}
  .cr-options{padding-inline:13px}
  .cr-swatches{gap:8px}
  .cr-defaults{padding-inline:10px}
  .cr-nav button,.cr-actions button{padding-inline:5px}
  .cr-pagination button span{display:none}
}
@media(max-width:830px){
  .cr-actions button span,.cr-current span{display:none}
  .cr-top,.cr-bottom{gap:4px;padding-inline:6px}
  .cr-bottom{grid-template-columns:auto minmax(0,1fr) auto}
  .cr-bottom button{padding-inline:4px}
  .cr-chapter-nav{padding-right:3px}
  .cr-zoom button:nth-child(2){min-width:3.6em}
}
@media(max-width:649px){
  .cr-quick-modes,.cr-top button.cr-direction{display:none}
}
@media(max-width:559px){
  .comic-reader{--panel-left:min(280px,78vw);--panel-right:min(280px,78vw)}
  .comic-reader button.cr-pin,.cr-inline-mode,.cr-zoom{display:none}
}
@media(max-height:670px){
  .comic-reader{--bar:40px;--foot:38px}
  .cr-head,.cr-defaults{padding-block:5px}
  .cr-options section{gap:4px;padding-block:7px}
  .cr-values button{min-height:29px}
  .cr-values.cr-modes button{min-height:42px;gap:3px;padding-block:3px}
  .cr-values.cr-modes svg{width:16px;height:16px}
  .cr-values.cr-papers button{min-height:31px}
  .cr-papers i{height:17px;width:16px}
}
@media(prefers-reduced-motion:no-preference){
  .cr-top,.cr-bottom{transition:opacity .14s ease,transform .14s ease}
  .comic-reader button,.cr-inline-mode{transition:color .12s,background-color .12s}
  .comic-reader button:enabled:active{transition-duration:50ms;background-color:var(--line)}
  .cr-drawer,.cr-status,.cr-confirm[open]{animation:cr-enter .14s ease-out both}
  @keyframes cr-enter{from{opacity:0}to{opacity:1}}
}
@media(forced-colors:active){
  .comic-reader button[aria-pressed=true],.comic-reader button[aria-current=true]{outline:2px solid Highlight;outline-offset:-2px}
}
</style>
