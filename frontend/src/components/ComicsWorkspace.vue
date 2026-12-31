<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {Smartphone,Archive,ArrowLeft,BookOpen,Check,CheckSquare,Clock3,Download,Folder,GalleryVerticalEnd,List,HardDrive,Heart,Layers,PanelLeftClose,PanelLeftOpen,PenLine,Plus,RefreshCw,Search,Sparkles,Trash2,X} from 'lucide-vue-next'
import {useLibraryList} from '../library_list'
import LibraryListStatus from './LibraryListStatus.vue'
import {api,native} from '../api'
import {canReadPage,canReadChapter,comicCompletion,pageLabel,type Chapter,type Comic} from '../comic_pages'
import {normalize} from '../book_shelf'
import {droppedBookPaths} from '../book_drop'
import AppSelect from './AppSelect.vue'
import ShelfShortcuts from './ShelfShortcuts.vue'
import ShelfViewPicker from './ShelfViewPicker.vue'
import ShelfRoom from './ShelfRoom.vue'
import ShelfWalk from './ShelfWalk.vue'
import {activeList,currentList,showStudio,arranged,catalogue,automaticSort} from '../catalogue'
import StudyBar from './StudyBar.vue'
import ShelfBatchBar from './ShelfBatchBar.vue'
import {study,updateStudy,startTrail,type Trail,useRoomWorkspace,studyImmersive} from '../study'
import ShelfFilter from './ShelfFilter.vue'
import ShelfFolders from './ShelfFolders.vue'
import FolderEditor from './FolderEditor.vue'
import {cycleDialogFocus,leadingItem,revealItem,useShelfLayout,useShelfSelection} from '../shelf_layout'
import ComicReader from './ComicReader.vue'
import Cover from './Cover.vue'
import CoverWorkshop from './CoverWorkshop.vue'
import {adoptPicture,asComicCover,savedChoice,usePicture,type WorkshopBook} from '../cover_design'
import {coverMode,canShow,inPrivate,shield,privacyVersion,quietReading} from '../privacy'
import {Shield} from 'lucide-vue-next'
import type {CenterEntry,DiscoverEntry} from '../source_center'
import DiscoveryPage from './DiscoveryPage.vue'
import {fromReadingSection} from '../discovery'
import WorkPrivacy from './WorkPrivacy.vue'
import ComicImport from './ComicImport.vue'
import ComicStorage from './ComicStorage.vue'
import {activePlatform} from '../platforms'
import ComicNetwork from './ComicNetwork.vue'
import NetworkHeader from './NetworkHeader.vue'
import ComicDetail from './ComicDetail.vue'
import ComicBatchDialog from './ComicBatchDialog.vue'
import '../books.css'
import '../comics.css'

const props=defineProps<{generation:string;initialShelfState?:unknown;initialImportedIds?:string[];initialComicId?:string;recentReturn?:string;resultsReturn?:string;initialFrame?:import('../notebook').Frame;initialDetailId?:string;fromCatalogue?:boolean;initialUpdates?:boolean;initialSources?:boolean;initialImport?:boolean;initialTrash?:boolean;initialSection?:keyof typeof tabs|'platforms';initialDiscovery?:DiscoverEntry}>()
const generation=props.generation
const emit=defineEmits<{'study-settings':[family:'novel'|'comic'];phone:[];viewChange:[value:boolean];closePreview:[];sources:[entry:CenterEntry];discover:[entry:DiscoverEntry];downloads:[comic:boolean];updates:[comic:boolean];back:[];sectionChange:[section:keyof typeof tabs]}>()
const tabs={shelf:'我的漫画',discover:'发现漫画',updates:'我的追更',downloads:'下载管理',sources:'来源中心'}
const statusLabels={all:'全部',want:'想看',reading:'在看',done:'已看完'}
const sorts=[{value:'last_read',label:'最近阅读'},{value:'updated_at',label:'最近更新'},{value:'created_at',label:'导入时间'},{value:'title',label:'漫画名称'},{value:'progress',label:'阅读进度'}]
const types=[{key:'category',slot:'categories',label:'分类',icon:Folder},{key:'group_name',slot:'groups',label:'分组',icon:Layers}] as const
type FolderType=typeof types[number]['key']
const tab=ref<keyof typeof tabs>(props.initialSection&&props.initialSection!=='platforms'&&props.initialSection!=='sources'?props.initialSection:'shelf'),shelf=ref('all'),q=ref(''),sort=ref('last_read')
const findInput=ref<HTMLInputElement>(),filtersOpen=ref(false)
const filters=ref<Record<string,string[]>>({})
type RemovedFolder={name:string;position:number}
const lastMove=ref<{field:FolderType;target:string;previous:Record<string,string>;removed?:RemovedFolder|null}>()
const movePrivate=ref(false)
const moveDetail=computed(()=>{
  const move=lastMove.value
  if(!move||movePrivate.value!==inPrivate.value||tab.value!=='shelf'||detail.value)return ''
  const label=move.field==='category'?'分类':'分组'
  const count=Object.keys(move.previous).length
  if(move.removed)return '已删除'+label+'「'+move.removed.name+'」'+(count?'，'+count+' 部漫画已移入未'+label:'')
  return count+' 部漫画已移至「'+(move.target||'未'+label)+'」'
})
watch(inPrivate,()=>{message.value='';error.value=''})
function rememberMove(move:NonNullable<typeof lastMove.value>){
  movePrivate.value=inPrivate.value
  clearTimeout(undoTimer)
  lastMove.value=move
  undoTimer=window.setTimeout(()=>{lastMove.value=undefined},10000)
}
let undoTimer=0
const {view,density,gallery,columns,gridStyle,moveByKey}=useShelfLayout('comics')
const folderQuery=ref('')
const compactQuery=window.matchMedia('(max-width:1000px)')
const foldersOpen=ref(false),folderToggle=ref<HTMLButtonElement>()
let wideFoldersOpen=false
function resizeLibrary(){
  // 实体视图用浮层，不挤占书架列宽。跨过平面视图的断点时保留正在操作的分组。
  if(physical.value)return
  if(compactQuery.matches){
    wideFoldersOpen=foldersOpen.value
    foldersOpen.value=false
  }else foldersOpen.value=wideFoldersOpen
}
function matchingFolders(t:typeof types[number]){
  const query=folderQuery.value.trim().toLocaleLowerCase()
  return [...lists.value[t.key],''].filter(name=>(name||'未'+t.label).toLocaleLowerCase().includes(query))
}
const rawComics=ref<Comic[]>([])
const data=computed(()=>rawComics.value.filter(c=>canShow(c,'comic',inPrivate.value?'private':'library')))
let roomRequest:AbortController|undefined
const privacyTarget=ref<Comic>(),switchFrom=ref<Comic>()
watch(tab,section=>emit('sectionChange',section))
function togglePrivate(){
  if(shield.value)return
  inPrivate.value=!inPrivate.value
  selectShelf('all')
}
function savedPrivacy(){
  privacyTarget.value=undefined
  if(detail.value&&!data.value.some(c=>c.id===detail.value.id))detail.value=undefined
  reset()
}
function switchSource(){
  const book=detail.value
  if(!book)return
  switchTab('discover');switchFrom.value=book
}
const folders=ref<Record<FolderType,string[]>>({category:[],group_name:[]})
const detailPane=ref<InstanceType<typeof ComicDetail>>()
const detail=ref<any>(),reading=ref<any>(),reader=ref<InstanceType<typeof ComicReader>>()
const main=ref<HTMLElement>(),importer=ref<InstanceType<typeof ComicImport>>(),modal=ref(''),form=ref<any>({})
const selected=ref<string[]>([]),organizing=ref(false),anchor=ref(''),over=ref(''),dragging=ref<string[]>([])
const busy=ref(false),error=ref(''),message=ref(''),failed=ref(new Set<string>())
let timer=0,epoch=0
const live=computed(()=>data.value.filter(x=>!x.trashed))
const quickShelves={all:'全部',favorites:'收藏',unread:'未读',new:'有更新',available:'离线'}
const shelves=[
  {key:'all',title:'全部漫画',icon:GalleryVerticalEnd,match:(c:Comic)=>!c.trashed},
  {key:'favorites',title:'我的收藏',icon:Heart,match:(c:Comic)=>!c.trashed&&c.favorite},
  {key:'unread',title:'尚未阅读',icon:BookOpen,match:(c:Comic)=>!c.trashed&&c.count>0&&!c.last_read&&!c.current_title&&!c.read_count},
  {key:'available',title:'离线漫画',icon:HardDrive,match:(c:Comic)=>!c.trashed&&(c.source==='copy'||c.source==='local'||c.downloads>0)},
  {key:'recent',title:'最近阅读',icon:Clock3,match:(c:Comic)=>!c.trashed&&c.last_read},
  {key:'new',title:'有新章节',icon:Sparkles,match:(c:Comic)=>!c.trashed&&c.new_count},
  {key:'offline',title:'已下载',icon:Download,match:(c:Comic)=>!c.trashed&&c.downloads},
  {key:'trash',title:'回收站',icon:Trash2,match:(c:Comic)=>!!c.trashed}
]
const links=computed(()=>shelves.map(({key,title,icon,match})=>({
  id:key,label:title,icon,n:data.value.filter(match).length
})))
function names(key:FolderType){return [...new Set([...folders.value[key],...live.value.map(c=>c[key])].filter(Boolean))]}
const lists=computed(()=>({category:names('category'),group_name:names('group_name')}))
const ratio=(c:Comic)=>Math.round(c.read_count*100/Math.max(1,c.count))
const sourceLabel=(c:Comic)=>c.mixed_source?'混合来源':({local:'原位置引用',copy:'已入库',network:'网络漫画'}[c.source]||c.source)
const allWithdrawn=(c:Comic)=>!c.count&&!!c.withdrawn
function coverLabel(c:Comic){
  if(allWithdrawn(c))return '全部撤下'
  if(c.new_count)return c.new_count+' 话更新'
  if(c.status==='done')return comicCompletion(c)
  return offlineLabel(c)
}
function offlineLabel(c:Comic){
  if(!c.downloads)return ''
  const archived=c.archived_downloads||0
  const active=c.downloads-archived
  if(!active)return '保留 '+archived+' 话副本'
  const label=active===c.count?'全部离线':'离线 '+active+' 话'
  return archived?label+' · 另存 '+archived+' 话':label
}
function byline(c:Comic){
  return [c.author,c.category,c.group_name].filter(Boolean).join(' · ')||'作者未知'
}
function extraInfo(c:Comic){
  const status=c.status==='done'||c.new_count?coverLabel(c):''
  const serial=c.completed==null?'':c.completed?'已完结':'连载中'
  return [status||serial,offlineLabel(c)||sourceLabel(c)].filter(Boolean).join(' · ')
}
const tags=(c:Comic)=>c.tags.split(/[，,、\s]+/).filter(Boolean)
type ComicFilter={label:string;options:{value:string;label:string}[];get:(comic:Comic)=>string[];matchAll?:boolean}
const filterFields=computed<Record<string,ComicFilter>>(()=>{
  const source=data.value.filter(c=>!!c.trashed===(shelf.value==='trash'))
  const options=(values:string[],missing='')=>Array.from(new Set(values)).sort((a,b)=>a.localeCompare(b,'zh-CN',{numeric:true}))
    .map(value=>({value,label:value||missing}))
  return {
    status:{label:'阅读状态',options:Object.entries(statusLabels).filter(([key])=>key!=='all').map(([value,label])=>({value,label})),get:c=>[c.status]},
    category:{label:'漫画分类',options:options(source.map(c=>c.category),'未分类'),get:c=>[c.category]},
    group_name:{label:'漫画分组',options:options(source.map(c=>c.group_name),'未分组'),get:c=>[c.group_name]},
    author:{label:'作者',options:options(source.map(c=>c.author),'作者未知'),get:c=>[c.author]},
    tag:{label:'标签',options:options(source.flatMap(tags)),matchAll:true,get:tags},
    source:{label:'漫画来源',options:options(['原位置引用','已入库','网络漫画','混合来源']),get:c=>[sourceLabel(c)]},
    serial:{label:'连载状态',options:[{value:'0',label:'连载中'},{value:'1',label:'已完结'}],get:c=>[String(c.completed)]}
  }
})
const chips=computed(()=>Object.entries(filters.value).flatMap(([key,values])=>{
  const field=filterFields.value[key]
  return values.map(value=>({key,value,label:field.label+' · '+(field.options.find(o=>o.value===value)?.label||value)}))
}))
function clearFilters(){filters.value={}}
function resetFilters(){clearFilters();q.value=''}
// 本次导入只在点击查看时临时筛选，不改漫画架的默认排序和分组。
const received=new Set(props.initialImportedIds)
const currentShelf=computed(()=>shelf.value==='received'?'本次导入':shelves.find(x=>x.key===shelf.value)?.title||
  shelf.value.slice(shelf.value.indexOf(':')+1)||(shelf.value.startsWith('category:')?'未分类':'未分组'))
function searchAll(){
  const term=q.value
  browseShelf('all')
  q.value=term
}
const baseVisible=computed(()=>{
  const filter=shelf.value==='received'?{match:(c:Comic)=>!c.trashed&&received.has(c.id)}:shelves.find(x=>x.key===shelf.value)
  const needle=normalize(q.value)
  const checks=Object.entries(filters.value).filter(([,values])=>values.length)
  return data.value.filter(c=>{
    if(filter?!filter.match(c):c.trashed||!types.some(t=>shelf.value===t.key+':'+c[t.key]))return false
    if(needle&&![c.title,c.author,c.tags,c.category,c.group_name,sourceLabel(c),c.source].some(x=>normalize(x||'').includes(needle)))return false
    return checks.every(([key,values])=>{
      const field=filterFields.value[key],list=field.get(c)
      return field.matchAll?values.every(v=>list.includes(v)):values.some(v=>list.includes(v))
    })
  })
    .sort((a,b)=>sort.value==='title'?a.title.localeCompare(b.title,'zh-CN',{numeric:true}):sort.value==='progress'?ratio(b)-ratio(a)
      :String(b[sort.value as 'last_read']||'').localeCompare(String(a[sort.value as 'last_read']||'')))
})
const pickedList=computed(()=>activeList('comic'))
const visible=computed(()=>arranged(baseVisible.value,'comic',inPrivate.value||shelf.value==='trash'))
const canArrange=computed(()=>!inPrivate.value&&shelf.value!=='trash')
const listOrder=computed(()=>canArrange.value&&!!pickedList.value&&!pickedList.value.rules.length)
const manualOrder=computed(()=>canArrange.value&&!listOrder.value&&catalogue.value.comic.manual)
const catalogueOrder=()=>!pickedList.value&&shelf.value==='all'&&!chips.value.length&&!q.value?baseVisible.value.map(w=>w.id):undefined
function openCatalogue(page:import('../catalogue').PageName){
  const items=visible.value
  const current=items.some(w=>w.id===roomChoice.value)?roomChoice.value:items[0]?.id
  showStudio('comic',current,page,catalogueOrder())
}
async function applyList(id:string,target?:string){
  walk.value=undefined
  studyImmersive.value=false
  selectShelf('all')
  currentList.comic=id
  if(!target)return
  updateStudy('comic',{physical:true,poses:true})
  await nextTick()
  chooseComic(target)
  await nextTick()
  roomPane.value?.focusBook()
}
// 单部藏书保留横向续看区。多部作品统一按当前排序排成完整的行，键盘与 Shift 选择共用相同顺序。
const solo=computed(()=>view.value==='grid'&&density.value==='standard'&&shelf.value!=='trash'&&visible.value.length===1)
const feature=computed(()=>solo.value||(view.value==='grid'&&density.value==='standard'&&sort.value==='last_read'&&shelf.value==='all'
  &&!q.value.trim()&&!chips.value.length)?visible.value[0]:undefined)
function gridProgress(c:Comic){
  if(!c.count)return allWithdrawn(c)?'章节已撤下':'暂无章节'
  const label=c.read_count?'已读 '+c.read_count+' 话':c.current_title||c.last_read?'在读':'未读'
  return label+' / 共 '+c.count+' 话'
}
function quickShelf(key:string){
  if(shelf.value==='trash'||!organizing.value)reset()
  shelf.value=key
  filtersOpen.value=false
  main.value?.scrollTo(0,0)
}
const readingPlace=(c:Comic)=>[c.current_title,pageLabel(c)].filter(Boolean).join(' · ')
const unified=computed(()=>tab.value==='shelf'&&!inPrivate.value&&shelf.value!=='trash')
const walk=ref<Trail>()
const walkPane=ref<{keys:(e:KeyboardEvent)=>void}>()
const {physical,selected:roomChoice,choose:chooseComic,roomPane,studyBar,organizeButton,batchTab}=useRoomWorkspace('comic',unified,organizing,
  computed(()=>!!(pickedList.value||q.value||chips.value.length||shelf.value!=='all')),visible,gallery,undefined,walk)
if(sorts.some(o=>o.value===study.value.comic.sort))sort.value=study.value.comic.sort
watch(physical,on=>{if(!on)roomRequest?.abort()},{flush:'sync'})
function roomInfo(c:Comic){
  return {
    line:[c.author,c.source_name||sourceLabel(c),readingPlace(c)].filter(Boolean).join(' · '),
    amount:gridProgress(c),progress:c.count?c.read_count/c.count*100:0,
    action:!c.count?'':c.last_read||c.current_title?'继续看':'开始看'
  }
}
function edition(c:Comic){
  return [sourceLabel(c),c.completed==null?'':c.completed?'已完结':'连载中',offlineLabel(c)].filter(Boolean).join(' · ')
}
const cover=(c:Comic)=>asComicCover(c).cover_url!
const coverBook=(c:Comic)=>asComicCover(c,!failed.value.has(c.id))
const showOriginal=(c:Comic)=>{const book=coverBook(c);return usePicture(book,savedChoice(book))}
const coverWorkshop=ref<InstanceType<typeof CoverWorkshop>>()
const jacketTargets=ref<WorkshopBook[]>([])
function workshop(items:Comic[]){
  if(!busy.value&&!coverBusy.value)jacketTargets.value=items.map(coverBook)
}
async function jacketApplied(note:string){
  jacketTargets.value.forEach(item=>failed.value.delete(item.id))
  jacketTargets.value=[]
  await refresh()
  notify(note)
}
function notify(text:string){message.value=text;clearTimeout(timer);timer=window.setTimeout(()=>message.value='',4200)}
function report(e:any){error.value=e?.message||String(e)}
async function run(task:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await task()}catch(e){report(e)}finally{busy.value=false}
}
const comicList=useLibraryList('漫画',signal=>api('/comics',undefined,signal),result=>{
  if(!Array.isArray(result.items)||!Array.isArray(result.folders?.category)||!Array.isArray(result.folders?.group_name))throw Error()
  rawComics.value=result.items;folders.value=result.folders
})
const libraryReady=computed(()=>comicList.state.value==='ready')
watch(comicList.state,state=>{
  if(state!=='failed')return
  rawComics.value=[];folders.value={category:[],group_name:[]}
  reset();lastMove.value=undefined
})
async function reload(){
  const token=++epoch
  if(!await comicList.reload()||token!==epoch)return
  if(detail.value){const id=detail.value.id;const item=await api('/comics/detail/'+id);if(detail.value?.id===id&&token===epoch)detail.value=item}
}
function refresh(){return reload().catch(report)}
function reset(){selected.value=[];anchor.value='';organizing.value=false}
function selectAll(){
  anchor.value=''
  selected.value=selected.value.length===visible.value.length?[]:visible.value.map(c=>c.id)
}
function closeFolders(){
  foldersOpen.value=false
  void nextTick(()=>(studyBar.value?.folderButton||folderToggle.value)?.focus({preventScroll:true}))
}
function browseShelf(key:string){
  studyBar.value?.finishBrowse()
  selectShelf(key,organizing.value&&shelf.value!=='trash'&&key!=='trash')
}
function selectShelf(key:string,keepOrganizing=false){
  currentList.comic='';shelf.value=key;resetFilters();filtersOpen.value=false
  if(!keepOrganizing)reset()
  main.value?.scrollTo(0,0)
}
const comicNetwork=ref<InstanceType<typeof ComicNetwork>>()
function requestSourceLeave(next:()=>void){
  if(comicNetwork.value)comicNetwork.value.requestSourceLeave(next)
  else next()
}
function switchTab(key:keyof typeof tabs){
  if(key==='sources'){emit('sources',{filter:'comic'});return}
  const next=()=>{inPrivate.value=false;switchFrom.value=undefined;tab.value=key;detail.value=undefined;error.value=message.value='';reset();void refresh()}
  if(key===tab.value)next()
  else requestSourceLeave(next)
}
type ShelfOrigin={id:string;top:number;selector?:string}
let origin:ShelfOrigin|undefined
async function openFromShelf(c:Comic,e:MouseEvent,info=false){
  if(busy.value)return
  const button=e.currentTarget
  // 键盘和辅助技术触发的原生 click 次数为零，不依赖浏览器是否绘制焦点环。
  const selector=e.detail===0&&button instanceof HTMLButtonElement
    ?['.cm-cover','.cm-name','.cm-start-read','.cm-choose'].find(key=>button.matches(key)):undefined
  const point={id:c.id,top:main.value?.scrollTop||0,selector}
  await (info?open(c.id):read(c.id))
  if(detail.value?.id===c.id||reading.value?.comic.id===c.id)origin=point
}
// 目录返回和进度刷新可能同时进行。等漫画架恢复可见、数据就绪且列宽已测量后再还原。
const shelfReady=computed(()=>tab.value==='shelf'&&!detail.value&&!reading.value&&libraryReady.value
  &&!!main.value&&(!visible.value.length||columns.value>0))
watch(shelfReady,ready=>{
  if(!ready||!origin||!main.value)return
  const {id,top,selector}=origin
  origin=undefined
  main.value.scrollTop=top
  if(!selector||document.activeElement!==document.body)return
  const row=gallery.value?revealItem(gallery.value,id,'nearest'):undefined
  const target=row?.querySelector<HTMLButtonElement>(selector)||row?.querySelector<HTMLButtonElement>('.cm-cover')||findInput.value
  if(target)target.focus({preventScroll:true})
  else studyBar.value?.focus()
},{flush:'post'})
async function getDetail(id:string,fromRoom=false){
  const path='/comics/detail/'+id
  if(!fromRoom){
    const comic=await api(path)
    if(props.fromCatalogue&&id===props.initialDetailId&&!canShow(comic,'comic','library')&&!inPrivate.value)throw Error('这部漫画已不在当前书架中。')
    if(switchFrom.value?.id===id&&canShow(comic,'comic','private'))return comic
    if(fromReadingSection(comic,'comic',tab.value)||canShow(comic,'comic',inPrivate.value?'private':'library')||canShow(comic,'comic','search')||canShow(comic,'comic','recent'))return comic
    throw Error('这本漫画在当前显示范围外。')
  }
  // 关闭陈列后，迟到的详情和续读响应都不能抢回窗口。
  const request=roomRequest=new AbortController()
  try{
    const comic=await api(path,undefined,request.signal)
    if(!request.signal.aborted&&visible.value.some(item=>item.id===id))return comic
  }catch(e){if(!request.signal.aborted)throw e}
  finally{if(roomRequest===request)roomRequest=undefined}
}
function open(id:string,fromRoom=false){
  return run(async()=>{
    const comic=await getDetail(id,fromRoom)
    if(comic)detail.value=comic
  })
}
const previewFromHome=ref(false)
watch(detail,value=>{
  if(!value)previewFromHome.value=false
  else if(value.id===switchFrom.value?.id)switchFrom.value=value
},{flush:'sync'})
function back(){
  const home=previewFromHome.value
  detail.value=undefined
  if(home)emit('closePreview')
}
function read(id:string,chapter?:string,page?:number,offset?:number,fromRoom=false,half?:'left'|'right',review=false,fromRecent=false){
  return run(async()=>{
    const comic=await getDetail(id,fromRoom)
    if(!comic)return
    if(!comic.chapters.length)throw Error('还没有可阅读的章节')
    const chapters:Chapter[]=comic.chapters
    const selected=chapter||comic.progress?.chapter_id
    const target=selected?chapters.find(c=>c.id===selected):chapters.find(c=>!c.missing&&canReadChapter(c))
    // 从最近、漫画架或搜索直达时同样核对新目录，不能把无效进度静默重置到第一话。
    if(!canReadPage(target,page??(chapter?0:comic.progress?.page??0))){
      detail.value=comic
      notify(target?.revised&&target.missing||canReadChapter(target)?'原站页序已变，原进度已保留。请从目录选择新位置。':target?.missing?'这一话已撤下，没有离线副本。原进度已保留。':
        target?.revised?'来源已改版，请先核对下载内容。原进度已保留。':'当前章节不可用，请从目录选择可阅读的章节。')
      return
    }
    message.value='';reading.value={comic,chapter,page,offset,half,review,fromRecent,
      trigger:review&&detail.value&&document.activeElement instanceof HTMLButtonElement?document.activeElement:undefined};emit('viewChange',true)
  })
}
async function closeReader(){
  const {fromRecent,trigger}=reading.value||{}
  reading.value=undefined
  emit('viewChange',false)
  if(fromRecent){emit('back');return}
  await refresh()
  await nextTick()
  if(trigger?.isConnected&&!trigger.disabled&&document.activeElement===document.body)trigger.focus({preventScroll:true})
}
const selectFromSpace=useShelfSelection(()=>visible.value,()=>selected.value,()=>busy.value||!libraryReady.value||!!modal.value,ids=>{
  selected.value=ids
  anchor.value=ids.at(-1)||''
  if(ids.length)organizing.value=true
})
function clickRow(c:Comic,e:MouseEvent){
  if(view.value==='rows'&&!(e.target as Element).closest('button,input,label'))toggle(c,e)
}
function toggle(c:Comic,e:MouseEvent,info=false){
  if(!c.trashed&&!organizing.value&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey){openFromShelf(c,e,info);return}
  organizing.value=true
  const choice=new Set(selected.value),ids=visible.value.map(i=>i.id)
  const a=ids.indexOf(anchor.value),b=ids.indexOf(c.id)
  if(e.shiftKey&&a!==-1&&b!==-1){
    if(!e.ctrlKey&&!e.metaKey)choice.clear()
    ids.slice(Math.min(a,b),Math.max(a,b)+1).forEach(id=>choice.add(id))
    selected.value=[...choice]
    return
  }
  else if(choice.has(c.id))choice.delete(c.id)
  else choice.add(c.id)
  selected.value=[...choice];anchor.value=choice.size?c.id:''
}
const selectedIds=computed(()=>new Set(selected.value))
const picked=computed(()=>visible.value.filter(c=>selectedIds.value.has(c.id)))
watch(visible,items=>{
  if(!selected.value.length)return
  const allowed=new Set(items.map(c=>c.id))
  selected.value=selected.value.filter(id=>allowed.has(id))
  if(!allowed.has(anchor.value))anchor.value=''
})
type BatchField=FolderType|'status'|'trashed'
const batch=ref<{field:BatchField;items:Comic[]}>()
const batchDialog=ref<InstanceType<typeof ComicBatchDialog>>()
const batchFolder=computed(()=>types.find(t=>t.key===batch.value?.field)?.key)
function organize(field:BatchField){
  if(busy.value||!picked.value.length)return
  error.value=''
  batch.value={field,items:picked.value}
}
const removable=computed(()=>detail.value&&!previewFromHome.value&&live.value.find(c=>c.id===detail.value.id))
function removeFromShelf(){
  if(!removable.value||busy.value||!libraryReady.value)return
  error.value=''
  batch.value={field:'trashed',items:[removable.value]}
}
function submitBatch(ids:string[],value:boolean|string){
  if(batch.value)void change(ids,{[batch.value.field]:value})
}
function closeBatch(){
  if(busy.value)return
  batch.value=undefined
  error.value=''
}
function undoOrganization(){
  const move=lastMove.value
  if(!move||!moveDetail.value)return
  return run(async()=>{
    await api('/comics/undo-organization',move)
    lastMove.value=undefined;clearTimeout(undoTimer)
    await reload();notify('已撤销上次整理。')
  })
}
function change(ids:string[],props:Record<string,unknown>){
  return run(async()=>{
    const field=Object.keys(props).length===1?types.find(t=>t.key in props)?.key:undefined
    const target=field?String(props[field]).trim():''
    const chosen=new Set(ids)
    const previous=field?Object.fromEntries(live.value.filter(c=>chosen.has(c.id)&&c[field]!==target).map(c=>[c.id,c[field]])):{}
    await api('/comics/edit',{generation,ids,...props})
    const warning=props.custom_cover?await adoptPicture(live.value.filter(c=>chosen.has(c.id)).map(coverBook)):''
    if(field&&Object.keys(previous).length)rememberMove({field,target,previous})
    if(props.trashed)detail.value=undefined
    if(modal.value)modal.value=''
    batch.value=undefined
    // 连续整理时不主动退出。重载后由 visible 排除已移出当前分组或已回收的作品。
    ids.forEach(id=>failed.value.delete(id))
    await reload()
    if(field){
      if(foldersOpen.value&&!folderQuery.value)folderBrowser.value?.reveal(field==='category'?'categories':'groups')
      const changed=Object.keys(previous).length
      notify(changed?changed+' 部漫画已移至「'+(target||(field==='category'?'未分类':'未分组'))+'」':'所选漫画已在目标位置，无需更改。')
    }
    else if('trashed' in props)notify(ids.length+(props.trashed?' 部漫画已移入回收站':' 部漫画已恢复'))
    else if(props.status==='want'||props.status==='reading'||props.status==='done')notify(ids.length+' 部漫画已设为「'+statusLabels[props.status]+'」')
    else notify(warning||'已更新 '+ids.length+' 部漫画')
  })
}
const dialog=ref<HTMLDialogElement>()
const discardDialog=ref<HTMLDialogElement>(),coverBusy=ref(false),editError=ref<HTMLElement>()
let editBaseline='',exitAfterDiscard:(()=>void)|undefined
const editFields={title:'漫画名称',author:'作者',tags:'标签',category:'分类',group_name:'分组'}
const fieldLength=(value:string)=>Array.from((value||'').trim()).length
function editSnapshot(){
  const fields=[...Object.keys(editFields),'description'].map(key=>(form.value[key]||'').trim())
  return JSON.stringify([...fields,form.value.completed??null])
}
const overLimit=computed(()=>modal.value==='edit'&&types.some(({key})=>
  fieldLength(form.value[key])>200&&form.value[key]!==detail.value?.[key]))
watch(error,value=>{if(value&&modal.value==='edit')void nextTick(()=>editError.value?.focus())})
const folderBrowser=ref<InstanceType<typeof ShelfFolders>>()
const folderLabel=computed(()=>form.value.kind==='category'?'分类':'分组')
watch(modal,async name=>{
  dialog.value?.close()
  if(name!=='edit'){editBaseline='';exitAfterDiscard=undefined}
  if(!name||name==='import'||name==='folder')return
  await nextTick()
  if(name!==modal.value)return
  dialog.value?.showModal()
})
function newFolder(kind:FolderType,previous=''){
  error.value=''
  form.value={kind,previous,name:previous}
  modal.value='folder'
}
async function saveFolder(){
  const name=form.value.name.trim()
  if(!name||busy.value)return
  await run(async()=>{
    await api('/comics/folders',form.value)
    if(form.value.previous&&shelf.value===form.value.kind+':'+form.value.previous)shelf.value=form.value.kind+':'+form.value.name
    folderBrowser.value?.reveal(form.value.kind==='category'?'categories':'groups')
    modal.value='';lastMove.value=undefined;await reload()
  })
  if(batch.value&&!modal.value&&!error.value)await batchDialog.value?.reveal(name)
}
function deleteFolder(kind:FolderType,name:string){
  const label=kind==='category'?'分类':'分组'
  return run(async()=>{
    const res=await api<{affected:number;previous:Record<string,string>;removed:RemovedFolder|null}>('/comics/delete-organization',{field:kind,name})
    modal.value=''
    if(shelf.value===kind+':'+name)selectShelf('all')
    rememberMove({field:kind,target:'',previous:res.previous,removed:res.removed})
    await reload()
    notify(`已删除${label}「${name}」`+(res.affected?`，${res.affected} 部漫画已移入未${label}`:''))
  })
}
async function chooseCover(event:Event){
  const file=(event.target as HTMLInputElement).files?.[0]
  if(!file||busy.value||coverBusy.value||detail.value&&savedChoice(coverBook(detail.value)).locked)return
  coverBusy.value=true
  const current=form.value
  try{
    const img=await createImageBitmap(file)
    const scale=Math.min(1,720/img.width,960/img.height)
    const canvas=document.createElement('canvas')
    canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale))
    canvas.getContext('2d')!.drawImage(img,0,0,canvas.width,canvas.height)
    img.close()
    current.expected_cover_revision=detail.value?.cover_revision
    current.custom_cover=canvas.toDataURL('image/jpeg',.9).split(',')[1]
    error.value=''
  }catch{error.value='无法打开封面图片，请重新选择'}
  finally{coverBusy.value=false}
}
function edit(){
  const {id,title,author,tags,description,category,group_name,completed}=detail.value
  form.value={id,title,author,tags,description,category,group_name,completed}
  error.value='';editBaseline=editSnapshot();modal.value='edit'
}
function drag(event:DragEvent,c:Comic){
  if(c.trashed||!event.dataTransfer){event.preventDefault();return}
  dragging.value=selected.value.includes(c.id)?selected.value:[c.id]
  event.dataTransfer.setData('application/x-inkdesk-comic',c.id)
  event.dataTransfer.effectAllowed='move'
}
function dragLeave(e:DragEvent){if(!(e.relatedTarget instanceof Node)||(e.currentTarget instanceof HTMLElement&&!e.currentTarget.contains(e.relatedTarget)))over.value=''}
function dragOver(e:DragEvent,target=''){
  if(modal.value||batch.value||tab.value!=='shelf'||detail.value||reading.value)return
  const files=e.dataTransfer?.types.includes('Files')
  if(files||target&&dragging.value.length){e.preventDefault();e.stopPropagation();over.value=target||'files';if(e.dataTransfer)e.dataTransfer.dropEffect=files?'copy':'move'}
}
async function drop(e:DragEvent,kind?:FolderType,name=''){
  e.preventDefault();e.stopPropagation();over.value=''
  if(!libraryReady.value||modal.value||batch.value||detail.value||reading.value||tab.value!=='shelf')return
  if(e.dataTransfer?.types.includes('Files')){
    try{
      const {paths}=await droppedBookPaths(e)
      await showImport(paths,kind,name)
    }catch(e:any){report(Error(e.message.replaceAll('书籍','漫画')))}
  }else if(kind&&dragging.value.length)await change(dragging.value,{[kind]:name})
  dragging.value=[]
}
async function showImport(paths?:string[],kind?:FolderType,name='',rescan=''){
  if(!libraryReady.value&&!rescan){report(Error('请先在漫画书架重试读取漫画列表。'));return}
  const cat=kind==='category'?name:shelf.value.startsWith('category:')?shelf.value.slice(9):''
  const grp=kind==='group_name'?name:shelf.value.startsWith('group_name:')?shelf.value.slice(11):''
  modal.value='import';await nextTick()
  if(paths||rescan)await importer.value?.scan(paths,false,cat,grp,rescan)
  else importer.value?.preset(cat,grp)
}
async function imported(text:string){
  modal.value='';failed.value.clear();if(!detail.value){tab.value='shelf';selectShelf('all')}
  await refresh();notify(text)
}
function relink(id=''){
  return run(async()=>{
    const paths=await native<string[]>('pick_comics',{folder:true})
    if(!paths.length)return
    const res=await api('/comics/import/relink',{paths,id})
    failed.value.clear();await reload();notify('已重新定位 '+res.updated+' 话，仍缺少 '+res.missing+' 话')

  })
}
function dismiss(exit?:()=>void){
  if(busy.value||coverBusy.value||importer.value?.busy||discardDialog.value?.open)return
  if(jacketTargets.value.length){
    if(exit)coverWorkshop.value?.requestExit(()=>dismiss(exit))
    else coverWorkshop.value?.leave()
    return
  }
  if(modal.value==='edit'&&(form.value.custom_cover||editSnapshot()!==editBaseline)){
    exitAfterDiscard=exit
    discardDialog.value?.showModal()
    return
  }
  if(exit)exit()
  else{modal.value='';error.value=''}
}
function closeModal(){dismiss()}
function resolveEdit(discard:boolean){
  const exit=exitAfterDiscard
  exitAfterDiscard=undefined
  discardDialog.value?.close()
  if(!discard)return
  modal.value='';error.value='';form.value={}
  exit?.()
}
async function locateTrash(id:string){
  closeModal();switchFrom.value=undefined;tab.value='shelf';detail.value=undefined;selectShelf('trash')
  await refresh();await nextTick()
  const row=main.value?.querySelector<HTMLElement>('[data-comic="'+CSS.escape(id)+'"]')
  row?.scrollIntoView({block:'center'});row?.querySelector<HTMLButtonElement>('.cm-restore')?.focus({preventScroll:true})
}
function consumeBack(){
  if(!detail.value||reading.value||modal.value||batch.value||activePlatform.value||privacyTarget.value)return false
  if(document.querySelector('.settings-open,dialog[open],[aria-modal="true"]:not(dialog)')||
    document.activeElement?.closest('input,textarea,select,[contenteditable],.app-select,.app-select-menu'))return false
  back()
  return true
}
function shortcuts(e:KeyboardEvent){
  if(activePlatform.value||e.defaultPrevented||e.isComposing||reading.value||modal.value||batch.value||document.querySelector('.settings-open,[aria-modal="true"],dialog[open]'))return
  if(document.querySelector(':popover-open'))return
  detailPane.value?.shortcuts(e)
  if(e.defaultPrevented)return
  if(!detail.value&&organizing.value&&batchTab(e))return
  if(!detail.value&&walkPane.value){walkPane.value.keys(e);return}
  if(e.target===findInput.value&&e.key==='Escape'&&q.value){e.preventDefault();q.value='';return}
  if(tab.value==='shelf'&&!detail.value&&!busy.value&&(e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&
    !(e.target as Element)?.closest('input,textarea,select,[contenteditable],.app-select,.app-select-menu')){
    if(e.key.toLowerCase()==='a'&&visible.value.length&&libraryReady.value){
      e.preventDefault()
      organizing.value=true
      anchor.value=''
      selected.value=visible.value.map(c=>c.id)
      return
    }
    if(e.key.toLowerCase()==='z'&&moveDetail.value){
      e.preventDefault()
      void undoOrganization()
      return
    }
  }
  if(e.ctrlKey&&e.key.toLowerCase()==='f'){
    if(studyBar.value&&!detail.value){e.preventDefault();studyImmersive.value=false;void nextTick(()=>studyBar.value?.focus());return}
    const target=detail.value?document.querySelector<HTMLInputElement>('.cd-search input'):tab.value==='shelf'?findInput.value:undefined
    if(target){e.preventDefault();target.focus();target.select()}
  }else if(e.key==='Escape'&&!(e.target instanceof HTMLInputElement)){
    if(detail.value)void back()
    else if(filtersOpen.value)filtersOpen.value=false
    else if(physical.value&&foldersOpen.value)closeFolders()
    else if(organizing.value)reset()
    else if(foldersOpen.value)closeFolders()
  }
}
function shelfState(){
  if(tab.value!=='shelf'||reading.value||inPrivate.value||shield.value||quietReading.value)return
  return {
    family:'comic' as const,generation:props.generation,privacy:privacyVersion.value,
    scope:shelf.value,list:currentList.comic,query:q.value,filters:JSON.parse(JSON.stringify(filters.value)) as Record<string,string[]>,
    imported:shelf.value==='received'?[...received]:[],folders:foldersOpen.value,folderQuery:folderQuery.value,
    top:main.value?.scrollTop??0,selected:roomChoice.value
  }
}
async function resumeShelf(state:NonNullable<ReturnType<typeof shelfState>>){
  for(const id of state.imported)received.add(id)
  shelf.value=state.scope
  currentList.comic=catalogue.value.lists.some(c=>c.id===state.list)?state.list:''
  q.value=state.query
  filters.value=state.filters
  foldersOpen.value=state.folders
  folderQuery.value=state.folderQuery
  await refresh()
  await nextTick()
  if(!main.value||!libraryReady.value||props.initialShelfState!==state||privacyVersion.value!==state.privacy||inPrivate.value||shield.value||quietReading.value)return
  if(visible.value.some(w=>w.id===state.selected))roomChoice.value=state.selected
  if(!physical.value)main.value.scrollTop=state.top
}
onMounted(()=>{
  compactQuery.addEventListener('change',resizeLibrary)
  window.addEventListener('keydown',shortcuts)
  const resume=props.initialShelfState as ReturnType<typeof shelfState>
  if(resume?.family==='comic'&&resume.generation===props.generation&&resume.privacy===privacyVersion.value&&tab.value==='shelf'&&
    !props.initialComicId&&!props.initialDetailId&&!props.initialTrash&&!props.initialImport&&!props.initialUpdates&&!received.size&&!inPrivate.value&&!shield.value&&!quietReading.value){
    void resumeShelf(resume)
    return
  }
  if(props.initialTrash)selectShelf('trash')
  else if(props.initialUpdates)selectShelf('new')
  else if(received.size)selectShelf('received')
  void refresh().then(()=>{
    if(props.initialImport&&tab.value==='shelf'&&libraryReady.value&&!detail.value&&!reading.value&&!modal.value&&!batch.value)return showImport()
  })
  if(props.initialComicId)void read(props.initialComicId,props.initialFrame?.chapter,props.initialFrame?.page,props.initialFrame?.offset,false,props.initialFrame?.half,props.initialFrame?.review,!!props.recentReturn)
  else if(props.initialDetailId)void open(props.initialDetailId).then(()=>{
    previewFromHome.value=!props.fromCatalogue&&detail.value?.id===props.initialDetailId
  })
})
watch(sort,value=>{main.value?.scrollTo(0,0);updateStudy('comic',{sort:value})})
// 选择由 visible 统一收窄。重置已经为空的筛选项不应取消仍在当前分组的勾选。
watch([q,filters],()=>main.value?.scrollTo(0,0),{deep:true})
onBeforeUnmount(()=>{
  roomRequest?.abort()
  compactQuery.removeEventListener('change',resizeLibrary)
  window.removeEventListener('keydown',shortcuts)
  clearTimeout(undoTimer);clearTimeout(timer);emit('viewChange',false)
})
async function readFromSearch(id:string){
  const top=main.value?.scrollTop||0
  await read(id)
  if(reading.value?.comic.id===id)origin={id,top}
}
const searchEntry=computed(()=>tab.value==='shelf'&&!detail.value?readFromSearch:undefined)
defineExpose({shelfState,applyList,importFromShelf:()=>showImport(),searchRange:()=>visible.value.filter(c=>!c.trashed).map(c=>'comic-'+c.id),refresh,open:searchEntry,consumeBack,requestSourceLeave,requestExit:(exit:()=>void)=>dismiss(exit),flush:async()=>{
  if(importer.value?.busy||coverBusy.value||modal.value==='edit'&&busy.value)throw Error('正在保存漫画，请稍后再离开')
  await reader.value?.flush()
}})
</script>

<template>
<ComicReader v-if="reading" ref="reader" :back-label="resultsReturn||(reading.fromRecent?recentReturn:reading.review&&detail?'返回漫画详情':undefined)" :generation="generation" :comic="reading.comic" :start-chapter="reading.chapter" :start-page="reading.page" :start-offset="reading.offset" :start-half="reading.half" :review="reading.review" @close="closeReader"/>
<CoverWorkshop ref="coverWorkshop" v-if="jacketTargets.length" :books="jacketTargets" :neighbours="visible.map(coverBook)" :generation="generation"
  @busy="coverBusy=$event" @close="jacketTargets=[]" @saved="jacketApplied"/>
<section v-show="!reading" class="books-space cm-space" :class="{'study-browser':unified&&!detail,'room-browser':physical&&!detail,'immersion':studyImmersive}" @dragover="dragOver($event)" @drop="drop($event)" @dragleave="dragLeave" @dragend="over='';dragging=[]">
  <NetworkHeader v-if="!detail&&(tab==='updates'||tab==='downloads')" :section="tab" family="comic"
    :disabled="busy" @peer="tab==='updates'?emit('updates',false):emit('downloads',false)" @switch="switchTab"/>
  <header v-if="!detail&&tab==='shelf'&&!unified" class="cm-top">
    <div class="cm-tabs">
      <h1><button aria-label="我的漫画" aria-current="page" @click="switchTab('shelf')">{{inPrivate?'私密漫画':'漫画'}}</button></h1>
      <small v-if="libraryReady" class="cm-count" aria-live="polite">共 {{visible.length}} 部</small>
      <nav aria-label="漫画空间功能">
        <button v-for="key in (['discover','updates','downloads','sources'] as const)" :key="key" :aria-label="tabs[key]" @click="switchTab(key)">{{tabs[key]}}</button>
      </nav>
    </div>
    <div class="cm-actions">
      <button :disabled="shield" class="private-toggle" :aria-pressed="inPrivate" :title="inPrivate?'返回普通漫画架':'私密漫画架'"
        :aria-label="inPrivate?'返回普通漫画架':'私密漫画架'" @click="togglePrivate"><Shield/></button>
      <button aria-label="漫画存储" title="漫画存储和完整备份" @click="modal='storage'"><HardDrive/><span>漫画存储</span></button>
      <button ref="organizeButton" class="cm-organize-toggle" :disabled="!libraryReady||busy" :aria-pressed="organizing" :aria-label="organizing?'完成整理':'整理漫画'" :title="organizing?'完成整理':'整理漫画'" @click="organizing?reset():organizing=true"><CheckSquare/><span>{{organizing?'完成整理':'整理漫画'}}</span></button>
      <div class="cm-find">
        <Search/><input ref="findInput" type="search" v-model="q" placeholder="查找漫画" title="按漫画名、作者或标签查找（Ctrl + F）" aria-label="搜索漫画" aria-keyshortcuts="Control+F">
        <button v-if="q" aria-label="清空搜索" @click="q='';findInput?.focus()"><X/></button>
      </div>
      <button v-if="!inPrivate" aria-label="手机传书" title="手机传书" :disabled="!libraryReady" @click="emit('phone')"><Smartphone/><span>手机传书</span></button>
      <button class="cm-add" aria-label="导入漫画" :disabled="!libraryReady" @click="showImport()"><Plus/>导入</button>
    </div>
  </header>
  <div v-if="inPrivate&&tab==='shelf'&&!detail" class="private-shelf-note">仅在光猫阅读中隐藏，原文件未加密。<button type="button" @click="togglePrivate">退出私密漫画架</button></div>
  <div v-if="error&&!modal&&!batch" class="cm-error" role="alert">{{error}}<button class="icon" aria-label="关闭提示" @click="error=''"><X/></button></div>
  <div v-if="(message||moveDetail)&&!modal&&!batch" class="cm-toast cm-actions" role="status">
    <span v-if="message&&message!==moveDetail">{{message}}</span>
    <div v-if="moveDetail" class="shelf-receipt">
      <span :title="moveDetail">{{moveDetail}}</span>
      <button :disabled="busy" :title="'撤销 · '+moveDetail" @click="undoOrganization">撤销</button>
    </div>
  </div>
  <WorkPrivacy v-if="privacyTarget" :book="privacyTarget" family="comic" @close="privacyTarget=undefined" @saved="savedPrivacy"/>
  <ComicDetail v-if="detail" :compare-from="switchFrom" @original="open" @downloads="switchTab('downloads')" @switch-source="switchSource" @privacy="privacyTarget=detail" :from-home="previewFromHome" :can-remove="!!removable&&libraryReady" ref="detailPane" @remove="removeFromShelf" :generation="generation" :comic="detail" @back="back" @read="(ch,p,o,h,r)=>read(detail.id,ch,p,o,false,h,r)" @edit="edit" @workshop="workshop([detail])" @rescan="showImport(undefined,undefined,'',detail.id)" @relink="relink(detail.id)" @refresh="refresh" @notice="notify"/>
  <DiscoveryPage v-if="tab==='discover'" v-show="!detail&&!reading" family="comic" :generation="generation" :catalog="rawComics"
    :initial="initialDiscovery" :from="switchFrom" :inactive="!!detail||!!reading"
    @sources="emit('sources',$event)" @discover="emit('discover',$event)" @updates="switchTab('updates')" @downloads="switchTab('downloads')"
    @back="emit('back')" @changed="refresh" @clear="switchFrom=undefined" @open="open" @read="read" @trash="locateTrash"/>
  <ComicNetwork v-else-if="tab==='updates'||tab==='downloads'" :generation="generation" ref="comicNetwork" v-show="!detail" :inactive="!!detail" @manage="switchTab('sources')" @updates="switchTab('updates')" @downloads="switchTab('downloads')" @import="showImport()" :tab="tab" :library="rawComics" @refresh="refresh" @open="open" @read="read" @trash="locateTrash"/>
  <div v-else v-show="!detail" class="cm-layout" :class="{'cm-collapsed':!foldersOpen||!!walk}">
    <aside v-show="!walk&&foldersOpen&&!studyImmersive" id="cm-organizer" class="cm-aside library-nav" aria-label="漫画空间" @dragleave="dragLeave">
      <ShelfShortcuts :items="links" :hide-counts="!libraryReady" :current="shelf" @select="browseShelf" @close="closeFolders">
        <ShelfFolders v-if="libraryReady" ref="folderBrowser" v-model="folderQuery" comic>
          <template #categoriesActions><button aria-label="新建漫画分类" title="新建漫画分类" @click="newFolder('category')"><Plus/></button></template>
          <template #groupsActions><button aria-label="新建漫画分组" title="新建漫画分组" @click="newFolder('group_name')"><Plus/></button></template>
          <template v-for="t in types" :key="t.key" #[t.slot]>
            <div v-for="name in matchingFolders(t)" :key="name" class="cm-node shelf-node" :class="{target:over===t.key+':'+name}" @dragleave="dragLeave" @dragover="dragOver($event,t.key+':'+name)" @drop="drop($event,t.key,name)">
              <button class="books-category" :aria-pressed="shelf===t.key+':'+name" :title="name||'未'+t.label" @click="browseShelf(t.key+':'+name)">
                <component :is="t.icon"/><span>{{name||'未'+t.label}}</span><small>{{live.filter(c=>c[t.key]===name).length}}</small>
              </button>
              <button v-if="name" class="books-group-edit" :aria-label="'重命名'+name"
                :title="'管理'+t.label" @click="newFolder(t.key,name)"><PenLine/></button>
            </div>
          </template>
        </ShelfFolders>
      </ShelfShortcuts>
      <p v-if="organizing&&!physical" class="cm-muted cm-drag-help">拖动封面到分类或分组<br/>按 Ctrl 或 Shift 多选</p>
    </aside>
    <div class="cm-library">
    <div class="cm-main" ref="main">
      <div v-if="!unified&&!(shelf in quickShelves)" class="cm-scope">
        <button class="shelf-back" title="返回全部漫画" aria-label="返回全部漫画" @click="browseShelf('all')"><ArrowLeft/></button>
        <h2 :title="currentShelf">{{currentShelf}}</h2>
      </div>
      <div v-if="!walk||!unified" class="cm-library-head">
      <StudyBar @settings="emit('study-settings','comic')" v-if="unified&&!detail" ref="studyBar" comic :heading="pickedList?.name||(shelf==='all'?'全部漫画':currentShelf)" :columns="columns"
        :organizing="organizing" :selection="organizing?picked.slice(0,3).map(c=>c.title).join('、')+(picked.length>3?' 等'+picked.length+'部':''):undefined"
        :folders="foldersOpen" :count="visible.length" :busy="busy" :can-import="libraryReady" :can-organize="libraryReady&&!!visible.length"
        v-model:query="q" v-model:view="view" v-model:density="density" @import="showImport()" @organize="organizing?reset():organizing=true"
        @folders="foldersOpen?closeFolders():foldersOpen=true" @preview="physical?roomPane?.preview():visible[0]&&open(visible[0].id)">
        <template #back v-if="organizing&&!physical&&!(shelf in quickShelves)">
          <button class="study-tool" aria-label="返回全部漫画" title="返回全部漫画" @click="browseShelf('all')"><ArrowLeft/></button>
        </template>
        <template #quick>
          <small>漫画快捷筛选</small>
          <button v-for="(label,key) in quickShelves" :key="key" :aria-pressed="shelf===key"
            @click="quickShelf(key)">{{label}}<Check v-if="shelf===key"/></button>
          <hr>
          <button :disabled="!libraryReady" @click="emit('phone')"><Smartphone/>手机传书</button>
          <button @click="modal='storage'"><HardDrive/>漫画存储</button>
          <button :disabled="shield" @click="togglePrivate"><Shield/>私密漫画架</button>
        </template>
        <template #filter><ShelfFilter v-model="filters" v-model:open="filtersOpen" :fields="filterFields" :results="visible.length" comic @clear="clearFilters"/></template>
        <template #sort>
          <small>{{listOrder?'按清单顺序展示，返回全部后可排序':'排列方式'}}</small>
          <button @click="openCatalogue('手动摆放')" :aria-pressed="manualOrder">手动摆放<Check v-if="manualOrder"/></button>
          <button v-for="o in sorts" :key="o.value" :disabled="listOrder" :aria-pressed="!listOrder&&!manualOrder&&sort===o.value"
            @click="automaticSort('comic')&&(sort=o.value)">{{o.label}}<Check v-if="!listOrder&&!manualOrder&&sort===o.value"/></button>
          <template v-if="catalogue.lists.length">
           <hr><small>清单与智能书架</small>
           <button v-if="pickedList" @click="selectShelf('all')">返回全部藏书</button>
           <button v-for="list in catalogue.lists" :key="list.id" :aria-pressed="list.id===pickedList?.id" :title="list.name" @click="applyList(list.id)"><span>{{list.name}}</span><Check v-if="list.id===pickedList?.id"/></button>
          </template>
        </template>
        <template #more>
          <button :disabled="!visible.length" @click="walk=startTrail('随机漫游',main?.scrollTop)">逛逛我的书架</button>
          <button :disabled="!visible.length" @click="walk=startTrail('套书陈列',main?.scrollTop)">套书陈列</button>
          <hr><small>私人藏书 · 管理可见作品</small>
          <button @click="openCatalogue('藏书卡')">藏书卡与套书</button>
          <button @click="openCatalogue('收藏与清单')">收藏与智能书架</button>
          <button @click="openCatalogue('手动摆放')">手动摆放</button>
          <button @click="openCatalogue('藏书检查')">藏书检查</button>
          <button v-if="pickedList" @click="selectShelf('all')">返回全部漫画架</button>
          <hr>
          <button :disabled="!libraryReady" @click="emit('phone')"><Smartphone/>手机传书</button>
          <button @click="modal='storage'"><HardDrive/>漫画存储</button>
          <button :disabled="shield" @click="togglePrivate"><Shield/>私密漫画架</button>
          <button @click="selectShelf('trash')"><Trash2/>回收站</button><hr>
          <button v-for="key in (['discover','updates','downloads','sources'] as const)" :key="key" @click="switchTab(key)">{{tabs[key]}}</button>
        </template>
      </StudyBar>
      <div v-else class="cm-actions cm-tools cm-library-tools">
        <div class="books-segments" role="group" aria-label="漫画快捷筛选">
          <button v-for="(label,key) in quickShelves" :key="key" :aria-pressed="shelf===key" @click="quickShelf(key)">{{label}}</button>
        </div>
        <button ref="folderToggle" class="cm-nav-toggle" :aria-label="foldersOpen?'收起漫画分类':'展开漫画分类'"
          :title="foldersOpen?'收起漫画分类':'分类、分组、收藏和回收站'" aria-controls="cm-organizer" :aria-expanded="foldersOpen" @click="foldersOpen=!foldersOpen">
          <component :is="foldersOpen?PanelLeftClose:PanelLeftOpen"/><span>分类</span>
        </button>
        <ShelfFilter v-model="filters" v-model:open="filtersOpen" :fields="filterFields" :results="visible.length" comic @clear="clearFilters"/>
        <div class="shelf-sort"><AppSelect :model-value="sort" :options="sorts" label="漫画排序" :disabled="listOrder" :trigger-label="listOrder?'清单顺序':manualOrder?'手动摆放':undefined" @update:model-value="v=>(!canArrange||automaticSort('comic'))&&(sort=v)"/></div>
        <ShelfViewPicker ordinary v-model:view="view" v-model:density="density" :columns="columns" comic/>
      </div>
      <div v-if="chips.length&&!studyImmersive" class="library-refinements">
        <button v-for="o in chips" :key="o.key+o.value" @click="filters[o.key]=filters[o.key].filter(v=>v!==o.value)">
          <span :title="o.label">{{o.label}}</span><X/>
        </button>
        <button @click="clearFilters">清空筛选</button>
      </div>
      </div>
      <ShelfWalk v-if="walk&&unified&&!detail&&!reading" v-model="walk" ref="walkPane" family="comic" :items="visible" :busy="busy" :describe="roomInfo"
        :paused="!!modal||!!privacyTarget||!!batch||!!jacketTargets.length" @close="walk=undefined"
        @frame="(item,ch,p,y,h,r)=>read(item.id,ch,p,y,true,h,r)" @detail="open($event.id,true)" @read="read($event.id,undefined,undefined,undefined,true)"/>
      <ShelfRoom v-else-if="physical&&!detail&&!reading&&(libraryReady||visible.length)" ref="roomPane" :catalogue-order="catalogueOrder" family="comic" :items="visible"
        :picked="organizing?selectedIds:undefined" @check="(event,item)=>toggle(item,event)"
        :initial="roomChoice" :busy="busy" :paused="!!modal||!!privacyTarget||!!batch||!!jacketTargets.length" :describe="roomInfo"
        :cover="coverBook" @frame="(item,ch,p,y,h,r)=>read(item.id,ch,p,y,true,h,r)"
        :filtered="!!pickedList||shelf!=='all'||!!q||!!chips.length" @choose="chooseComic" @detail="open($event.id,true)" @read="read($event.id,undefined,undefined,undefined,true)"
        @clear="selectShelf('all')" @import="showImport()" @more="(_,item)=>open(item.id,true)" @workshop="workshop([$event])"/>
      <div v-else-if="!visible.length" class="cm-empty cm-no-results" role="status">
        <template v-if="!libraryReady"><GalleryVerticalEnd/><LibraryListStatus class="ui" :lists="[comicList]"/></template>
        <template v-else-if="q.trim()||chips.length">
          <Search/><h2>{{q.trim()?'没找到相关漫画':'没有符合筛选条件的漫画'}}</h2>
          <p>{{q.trim()?'试试其他书名、作者或标签。':'试试减少筛选条件。'}}</p>
          <div class="cm-actions">
            <button v-if="shelf!=='all'&&q.trim()" class="primary" @click="searchAll">在全部漫画中搜索</button>
            <button :class="{primary:shelf==='all'||!q.trim()}" @click="resetFilters">{{q.trim()?chips.length?'清空搜索和筛选':'清空搜索':'清空筛选'}}</button>
          </div>
        </template>
        <template v-else-if="shelf==='all'">
          <div class="cm-welcome">
            <h2>从第一部漫画开始</h2>
            <p>拖入图片文件夹、压缩包或 PDF，也可以从漫画源中查找。</p>
            <div class="cm-actions"><button class="primary" :disabled="!libraryReady" @click="showImport()">导入本地漫画</button><button @click="switchTab('discover')">发现漫画</button></div>
          </div>
        </template>
        <template v-else-if="shelf==='new'"><Sparkles/><h2>目前没有新增章节</h2><button @click="switchTab('updates')">前往我的追更</button></template>
        <template v-else>
          <Trash2 v-if="shelf==='trash'"/><Folder v-else/>
          <h2>{{shelf==='trash'?'回收站是空的':'这里还没有漫画'}}</h2>
          <p v-if="shelf==='trash'">移入回收站的漫画可在这里恢复。</p>
          <p v-else-if="shelf.includes(':')">从全部漫画中拖动封面到左侧{{shelf.startsWith('category:')?'分类':'分组'}}，也可以批量整理。</p>
          <p v-else-if="shelf==='favorites'">点封面旁的爱心，收藏喜欢的漫画。</p>
          <button @click="browseShelf('all')">查看全部漫画</button>
        </template>
      </div>
      <div v-else ref="gallery" class="cm-grid" @keydown="moveByKey" @pointerdown="selectFromSpace" :class="{list:view==='rows','cm-featured':solo}" :data-view="view" :style="gridStyle">
        <article v-for="c in visible" :key="c.id" :data-comic="c.id" :data-study-focus="roomChoice===c.id?'':undefined" @focusin="chooseComic(c.id)" :class="{selected:selectedIds.has(c.id),'cm-lead':feature===c}"
          @click="clickRow(c,$event)" :draggable="!c.trashed" @dragstart="drag($event,c)">
          <button class="cm-cover" :aria-pressed="organizing||c.trashed?selectedIds.has(c.id):undefined" :title="c.title"
            :aria-label="(organizing||c.trashed?'选择 ':'阅读 ')+c.title" @click="toggle(c,$event)">
            <img v-if="showOriginal(c)&&coverMode(c,'comic')==='show'" :loading="feature===c?'eager':'lazy'" decoding="async" :draggable="false" :src="cover(c)" @error="failed.add(c.id)" alt=""/>
            <Cover v-else class="cm-fallback" :book="coverBook(c)"/>
            <em v-if="organizing" class="cm-choice"><Check v-if="selectedIds.has(c.id)"/></em>
            <em v-else-if="!c.trashed&&!solo&&coverLabel(c)" :class="{'cm-update':c.new_count,'cm-archived':allWithdrawn(c)}" :title="coverLabel(c)">{{coverLabel(c)}}</em>
          </button>
          <div class="cm-card-info">
            <div class="cm-identity">
              <span v-if="solo" class="cm-kicker">{{allWithdrawn(c)||c.status==='done'?coverLabel(c):c.current_title?'正在阅读':'待读漫画'}}</span>
              <button class="cm-link cm-name" :aria-label="(organizing||c.trashed?'选择 ':'查看详情 ')+c.title"
                :title="c.title+(organizing||c.trashed?'':' · 查看详情')" @click="toggle(c,$event,true)">{{c.title}}</button>
              <small v-if="c.author||c.category||c.group_name" class="cm-byline" :title="byline(c)">{{byline(c)}}</small>
            </div>
            <div v-if="solo" class="cm-feature-info">
              <strong v-if="c.current_title" :title="readingPlace(c)">{{readingPlace(c)}}</strong>
              <span>{{edition(c)}}</span><span v-if="c.new_count" class="cm-fresh">{{coverLabel(c)}}</span>
            </div>
            <div v-if="view==='rows'" class="cm-location">
              <span class="cm-current" :title="c.current_title||sourceLabel(c)">
                <span>{{c.current_title||(allWithdrawn(c)?'章节已撤下':c.status==='done'?'全部看完':c.read_count?'已开始阅读':'尚未开始')}}</span>
                <small v-if="pageLabel(c)">{{pageLabel(c)}}</small>
              </span>
              <small class="cm-extra" :title="extraInfo(c)">{{extraInfo(c)}}</small>
            </div>
            <div v-if="view!=='cover'" class="cm-read-meter">
              <div class="cm-meter-label" :title="[readingPlace(c),edition(c)].filter(Boolean).join(' · ')">
                <small v-if="view==='grid'&&!solo">{{gridProgress(c)}}</small>
                <small v-else-if="allWithdrawn(c)">章节已撤下</small>
                <small v-else><span>已读 </span>{{c.read_count}} / {{c.count}} 话</small>
              </div>
              <progress v-if="!allWithdrawn(c)" :value="c.read_count" :max="Math.max(1,c.count)" :aria-label="c.title+' 的阅读进度'"/>
            </div>
            <div v-if="feature===c&&solo&&organizing" class="cm-actions cm-start">
              <button :aria-pressed="selectedIds.has(c.id)" @click="toggle(c,$event)"><CheckSquare/>{{selectedIds.has(c.id)?'取消勾选':'选择这部漫画'}}</button>
            </div>
            <div v-else-if="feature===c&&!organizing" class="cm-actions cm-start">
              <button v-if="!allWithdrawn(c)" class="primary cm-start-read" @click="toggle(c,$event)"><BookOpen/>{{c.last_read||c.current_title?'继续看':'开始看'}}</button>
              <button class="cm-choose" @click="toggle(c,$event,true)"><List/>选话</button>
            </div>
          </div>
          <button v-if="c.trashed&&!organizing" class="cm-restore" :aria-label="'恢复漫画 '+c.title" @click="change([c.id],{trashed:false})">恢复</button>
          <button v-else-if="!organizing" class="icon cm-heart" :aria-label="(c.favorite?'取消收藏 ':'收藏 ')+c.title"
            :aria-pressed="!!c.favorite" @click="change([c.id],{favorite:!c.favorite})"><Heart :fill="c.favorite?'currentColor':'none'"/></button>
        </article>
      </div>
    </div>
    </div>
    <div v-if="over==='files'" class="cm-drop">松开即可预览漫画</div>
  </div>
  <Teleport v-if="organizing&&tab==='shelf'&&!detail" :disabled="!physical||!roomPane?.batchBar" :to="roomPane?.batchBar||'body'">
  <ShelfBatchBar comic :count="selected.length" :total="visible.length" :busy="busy"
    :trash="shelf==='trash'" :organizing="organizing"
    @all="selectAll" @restore="change(selected,{trashed:false})" @category="organize('category')"
    @group="organize('group_name')" @status="organize('status')" @cover="workshop(picked)"
    @remove="organize('trashed')" @close="reset">
    <template #favorite>
      <button v-if="!picked.length||picked.some(c=>!c.favorite)" :disabled="busy||!picked.length" @click="change(selected,{favorite:true})">收藏</button>
      <button v-if="picked.some(c=>c.favorite)" :disabled="busy" @click="change(selected,{favorite:false})">取消收藏</button>
    </template>
  </ShelfBatchBar>
  </Teleport>
  <ComicBatchDialog v-if="batch" ref="batchDialog" :field="batch.field" :items="batch.items" :busy="busy"
    :folders="batchFolder?lists[batchFolder]:[]" :error="modal?'':error" @create="batchFolder&&newFolder(batchFolder)"
    @close="closeBatch" @save="submitBatch"/>
  <ComicImport v-if="modal==='import'" ref="importer" :items="data" :categories="lists.category" :groups="lists.group_name" @close="closeModal" @finish="imported" @trash="locateTrash"/>
  <FolderEditor v-else-if="modal==='folder'" v-model="form.name" comic :kind="folderLabel"
    :original="form.previous" :hint="'每部漫画只能属于一个'+folderLabel+'。可从全部漫画拖动封面来整理。'"
    :removal="'该'+folderLabel+'下的漫画将移入未'+folderLabel+'，漫画和阅读记录都会保留。'"
    :busy="busy" :error="error" save-label="保存" @close="closeModal" @save="saveFolder"
    @remove="deleteFolder(form.kind,form.previous)"/>
  <dialog v-else-if="modal" ref="dialog" class="cm-dialog" :class="{'cm-import':modal==='storage','cm-edit':modal==='edit'}" aria-labelledby="cm-dialog-title" aria-modal="true" @cancel.prevent="closeModal" @keydown.tab="cycleDialogFocus">
      <header><h2 id="cm-dialog-title">{{modal==='edit'?'编辑漫画':'漫画存储'}}</h2><button class="icon" aria-label="关闭窗口" :disabled="busy||coverBusy" @click="closeModal"><X/></button></header>
      <div class="cm-dialog-body">
        <div v-if="error" ref="editError" role="alert" tabindex="-1" class="cm-error">{{error}}</div>
        <template v-if="modal==='edit'">
          <label v-for="(label,key) in editFields" :key="key" :class="{'cm-wide':key==='title'}"><span>{{label}}
            <small v-if="key==='category'||key==='group_name'">{{fieldLength(form[key])}} / 200
              {{fieldLength(form[key])>200?(form[key]===detail[key]?'保留原名，整理前请先缩短':'已超出上限'):''}}</small></span>
            <input v-model.trim="form[key]" :aria-label="label" :disabled="busy" :list="'cm-'+key"/></label>
          <datalist v-for="t in types" :id="'cm-'+t.key"><option v-for="n in lists[t.key]" :value="n"/></datalist>
          <label>连载状态<AppSelect v-model="form.completed" label="连载状态" :disabled="busy" :options="[{value:null,label:'未标注'},{value:0,label:'连载中'},{value:1,label:'已完结'}]"/></label>
          <p v-if="detail&&savedChoice(coverBook(detail)).locked">单本装帧已锁定。需要更换图片时，请先在封面工坊解锁。</p>
          <label v-else>自定义封面<input type="file" accept="image/png,image/jpeg,image/webp" :disabled="busy||coverBusy" @change="chooseCover"/></label>
          <img v-if="form.custom_cover" class="cm-edit-jacket" :src="'data:image/jpeg;base64,'+form.custom_cover" alt="封面预览"/>
          <small v-if="form.custom_cover&&detail&&coverMode(detail,'comic')!=='show'">预览仅在编辑时显示，保存后仍按隐私设置展示。</small>
          <label class="cm-wide">简介<textarea rows="4" v-model="form.description" :disabled="busy"/></label>
        </template>
        <ComicStorage v-else @refresh="failed.clear();refresh()"/>
      </div>
      <footer><button class="cm-end" :disabled="busy||coverBusy" @click="closeModal">{{modal==='storage'?'关闭':'取消'}}</button><button v-if="modal==='edit'" class="primary" :disabled="busy||coverBusy||overLimit" @click="change([form.id],form)">保存</button></footer>
  </dialog>
  <dialog ref="discardDialog" class="cm-dialog" aria-labelledby="cm-discard-title" @cancel.prevent="resolveEdit(false)" @keydown.tab="cycleDialogFocus">
    <header><h2 id="cm-discard-title">放弃未保存的漫画资料？</h2></header>
    <div class="cm-dialog-body">本次对漫画资料{{form.custom_cover?'和封面':''}}的修改尚未保存。</div>
    <footer><button autofocus class="primary" @click="resolveEdit(false)">继续编辑</button><button @click="resolveEdit(true)">放弃修改</button></footer>
  </dialog>
</section>
</template>
