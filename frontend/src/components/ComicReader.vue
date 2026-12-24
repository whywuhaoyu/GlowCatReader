<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowReactive, watch} from 'vue'
import {ArrowLeft, Bookmark, BookmarkCheck, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Check, Image as ImageIcon, List, Maximize, Minimize, Minus, Pin, Plus, RotateCw, Settings2, Trash2, X} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import {adjacent, clamp, defaults, measure, nearby, pageKey, pictureSize, spread, type Chapter, type Fit, type Layout, type Page, type Picture, type Preferences} from '../comic_pages'

type Mark={id:string;chapter_id:string;page:number;offset:number;note:string}
const props=defineProps<{comic:any;generation:string;startChapter?:string;startPage?:number;startOffset?:number}>()
const generation=props.generation
const emit=defineEmits<{close:[]}>()
const chapters=reactive<Chapter[]>(props.comic.chapters.filter((c:Chapter)=>c.page_count>0).map((c:Chapter)=>({...c})))
const initial=props.comic.progress||{}
const chapterIndex=Math.max(0,chapters.findIndex(c=>c.id===(props.startChapter||initial.chapter_id)))
const resume=!props.startChapter&&props.startPage===undefined&&chapters[chapterIndex]?.id===initial.chapter_id
const here=ref<Page>({chapter:chapterIndex,page:clamp(props.startPage??(resume?initial.page||0:0),0,(chapters[chapterIndex]?.page_count||1)-1)})
const offset=ref(clamp(props.startOffset??(resume?initial.offset||0:0),0,1))
const chapter=computed(()=>chapters[here.value.chapter])
const prefs=reactive<Preferences>({...defaults,...props.comic.settings})
// 旧版智能模式只会自动设为适应宽度或窗口，另外两种是手动选择。
if(props.comic.settings?.autoFit===undefined&&(prefs.fit==='height'||prefs.fit==='actual'))prefs.autoFit=false
const modes:[Layout,string][]=[['auto','智能'],['strip','纵向连续'],['single','单页'],['spread','双页'],['horizontal','横向连续']]
const fits:[Fit,string][]=[['width','适应宽度'],['height','适应高度'],['contain','适应窗口'],['actual','原始尺寸']]
// 普通封面后可能是条漫。按话记住已经读到的长图，避免夹图来回切换排版。
const stripChapters=reactive(new Set<number>())
const mode=computed(()=>prefs.mode==='auto'?(stripChapters.has(here.value.chapter)?'strip':'single'):prefs.mode)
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
const normalizedTitle=(text:string)=>text.toLowerCase().replace(/\s+/g,'')
const filteredChapters=computed(()=>{
  const term=normalizedTitle(filter.value)
  return chapters.map((chapter,index)=>({chapter,index})).filter(({chapter})=>!term||normalizedTitle(chapter.title).includes(term))
})
const small=ref(window.innerWidth<560),pinned=computed(()=>prefs.pin&&!small.value)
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
const controls=ref(true),keyboardTools=ref(false)
const shown=computed(()=>controls.value||keyboardTools.value||!!left.value||right.value||!prefs.autoHide||preview.value!==undefined)
function toolFocused(event:FocusEvent){
  const target=event.target
  keyboardTools.value=target instanceof HTMLElement&&!!target.closest('.cr-top,.cr-bottom')&&target.matches(':focus-visible')
}
const marks=ref<Mark[]>(props.comic.bookmarks||[]),working=ref(false)
const currentMark=computed(()=>marks.value.find(m=>m.chapter_id===chapter.value?.id&&m.page===here.value.page))
const drafts=reactive(new Map<string,{position:Page;offset:number;note:string}>())
const note=computed({
  get:()=>drafts.get(pageKey(here.value))?.note??currentMark.value?.note??'',
  set:(value:string)=>{
    const key=pageKey(here.value)
    if(value===(currentMark.value?.note||''))drafts.delete(key)
    else drafts.set(key,{position:{...here.value},offset:drafts.get(key)?.offset??offset.value,note:value})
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
  jump(draft.position,draft.offset)
  left.value='书签'
  if(window.innerWidth<900)right.value=false
  void nextTick(()=>root.value?.querySelector('textarea')?.focus())
}
const isWide=(p:Page)=>{const image=pictures.get(pageKey(p));return image&&image.width>image.height||false}
const pages=computed(()=>{
  if(!chapter.value)return []
  if(continuous.value)return nearby(chapters,here.value)
  if(mode.value==='spread')return spread(chapter.value,here.value,prefs.soloCover,isWide)
  return [here.value]
})
const previous=computed(()=>pages.value.length?adjacent(chapters,pages.value[0],-1):null)
const next=computed(()=>pages.value.length?adjacent(chapters,pages.value.at(-1)!,1):null)
const firstPage=computed(()=>continuous.value?!here.value.chapter&&!here.value.page:!previous.value)
const lastPage=computed(()=>here.value.chapter===chapters.length-1&&
  (mode.value==='spread'?pages.value.at(-1)?.page:here.value.page)===chapter.value?.page_count-1)
const crossing=ref<Page>()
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
  const width=pair?(dimensions.width-prefs.gap)/2:dimensions.width
  const size=pictureSize(meta,{...prefs,fit:effectiveFit.value},width,dimensions.height,mode.value)
  const divider=prefs.divider&&continuous.value&&p.page===0&&p.chapter>0&&i>0
  return {p,key,size,divider}
}))
const pageLabel=computed(()=>mode.value==='spread'&&pages.value.length>1?
  (pages.value[0].page+1)+'–'+(pages.value[1].page+1):String(here.value.page+1))
function url(p:Page){
  const attempt=retries.get(pageKey(p))
  return '/api/comics/chapters/'+encodeURIComponent(chapters[p.chapter].id)+'/pages/'+p.page+(attempt?'?retry='+attempt:'')
}
const thumbs=ref(false),batch=ref(0),thumbCount=12
const thumbnailPages=computed(()=>Array.from({length:Math.min(thumbCount,chapter.value.page_count-batch.value*thumbCount)},(_,i)=>i+batch.value*thumbCount))
const unavailable=reactive(new Set<string>())
const thumb=(id:string,page:number)=>'/api/comics/chapters/'+encodeURIComponent(id)+'/pages/'+page+'?thumbnail=1'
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
  jump({chapter:here.value.chapter,page})
}
watch(()=>here.value.chapter,()=>{dragPage.value=undefined;endPreview();batch.value=Math.floor(here.value.page/thumbCount)})
watch(()=>here.value.page,()=>{if(thumbs.value&&left.value==='目录')scrollDirectory()})
const preparing=reactive(new Set<number>()),prepared=new Set<number>(),prepareErrors=reactive(new Map<number,string>())
async function prepare(index:number){
  const record=chapters[index]
  if(!record||props.comic.source!=='network'||record.downloaded||record.page_count!==1||preparing.has(index)||prepared.has(index))return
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
  if(crossing.value&&pageKey(crossing.value)===key)jump(p)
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
  prefs.autoFit=value==='auto'
  prefs.mode=value
  prefs.zoom=100
  prefs.fit=mode.value==='strip'?'width':horizontal.value?'height':'contain'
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
function notify(value:string){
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
  if(event.clientY<48||event.clientY>window.innerHeight-46)reveal()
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
function panel(value:'目录'|'书签'){
  left.value=left.value===value?'':value
  filter.value='';thumbs.value=false
  if(window.innerWidth<900&&left.value)right.value=false
  if(left.value==='目录')scrollDirectory()
  reveal()
}
watch(()=>here.value.chapter,()=>{if(left.value==='目录'&&!filter.value)scrollDirectory()})
function clearFilter(){
  filter.value=''
  root.value?.querySelector<HTMLInputElement>('.cr-search input')?.focus()
}
watch(filter,value=>{
  if(!normalizedTitle(value))scrollDirectory()
  else if(directory.value)directory.value.scrollTop=0
})

let elapsed=0,tick=0,dirty=false,saveTimer:number
function payload(){
  return {generation,id:props.comic.id,chapter_id:chapter.value.id,page:here.value.page,offset:offset.value,settings:{...prefs}}
}
type ProgressBatch=ReturnType<typeof payload>&{request_id:string;seconds:number;finished:boolean}
const batches:ProgressBatch[]=[],syncing=reactive(new Set<string>()),stale=ref(false)
let pending:Promise<void>|undefined
function changed(){
  if(!chapter.value||stale.value)return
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
  return pageReady()&&!crossing.value&&!exitDialog.value?.open&&!removeDialog.value?.open
}
function persist(finished=false,retry=false):Promise<void>{
  if(stale.value)return Promise.resolve()
  if((dirty||elapsed||finished)&&pageReady()){
    clearTimeout(saveTimer)
    const body={...payload(),request_id:crypto.randomUUID(),seconds:elapsed,finished}
    // 队首可能已提交，重试必须原样发送。只合并尚未发送的同话位置，不丢弃跨话完成记录。
    const tail=batches.at(-1)
    if(batches.length>1&&tail&&!tail.finished&&tail.chapter_id===body.chapter_id){
      body.seconds+=tail.seconds
      batches.pop()
    }
    batches.push(body)
    if(finished)syncing.add(body.chapter_id)
    dirty=false;elapsed=0
  }
  if(pending)return pending
  if(!batches.length||savingError.value&&!retry)return Promise.resolve()
  pending=drain().finally(()=>{pending=undefined})
  return pending
}
function savePosition(retry=false){
  if(scrollFrame){cancelAnimationFrame(scrollFrame);scrollFrame=0;synchronize()}
  return persist(false,retry)
}
async function flush(){
  if(working.value||removeDialog.value?.open)throw Error('请先完成当前书签操作')
  await savePosition(true)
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
  if(!mark.note)return void bookmark(mark)
  removing.value={...mark}
  removeDialog.value?.showModal()
}
function bookmark(remove?:Mark){
  if(working.value)return
  removeDialog.value?.close()
  const key=pageKey(here.value),draft=drafts.get(key)
  const body=remove?{generation,id:props.comic.id,remove_id:remove.id,note:remove.note}:
    {generation,id:props.comic.id,chapter_id:chapter.value.id,page:here.value.page,offset:draft?.offset??offset.value,note:note.value}
  return action(async()=>{
    const result=await api('/comics/bookmarks',body)
    marks.value=result.bookmarks
    if(!remove&&draft===drafts.get(key))drafts.delete(key)
  },remove?'已移除书签':'书签已保存')
}
function setCover(){
  return action(()=>api('/comics/edit',{generation,ids:[props.comic.id],cover_chapter:chapter.value.id,cover_page:here.value.page}),'已设为漫画封面')
}
function asDefault(){return action(()=>api('/comics/settings',{generation,reader:{...prefs}}),'已设为默认阅读设置')}

const desktop=window.__TAURI__?.window.getCurrentWindow(),full=ref(false)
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
let scrollFrame=0,aligning=false,alignment=0,lastFinished='',centerCrossAxis=false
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
    const goal=distance(el)+viewportStart(target)-viewportStart(el)+offset.value*pageExtent(target)
    setDistance(el,clamp(goal,0,Math.max(0,limit(el))))
  }
  requestAnimationFrame(()=>{
    if(seq!==alignment)return
    aligning=false
    if(focus&&continuous.value)synchronize()
  })
}
watch(slots,align,{flush:'post'})
watch([mode,effectiveFit,()=>prefs.rotation],()=>{centerCrossAxis=true})
function unreadTail(){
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
  if(stale.value||!chapter.value||lastFinished===chapter.value.id||syncing.has(chapter.value.id)||unreadTail())return
  lastFinished=chapter.value.id
  void persist(true).catch(()=>{})
}
function setPosition(p:Page,fraction:number){
  if(pageKey(p)!==pageKey(here.value)){
    crossing.value=undefined
    // 即使有预载尺寸，跳回的历史页也可能加载失败。先保留上一张可读图。
    if(p.chapter===here.value.chapter&&!pageReady(p)&&(dirty||elapsed))void persist().catch(()=>{})
  }
  if(here.value.chapter!==p.chapter){
    if(here.value.chapter+1===p.chapter)markRead()
    // 快速跨话又返回时也要写入离开的章节，防抖仅合并同一话内的滚动。
    if(dirty||elapsed)void persist().catch(()=>{})
    lastFinished=''
  }
  if(pageKey(here.value)!==pageKey(p))here.value=p
  offset.value=clamp(fraction,0,1)
  changed()
}
function synchronize(){
  const el=viewport.value
  if(!el||aligning||!chapter.value)return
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
function jump(p:Page,fraction=0,fromPanel=false){
  if(!chapters[p.chapter])return
  crossing.value=undefined
  if(fromPanel&&!pinned.value)left.value=''
  centerCrossAxis=true
  setPosition({chapter:p.chapter,page:clamp(p.page,0,chapters[p.chapter].page_count-1)},fraction)
  void nextTick(align)
}
function openChapter(i:number){jump({chapter:i,page:0},0,true)}
function crossTo(p:Page){
  if(p.chapter!==here.value.chapter&&!pictures.has(pageKey(p))){
    crossing.value=p
    return
  }
  jump(p)
}
function byChapter(direction:number){
  const i=here.value.chapter+direction
  if(chapters[i])crossTo({chapter:i,page:0})
  else if(direction>0&&(mode.value==='spread'?pages.value.at(-1)?.page:here.value.page)===chapter.value.page_count-1)finish()
  else if(direction>0)notify('已经是最后一话')
  else notify('已经是第一话')
}
function finish(){
  const reason=unreadTail()
  if(reason){notify(reason);return}
  markRead()
  const finished=props.comic.completed===1 || (props.comic.completed==null && props.comic.source!=='network')
  notify(finished?'全书完':'已读至最新话')
}
function turn(direction:number){
  if(preparing.has(here.value.chapter)||prepareErrors.has(here.value.chapter)){notify('请等待当前章节加载，或重试');return}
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
  crossTo(destination)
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
function mouseDown(e:MouseEvent){
  moved=false
  const el=viewport.value
  if(!el||!(e.target instanceof Element)||!e.target.closest('.cr-image')||e.target.closest('.cr-placeholder'))return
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
  if(window.innerWidth<900&&right.value)left.value=''
}
function keyboard(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||!chapter.value||exitDialog.value?.open||removeDialog.value?.open)return
  if(event.key==='Tab'){reveal();return}
  const target=event.target instanceof HTMLElement?event.target:null
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'){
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
      const label=target?.closest('.cr-right')||!left.value?'阅读设置':left.value
      left.value='';right.value=false
      if(target?.closest('.cr-drawer'))root.value?.querySelector<HTMLButtonElement>('.cr-top button[aria-label="'+label+'"]')?.focus({preventScroll:true})
    }
    else if(full.value)toggleFull()
    else if(shown.value){
      if(target?.closest('.cr-top,.cr-bottom'))target.blur()
      controls.value=false
    }else reveal()
    event.preventDefault()
    return
  }
  if(target?.closest('input,textarea,select,[contenteditable],.cr-drawer'))return
  if(event.key===' '&&event.target instanceof HTMLButtonElement&&event.target.matches(':focus-visible'))return
  const step=(horizontal.value?dimensions.width:dimensions.height)*.85
  const keys:Record<string,()=>void>={
    ArrowLeft:()=>turn(prefs.rtl?1:-1),ArrowRight:()=>turn(prefs.rtl?-1:1),
    ArrowDown:()=>panVertically(96),ArrowUp:()=>panVertically(-96),PageDown:()=>pan(step),PageUp:()=>pan(-step),
    ' ':()=>pan(event.shiftKey?-step:step),Home:()=>openChapter(here.value.chapter),
    End:()=>jump({chapter:here.value.chapter,page:chapter.value.page_count-1}),
    F11:toggleFull,'+':()=>zoom(10),'=':()=>zoom(10),'-':()=>zoom(-10),'0':resetZoom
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
      elapsed++
      if(elapsed>=15)void persist().catch(()=>{})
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
  <section ref="root" class="comic-reader" :class="{'cr-dark-hud':isDarkCanvas}" aria-label="漫画阅读器" :style="{'--cr-bg':prefs.bg}" @mousemove="track" @focusin="toolFocused" @focusout="keyboardTools=false">
    <div v-if="!chapter" class="cr-unavailable">本漫画暂无可阅读的章节。<button @click="close">返回漫画空间</button></div>
    <template v-else>
      <div ref="viewport" class="cr-viewport" :style="{'--cr-vw':dimensions.width+'px','--cr-vh':dimensions.height+'px'}" :class="{'cr-horizontal':horizontal,'cr-reversed':reversed,'cr-reserved':!prefs.autoHide,'cr-pin-left':pinned&&left,'cr-pin-right':pinned&&right}"
        @scroll.passive="onScroll" @wheel="wheel" @click="onViewportClick" @dblclick="onViewportDblClick"
        @mousedown="mouseDown" @mousemove="mouseMove" @mouseleave="releaseMouse">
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
        <button aria-label="返回漫画空间" title="返回漫画空间" @click="close"><ArrowLeft/><span>返回</span></button>
        <strong class="folio-title" :title="comic.title+' · '+chapter.title" data-tauri-drag-region>{{comic.title}}　·　{{chapter.title}}</strong>
        <div class="cr-space" data-tauri-drag-region/>
        <button aria-label="目录" title="目录（Ctrl + F 搜索章节）" :aria-pressed="left==='目录'" @click="panel('目录')"><List/><span>目录</span></button>
        <button aria-label="书签" :title="drafts.size?'书签 · '+drafts.size+' 条待存':'书签'" :aria-pressed="left==='书签'" @click="panel('书签')"><component :is="currentMark?BookmarkCheck:Bookmark"/><span>书签{{drafts.size?' · '+drafts.size+' 条待存':''}}</span></button>
        <button aria-label="阅读设置" title="阅读设置" :aria-pressed="right" @click="right=!right;narrowWindow()"><Settings2/><span>阅读设置</span></button>
        <button :aria-label="full?'退出全屏':'进入全屏'" title="全屏 F11" @click="toggleFull"><component :is="full?Minimize:Maximize"/></button>
      </header>
      <aside v-if="left" class="cr-drawer cr-left" :aria-label="left">
        <div class="cr-head"><strong>{{left}}</strong><span v-if="left==='目录'">{{here.chapter+1}} / {{chapters.length}} 话</span><div class="cr-space"/>
          <button class="cr-pin" :aria-label="prefs.pin?'取消固定':'固定面板'" :aria-pressed="prefs.pin" @click="prefs.pin=!prefs.pin"><Pin/></button>
          <button aria-label="关闭左侧栏" @click="left=''"><X/></button>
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
              <button v-for="index in thumbnailPages" :key="index" :aria-label="'跳至第 '+(index+1)+' 页'" :aria-current="here.page===index" @click="jump({chapter:here.chapter,page:index},0,true)">
                <img v-if="!unavailable.has(thumb(chapter.id,index))" :src="thumb(chapter.id,index)" alt="" loading="lazy" @error="unavailable.add(thumb(chapter.id,index))"/>
                <small v-else>{{comic.source==='network'&&!chapter.downloaded?'尚未缓存':'暂无预览'}}</small>
                {{index+1}}
              </button>
            </div>
          </template>
          <template v-else>
            <div class="cr-search"><input v-model="filter" type="search" aria-label="搜索章节" placeholder="搜索章名或话数"/>
              <button @click="filter='';scrollDirectory()">定位本话</button>
            </div>
            <div ref="directory" class="cr-list">
              <button v-for="{chapter:c,index} in filteredChapters" :key="c.id" :aria-current="index===here.chapter" @click="openChapter(index)">
                <span>{{c.title}}</span><small>{{c.page_count}} 页</small><small v-if="syncing.has(c.id)">待同步</small><Check v-else-if="c.is_read" aria-label="已读"/>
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
            <strong>{{chapter.title}} · 第 {{here.page+1}} 页</strong>
            <textarea :key="pageKey(here)" v-model="note" :disabled="working" placeholder="添加书签备注（可选）" aria-label="书签备注" maxlength="500" rows="3"/>
            <button :disabled="working" class="cr-save" @click="bookmark()">{{currentMark?'更新备注':'添加书签'}}</button>
            <button v-if="drafts.has(pageKey(here))" :disabled="working" @click="drafts.delete(pageKey(here))">放弃本页草稿</button>
            <button v-else-if="drafts.size" @click="editDraft">返回未保存的备注（{{drafts.size}}）</button>
          </div>
          <div class="cr-list">
            <p v-if="!marks.length" class="cr-muted">暂时没有书签</p>
            <div v-for="m in marks" :key="m.id" class="cr-mark-row">
              <button @click="jump({chapter:chapters.findIndex(c=>c.id===m.chapter_id),page:m.page},m.offset,true)">
                <img v-if="!unavailable.has(thumb(m.chapter_id,m.page))" loading="lazy" :src="thumb(m.chapter_id,m.page)" alt="" @error="unavailable.add(thumb(m.chapter_id,m.page))"/>
                <ImageIcon v-else aria-label="暂无预览"/>
                <span>{{chapters.find(c=>c.id===m.chapter_id)?.title}} · 第 {{m.page+1}} 页<small v-if="m.note">{{m.note}}</small></span>
              </button>
              <button :disabled="working" aria-label="移除书签" @click="askRemove(m)"><Trash2/></button>
            </div>
          </div>
        </template>
      </aside>
      <aside v-if="right" class="cr-drawer cr-right" aria-label="阅读设置">
        <div class="cr-head"><strong>阅读设置</strong><div class="cr-space"/>
          <button class="cr-pin" :aria-label="prefs.pin?'取消固定设置':'固定设置面板'" :aria-pressed="prefs.pin" @click="prefs.pin=!prefs.pin"><Pin/></button>
          <button @click="Object.assign(prefs,defaults);chooseMode('auto')">恢复默认</button>
          <button aria-label="关闭阅读设置" @click="right=false"><X/></button>
        </div>
        <div class="cr-options">
          <section><strong>阅读模式</strong>
            <div class="cr-values cr-modes"><button v-for="[key,name] in modes" :key="key" :aria-pressed="prefs.mode===key" @click="chooseMode(key)">{{name}}</button></div>
            <small v-if="prefs.mode==='auto'">根据画幅使用{{mode==='strip'?'纵向连续':'单页'}}阅读</small>
          </section>
          <section><strong>阅读方向</strong>
            <div class="cr-values"><button :aria-pressed="!prefs.rtl" @click="prefs.rtl=false">从左向右</button><button :aria-pressed="prefs.rtl" @click="prefs.rtl=true">从右向左</button></div>
            <label v-if="mode==='spread'"><input type="checkbox" v-model="prefs.soloCover"/>封面单独显示</label>
          </section>
          <section><strong>页面适配</strong>
            <div class="cr-values"><button v-for="[key,name] in fits" :key="key" :aria-pressed="effectiveFit===key" @click="prefs.autoFit=false;prefs.fit=key;prefs.zoom=100">{{name}}</button></div>
            <label v-if="effectiveFit==='width'||effectiveFit==='contain'"><input type="checkbox" v-model="prefs.fixed"/>固定宽度</label>
            <label v-if="effectiveFit==='width'||effectiveFit==='contain'" class="cr-range">宽度
              <input v-if="prefs.fixed" v-model.number="prefs.fixedWidth" type="range" min="300" max="2400" step="20" aria-label="固定宽度"/>
              <input v-else v-model.number="prefs.width" type="range" min="25" max="100" aria-label="宽度比例"/>
              <span>{{prefs.fixed?prefs.fixedWidth+' px':prefs.width+'%'}}</span>
            </label>
            <label class="cr-range">间距<input v-model.number="prefs.gap" type="range" min="0" max="40"/><span>{{prefs.gap}} px</span></label>
            <button @click="prefs.rotation=(prefs.rotation+90)%360"><RotateCw/>顺时针旋转 · {{prefs.rotation}}°</button>
            <label><input type="checkbox" v-model="prefs.trim"/>裁剪白边</label>
          </section>
          <section><strong>阅读背景</strong>
            <div class="cr-swatches"><button v-for="[name,color] in [['黑色','#000000'],['深灰','#202123'],['浅灰','#e5e5e5'],['白色','#ffffff'],['浅绿','#c7e5ce']]" :key="color" :style="{background:color}" :aria-label="name" :aria-pressed="prefs.bg===color" @click="prefs.bg=color"/>
              <input aria-label="自定义背景颜色" type="color" v-model="prefs.bg"/>
            </div>
            <label class="cr-range">亮度<input v-model.number="prefs.brightness" type="range" min="30" max="140"/><span>{{prefs.brightness}}%</span></label>
          </section>
          <section>
            <label><input type="checkbox" v-model="prefs.autoHide"/>自动隐藏工具栏</label>
            <label><input type="checkbox" v-model="prefs.divider"/>显示跨话分隔</label>
            <button :disabled="working" @click="setCover"><ImageIcon/>用当前页作封面</button>
            <button :disabled="working" class="cr-save" @click="asDefault">设为全局默认</button>
            <small>自动保存本漫画的阅读设置。左右键翻页，上下键滚动，空格向前阅读。Ctrl + 滚轮缩放，双击恢复。按住中键局部放大，左键拖动画面，Ctrl + F 搜索章节。</small>
          </section>
        </div>
      </aside>
      <footer class="cr-bottom" :class="{hidden:!shown,'cr-single-page':chapter.page_count===1}" @mouseenter="reveal" @mouseleave="controls&&reveal()">
        <button title="上一话" aria-label="上一话" :disabled="!here.chapter" @click="byChapter(-1)"><ChevronsLeft/></button>
        <button aria-label="上一页" title="上一页" :disabled="firstPage" @click="turn(-1)"><ChevronLeft/></button>
        <button class="cr-current" aria-label="定位当前章节" :title="chapter.title" @click="left='';panel('目录')"><List/><span>{{chapter.title}}</span></button>
        <input v-if="chapter.page_count>1" class="cr-seek" aria-label="章节页码" :style="{'--cr-fill':((dragPage??here.page+1)-1)/(chapter.page_count-1)*100+'%'}" :value="dragPage??here.page+1" type="range" min="1" :max="chapter.page_count" :dir="prefs.rtl?'rtl':'ltr'" @input="dragPage=Number(($event.target as HTMLInputElement).value)" @change="scrub"
          @pointermove="previewAt" @pointerenter="previewAt" @pointerleave="endPreview" @pointercancel="dragPage=undefined;endPreview()" @pointerup="endPreview"/>
        <span v-else class="cr-space"/>
        <span class="cr-pages">{{pageLabel}} / {{chapter.page_count}} 页</span>
        <div class="cr-zoom">
          <button aria-label="缩小" title="缩小" :disabled="prefs.zoom<=20" @click="zoom(-10)"><Minus/></button>
          <button aria-label="重置缩放" title="恢复 100%" @click="resetZoom">{{prefs.zoom}}%</button>
          <button aria-label="放大" title="放大" :disabled="prefs.zoom>=400" @click="zoom(10)"><Plus/></button>
        </div>
        <button aria-label="下一页" :title="lastPage?'已到末页，读到页尾后点击完成阅读':'下一页'" @click="turn(1)"><ChevronRight/></button>
        <button aria-label="下一话" title="下一话" :disabled="here.chapter===chapters.length-1" @click="byChapter(1)"><ChevronsRight/></button>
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
        <strong id="cr-remove-heading">移除书签和备注？</strong>
        <p v-if="removing" style="overflow-wrap:anywhere">{{chapters.find(c=>c.id===removing?.chapter_id)?.title}} · 第 {{removing.page+1}} 页<br/>{{removing.note.slice(0,80)}}{{removing.note.length>80?'…':''}}</p>
        <div><button autofocus @click="removeDialog?.close()">取消</button><button :disabled="working||!removing" @click="removing&&bookmark(removing)">确认移除</button></div>
      </dialog>
      <button v-if="savingError" class="cr-status" @click="retryProgress().catch(()=>{})">{{savingError}}</button>
      <div v-else-if="crossing" class="cr-status" role="status">
        {{crossError||'正在加载 '+chapters[crossing.chapter].title+'…'}}
        <button v-if="crossError" @click="retryCross">重试</button>
        <button @click="crossing=undefined">取消</button>
      </div>
      <div v-else-if="status" class="cr-status" role="status">{{status}}</div>
    </template>
  </section>
</template>
<style scoped>
.comic-reader {
  --bar:46px;--foot:44px;--card:var(--ui-control,#fcfaf6);--line:var(--ui-line,#ddd8d0);
  --ink:var(--ui-ink,#292722);--muted:var(--ui-muted,#776f64);--hover:var(--ui-hover,#eeeae2);
  --cr-accent:var(--ui-accent,#285e4c);--cr-selected:color-mix(in srgb,var(--cr-accent) 12%,var(--card));
  position:fixed;inset:0;z-index:980;background:var(--cr-bg);color:var(--ink);
  font-size:calc(13px * var(--font-scale,1));line-height:1.45;user-select:none;overflow:hidden;
}
.comic-reader.cr-dark-hud {
  color-scheme:dark;--ui-control:#1b211f;--ui-line:#37423d;--ui-ink:#e2e9e4;--ui-muted:#adbcb3;
  --ui-hover:#303e37;--ui-accent:#a6d3bb;--ui-focus:var(--ui-accent);--ui-on-accent:#14251e;--cr-selected:#2b463a;
}
.comic-reader button {
  display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:30px;min-height:30px;
  height:auto;padding:5px 8px;border-radius:6px;background:transparent;border:0;color:inherit;font:inherit;cursor:pointer;
}
.comic-reader button:hover:not(:disabled){background:var(--hover)}
.comic-reader button[aria-pressed=true]{color:var(--cr-accent);background:var(--cr-selected)}
.comic-reader button:disabled{cursor:default;opacity:.45}
.comic-reader button:focus-visible{outline:2px solid currentColor;outline-offset:-2px}
.comic-reader button svg,.cr-placeholder svg{width:16px;height:16px;flex:none}
.cr-viewport{
  position:absolute;inset:0;overflow:auto;overscroll-behavior:none;overflow-anchor:none;scrollbar-width:none;
  background:var(--cr-bg);color:#fff;line-height:0;
}
.cr-viewport.cr-reserved{top:var(--bar);bottom:var(--foot)}
.cr-viewport.cr-pin-left{left:292px}
.cr-viewport.cr-pin-right{right:292px}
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
.cr-divider span{background:#17191dc9;border-radius:16px;padding:5px 16px}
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
.cr-top,.cr-bottom {
  position:absolute;z-index:4;left:0;right:0;display:flex;align-items:center;gap:6px;
  background:color-mix(in srgb,var(--card) 96%,transparent);backdrop-filter:blur(12px);
  padding:0 12px;transition:transform .16s ease,opacity .16s ease;
}
.cr-top{top:0;height:var(--bar);padding-right:4px;border-bottom:1px solid var(--line)}
.cr-top :deep(.window-controls){display:flex;align-items:stretch;align-self:stretch}
.cr-top :deep(.window-control){width:40px;padding:0;border:none;border-radius:0;background:transparent;color:var(--muted);display:grid;place-items:center}
.cr-top :deep(.window-control:hover){background:var(--hover)}
.cr-top :deep(.window-close:hover){background:#c42b32;color:white}
.cr-top :deep(.window-control svg){width:14px;height:14px}
.cr-top strong,.cr-current span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:left}
.cr-top strong{min-width:0;max-width:46vw;font-size:calc(14px * var(--font-scale,1));font-weight:500}
.cr-top .folio-title{margin-inline:8px}
.cr-top button{flex:none}
.cr-top.hidden{transform:translateY(-100%)}
.cr-bottom{bottom:0;height:var(--foot);border-top:1px solid var(--line)}
.cr-bottom.hidden{transform:translateY(100%)}
.hidden{opacity:0;pointer-events:none}
.cr-bottom .cr-current{min-width:0;max-width:min(23vw,180px)}
.cr-space{flex:1;align-self:stretch}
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
.cr-zoom{display:flex;align-items:center;border-left:1px solid var(--line);border-right:1px solid var(--line);margin:0 6px;padding:0 6px}
.cr-zoom button:nth-child(2){min-width:4.4em;font-variant-numeric:tabular-nums}
.cr-pages{min-width:6em;text-align:center;font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--muted)}
.cr-drawer{
  position:absolute;z-index:3;top:var(--bar);bottom:var(--foot);width:min(292px,90vw);display:flex;flex-direction:column;
  background:var(--card);box-shadow:0 2px 14px #0002;overflow:hidden;
}
.cr-left{left:0;border-right:1px solid var(--line)}
.cr-right{right:0;border-left:1px solid var(--line)}
.cr-head,.cr-search{display:flex;align-items:center;gap:5px;padding:10px 12px;border-bottom:1px solid var(--line)}
.cr-head strong{font-size:calc(15px * var(--font-scale,1));font-weight:600;white-space:nowrap}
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
.cr-list>button[aria-current=true]{color:var(--cr-accent);background:var(--cr-selected);box-shadow:inset 3px 0 var(--cr-accent);font-weight:600}
.cr-list span{flex:1;min-width:0;overflow-wrap:anywhere}
.cr-list small,.cr-options small,.cr-muted{font-size:calc(12px * var(--font-scale,1));color:var(--muted);line-height:1.65}
.cr-list small{display:block;flex:none}
.cr-mark-row{padding:5px 0}
.cr-mark-row button:first-child{flex:1;min-width:0;text-align:left;white-space:normal}
.cr-mark-row img{width:36px;height:46px;object-fit:contain;flex:none}
.cr-switch,.cr-batch{display:flex;gap:4px;padding:6px 10px;justify-content:space-between;border-bottom:1px solid var(--line)}
.cr-switch button{flex:1}
.cr-thumbnails{display:grid;flex:1;min-height:0;grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-rows:max-content;align-content:start;overflow-y:auto;padding:8px;gap:4px}
.cr-thumbnails button{display:flex;flex-direction:column;gap:4px;padding:4px;min-width:0}
.cr-thumbnails button[aria-current=true]{background:var(--cr-selected);box-shadow:inset 0 0 0 1px var(--cr-accent)}
.cr-thumbnails img,.cr-thumbnails small{width:100%;height:98px;flex:none;object-fit:contain;background:var(--hover);border-radius:4px}
.cr-thumbnails small{display:grid;place-items:center;color:var(--muted)}
.cr-preview{position:absolute;z-index:6;bottom:calc(var(--foot) + 8px);pointer-events:none;display:grid;justify-items:center;gap:5px;background:var(--card);padding:8px;width:128px;transform:translateX(-50%);border-radius:8px;box-shadow:0 4px 22px #0004}
.cr-preview img{width:112px;height:146px;object-fit:contain}
.cr-confirm{background:var(--card);color:var(--ink);border:1px solid var(--line);padding:20px;width:min(360px,90vw);border-radius:12px;box-shadow:0 8px 40px #0004;margin:auto}
.cr-confirm::backdrop{background:#0005}
.cr-confirm p{margin:12px 0 20px;color:var(--muted)}
.cr-confirm div{display:flex;justify-content:flex-end;gap:8px}
.cr-confirm button{border:1px solid var(--line)}
.cr-mark{display:grid;gap:10px;padding:14px;border-bottom:1px solid var(--line);max-height:70%;overflow:auto}
.cr-mark strong{overflow-wrap:anywhere}
.cr-options{padding:0 16px 24px}
.cr-options section{display:flex;flex-direction:column;align-items:stretch;gap:12px;padding:16px 0;border-bottom:1px solid var(--line)}
.cr-options section:last-child{border-bottom:0}
.cr-options section>strong{font-weight:600;font-size:calc(14px * var(--font-scale,1))}
.cr-options section>button,.cr-values button,.cr-switch button{min-height:34px;white-space:normal}
.cr-options label{display:flex;flex-direction:row;gap:8px;align-items:center;cursor:pointer}
.cr-options input[type=checkbox]{appearance:auto;width:16px;height:16px;margin:0;padding:0;flex:none}
.cr-options .cr-range span{min-width:4.6em;text-align:right;color:var(--muted);font-size:calc(12px * var(--font-scale,1));font-variant-numeric:tabular-nums}
.cr-values{display:grid;grid-template-columns:1fr 1fr;gap:5px}
.cr-values.cr-modes button:first-child{grid-column:1 / -1}
.cr-values button,.cr-options section>button{border:1px solid var(--line)}
.cr-values button[aria-pressed=true]{border-color:color-mix(in srgb,var(--cr-accent) 58%,var(--line));font-weight:600}
.cr-options section>button.cr-save,.cr-mark button.cr-save,.cr-options section>button.cr-save:hover,.cr-mark button.cr-save:hover{color:var(--ui-on-accent);background:var(--cr-accent);font-weight:600}
.cr-swatches{display:flex;gap:9px;align-items:center}
.cr-swatches button,.cr-swatches input[type=color]{width:30px;height:30px;border:1px solid var(--line);border-radius:100%;padding:0;overflow:hidden;cursor:pointer}
.cr-swatches button[aria-pressed=true]{outline:2px solid var(--cr-accent);outline-offset:2px}
.cr-status,.comic-reader button.cr-status{max-width:min(90vw,620px);overflow-wrap:anywhere;white-space:normal;line-height:1.6;z-index:5;position:absolute;bottom:64px;left:50%;transform:translateX(-50%);border-radius:12px;padding:8px 16px;background:var(--card);color:var(--ink);box-shadow:0 2px 8px #0002}
@media(min-width:1100px){
  .comic-reader .cr-top .folio-title{position:absolute;left:50%;translate:-50% 0;margin:0;max-width:min(35vw,calc(100vw - 31em - 330px));text-align:center}
}
@media(min-width:760px){
  .comic-reader .cr-bottom{max-width:770px;left:50%;right:auto;width:calc(100% - 36px);translate:-50% 0;border:1px solid var(--line);border-radius:10px 10px 0 0;box-shadow:0 -2px 20px #0001}
  .comic-reader .cr-bottom.cr-single-page{width:max-content;max-width:calc(100% - 36px)}
  .cr-bottom.cr-single-page .cr-space{min-width:16px}
}
@media(max-width:950px){
  .cr-top,.cr-bottom{gap:3px;padding-inline:8px}
  .cr-zoom{padding-inline:3px;margin-inline:2px}
  .cr-bottom .cr-current{max-width:19vw}
}
@media(max-width:700px){
  .cr-top button span,.cr-current span{display:none}
  .cr-top,.cr-bottom{gap:1px;padding:0 3px}
  .cr-bottom button{padding-inline:4px}
  .cr-top strong{max-width:50vw}
}
@media(max-width:559px){.comic-reader button.cr-pin{display:none}}
@media(prefers-reduced-motion:reduce){.cr-top,.cr-bottom,.comic-reader button{transition:none}}
</style>
