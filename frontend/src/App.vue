<script setup lang="ts">
import {computed,defineAsyncComponent,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {BookOpen,X} from 'lucide-vue-next'
import {ApiError,api,native} from './api'
import {workbenchApi,requestId} from './workbench'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'
import {recentTime} from './book_shelf'
import {UnsavedWriting,type WritingProject,type WritingReference,type ProjectSummary} from './writing'
import {flushPreferences,hydratePreferencesFromDatabase,pausePreferenceSync,preferenceWarning,syncPreference} from './preferences_sync'
import WritingLibrary from './components/WritingLibrary.vue'
import RecentPage from './components/RecentPage.vue'
import WindowNavigation,{windowTabs,type WindowTab as Tab} from './components/WindowNavigation.vue'
import LibrarySearch from './components/LibrarySearch.vue'
import HomeImport from './components/HomeImport.vue'
import AppTooltip from './components/AppTooltip.vue'
import {activePlatform,clearPlatforms,hydratePlatforms} from './platforms'
import PlatformTabs from './components/PlatformTabs.vue'
import DataPanel from './components/DataPanel.vue'
import SettingsPanel,{type SettingsTab} from './components/SettingsPanel.vue'
import LibraryRecovery,{type Recovery} from './components/LibraryRecovery.vue'
import LibraryListStatus from './components/LibraryListStatus.vue'
import {useLibraryList} from './library_list'

const Books=defineAsyncComponent(()=>import('./components/BooksWorkspace.vue'))
const Comics=defineAsyncComponent(()=>import('./components/ComicsWorkspace.vue'))
const Editor=defineAsyncComponent(()=>import('./components/WritingStudio.vue'))
const BookAssistant=defineAsyncComponent(()=>import('./components/BookAssistantPanel.vue'))
const ModelSettings=defineAsyncComponent(()=>import('./components/IndependentAssistantSettings.vue'))

type Section='shelf'|'discover'|'platforms'|'updates'|'downloads'|'sources'
type Opening={detail?:string;locate?:string;imported?:string[];section?:Section;query?:string;importComic?:boolean}
type Page={flush:()=>Promise<void>;open?:(id:string)=>Promise<void>;requestSourceLeave?:(next:()=>void)=>void;requestExit?:(exit:()=>void)=>void}
const tab=ref<Tab>('recent'),generation=ref(''),root=ref(''),busy=ref(false),notice=ref(''),ready=ref(false)
const reading=ref(false),bookId=ref(''),comicId=ref('')
const section=ref<Section>('shelf'),opening=ref<Opening>({}),entryKey=ref(0)
const currentTab=computed(()=>tab.value==='shelf'&&section.value!=='shelf'?'find':tab.value)
const searchOpen=ref(false)
const lastSearch=ref<{query:string;target:'shelf'|'comics';id:string}>()
const homeImport=ref<InstanceType<typeof HomeImport>>()
const homePreview=ref('')
let savedHomeTop=0,returnControl=''
const projectId=ref(''),chapterId=ref(''),sourceBookId=ref(''),references=ref<WritingReference[]>([]),editing=ref(false)
const localBooks=ref<Book[]>([]),onlineBooks=ref<Book[]>([]),comics=ref<Comic[]>([]),projects=ref<ProjectSummary[]>([])
const workQuery=ref('')
const view=ref<Page>(),assistant=ref<Page&{refreshStatus:()=>Promise<void>}>(),home=ref<HTMLElement>()
const config=ref<{unsaved:boolean;busy:boolean;requestLeave:(next:()=>void)=>void}>()
const modelDialog=ref<HTMLDialogElement>()
const immersive=computed(()=>reading.value||editing.value)
const readTheme=()=>localStorage.getItem('inkdesk.theme')==='dark'?'dark':'light'
const theme=ref<string>(readTheme())
const archive=ref<{busy:boolean}>()
const settings=ref<SettingsTab>('appearance'),modelOpen=ref(false)
const createDialog=ref<HTMLDialogElement>(),name=ref(''),goal=ref('')
const titleLength=computed(()=>Array.from(name.value.trim()).length)
const goalLength=computed(()=>Array.from(goal.value.trim()).length)
const canCreate=computed(()=>titleLength.value>0&&titleLength.value<=200&&goalLength.value<=2000)
let creation:{generation:string;title:string;goal:string;request_id:string}|undefined
let off:(()=>void)|undefined
watch(theme,v=>{
  document.documentElement.dataset.theme=v
  if(v!==readTheme()){
    localStorage.setItem('inkdesk.theme',v)
    syncPreference('inkdesk.theme',v)
  }
},{immediate:true})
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
  list=>{localBooks.value=[...list.items]})
const onlineList=useLibraryList('网络书',signal=>api<{items:Book[]}>('/online-books',undefined,signal),
  list=>{onlineBooks.value=list.items.filter(b=>!b.removed)})
const comicList=useLibraryList('漫画',signal=>api<{items:Comic[]}>('/comics',undefined,signal),
  list=>{comics.value=list.items.filter(c=>!c.trashed).sort((a,b)=>(b.last_read||'').localeCompare(a.last_read||'')
    ||b.created_at.localeCompare(a.created_at))})
const workList=useLibraryList('作品',signal=>workbenchApi<ProjectSummary[]>('/writing/projects'+(tab.value==='writing'?'?catalog=true':''),undefined,signal),
  works=>{projects.value=works.sort((a,b)=>b.updated_at.localeCompare(a.updated_at))})
const searchLists=[localList,onlineList,comicList]
const lists=[...searchLists,workList]
const books=computed(()=>[...localBooks.value,...onlineBooks.value].sort((a,b)=>recentTime(b).localeCompare(recentTime(a))
  ||Number(b.progress>0)-Number(a.progress>0)||b.created_at.localeCompare(a.created_at)))
const canImport=computed(()=>localList.state.value==='ready'&&!homeImport.value?.working)
const settled=computed(()=>lists.every(list=>list.state.value!=='loading'))
const incomplete=computed(()=>lists.some(list=>list.state.value==='failed'))
function loadCollection(){
  localBooks.value=[];onlineBooks.value=[];comics.value=[]
  for(const list of searchLists)void list.reload()
}
function load(){
  loadCollection()
  projects.value=[]
  void workList.reload()
}
function showSearch(){
  if(!ready.value||busy.value||archive.value?.busy||homeImport.value?.working||immersive.value||document.querySelector('dialog[open],[aria-modal=true]'))return
  if(tab.value!=='recent')loadCollection()
  searchOpen.value=true
}
function clearSearch(){
  searchOpen.value=false
  lastSearch.value=undefined
}
function selectResult(where:'shelf'|'comics',id:string,query:string){
  searchOpen.value=false
  lastSearch.value={query,target:where,id}
  // 在本书架内查书沿用当前分组和浏览位置，跨工作区仍走完整的离开保护。
  const read=where===currentTab.value&&!activePlatform.value&&view.value?.open
  if(read)void run(async()=>{await flush();await read(id)})
  else open(where,id)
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
async function initialize(){
  ready.value=false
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
    const reason=e instanceof Error?e.message:String(e)
    throw new Error((switched?'数据已切换，请重新加载书架偏好。':'无法读取书架偏好。')+reason)
  }
  theme.value=readTheme()
  hydratePlatforms()
  load()
  if(restoreNotice){
    tab.value='recent'
    notice.value=switched?restoreNotice:'未检测到书库切换。原书库仍在使用，请核对后再恢复。'
    restoreNotice=unconfirmedGeneration=''
  }
  if(warning)notice.value+=warning
  ready.value=true
}
async function flush(){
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
async function go(where:Tab,id='',chapter='',refs:WritingReference[]=[],source='',entry:Opening={}){
  await flush()
  retryPreferences()
  if(home.value)savedHomeTop=home.value.scrollTop
  if(id&&(where==='shelf'||where==='comics'))homePreview.value=''
  for(const list of lists)list.cancel()
  section.value=entry.section||(where==='find'?'discover':'shelf')
  opening.value={...entry,section:section.value}
  entryKey.value++
  if(where==='find')where='shelf'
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
  tab.value=where
  if(where==='recent')load()
  if(where==='writing'&&!editing.value)void workList.reload()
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
function open(where:Tab,id='',chapter='',entry:Opening={}){
  if(!ready.value||archive.value?.busy||busy.value||homeImport.value?.working)return
  if(where===currentTab.value&&!id&&!Object.keys(entry).length&&!immersive.value){
    if(activePlatform.value)activePlatform.value=0
    else if(where==='recent')home.value?.scrollTo(0,0)
    return
  }
  leaveSettings(()=>void leaveSource(()=>void run(()=>go(where,id,chapter,[],'',entry))))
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
  if(searchOpen.value)clearSearch()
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
function shortcut(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||immersive.value||!e.ctrlKey||e.altKey||e.shiftKey||e.metaKey)return
  if(document.querySelector('dialog[open],[aria-modal=true]'))return
  const target=e.target
  if(target instanceof HTMLElement&&(target.isContentEditable||target.closest('input,textarea,select,[role="textbox"],[role="combobox"]:not([aria-expanded="false"]),[role="listbox"]')))return
  if(e.key.toLowerCase()==='k'){e.preventDefault();showSearch();return}
  const page=windowTabs[Number(e.key)-1]
  if(page){e.preventDefault();open(page.id)}
}
onMounted(async()=>{
  window.addEventListener('keydown',shortcut)
  await run(initialize)
  try{await readyDesktop()}catch(e){notice.value=String(e)}
})
onUnmounted(()=>{
  off?.()
  window.removeEventListener('keydown',shortcut)
})
</script>

<template>
  <AppTooltip/>
  <div class="frame ink-window" data-edition="folio-5217">
    <WindowNavigation v-show="!immersive" :active="currentTab" :disabled="!ready||busy||!!archive?.busy||!!homeImport?.working"
      :can-import="canImport" @navigate="open" @search="showSearch" @import="homeImport?.start('file')"/>
    <div class="content">
      <PlatformTabs :return-label="section==='shelf'?'书架':'返回找书'" :visible="ready&&!searchOpen&&!immersive&&(tab==='shelf'||tab==='comics')" :comic="tab==='comics'"/>
      <LibraryRecovery v-if="recovery" :recovery="recovery" :busy="busy" @retry="run(initialize)" @close="requestExit"/>
      <div v-else-if="!ready" class="ui panel"><div class="blank"><BookOpen/><h2>{{busy?'正在打开书库':'无法打开书库'}}</h2><button v-if="!busy" @click="run(initialize)">重新加载</button></div></div>
      <main v-else-if="tab==='recent'" ref="home" class="ui panel ink-home">
        <LibraryListStatus :lists="lists"/>
        <RecentPage v-if="books.length||comics.length||projects.length||(settled&&localList.state.value==='ready')"
          v-model:preview-key="homePreview" :incomplete="incomplete" :books="books" :comics="comics" :projects="projects"
          :can-import="canImport" @open="open" @inspect="inspect" @import-comic="open('comics','','',{importComic:true})"
          @create="showCreation" @import="homeImport?.start($event)"/>
      </main>
      <div class="tools-page" v-show="!activePlatform" v-else-if="tab==='shelf'">
        <Books :key="entryKey" ref="view"
          :generation="generation" :initial-book-id="bookId" :initial-section="opening.section"
          @close-preview="returnFromPreview" :initial-query="opening.query" :initial-detail-id="opening.detail" :initial-imported-ids="opening.imported" :initial-locate-id="opening.locate"
          :assistant-before-close="async()=>{await assistant?.flush()}" @section-change="section=$event" @view-change="reading=$event">
          <template #assistant="{book,chapter:pos,page,offset,selection,clearSelection,jump,close:hide,initialIntent,refreshNotes}">
            <BookAssistant v-if="book" ref="assistant" :generation="generation" bank-id="" :book="book" :chapter="pos" :page="page" :position-offset="offset" :selection="selection" :clear-selection="clearSelection" :jump="jump" :close="hide" :initial-intent="initialIntent" @note-saved="refreshNotes" @profile-changed="value=>Object.assign(book,value)" @model-settings="showModels" @writing="refs=>run(()=>go('writing','','',refs,book.id))"/>
          </template>
        </Books>
      </div>
      <div class="tools-page" v-show="!activePlatform" v-else-if="tab==='comics'">
        <Comics :generation="generation" :key="entryKey" :initial-detail-id="opening.detail" @close-preview="returnFromPreview" :initial-import="opening.importComic" :initial-sources="opening.section==='sources'" ref="view" :initial-comic-id="comicId" @view-change="reading=$event"/>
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
      <SettingsPanel v-else :section="settings" :busy="!!(busy||archive?.busy||config?.busy)" v-model:theme="theme"
        @change="switchSettings" @open="open" @sources="kind=>open(kind,'','',{section:'sources'})">
        <template #data>
          <DataPanel ref="archive" :generation="generation" :root="root" :flush="flushBeforeArchive" @restored="afterRestore"/>
        </template>
        <template #models><ModelSettings ref="config" :generation="generation"/></template>
      </SettingsPanel>
    </div>
  </div>
  <HomeImport v-if="ready&&tab==='recent'" :key="generation" ref="homeImport" :generation="generation"
    @error="notice=$event" @changed="localList.reload()" @read="open('shelf',$event)"
    @locate="open('shelf','','',{locate:$event})" @imported="open('shelf','','',{imported:$event})"/>
  <LibrarySearch v-if="searchOpen" :lists="searchLists" :books="books" :comics="comics" :initial="lastSearch"
    @close="clearSearch" @open="selectResult" @discover="clearSearch();open('find','','',{section:'discover',query:$event})"/>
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
