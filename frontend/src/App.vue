<script setup lang="ts">
import {computed,defineAsyncComponent,nextTick,onMounted,onUnmounted,ref,shallowRef,watch,watchEffect} from 'vue'
import {BookOpen,ShieldCheck,X} from 'lucide-vue-next'
import {ApiError,api,native} from './api'
import {hydrateStudy,useStudyPalette,studyImmersive} from './study'
import {hydrateLabels} from './notebook'
import {hydrateCatalogue,studio,familyOf,type Work} from './catalogue'
import {hydrateDesk} from './desk'
import {freshLibrary} from './preferences_sync'
import {hydrateAppearance} from './appearance'
import {hydrateCoverDesign} from './cover_design'
import {hydratePrivacy,canShow,privacy,privacyVersion,quietReading,shield,toggleShield,inPrivate,curtainOpen} from './privacy'
import {hydrateCenter,loadCenter,type CenterEntry,type DiscoverEntry} from './source_center'
import {clearSessions,resetDiscovery} from './discovery'
import {workbenchApi,requestId} from './workbench'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'
import {recentTime} from './book_shelf'
import {UnsavedWriting,type WritingProject,type WritingReference,type ProjectSummary} from './writing'
import {flushPreferences,hydratePreferencesFromDatabase,pausePreferenceSync,preferenceWarning,syncPreference,
  PrivacyIssue,resetPrivacy} from './preferences_sync'
import RecentPage from './components/RecentPage.vue'
import BlindReading from './components/BlindReading.vue'
import WindowNavigation,{windowTabs,type WindowTab as Tab} from './components/WindowNavigation.vue'
import HomeImport from './components/HomeImport.vue'
import ShelfDrop from './components/ShelfDrop.vue'
import {useWindowPalette} from './window_palette'
import AppTooltip from './components/AppTooltip.vue'
import {activePlatform,clearPlatforms,hydratePlatforms} from './platforms'
import PlatformTabs from './components/PlatformTabs.vue'
import type {SettingsTab} from './components/SettingsPanel.vue'
import LibraryRecovery,{type Recovery} from './components/LibraryRecovery.vue'
import LibraryListStatus from './components/LibraryListStatus.vue'
import {useLibraryList} from './library_list'

const PhoneTransfer=defineAsyncComponent(()=>import('./components/PhoneTransfer.vue'))
const WritingLibrary=defineAsyncComponent(()=>import('./components/WritingLibrary.vue'))
const CatalogueStudio=defineAsyncComponent(()=>import('./components/CatalogueStudio.vue'))
const LibrarySearch=defineAsyncComponent(()=>import('./components/LibrarySearch.vue'))
const SettingsPanel=defineAsyncComponent(()=>import('./components/SettingsPanel.vue'))
const DataPanel=defineAsyncComponent(()=>import('./components/DataPanel.vue'))
const Sources=defineAsyncComponent(()=>import('./components/SourceCenter.vue'))
const Books=defineAsyncComponent(()=>import('./components/BooksWorkspace.vue'))
const Comics=defineAsyncComponent(()=>import('./components/ComicsWorkspace.vue'))
const Editor=defineAsyncComponent(()=>import('./components/WritingStudio.vue'))
const BookAssistant=defineAsyncComponent(()=>import('./components/BookAssistantPanel.vue'))
const ModelSettings=defineAsyncComponent(()=>import('./components/IndependentAssistantSettings.vue'))

type Section='shelf'|'discover'|'platforms'|'updates'|'downloads'|'sources'
type Opening={catalogue?:boolean;frame?:import('./notebook').Frame;position?:import('./book_types').ReadingTarget;detail?:string;locate?:string;imported?:string[];section?:Section;query?:string;importComic?:boolean;trash?:boolean;center?:CenterEntry;discovery?:DiscoverEntry;comic?:boolean}
type Page={applyList?:(id:string)=>void;searchRange?:()=>string[];startImport?:(event:DragEvent)=>void;acceptFiles?:boolean;refresh?:()=>Promise<unknown>;flush:()=>Promise<void>;consumeBack?:()=>boolean;open?:(id:string,position?:import('./book_types').ReadingTarget)=>Promise<void>;requestSourceLeave?:(next:()=>void)=>void;requestExit?:(exit:()=>void)=>void}
const tab=ref<Tab>('recent'),generation=ref(''),root=ref(''),busy=ref(false),notice=ref(''),ready=ref(false)
const reading=ref(false),bookId=ref(''),comicId=ref('')
const section=ref<Section>('shelf'),opening=ref<Opening>({}),entryKey=ref(0)
const lastFamily=ref<'novel'|'comic'>('novel')
const currentTab=computed<Tab>(()=>{
  if((tab.value==='shelf'||tab.value==='comics')&&section.value==='downloads')return 'downloads'
  if(section.value==='discover'||section.value==='platforms')return 'find'
  if(section.value==='updates')return 'find'
  return tab.value
})
const settingBusy=ref(false)
type Destination={where:Tab;entry:Opening}
const trail:Destination[]=[]
function centerPage(center:CenterEntry={}){open('sources','','',{center})}
function discover(discovery:DiscoverEntry){open('find','','',{discovery,section:'discover',query:discovery.query})}
function back(){
  if(activePlatform.value){activePlatform.value=0;return}
  if(view.value?.consumeBack?.())return
  const prior=trail.at(-1)
  if(!prior){open('recent');return}
  open(prior.where,'','',prior.entry,true)
}
function navigate(where:Tab){
  if(where==='find'&&currentTab.value!=='find')discover({family:lastFamily.value})
  else if(where==='downloads')open(where,'','',{comic:tab.value==='comics'})
  else open(where)
}
const searchOpen=ref(false),searchRange=shallowRef<string[]>(),notesOpen=ref(false)
const lastSearch=ref<{query:string;target:'shelf'|'comics';id:string}>()
const homeImport=ref<InstanceType<typeof HomeImport>>()
const homePreview=ref('')
const blindOpen=ref(false)
let savedHomeTop=0,returnControl=''
const projectId=ref(''),chapterId=ref(''),sourceBookId=ref(''),references=ref<WritingReference[]>([]),editing=ref(false)
// 最近与搜索只替换整批只读结果。书架、漫画和编辑器各自维护可编辑的数据。
const localBooks=shallowRef<Book[]>([]),onlineBooks=shallowRef<Book[]>([]),comics=shallowRef<Comic[]>([]),projects=shallowRef<ProjectSummary[]>([])
const workQuery=ref('')
const view=ref<Page>(),assistant=ref<Page&{refreshStatus:()=>Promise<void>}>(),home=ref<HTMLElement>()
const config=ref<{unsaved:boolean;busy:boolean;requestLeave:(next:()=>void)=>void}>()
const modelDialog=ref<HTMLDialogElement>()
const immersive=computed(()=>reading.value||editing.value)
const systemTheme=window.matchMedia('(prefers-color-scheme: dark)')
useWindowPalette(reading)
const studyTheme=useStudyPalette(currentTab,reading)
const phoneOpen=ref(false)
const studioPane=ref<{requestExit:(next:()=>void)=>void}>()
const libraryPane=ref<{requestExit:(next:()=>void)=>void}>()
const receiver=ref<{requestExit:(exit:()=>void)=>void}>()
function finishPhone(books:string[],comics:string[],target?:'shelf'|'comics'){
  phoneOpen.value=false
  if(target==='shelf'&&books.length)open('shelf','','',{imported:books})
  else if(target==='comics'&&comics.length)open('comics','','',{imported:comics})
  else if(tab.value==='recent'&&(books.length||comics.length))loadCollection()
  else if(tab.value==='shelf'&&books.length||tab.value==='comics'&&comics.length)void view.value?.refresh?.()
}
function fromExplorer(event:DragEvent){
  if(tab.value==='recent')homeImport.value?.start(event)
  else if(tab.value==='shelf')view.value?.startImport?.(event)
}
const readTheme=()=>{const v=localStorage.getItem('inkdesk.theme');return v==='system'||v==='dark'||v==='paper'?v:'light'}
function applyTheme(){
  const original=theme.value==='system'?(systemTheme.matches?'dark':'light'):theme.value
  document.documentElement.dataset.theme=studyTheme.value??original
}
const theme=ref<string>(readTheme())
const archive=ref<{busy:boolean}>()
const settings=ref<SettingsTab>('study'),modelOpen=ref(false)
const createDialog=ref<HTMLDialogElement>(),name=ref(''),goal=ref('')
const titleLength=computed(()=>Array.from(name.value.trim()).length)
const goalLength=computed(()=>Array.from(goal.value.trim()).length)
const canCreate=computed(()=>titleLength.value>0&&titleLength.value<=200&&goalLength.value<=2000)
let creation:{generation:string;title:string;goal:string;request_id:string}|undefined
let off:(()=>void)|undefined
watch([theme,studyTheme],applyTheme,{immediate:true,flush:'sync'})
watch(theme,v=>{
  if(v!==readTheme()){
    localStorage.setItem('inkdesk.theme',v)
    syncPreference('inkdesk.theme',v)
  }
})
let blockedWriting:UnsavedWriting|undefined
function writingSaved(id:string){
  if(blockedWriting?.projectId===id&&notice.value===blockedWriting.message)notice.value=''
  blockedWriting=undefined
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;notice.value='';blockedWriting=undefined
  try{await action()}catch(e){
    if(e instanceof UnsavedWriting)blockedWriting=e
    notice.value=e instanceof Error?e.message:String(e)
  }
  finally{busy.value=false}
}
const recovery=ref<Recovery>()
const localList=useLibraryList('本地书',signal=>api<{items:Book[]}>('/books',undefined,signal),
  list=>{localBooks.value=list.items})
const onlineList=useLibraryList('网络书',signal=>api<{items:Book[]}>('/online-books',undefined,signal),
  list=>{onlineBooks.value=list.items.filter(b=>!b.removed)})
const comicList=useLibraryList('漫画',signal=>api<{items:Comic[]}>('/comics',undefined,signal),
  list=>{comics.value=list.items.filter(c=>!c.trashed).sort((a,b)=>(b.last_read||'').localeCompare(a.last_read||'')
    ||b.created_at.localeCompare(a.created_at))})
const workList=useLibraryList('作品',signal=>workbenchApi<ProjectSummary[]>('/writing/projects'+(tab.value==='writing'?'?catalog=true':''),undefined,signal),
  works=>{projects.value=works.sort((a,b)=>b.updated_at.localeCompare(a.updated_at))})
const searchLists=[localList,onlineList,comicList]
const lists=[...searchLists,workList]
const homeBooks=shallowRef<Book[]>([]),homeComics=shallowRef<Comic[]>([])
const searchableBooks=shallowRef<Book[]>([]),searchableComics=shallowRef<Comic[]>([])
// 切页后同步清空派生结果，避免未再访问的 computed 长期保留上次整份书库。
watchEffect(()=>{
  const recent=tab.value==='recent'
  const books=[...localBooks.value,...onlineBooks.value].sort((a,b)=>recentTime(b).localeCompare(recentTime(a))
    ||Number(b.progress>0)-Number(a.progress>0)||b.created_at.localeCompare(a.created_at))
  homeBooks.value=recent||tab.value==='settings'?books.filter(b=>canShow(b,'novel','recent')):[]
  homeComics.value=recent?comics.value.filter(c=>canShow(c,'comic','recent')):[]
  searchableBooks.value=searchOpen.value?books.filter(b=>canShow(b,'novel','search')):[]
  searchableComics.value=searchOpen.value?comics.value.filter(c=>canShow(c,'comic','search')):[]
})
const canImport=computed(()=>localList.state.value==='ready'&&!homeImport.value?.working)
const settled=computed(()=>lists.every(list=>list.state.value!=='loading'))
const incomplete=computed(()=>lists.some(list=>list.state.value==='failed'))
// 初次合并时要等三类藏书都返回或报错，避免主书随请求顺序闪换。单项重试保留现有书桌。
const ranked=ref(false)
watchEffect(()=>{
  if(searchLists.every(list=>list.state.value!=='loading'))ranked.value=true
})
const showRecent=computed(()=>ranked.value&&(homeBooks.value.length||homeComics.value.length||projects.value.length
  ||(settled.value&&localList.state.value==='ready')))
function releaseCollection(keepLocal=false){
  if(!keepLocal){localList.cancel();localBooks.value=[]}
  onlineList.cancel();onlineBooks.value=[]
  comicList.cancel();comics.value=[]
}
function loadCollection(){
  ranked.value=false
  releaseCollection()
  for(const list of searchLists)void list.reload()
}
function load(){
  loadCollection()
  projects.value=[]
  void workList.reload()
}
const studioWorks=computed<Work[]>(()=>studio.value?[
 ...localBooks.value.filter(b=>!b.removed&&canShow(b,'novel','library')),
 ...onlineBooks.value.filter(b=>!b.removed&&canShow(b,'novel','library')),
 ...comics.value.filter(c=>!c.trashed&&canShow(c,'comic','library'))]:[])
watch(studio,(request,prior)=>{
  if(tab.value==='recent'||searchOpen.value)return
  if(request&&!prior)loadCollection()
  if(!request&&prior)releaseCollection(tab.value==='settings')
})
function fromStudio(w:Work,detail=false){
  if(!studioWorks.value.some(row=>row===w)||!canShow(w,familyOf(w),'library'))return
  studio.value=undefined
  const area=familyOf(w)==='novel'?'shelf':'comics'
  if(detail)open(area,'','',{detail:w.id,catalogue:true})
  else open(area,w.id)
}
function showNotebook(){
  showSearch()
  if(searchOpen.value)notesOpen.value=true
}
function showSearch(){
  if(!ready.value||busy.value||archive.value?.busy||homeImport.value?.working||immersive.value||document.querySelector('dialog[open],[aria-modal=true]'))return
  searchRange.value=view.value?.searchRange?.()
  if(tab.value!=='recent')loadCollection()
  searchOpen.value=true
}
watch(searchOpen,open=>{
  if(!open){notesOpen.value=false;searchRange.value=undefined}
  if(!open&&tab.value!=='recent')releaseCollection(tab.value==='settings')
})
function clearSearch(){
  searchOpen.value=false
  searchRange.value=undefined
  notesOpen.value=false
  lastSearch.value=undefined
}
function selectResult(where:'shelf'|'comics',id:string,query:string,position?:import('./book_types').ReadingTarget,frame?:Opening['frame']){
  if(!(where==='shelf'?searchableBooks.value:searchableComics.value).some(w=>w.id===id))return
  searchOpen.value=false
  lastSearch.value=quietReading.value?undefined:{query,target:where,id}
  // 在本书架内查书沿用当前分组和浏览位置，跨工作区仍走完整的离开保护。
  const read=where===currentTab.value&&!activePlatform.value&&view.value?.open
  if(read&&!frame)void run(async()=>{await flush();await read(id,position)})
  else open(where,id,'',{position,frame})
}
watch(settled,async loaded=>{
  if(!loaded||tab.value!=='recent'||(!savedHomeTop&&!returnControl))return
  await nextTick()
  const root=home.value
  if(!root)return
  root.scrollTop=savedHomeTop
  if(returnControl){
    const button=Array.from(root.querySelectorAll<HTMLButtonElement>('[data-inspect]')).find(b=>b.dataset.inspect===returnControl)
    button?.focus({preventScroll:true})
    button?.scrollIntoView({block:'nearest',inline:'nearest'})
  }
  returnControl=''
  savedHomeTop=0
},{flush:'post'})
let restoreNotice='',unconfirmedGeneration=''
const privacyIssue=ref<PrivacyIssue>(),confirmReset=ref(false)
async function resetAndReload(){
  if(!privacyIssue.value||!confirmReset.value)return
  confirmReset.value=false
  await resetPrivacy(generation.value,privacyIssue.value)
  await initialize()
  if(ready.value)notice.value+='已重设隐私偏好，仅本地阅读已开启。'
}
async function initialize(){
  ready.value=false
  privacyIssue.value=undefined;confirmReset.value=false
  privacy.value={...privacy.value,localOnly:true,showAdult:false}
  clearSearch()
  savedHomeTop=0;returnControl=''
  pausePreferenceSync()
  for(const list of lists)list.cancel()
  recovery.value=undefined
  const info=await api('/bootstrap')
  if(typeof info?.data_root!=='string'||!/^(?:[a-z]:[\\/]|\\\\[^\\]+\\[^\\]+|\/)/i.test(info.data_root)||
    (root.value&&root.value!==info.data_root))
    throw new Error('无法核实当前书库目录，请关闭后重新打开。')
  if(info.generation===null&&Array.isArray(info.recovery?.candidates)){
    recovery.value=info.recovery
    return
  }
  if(typeof info.generation!=='string'||!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(info.generation))
    throw new Error('无法核实当前书库，请重新加载。')
  const switched=!!restoreNotice&&unconfirmedGeneration!==info.generation
  if(generation.value&&generation.value!==info.generation){
    quietReading.value=false
    // 暂存输入只在原资料库中复用，避免旧库的作品、预览和引用出现在另一书库。
    name.value=goal.value=workQuery.value=projectId.value=chapterId.value=sourceBookId.value=''
    homePreview.value=bookId.value=comicId.value=''
    references.value=[];creation=undefined;opening.value={}
  }
  if(switched)await clearPlatforms()
  root.value=info.data_root;generation.value=info.generation
  let warning=''
  try{warning=await hydratePreferencesFromDatabase(info.generation,switched)}
  catch(e){
    if(e instanceof PrivacyIssue){privacyIssue.value=e;return}
    const reason=e instanceof Error?e.message:String(e)
    throw new Error((switched?'数据已切换，请重新加载书架偏好。':'无法读取书架偏好。')+reason)
  }
  trail.length=0;lastFamily.value='novel';section.value='shelf'
  theme.value=readTheme()
  hydrateAppearance()
  hydrateStudy(freshLibrary)
  hydratePrivacy()
  hydrateDesk()
  hydrateCatalogue()
  hydrateLabels()
  hydrateCoverDesign()
  hydratePlatforms()
  hydrateCenter()
  resetDiscovery()
  await loadCenter()
  await api('/preferences/confirm',{generation:info.generation,localOnly:privacy.value.localOnly})
  load()
  if(restoreNotice){
    tab.value='recent'
    notice.value=switched?restoreNotice:'未检测到书库切换。原书库仍在使用，请核对后再恢复。'
    restoreNotice=unconfirmedGeneration=''
  }
  if(warning)notice.value+=warning
  ready.value=true
  void checkFeeds()
}
let feedTimer:number|undefined,feedRun=0
async function checkFeeds(){
  clearTimeout(feedTimer)
  const current=++feedRun,saved=generation.value
  try{
    if(!ready.value||privacy.value.localOnly)return
    const list=await api<{id:string;due:boolean}[]>('/source-feeds')
    for(const item of list){
      if(current!==feedRun||!ready.value||saved!==generation.value||privacy.value.localOnly)return
      if(item.due)await api('/source-feeds/check',{generation:saved,id:item.id}).catch(()=>{})
    }
  }catch{ /* 订阅状态由来源中心展示，不阻断本地书库。 */ }
  finally{if(current===feedRun)feedTimer=window.setTimeout(()=>void checkFeeds(),30*60*1000)}
}
watch(privacyVersion,()=>{
  studio.value=undefined
  if(ready.value)void api('/books/index/control',{generation:generation.value,action:'clear'}).catch(()=>{})
  blindOpen.value=false
  clearSessions()
  clearSearch()
  homePreview.value=''
})
async function flush(){
  if(settingBusy.value)throw Error('正在保存偏好，请稍后再离开。')
  if(homeImport.value?.working)throw new Error('请先结束文件选择、扫描或导入。')
  if(config.value?.unsaved||config.value?.busy)throw new Error('请先保存或取消模型设置。')
  await assistant.value?.flush()
  await view.value?.flush()
}
// 普通换页可后台同步，备份和切库前必须确认最后一次修改已写入当前书库。
async function flushBeforeArchive(){
  await flush()
  try{await flushPreferences()}
  catch{throw new Error('偏好尚未同步到书库，请重试。同步成功前不会创建备份或切换书库。')}
}
function retryPreferences(){void flushPreferences().catch(()=>{})}
const closePreferenceDialog=ref<HTMLDialogElement>()
function leaveWithLocalPreferences(){
  closePreferenceDialog.value?.close()
  void run(()=>close(true))
}
async function go(where:Tab,id='',chapter='',refs:WritingReference[]=[],source='',entry:Opening={},returning=false){
  await flush()
  if(returning)trail.pop()
  else if(!immersive.value){
    const prior={section:section.value,comic:tab.value==='comics',center:opening.value.center}
    trail.push({where:tab.value,entry:prior})
    if(trail.length>24)trail.shift()
  }
  inPrivate.value=false
  retryPreferences()
  if(home.value)savedHomeTop=home.value.scrollTop
  blindOpen.value=false
  studio.value=undefined
  if(id&&(where==='shelf'||where==='comics'))homePreview.value=''
  for(const list of lists)list.cancel()
  const family=entry.discovery?.family||(entry.comic?'comic':where==='find'?lastFamily.value:'novel')
  section.value=entry.section||(where==='find'?'discover':where==='downloads'?'downloads':'shelf')
  if(section.value==='discover')lastFamily.value=where==='comics'?'comic':family
  opening.value={...entry,section:section.value}
  entryKey.value++
  if(where==='find'||where==='downloads')where=family==='comic'?'comics':'shelf'
  activePlatform.value=0
  editing.value=false;reading.value=false
  bookId.value=where==='shelf'?id:''
  comicId.value=where==='comics'?id:''
  sourceBookId.value=source
  references.value=refs
  if(where!=='writing')workQuery.value=''
  if(where==='writing'){
    if(id||source)projectId.value=id
    chapterId.value=chapter
    editing.value=!!(id||source)
  }
  const keepLocal=where==='settings'&&tab.value==='recent'&&localList.state.value==='ready'
  tab.value=where
  if(where==='recent')load()
  else{
    projects.value=[]
    releaseCollection(keepLocal)
    if(where==='settings'&&!keepLocal)void localList.reload()
    if(where==='writing'&&!editing.value)void workList.reload()
  }
  await nextTick()
  if(home.value&&!savedHomeTop)home.value.scrollTop=0
}
function leaveSettings(next:()=>void){
  if(config.value)config.value.requestLeave(next)
  else next()
}
async function leaveSource(next:()=>void){
  // 离开确认属于本地工作区。先收起覆盖在它上面的原生官网窗口。
  if(activePlatform.value){
    activePlatform.value=0
    await nextTick()
  }
  if(view.value?.requestSourceLeave)view.value.requestSourceLeave(next)
  else next()
}
function open(where:Tab,id='',chapter='',entry:Opening={},returning=false){
  if(!ready.value||archive.value?.busy||busy.value||homeImport.value?.working)return
  if(where===currentTab.value&&!id&&!Object.keys(entry).length&&!immersive.value&&!returning){
    if(activePlatform.value)activePlatform.value=0
    else if(where==='recent')home.value?.scrollTo(0,0)
    return
  }
  leaveSettings(()=>void leaveSource(()=>void run(()=>go(where,id,chapter,[],'',entry,returning))))
}
function inspect(kind:'shelf'|'comics',id:string){open(kind,'','',{detail:id})}
function returnFromPreview(){
  const id=opening.value.detail
  if(!id)return
  returnControl=(tab.value==='comics'?'comic-':'book-')+id
  open('recent')
}
function switchSettings(section:SettingsTab){
  if(settings.value!==section)leaveSettings(()=>{settings.value=section})
}
function showModels(){
  notice.value='';modelOpen.value=true
  modelDialog.value?.showModal()
}
function closeModels(){
  leaveSettings(()=>{
    modelDialog.value?.close()
    modelOpen.value=false
    void assistant.value?.refreshStatus()
  })
}
function afterRestore(message:string,uncertain=false){
  unconfirmedGeneration=uncertain?generation.value:''
  pausePreferenceSync()
  ready.value=false
  restoreNotice=message
  void run(initialize)
}
function showCreation(){
  notice.value=''
  createDialog.value?.showModal()
}
function submitCreation(event:KeyboardEvent){
  if(event.isComposing||event.repeat)return
  event.preventDefault()
  if(canCreate.value&&!busy.value)void run(newProject)
}
function cancelCreation(){
  if(busy.value)return
  createDialog.value?.close()
  notice.value=''
}
async function newProject(){
  if(!canCreate.value)return
  const title=name.value.trim(),idea=goal.value.trim()
  // 保存成功但响应中断时，同一份输入再次提交仍是同一次创建。
  if(!creation||creation.generation!==generation.value||creation.title!==title||creation.goal!==idea){
    creation={generation:generation.value,request_id:requestId(),title,goal:idea}
  }
  let project:WritingProject
  try{
    project=await workbenchApi<WritingProject>('/writing/projects',creation)
  }catch(e){
    if(e instanceof ApiError&&!e.responseComplete){
      throw new Error('暂时无法确认作品是否创建成功。输入已保留，可以在此窗口用原内容重试。')
    }
    throw e
  }
  creation=undefined
  createDialog.value?.close()
  name.value='';goal.value='';workQuery.value=''
  await go('writing',project.id)
}
async function close(skipPreferences=false){
  if(archive.value?.busy)throw new Error('数据操作正在进行，请稍后再关闭。')
  await flush()
  if(createDialog.value?.open&&(name.value||goal.value))throw new Error('新作品还没保存。请先创建作品或取消。')
  if(!skipPreferences){
    try{await flushPreferences()}catch{
      if(!closePreferenceDialog.value?.open)closePreferenceDialog.value?.showModal()
      return
    }
  }
  await clearPlatforms()
  await api('/shutdown',{}).catch(async e=>{if(await api('/health').catch(()=>null))throw e})
  await native('finish_exit')
}
function closeEditor(id?:string){
  projectId.value=id||''
  open(sourceBookId.value?'shelf':'writing',sourceBookId.value)
}
function requestExit(){
  if(busy.value)return
  if(phoneOpen.value){receiver.value?.requestExit(requestExit);return}
  if(searchOpen.value){
    libraryPane.value?.requestExit(()=>{clearSearch();requestExit()})
    return
  }
  if(studio.value){
    studioPane.value?.requestExit(()=>{studio.value=undefined;requestExit()})
    return
  }
  leaveSettings(()=>void leaveSource(()=>{
    const exit=()=>void run(close)
    if(view.value?.requestExit)view.value.requestExit(exit)
    else exit()
  }))
}
async function readyDesktop(){
  if(window.__TAURI__){
    off=await window.__TAURI__.event.listen('inkdesk-close',requestExit)
    await native('mark_ready')
  }
}
const curtain=ref<HTMLDialogElement>()
function privacyShortcut(e:KeyboardEvent){
  if(!e.ctrlKey||!e.shiftKey||e.altKey||e.metaKey||e.key.toLowerCase()!=='h')return
  e.preventDefault()
  e.stopImmediatePropagation()
  if(e.repeat||!ready.value)return
  if(curtain.value?.open){curtain.value.close();return}
  void clearPlatforms()
  // 沉浸模式或弹窗里不切页面、不卸载草稿。最上层实色遮挡，解除后仍是原来的阅读位置。
  if(immersive.value||document.querySelector('dialog[open],[aria-modal=true]')){
    curtain.value?.showModal()
    curtainOpen.value=!!curtain.value?.open
    return
  }
  toggleShield()
  if(shield.value&&currentTab.value!=='settings')open('recent','','',{section:'shelf'})
}
function shortcut(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||immersive.value||document.querySelector('dialog[open],[aria-modal=true]'))return
  if(e.altKey&&e.key==='ArrowLeft'&&!e.ctrlKey&&!e.shiftKey&&!(e.target as HTMLElement)?.closest?.('input,textarea,select,[contenteditable=true]')){
    e.preventDefault();back();return
  }
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||immersive.value||!e.ctrlKey||e.altKey||e.shiftKey||e.metaKey)return
  if(document.querySelector('dialog[open],[aria-modal=true]'))return
  const target=e.target
  if(target instanceof HTMLElement&&(target.isContentEditable||target.closest('input,textarea,select,[role="textbox"],[role="combobox"]:not([aria-expanded="false"]),[role="listbox"]')))return
  if(e.key.toLowerCase()==='k'){e.preventDefault();showSearch();return}
  const page=windowTabs[Number(e.key)-1]
  if(page){e.preventDefault();navigate(page.id)}
}
onMounted(async()=>{
  window.addEventListener('keydown',privacyShortcut,true)
  window.addEventListener('keydown',shortcut)
  systemTheme.addEventListener('change',applyTheme)
  await run(initialize)
  try{await readyDesktop()}catch(e){notice.value=String(e)}
})
onUnmounted(()=>{
  off?.()
  window.removeEventListener('keydown',privacyShortcut,true)
  window.removeEventListener('keydown',shortcut)
  systemTheme.removeEventListener('change',applyTheme)
  feedRun++;clearTimeout(feedTimer)
})
</script>

<template>
  <AppTooltip/>
  <dialog ref="curtain" class="ui privacy-curtain" aria-label="内容已隐藏" @close="curtainOpen=!!curtain?.open" @cancel.prevent @keydown.stop>
    <section>
      <ShieldCheck aria-hidden="true"/>
      <h2 tabindex="-1" autofocus>内容已隐藏</h2>
      <p>按 Ctrl + Shift + H 回到刚才的位置</p>
      <button @click="curtain?.close()">继续使用</button>
    </section>
  </dialog>
  <div class="frame ink-window" :class="{'at-desk':currentTab==='recent'}" data-edition="folio-5217">
    <WindowNavigation v-show="!immersive&&!studyImmersive&&tab!=='settings'" :active="currentTab" :disabled="!ready||busy||!!archive?.busy||!!homeImport?.working"
      @navigate="navigate" @search="showSearch"/>
    <div class="content">
      <PlatformTabs :return-label="section==='shelf'?'书架':'返回发现'" :visible="ready&&!searchOpen&&!immersive&&(tab==='shelf'||tab==='comics'||tab==='sources')" :comic="tab==='comics'"/>
      <LibraryRecovery v-if="recovery" :recovery="recovery" :busy="busy" @retry="run(initialize)" @close="requestExit"/>
      <section v-else-if="privacyIssue" class="ui panel privacy-block" aria-labelledby="privacy-block-title">
        <div>
          <ShieldCheck aria-hidden="true"/>
          <h2 id="privacy-block-title">{{privacyIssue.message}}</h2>
          <p role="alert">已暂停联网并隐藏书库内容和封面。<br>原记录仍在，修复后可重新加载。</p>
          <template v-if="confirmReset">
            <p>重设会保留原记录并开启仅本地阅读。原先单独隐藏的书名、作品和封面可能重新显示，请先确认周围环境安全。</p>
            <footer>
              <button :disabled="busy" @click="confirmReset=false">取消</button>
              <button :disabled="busy" @click="run(resetAndReload)">确认重设</button>
            </footer>
          </template>
          <footer v-else>
            <button :disabled="busy" @click="confirmReset=true">重设隐私偏好</button>
            <button class="primary" :disabled="busy" @click="run(initialize)">重新加载</button>
          </footer>
        </div>
      </section>
      <div v-else-if="!ready&&busy" class="opening-shelf" aria-hidden="true"/>
      <div v-else-if="!ready" class="ui panel"><div class="blank"><BookOpen/><h2>无法打开书库</h2><p>无法核实隐私偏好，已暂停联网并隐藏书库内容。</p><button @click="run(initialize)">重新加载</button></div></div>
      <main v-else-if="tab==='recent'" ref="home" class="ui panel ink-home">
        <LibraryListStatus :lists="lists"/>
        <RecentPage v-if="showRecent"
          v-model:preview-key="homePreview" :incomplete="incomplete||!settled" :books="homeBooks" :comics="homeComics" :projects="projects"
          :generation="generation" @phone="phoneOpen=true" @blind="blindOpen=true" @notebook="showNotebook" @jump="(id,position)=>open('shelf',id,'',{position})" @frame="(id,frame)=>open('comics',id,'',{frame})"
          :can-import="canImport" @open="open" @inspect="inspect" @import-comic="open('comics','','',{importComic:true})"
          @create="showCreation" @sources="centerPage()" @import="homeImport?.start($event)"/>
      </main>
      <Sources v-else-if="tab==='sources'" v-show="!activePlatform" ref="view" :generation="generation" :entry="opening.center" @back="back" @discover="discover" @settings="switchSettings('content');open('settings')"/>
      <div class="tools-page" v-show="!activePlatform" v-else-if="tab==='shelf'">
        <Books :key="entryKey" ref="view" @phone="phoneOpen=true" @comics="open('comics','','',{imported:$event})" :initial-trash="opening.trash" :initial-discovery="opening.discovery"
          @sources="centerPage" @discover="discover" @back="back" @downloads="(comic:boolean)=>open('downloads','','',{comic})" @updates="(comic:boolean)=>open(comic?'comics':'shelf','','',{comic,section:'updates'})"
          :generation="generation" :initial-book-id="bookId" :initial-source-page="opening.position?.page"
          :initial-source-offset="opening.position?.offset" :initial-mark="opening.position?.mark" :initial-chapter-id="opening.position?.chapterId" :initial-mode="opening.position?.mode" :initial-section="opening.section"
          @close-preview="returnFromPreview" :initial-query="opening.query" :initial-detail-id="opening.detail" :from-catalogue="opening.catalogue" :initial-imported-ids="opening.imported" :initial-locate-id="opening.locate"
          :assistant-before-close="async()=>{await assistant?.flush()}" @section-change="section=$event" @view-change="reading=$event">
          <template #assistant="{book,chapter:pos,page,offset,selection,clearSelection,jump,close:hide,initialIntent,refreshNotes}">
            <BookAssistant v-if="book" ref="assistant" :generation="generation" bank-id="" :book="book" :chapter="pos" :page="page" :position-offset="offset" :selection="selection" :clear-selection="clearSelection" :jump="jump" :close="hide" :initial-intent="initialIntent" @note-saved="refreshNotes" @profile-changed="value=>Object.assign(book,value)" @model-settings="showModels" @writing="refs=>run(()=>go('writing','','',refs,book.id))"/>
          </template>
        </Books>
      </div>
      <div class="tools-page" v-show="!activePlatform" v-else-if="tab==='comics'">
        <Comics :generation="generation" :key="entryKey" :initial-imported-ids="opening.imported" @phone="phoneOpen=true" :initial-trash="opening.trash" :initial-discovery="opening.discovery"
          :initial-section="opening.section" @section-change="section=$event"
          @sources="centerPage" @discover="discover" @back="back" @downloads="(comic:boolean)=>open('downloads','','',{comic})" @updates="(comic:boolean)=>open(comic?'comics':'shelf','','',{comic,section:'updates'})"  :initial-detail-id="opening.detail" :from-catalogue="opening.catalogue" @close-preview="returnFromPreview" :initial-import="opening.importComic" :initial-sources="opening.section==='sources'" ref="view" :initial-comic-id="comicId" :initial-frame="opening.frame" @view-change="reading=$event"/>
      </div>
      <div v-else-if="editing" class="tools-page">
        <Editor ref="view" :generation="generation" :initial-project-id="projectId" :initial-chapter-id="chapterId" :source-book-id="sourceBookId" :source-references="references" @references-consumed="references=[]" @saved="writingSaved" @close="closeEditor"/>
      </div>
      <main v-else-if="tab==='writing'&&workList.state.value!=='ready'" class="ui panel">
        <h1>写作</h1>
        <LibraryListStatus :lists="[workList]"/>
      </main>
      <WritingLibrary v-else-if="tab==='writing'" v-model:query="workQuery" v-model:project-id="projectId"
        :projects="projects" :generation="generation" @create="showCreation" @open="(id,chapter)=>open('writing',id,chapter)"/>
      <SettingsPanel v-else @back="back" :books="homeBooks" :generation="generation" :section="settings" :busy="!!(busy||archive?.busy||config?.busy)" v-model:theme="theme"
        @change="switchSettings" @busy="settingBusy=$event" @sources="centerPage" @trash="kind=>open(kind==='novel'?'shelf':'comics','','',{trash:true})">
        <template #data>
          <DataPanel ref="archive" :generation="generation" :root="root" :flush="flushBeforeArchive" @restored="afterRestore"/>
        </template>
        <template #models><ModelSettings ref="config" :generation="generation"/></template>
      </SettingsPanel>
    </div>
  </div>
  <ShelfDrop v-if="ready&&(currentTab==='recent'||currentTab==='shelf')" :where="tab"
    :enabled="!busy&&!phoneOpen&&!searchOpen&&!activePlatform&&!immersive&&(tab==='recent'?canImport:!!view?.acceptFiles)"
    @books="fromExplorer"/>
  <PhoneTransfer v-if="ready&&phoneOpen" ref="receiver" :generation="generation" @close="finishPhone"/>
  <BlindReading v-if="ready&&tab==='recent'&&blindOpen" :books="homeBooks" @close="blindOpen=false"
    @read="(id,position)=>open('shelf',id,'',{position})" @import="homeImport?.start('file')"/>
  <HomeImport v-if="ready&&tab==='recent'" @comics="open('comics','','',{imported:$event})" :key="generation" ref="homeImport" :generation="generation"
    @error="notice=$event" @changed="localList.reload()" @comic-change="comicList.reload()" @read="open('shelf',$event)"
    @locate="open('shelf','','',{locate:$event})" @imported="open('shelf','','',{imported:$event})"/>
  <CatalogueStudio ref="studioPane" v-if="studio&&ready" :request="studio" :works="studioWorks" :generation="generation" :lists="searchLists"
    @close="studio=undefined" @visit="fromStudio" @apply="id=>{view?.applyList?.(id);studio=undefined}"/>
  <LibrarySearch ref="libraryPane" v-if="searchOpen" :generation="generation" :range="searchRange" :notebook="notesOpen" :lists="searchLists" :books="searchableBooks" :comics="searchableComics" :initial="lastSearch"
    @close="clearSearch" @open="selectResult" @discover="(query,family)=>{clearSearch();discover({family,query,submit:false})}"/>
  <dialog ref="createDialog" class="ui new-work create-manuscript" aria-labelledby="create-heading" @cancel.prevent="cancelCreation">
    <form class="sheet" @submit.prevent="run(newProject)" @keydown.ctrl.enter.exact="submitCreation">
      <div class="sheet-top">
        <h2 id="create-heading">新建作品</h2>
        <button type="button" class="compact" aria-label="关闭" :disabled="busy" @click="cancelCreation"><X/></button>
      </div>
      <div class="sheet-body">
        <label>
          <span>作品名称 <small :class="{'error-text':titleLength>200}">{{titleLength}} / 200</small></span>
          <input v-model="name" aria-label="作品名称" :aria-invalid="titleLength>200" :disabled="busy" required autofocus placeholder="书名">
        </label>
        <label>
          <span>创作想法 <em>选填</em><small :class="{'error-text':goalLength>2000}">{{goalLength}} / 2,000</small></span>
          <textarea v-model="goal" aria-label="创作想法" :aria-invalid="goalLength>2000" :disabled="busy" rows="4" placeholder="写下故事梗概、角色，或脑海里的第一个场景"></textarea>
        </label>
        <p v-if="titleLength>200||goalLength>2000" class="error-text" role="alert">{{titleLength>200?'作品名称最多 200 字。':'创作想法最多 2,000 字。'}}请缩短后再创建。</p>
        <p v-else-if="notice" class="error-text" role="alert">{{notice}}</p>
        <p v-else class="creation-help">取消后可在当前书库接着填写。退出程序或切换书库会清空输入。</p>
      </div>
      <div class="sheet-actions">
        <button type="button" :disabled="busy" @click="cancelCreation">取消</button>
        <button :disabled="!canCreate||busy" class="primary" aria-keyshortcuts="Control+Enter" title="创建作品　Ctrl + Enter">{{busy?'正在创建…':'创建作品'}}</button>
      </div>
    </form>
  </dialog>
  <dialog class="ui model-window" ref="modelDialog" aria-labelledby="model-heading" :aria-modal="modelOpen||undefined"
    @cancel.prevent="closeModels" @keydown.stop>
    <section class="sheet">
      <header class="sheet-top">
        <h2 id="model-heading">阅读与写作助手</h2>
        <button class="compact" :disabled="config?.busy" aria-label="关闭助手设置" autofocus @click="closeModels"><X/></button>
      </header>
      <div class="sheet-body">
        <p v-if="notice" class="model-notice" role="alert">{{notice}}</p>
        <ModelSettings v-if="modelOpen" ref="config" :generation="generation"/>
      </div>
    </section>
  </dialog>
  <dialog ref="closePreferenceDialog" class="ui" aria-label="偏好尚未同步">
    <section class="sheet">
      <header class="sheet-top"><h2>偏好尚未同步</h2></header>
      <p class="sheet-body">{{preferenceWarning}}仍要退出吗？</p>
      <footer class="sheet-actions">
        <button autofocus @click="closePreferenceDialog?.close()">继续使用</button>
        <button @click="closePreferenceDialog?.close();requestExit()">重试并退出</button>
        <button @click="leaveWithLocalPreferences">仍然退出</button>
      </footer>
    </section>
  </dialog>
  <div class="ui toastline" role="status" v-if="preferenceWarning&&!notice&&!createDialog?.open&&!modelOpen&&!immersive">
    {{preferenceWarning}}<button @click="retryPreferences">重试同步</button>
  </div>
  <div class="ui toastline" role="alert" v-if="notice&&!createDialog?.open&&!modelOpen">{{notice}}<button class="compact" aria-label="关闭提示" @click="notice=''"><X/></button></div>
</template>

<style>
.privacy-block{display:grid;place-items:center;overflow:auto;padding:28px}
.privacy-block>div{display:grid;justify-items:center;gap:16px;text-align:center;max-width:420px}
.ui.privacy-block>div>svg{height:38px;width:38px;stroke-width:1.5;color:var(--ui-accent)}
.ui.privacy-block h2{font:600 24px/1.45 var(--ink-serif)}
.privacy-block p{color:var(--ui-muted);font-size:14px;line-height:1.85}
.privacy-block footer{display:flex;gap:12px;justify-content:center;flex-wrap:wrap;margin-top:6px}
dialog.privacy-curtain[open]{
  inset:0;width:100vw;height:100vh;max-width:none;max-height:none;
  margin:0;padding:0;border:0;border-radius:0;box-shadow:none;animation:none;transition:none;
  background:var(--ui-page,#faf9f5);color:var(--ui-ink,#222d29);display:grid;place-items:center;text-align:center
}
dialog.privacy-curtain::backdrop{background:#1c2723;animation:none;transition:none}
.privacy-curtain section{display:grid;justify-items:center;gap:16px}
.privacy-curtain section>svg{width:36px;height:36px;stroke-width:1.5;color:var(--ui-accent)}
.privacy-curtain h2{font:600 24px/1.45 var(--ink-serif)}
.privacy-curtain p{color:var(--ui-muted);font-size:14px}
body:has(.privacy-curtain[open]) #app>:not(.privacy-curtain),
body:has(.privacy-curtain[open]) #app>:not(.privacy-curtain) *,
body:has(.privacy-curtain[open]) dialog[open]:not(.privacy-curtain){visibility:hidden!important}
</style>
