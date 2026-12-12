<script setup lang="ts">
import brandIcon from '../../desktop/loading/icon.svg?inline'
import {computed,defineAsyncComponent,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowRight,Bookmark,BookOpen,Clock3,GalleryVerticalEnd,LibraryBig,PanelLeft,PenLine,Plus,Settings2,X} from 'lucide-vue-next'
import {api,native} from './api'
import {workbenchApi,requestId} from './workbench'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'
import {recentTime} from './book_shelf'
import type {WritingProject,WritingReference} from './writing'
import {hydratePreferencesFromDatabase} from './preferences_sync'
import RecentPage from './components/RecentPage.vue'
import AppTooltip from './components/AppTooltip.vue'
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
type Page={flush:()=>Promise<void>}
const tab=ref<Tab>('recent'),generation=ref(''),root=ref(''),busy=ref(false),notice=ref(''),ready=ref(false)
const narrow=ref(false),reading=ref(false),bookId=ref(''),comicId=ref('')
const desktopRail=window.matchMedia('(min-width:1021px)')
const wide=ref(desktopRail.matches)
const useRail=computed(()=>!narrow.value&&wide.value)
function resizeRail(){wide.value=desktopRail.matches}
const projectId=ref(''),chapterId=ref(''),sourceBookId=ref(''),references=ref<WritingReference[]>([]),editing=ref(false)
const books=ref<Book[]>([]),comics=ref<Comic[]>([]),projects=ref<WritingProject[]>([])
const selected=computed(()=>projects.value.find(x=>x.id===projectId.value)||projects.value[0])
const view=ref<Page>(),assistant=ref<Page>(),config=ref<{unsaved:boolean;busy:boolean}>(),home=ref<HTMLElement>()
const immersive=computed(()=>reading.value||editing.value)
const theme=ref(localStorage.getItem('inkdesk.theme')||'light')
const settings=ref<'appearance'|'data'|'models'>('appearance'),modelOpen=ref(false)
const createOpen=ref(false),name=ref(''),goal=ref('')
const countWords=(p:WritingProject)=>p.chapters.reduce((n,c)=>n+c.body.replace(/\s/g,'').length,0)
const lastChapter=(p:WritingProject)=>[...p.chapters].sort((a,b)=>b.updated_at.localeCompare(a.updated_at))[0]
const shortDate=(date:string)=>new Date(date).toLocaleDateString('zh-CN',{month:'long',day:'numeric'})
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
  const [shelf,items]=await Promise.all([
    api<{items:Book[]}>('/books'),api<{items:Comic[]}>('/comics'),loadProjects()])
  books.value=[...shelf.items].sort((a,b)=>recentTime(b).localeCompare(recentTime(a))
    ||Number(b.progress>0)-Number(a.progress>0)||b.created_at.localeCompare(a.created_at))
  comics.value=items.items.filter(c=>!c.trashed).sort((a,b)=>(b.last_read||'').localeCompare(a.last_read||'')
    ||b.created_at.localeCompare(a.created_at))
}
async function initialize(){
  const info=await api('/bootstrap')
  root.value=info.data_root;generation.value=info.generation
  await hydratePreferencesFromDatabase()
  await load()
  ready.value=true
}
async function flush(){
  if(config.value?.unsaved||config.value?.busy)throw new Error('请先保存或取消模型设置。')
  await assistant.value?.flush()
  await view.value?.flush()
}
async function go(where:Tab,id='',chapter='',refs:WritingReference[]=[],source=''){
  await flush()
  editing.value=false;reading.value=false
  bookId.value=where==='shelf'?id:''
  comicId.value=where==='comics'?id:''
  sourceBookId.value=source
  references.value=refs
  if(where==='recent')await load()
  if(where==='writing'){
    if(!id&&!source)await loadProjects()
    projectId.value=id;chapterId.value=chapter
    editing.value=!!(id||source)
  }
  tab.value=where
  await nextTick()
  if(home.value)home.value.scrollTop=0
}
function open(where:Tab,id='',chapter=''){void run(()=>go(where,id,chapter))}
async function newProject(){
  if(!name.value.trim())return
  const project=await workbenchApi<WritingProject>('/writing/projects',{generation:generation.value,request_id:requestId(),title:name.value.trim(),goal:goal.value.trim()})
  createOpen.value=false;name.value='';goal.value=''
  await go('writing',project.id)
}
async function close(){
  await flush()
  if(createOpen.value&&(name.value||goal.value))throw new Error('新作品还没保存。请先创建作品或取消。')
  await api('/shutdown',{}).catch(async e=>{if(await api('/health').catch(()=>null))throw e})
  await native('finish_exit')
}
function closeEditor(){open(sourceBookId.value?'shelf':'writing',sourceBookId.value)}
async function readyDesktop(){
  if(window.__TAURI__){
    off=await window.__TAURI__.event.listen('inkdesk-close',()=>void run(close))
    await native('mark_ready')
  }
}
function shortcut(e:KeyboardEvent){
  if(e.key==='Escape'&&modelOpen.value&&!config.value?.unsaved)modelOpen.value=false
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
      <button v-for="n in tabs" :key="n.id" class="nav-link" :class="{active:n.id===tab}" :title="n.name" :aria-label="n.name" :disabled="!ready||busy" @click="open(n.id)">
        <component :is="n.icon"/><span>{{n.name}}</span>
      </button>
      <div id="shelf-navigation" v-show="(tab==='shelf'||tab==='comics')&&!reading&&useRail"/>
      <div class="foot"><button class="nav-link" :class="{active:tab==='settings'}" aria-label="设置" :disabled="!ready||busy" @click="open('settings')"><Settings2/><span>设置</span></button></div>
    </nav>
    <div class="content">
      <div v-if="!ready" class="ui panel"><div class="blank"><BookOpen/><h2>{{notice?'无法打开书库':'正在打开书库'}}</h2><button v-if="notice" @click="run(initialize)">重新加载</button></div></div>
      <main v-else-if="tab==='recent'" ref="home" class="ui panel ink-home">
        <div v-if="!books.length&&!comics.length&&!projects.length" class="blank ink-first">
          <BookOpen/><h1>从一本书开始</h1>
          <p>把本地的 TXT、EPUB 或 PDF 放上书架。下次打开时，接着上次的位置读。</p>
          <div class="row wrap"><button class="primary" @click="open('shelf')">打开书架</button><button @click="open('comics')">打开漫画书架</button><button @click="createOpen=true">写一部作品</button></div>
        </div>
        <RecentPage v-else :books="books" :comics="comics" :projects="projects" @open="open"/>
      </main>
      <div class="tools-page" v-else-if="tab==='shelf'">
        <Books :use-rail="useRail" :key="generation+'-'+bookId" ref="view" :generation="generation" :initial-book-id="bookId" :assistant-before-close="async()=>{await assistant?.flush()}" @view-change="reading=$event">
          <template #assistant="{book,chapter:pos,page,offset,selection,jump,close:hide,initialIntent}">
            <BookAssistant v-if="book" ref="assistant" :generation="generation" bank-id="" :book="book" :chapter="pos" :page="page" :position-offset="offset" :selection="selection" :jump="jump" :close="hide" :initial-intent="initialIntent" @profile-changed="value=>Object.assign(book,value)" @model-settings="modelOpen=true" @writing="refs=>run(()=>go('writing','','',refs,book.id))"/>
          </template>
        </Books>
      </div>
      <div class="tools-page" v-else-if="tab==='comics'">
        <Comics :use-rail="useRail" :key="generation+'-'+comicId" ref="view" :initial-comic-id="comicId" @view-change="reading=$event"/>
      </div>
      <div v-else-if="editing" class="tools-page">
        <Editor ref="view" :generation="generation" :initial-project-id="projectId" :initial-chapter-id="chapterId" :source-book-id="sourceBookId" :source-references="references" @references-consumed="references=[]" @close="closeEditor"/>
      </div>
      <main v-else-if="tab==='writing'" class="ui panel ink-works">
        <div class="row between"><div class="row"><h1>我的作品</h1><small>共 {{projects.length}} 部作品</small></div><button class="primary" @click="createOpen=true"><Plus/>新建作品</button></div>
        <div class="blank" v-if="!projects.length"><PenLine/><h2>还没有作品</h2><p>从一个书名开始，正文、大纲和人物设定都可以稍后再写。</p></div>
        <div v-else class="ink-library">
          <div>
            <article v-for="p in projects" :key="p.id" :class="{chosen:selected?.id===p.id}" @click="projectId=p.id">
              <div class="row between"><button class="plain" @click="projectId=p.id"><h3>《{{p.title}}》</h3></button>
              <button :class="{primary:selected?.id===p.id}" @click.stop="open('writing',p.id)">继续写作<ArrowRight/></button></div>
              <small>{{p.chapters.length}} 章　·　{{countWords(p).toLocaleString()}} 字　·　{{lastChapter(p)?.title||'尚无正文'}}　·　{{shortDate(p.updated_at)}}</small>
            </article>
          </div>
          <aside v-if="selected">
            <h3 class="row"><Bookmark/>目录</h3>
            <button class="list-row" v-for="c in selected.chapters" :key="c.id" @click="open('writing',selected.id,c.id)">
              <span class="clip grow">{{c.title}}</span><small>{{c.body.replace(/\s/g,'').length}} 字</small>
            </button>
            <button class="link" v-if="!selected.chapters.length" @click="open('writing',selected.id)">开始第一章<ArrowRight/></button>
            <h3>作品设定</h3><p class="explanation">{{selected.goal||selected.setting||'尚未填写简介。'}}</p>
          </aside>
        </div>
      </main>
      <main v-else class="ui panel">
        <div class="settings-body stack">
          <h1>设置</h1>
          <div class="switcher">
            <button :class="{active:settings==='appearance'}" @click="settings='appearance'">外观</button>
            <button :class="{active:settings==='data'}" @click="settings='data'">数据与备份</button>
            <button :class="{active:settings==='models'}" @click="settings='models'">阅读与写作助手</button>
          </div>
          <template v-if="settings==='appearance'">
            <div class="option-row"><div>窗口外观<small>正文的字号、背景和翻页方式在阅读器中单独设置。</small></div>
              <select aria-label="窗口外观" v-model="theme"><option value="light">浅色</option><option value="dark">深色</option></select>
            </div>
            <div class="option-row"><div>漫画联网<small>来源默认关闭。可以在漫画中添加来源、开启订阅和管理离线下载。</small></div>
            <button @click="open('comics')">管理漫画<ArrowRight/></button></div>
            <div class="option-row"><div>光猫阅读<small>版本 0.1.0　·　Ctrl + 1 至 4 切换主要页面</small></div></div>
          </template>
          <DataPanel v-else-if="settings==='data'" :generation="generation" :root="root" :flush="flush" @restored="run(async()=>{await initialize();await go('recent')})"/>
          <div class="embedded-models" v-else><ModelSettings ref="config" :generation="generation"/></div>
        </div>
      </main>
    </div>
  </div>
  <div v-if="createOpen" class="ui window-layer" @keydown.esc="!busy&&(createOpen=false)">
    <form class="sheet" @submit.prevent="run(newProject)">
      <div class="sheet-top"><h2>新建作品</h2><button type="button" class="compact" aria-label="关闭" @click="createOpen=false"><X/></button></div>
      <div class="sheet-body"><label>作品名称<input v-model="name" required maxlength="160" autofocus placeholder="书名"></label><label>创作想法<textarea v-model="goal" maxlength="3000" placeholder="可以从故事的一句话梗概写起"></textarea></label></div>
      <div class="sheet-actions"><button type="button" @click="createOpen=false">取消</button><button :disabled="!name.trim()||busy" class="primary">创建作品</button></div>
    </form>
  </div>
  <div class="ui window-layer" v-if="modelOpen">
    <div class="sheet"><div class="sheet-top"><h2>阅读与写作助手</h2><button class="compact" :disabled="config?.busy||config?.unsaved" aria-label="关闭" @click="modelOpen=false"><X/></button></div>
    <div class="sheet-body"><ModelSettings ref="config" :generation="generation"/></div></div>
  </div>
  <div class="ui toastline" role="alert" v-if="notice">{{notice}}<button class="compact" @click="notice=''"><X/></button></div>
</template>
