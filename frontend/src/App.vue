<script setup lang="ts">
import brandIcon from '../../desktop/loading/icon.svg?inline'
import {computed,defineAsyncComponent,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {BookOpen,Clock3,GalleryVerticalEnd,LibraryBig,PanelLeft,PenLine,Settings2,X} from 'lucide-vue-next'
import {ApiError,api,native} from './api'
import {workbenchApi,requestId} from './workbench'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'
import {recentTime} from './book_shelf'
import type {WritingProject,WritingReference} from './writing'
import {flushPreferences,hydratePreferencesFromDatabase} from './preferences_sync'
import WritingLibrary from './components/WritingLibrary.vue'
import RecentPage from './components/RecentPage.vue'
import AppTooltip from './components/AppTooltip.vue'
import {activePlatform,clearPlatforms,hydratePlatforms} from './platforms'
import PlatformTabs from './components/PlatformTabs.vue'
import DataPanel from './components/DataPanel.vue'

const Books=defineAsyncComponent(()=>import('./components/BooksWorkspace.vue'))
const Comics=defineAsyncComponent(()=>import('./components/ComicsWorkspace.vue'))
const Editor=defineAsyncComponent(()=>import('./components/WritingStudio.vue'))
const BookAssistant=defineAsyncComponent(()=>import('./components/BookAssistantPanel.vue'))
const ModelSettings=defineAsyncComponent(()=>import('./components/IndependentAssistantSettings.vue'))

const tabs=[
  {id:'recent',name:'最近',icon:Clock3},{id:'shelf',name:'书架',icon:LibraryBig},
  {id:'comics',name:'漫画',icon:GalleryVerticalEnd},{id:'writing',name:'写作',icon:PenLine},
] as const
type Tab=typeof tabs[number]['id']|'settings'
type Page={flush:()=>Promise<void>;requestExit?:(exit:()=>void)=>void}
const tab=ref<Tab>('recent'),generation=ref(''),root=ref(''),busy=ref(false),notice=ref(''),ready=ref(false)
const narrow=ref(false),reading=ref(false),bookId=ref(''),comicId=ref('')
const desktopRail=window.matchMedia('(min-width:1021px)')
const wide=ref(desktopRail.matches)
const useRail=computed(()=>!narrow.value&&wide.value)
function resizeRail(){wide.value=desktopRail.matches}
const projectId=ref(''),chapterId=ref(''),sourceBookId=ref(''),references=ref<WritingReference[]>([]),editing=ref(false)
const books=ref<Book[]>([]),comics=ref<Comic[]>([]),projects=ref<WritingProject[]>([])
const workQuery=ref('')
const view=ref<Page>(),assistant=ref<Page&{refreshStatus:()=>Promise<void>}>(),home=ref<HTMLElement>()
const config=ref<{unsaved:boolean;busy:boolean;requestLeave:(next:()=>void)=>void}>()
const modelDialog=ref<HTMLDialogElement>()
const immersive=computed(()=>reading.value||editing.value)
const theme=ref(localStorage.getItem('inkdesk.theme')||'light')
const archive=ref<{busy:boolean}>()
type SettingsTab='appearance'|'data'|'models'
const settings=ref<SettingsTab>('appearance'),modelOpen=ref(false)
const createDialog=ref<HTMLDialogElement>(),name=ref(''),goal=ref('')
const titleLength=computed(()=>Array.from(name.value.trim()).length)
const goalLength=computed(()=>Array.from(goal.value.trim()).length)
const canCreate=computed(()=>titleLength.value>0&&titleLength.value<=200&&goalLength.value<=2000)
let creation:{generation:string;title:string;goal:string;request_id:string}|undefined
let off:(()=>void)|undefined
watch(theme,v=>{document.documentElement.dataset.theme=v;localStorage.setItem('inkdesk.theme',v)},{immediate:true})
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;notice.value=''
  try{await action()}catch(e){notice.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function loadProjects(){
  const works=await workbenchApi<WritingProject[]>('/writing/projects')
  projects.value=works.sort((a,b)=>b.updated_at.localeCompare(a.updated_at))
}
async function load(){
  const [shelf,items,web]=await Promise.all([
    api<{items:Book[]}>('/books'),api<{items:Comic[]}>('/comics'),api<{items:Book[]}>('/online-books'),loadProjects()])
  books.value=[...shelf.items,...web.items.filter(b=>!b.removed)].sort((a,b)=>recentTime(b).localeCompare(recentTime(a))
    ||Number(b.progress>0)-Number(a.progress>0)||b.created_at.localeCompare(a.created_at))
  comics.value=items.items.filter(c=>!c.trashed).sort((a,b)=>(b.last_read||'').localeCompare(a.last_read||'')
    ||b.created_at.localeCompare(a.created_at))
}
async function initialize(restoring=false){
  const info=await api('/bootstrap')
  root.value=info.data_root;generation.value=info.generation
  await hydratePreferencesFromDatabase(restoring)
  hydratePlatforms()
  await load()
  ready.value=true
}
async function flush(){
  if(config.value?.unsaved||config.value?.busy)throw new Error('请先保存或取消模型设置。')
  await assistant.value?.flush()
  await view.value?.flush()
  await flushPreferences()
}
async function go(where:Tab,id='',chapter='',refs:WritingReference[]=[],source=''){
  await flush()
  activePlatform.value=0
  editing.value=false;reading.value=false
  bookId.value=where==='shelf'?id:''
  comicId.value=where==='comics'?id:''
  sourceBookId.value=source
  references.value=refs
  if(where==='recent')await load()
  if(where!=='writing')workQuery.value=''
  if(where==='writing'){
    if(!id&&!source)await loadProjects()
    else projectId.value=id
    chapterId.value=chapter
    editing.value=!!(id||source)
  }
  tab.value=where
  await nextTick()
  if(home.value)home.value.scrollTop=0
}
function leaveSettings(next:()=>void){
  if(config.value)config.value.requestLeave(next)
  else next()
}
function open(where:Tab,id='',chapter=''){
  if(archive.value?.busy||busy.value||(where==='settings'&&tab.value==='settings'))return
  leaveSettings(()=>void run(()=>go(where,id,chapter)))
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
function afterRestore(message:string){
  void run(async()=>{
    await clearPlatforms()
    await initialize(true)
    await go('recent')
    notice.value=message
  })
}
function showCreation(){
  notice.value=''
  createDialog.value?.showModal()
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
async function close(){
  if(archive.value?.busy)throw new Error('数据操作正在进行，请稍后再关闭。')
  await flush()
  if(createDialog.value?.open&&(name.value||goal.value))throw new Error('新作品还没保存。请先创建作品或取消。')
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
  leaveSettings(()=>{
    const exit=()=>void run(close)
    if(view.value?.requestExit)view.value.requestExit(exit)
    else exit()
  })
}
async function readyDesktop(){
  if(window.__TAURI__){
    off=await window.__TAURI__.event.listen('inkdesk-close',requestExit)
    await native('mark_ready')
  }
}
function shortcut(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||immersive.value||!e.ctrlKey||!['1','2','3','4'].includes(e.key))return
  e.preventDefault()
  if(!document.querySelector('dialog[open],[aria-modal=true]'))open(tabs[Number(e.key)-1].id)
}
onMounted(async()=>{
  desktopRail.addEventListener('change',resizeRail)
  window.addEventListener('keydown',shortcut)
  await run(initialize)
  try{await readyDesktop()}catch(e){notice.value=String(e)}
})
onUnmounted(()=>{
  off?.()
  desktopRail.removeEventListener('change',resizeRail)
  window.removeEventListener('keydown',shortcut)
})
</script>

<template>
  <AppTooltip/>
  <div class="frame ink-window">
    <nav v-show="!immersive" class="ui nav-rail" :class="{narrow}" aria-label="导航">
      <div class="brand"><button class="compact" title="展开或收起侧栏" aria-label="展开或收起侧栏" @click="narrow=!narrow"><img :src="brandIcon" alt=""></button><b>光猫阅读</b></div>
      <button v-for="n in tabs" :key="n.id" class="nav-link" :class="{active:n.id===tab}" :title="n.name" :aria-label="n.name" :disabled="!ready||busy||archive?.busy" @click="open(n.id)">
        <component :is="n.icon"/><span>{{n.name}}</span>
      </button>
      <div id="shelf-navigation" v-show="(tab==='shelf'||tab==='comics')&&!reading&&useRail&&!activePlatform"/>
      <div class="foot"><button class="nav-link" :class="{active:tab==='settings'}" aria-label="设置" :disabled="!ready||busy||archive?.busy" @click="open('settings')"><Settings2/><span>设置</span></button></div>
    </nav>
    <div class="content">
      <PlatformTabs :visible="ready&&!immersive&&(tab==='shelf'||tab==='comics')" :comic="tab==='comics'"/>
      <div v-if="!ready" class="ui panel"><div class="blank"><BookOpen/><h2>{{notice?'无法打开书库':'正在打开书库'}}</h2><button v-if="notice" @click="run(initialize)">重新加载</button></div></div>
      <main v-else-if="tab==='recent'" ref="home" class="ui panel ink-home">
        <div v-if="!books.length&&!comics.length&&!projects.length" class="blank ink-first">
          <BookOpen/><h1>从一本书开始</h1>
          <p>把本地的 TXT、EPUB 或 PDF 放上书架。下次打开时，接着上次的位置读。</p>
          <div class="row wrap"><button class="primary" @click="open('shelf')">打开书架</button><button @click="open('comics')">打开漫画书架</button><button @click="showCreation">写一部作品</button></div>
        </div>
        <RecentPage v-else :books="books" :comics="comics" :projects="projects" @open="open"/>
      </main>
      <div class="tools-page" v-show="!activePlatform" v-else-if="tab==='shelf'">
        <Books :use-rail="useRail" :key="generation+'-'+bookId" ref="view" :generation="generation" :initial-book-id="bookId" :assistant-before-close="async()=>{await assistant?.flush()}" @view-change="reading=$event">
          <template #assistant="{book,chapter:pos,page,offset,selection,jump,close:hide,initialIntent,refreshNotes}">
            <BookAssistant v-if="book" ref="assistant" :generation="generation" bank-id="" :book="book" :chapter="pos" :page="page" :position-offset="offset" :selection="selection" :jump="jump" :close="hide" :initial-intent="initialIntent" @note-saved="refreshNotes" @profile-changed="value=>Object.assign(book,value)" @model-settings="showModels" @writing="refs=>run(()=>go('writing','','',refs,book.id))"/>
          </template>
        </Books>
      </div>
      <div class="tools-page" v-show="!activePlatform" v-else-if="tab==='comics'">
        <Comics :use-rail="useRail" :key="generation+'-'+comicId" ref="view" :initial-comic-id="comicId" @view-change="reading=$event"/>
      </div>
      <div v-else-if="editing" class="tools-page">
        <Editor ref="view" :generation="generation" :initial-project-id="projectId" :initial-chapter-id="chapterId" :source-book-id="sourceBookId" :source-references="references" @references-consumed="references=[]" @close="closeEditor"/>
      </div>
      <WritingLibrary v-else-if="tab==='writing'" v-model:query="workQuery" v-model:project-id="projectId"
        :projects="projects" :generation="generation" @create="showCreation" @open="(id,chapter)=>open('writing',id,chapter)"/>
      <main v-else class="ui panel">
        <div class="settings-body stack">
          <h1>设置</h1>
          <div class="switcher">
            <button :disabled="busy||archive?.busy||config?.busy" :class="{active:settings==='appearance'}" :aria-pressed="settings==='appearance'" @click="switchSettings('appearance')">外观</button>
            <button :disabled="busy||archive?.busy||config?.busy" :class="{active:settings==='data'}" :aria-pressed="settings==='data'" @click="switchSettings('data')">数据与备份</button>
            <button :disabled="busy||archive?.busy||config?.busy" :class="{active:settings==='models'}" :aria-pressed="settings==='models'" @click="switchSettings('models')">阅读与写作助手</button>
          </div>
          <template v-if="settings==='appearance'">
            <div class="option-row"><div>窗口外观<small>正文的字号、背景和翻页方式在阅读器中单独设置。</small></div>
              <select aria-label="窗口外观" v-model="theme"><option value="light">浅色</option><option value="dark">深色</option></select>
            </div>
            <div class="option-row"><div>漫画联网<small>来源默认关闭。可以在漫画中添加来源、开启订阅和管理离线下载。</small></div>
            <button @click="open('comics')">管理漫画<ArrowRight/></button></div>
            <div class="option-row"><div>光猫阅读<small>版本 0.2.1　·　Ctrl + 1 至 4 切换主要页面</small></div></div>
          </template>
          <DataPanel v-else-if="settings==='data'" ref="archive" :generation="generation" :root="root" :flush="flush" @restored="afterRestore"/>
          <div class="embedded-models" v-else><ModelSettings ref="config" :generation="generation"/></div>
        </div>
      </main>
    </div>
  </div>
  <dialog ref="createDialog" class="ui new-work" aria-labelledby="create-heading" @cancel.prevent="cancelCreation">
    <form class="sheet" @submit.prevent="run(newProject)">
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
          <span>创作想法 <small :class="{'error-text':goalLength>2000}">{{goalLength}} / 2,000</small></span>
          <textarea v-model="goal" aria-label="创作想法" :aria-invalid="goalLength>2000" :disabled="busy" rows="4" placeholder="可选，写下故事梗概或一个场景"></textarea>
        </label>
        <p v-if="titleLength>200||goalLength>2000" class="error-text" role="alert">{{titleLength>200?'作品名称最多 200 字。':'创作想法最多 2,000 字。'}}请缩短后再创建。</p>
        <p v-else-if="notice" class="error-text" role="alert">{{notice}}</p>
      </div>
      <div class="sheet-actions">
        <button type="button" :disabled="busy" @click="cancelCreation">取消</button>
        <button :disabled="!canCreate||busy" class="primary">{{busy?'正在创建…':'创建作品'}}</button>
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
  <div class="ui toastline" role="alert" v-if="notice&&!createDialog?.open&&!modelOpen">{{notice}}<button class="compact" aria-label="关闭提示" @click="notice=''"><X/></button></div>
</template>
