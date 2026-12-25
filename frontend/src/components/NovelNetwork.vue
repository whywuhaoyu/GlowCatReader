<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowRight,BookOpen,Check,ChevronDown,ChevronUp,Download,RefreshCw,Search} from 'lucide-vue-next'
import {api} from '../api'
import {normalize,sourceLabels} from '../book_shelf'
import {activePlatform} from '../platforms'
import {dateLabel,friendlyError,type NetworkBook,type NovelResult,type NovelTask,type Source} from '../online'
import AppSelect from './AppSelect.vue'
import Cover from './Cover.vue'
import HarbourPrint from './HarbourPrint.vue'
const props=defineProps<{generation:string;section:'discover'|'updates'|'downloads';catalog:NetworkBook[];from?:NetworkBook;inactive?:boolean;initialQuery?:string}>()
const emit=defineEmits<{detail:[target:string|NovelResult];open:[key:string];sources:[];platforms:[];discover:[];changed:[];clear:[]}>()
const sources=ref<Source[]>([]),books=ref<NetworkBook[]>([]),tasks=ref<NovelTask[]>([])
const listTitle=ref<HTMLElement>(),pageRoot=ref<HTMLElement>(),searchField=ref<HTMLInputElement>()
const query=ref(''),author=ref(''),site=ref(''),status=ref(''),results=ref<NovelResult[]>([])
const expanded=ref<string[]>([]),pending=ref<Source[]>([]),errors=ref<string[]>([]),message=ref('')
const running=ref(false),scheduled=ref(false),searched=ref(false),page=ref(1),failedSources=ref<string[]>([])
const updateFilters={following:'追更中',fresh:'有新章节',all:'全部网络书籍'}
const taskFilters={all:'全部任务',active:'进行中',paused:'已暂停',failed:'失败',done:'已完成'}
const updateFilter=ref<keyof typeof updateFilters>('following'),taskFilter=ref<keyof typeof taskFilters>('all')
const labels={waiting:'等待中',running:'下载中',paused:'已暂停',done:'已完成',failed:'失败'}
const enabled=computed(()=>sources.value.filter(s=>s.enabled&&s.id!==props.from?.source_id))
const builtins=computed(()=>sources.value.filter(s=>s.builtin&&s.id!==props.from?.source_id))
const welcome=computed(()=>props.section==='discover'&&listReady.value&&!listError.value&&!enabled.value.length)
const catalogById=computed(()=>new Map(props.catalog.map(b=>[b.id,b])))
const sourcesById=computed(()=>new Map(enabled.value.map(s=>[s.id,s])))
// 即便本机封面地址也可能委托书源联网取图，找书和详情统一使用本地题名插画。
function cover(b:{title:string;author?:string;source_name:string}){
  return {title:b.title,author:b.author||'',source_name:b.source_name,format:'web' as const,cover_url:null}
}
const sourceNames=computed(()=>sourceLabels(
  [...props.catalog,...books.value,...(props.from?[props.from]:[])],sources.value
))
const options=computed(()=>[{value:'',label:'全部来源'},...enabled.value.map(s=>({
  value:s.id,label:sourceNames.value.get(s.id)||s.name,description:[s.host,s.allow_download?'支持离线':'仅在线'].filter(Boolean).join(' · ')
}))])
const selectedSource=computed(()=>sourcesById.value.get(site.value))
const shortcuts=computed(()=>enabled.value.length<=3?enabled.value:selectedSource.value?[selectedSource.value]:[])
function taskSource(task:NovelTask){
  const source=catalogById.value.get(task.book_id)?.source_id
  return source&&sourceNames.value.get(source)||task.source_name
}
const submitted=ref({word:'',source:''})
const changedQuery=computed(()=>submitted.value.word!==query.value.trim()||submitted.value.source!==site.value)
const sourceTotal=computed(()=>enabled.value.filter(s=>(!submitted.value.source||s.id===submitted.value.source)&&(searched.value||s.builtin)).length)
function entry(r:NovelResult){
  const book=r.book_id?catalogById.value.get(r.book_id):undefined
  const offline=book?.allow_download??sourcesById.value.get(r.source)?.allow_download
  const removed=book?.removed??r.removed
  const inLibrary=!!r.book_id&&!removed
  const canRead=inLibrary&&!props.from&&(!book||book.source_enabled&&!book.current_missing)
  return {result:r,book,removed,offline,inLibrary,canRead}
}
const checking=ref(false),listReady=ref(false),listLoading=ref(false),listError=ref('')
const updatesLocked=computed(()=>running.value||!listReady.value||listLoading.value||!!listError.value)
const pollError=ref(''),polled=ref(false),polling=ref(false)
let pollRequest:AbortController|undefined,failures=0
const canPage=computed(()=>enabled.value.some(s=>s.kind==='legado'&&(!site.value||site.value===s.id)))
const grouped=computed(()=>{
  const groups=new Map<string,ReturnType<typeof entry>[]>()
  // 首页轮流展示各站作品，慢站返回时仍按书源管理中的顺序排列。
  const ranked=searched.value?results.value:[]
  if(!searched.value){
    const feeds=new Map<string,NovelResult[]>()
    for(const s of enabled.value)if(s.builtin)feeds.set(s.id,[])
    let longest=0
    for(const r of results.value)longest=Math.max(longest,feeds.get(r.source)?.push(r)??0)
    for(let i=0;i<longest;i++)for(const feed of feeds.values())if(feed[i])ranked.push(feed[i])
  }
  const byAuthor=normalize(author.value)
  for(const r of ranked){
    if(byAuthor&&!normalize(r.author||'').includes(byAuthor))continue
    const row=entry(r)
    if(status.value==='latest'&&!r.latest&&!r.updated&&!row.book?.fresh||status.value==='shelf'&&!row.inLibrary)continue
    const id=r.author&&r.author!==r.source_name?normalize(r.title)+'|'+normalize(r.author):r.source+'|'+r.url
    const list=groups.get(id)||[]
    if(row.inLibrary&&list.length&&!list[0].inLibrary)list.unshift(row)
    else list.push(row)
    groups.set(id,list)
  }
  return Array.from(groups.entries())
})
function versionLabel(list:ReturnType<typeof entry>[]){
  const count=new Set(list.map(row=>row.result.source)).size
  return (count===list.length?'':list.length+' 个版本 · ')+count+' 个来源'
}
const followed=computed(()=>books.value.filter(b=>b.follow))
const following=computed(()=>{
  const list=updateFilter.value==='all'?books.value:followed.value
  return list.filter(b=>updateFilter.value!=='fresh'||b.fresh>0).sort((a,b)=>b.fresh-a.fresh)
})
function matchesTask(t:NovelTask){
  return taskFilter.value==='all'||(taskFilter.value==='active'
    ?t.status==='waiting'||t.status==='running':t.status===taskFilter.value)
}
const queues=computed(()=>{
  const out=new Map<string,NovelTask[]>()
  for(const t of tasks.value){const list=out.get(t.book_id)||[];list.push(t);out.set(t.book_id,list)}
  return Array.from(out,([id,list])=>{
    const visible=list.filter(matchesTask)
    return {id,list,visible,issue:visible.find(t=>t.status==='failed'&&t.error)?.error,done:count(list,'done'),paused:count(list,'paused'),
      active:count(list,'waiting')+count(list,'running'),damaged:list.filter(t=>t.damaged).length,
      failed:list.filter(t=>t.status==='failed'&&!t.damaged).length}
  })
})
const visibleQueues=computed(()=>queues.value.filter(q=>q.visible.length))
let serial=0,tick=0,listRequest=0
let searchRequest:AbortController|undefined
const interrupted=ref(false)
// 从本地带来的关键词不得由首屏推荐、启用书源或来源切换隐式提交。
const awaitingQuery=ref(false)
const hidden=()=>props.inactive||document.hidden||!!activePlatform.value
const post=(route:string,params:object={})=>api('/online-books/'+route,{generation:props.generation,...params})
async function refresh(enter=false){
  if(props.section==='downloads')return false
  const request=++listRequest
  listLoading.value=true;listError.value=''
  try{
    if(props.section==='discover'){
      const list=await api<Source[]>('/novel-sources')
      if(request!==listRequest)return false
      sources.value=list
      if(enter&&enabled.value.length&&!awaitingQuery.value)void search(1,!props.from)
    }else{
      const data=await api<{items:NetworkBook[];scheduled:boolean}>('/online-books')
      if(request!==listRequest)return false
      books.value=data.items.filter(b=>!b.removed)
      scheduled.value=data.scheduled
    }
    listReady.value=true
    if(awaitingQuery.value&&props.section==='discover'){
      await nextTick()
      if(request===listRequest&&!hidden()&&!document.querySelector('dialog[open]'))searchField.value?.focus()
    }
    return true
  }catch(e){
    if(request===listRequest)listError.value=friendlyError(e)
    return false
  }finally{if(request===listRequest)listLoading.value=false}
}
async function poll(){
  if(pollRequest||props.section!=='downloads'||hidden())return
  window.clearTimeout(tick)
  const id=serial,current=new AbortController()
  pollRequest=current;polling.value=true
  const timeout=window.setTimeout(()=>current.abort(),15000)
  try{
    const list=await api<NovelTask[]>('/online-books/downloads',undefined,current.signal)
    if(id!==serial||pollRequest!==current)return
    if(tasks.value.filter(t=>t.status==='done').length!==list.filter(t=>t.status==='done').length)emit('changed')
    tasks.value=list;pollError.value='';polled.value=true;failures=0
  }catch(e){
    if(id!==serial||pollRequest!==current)return
    failures++
    const reason=current.signal.aborted?'读取下载列表超时。':friendlyError(e)
    pollError.value=reason+(polled.value?' 当前显示上次结果。':'')+(reason.includes('自动重试')?'':' 将自动重试。')
  }finally{
    window.clearTimeout(timeout)
    if(id===serial&&pollRequest===current){
      pollRequest=undefined;polling.value=false
      if(!hidden())tick=window.setTimeout(poll,1600*2**Math.min(failures,3))
    }
  }
}
async function run(fn:()=>Promise<void>){
  if(running.value)return
  const token=serial
  running.value=true;message.value='';errors.value=[]
  try{await fn()}catch(e){if(token===serial)errors.value=[friendlyError(e)]}
  finally{if(token===serial)running.value=false}
}
async function search(n=1,discover=false,retry=false){
  if(props.inactive||props.section!=='discover'||!enabled.value.length)return
  awaitingQuery.value=false
  if(n!==1&&changedQuery.value)n=1
  if(n===1)submitted.value={word:query.value.trim(),source:site.value}
  const {word,source}=submitted.value,token=++serial
  searchRequest?.abort()
  const request=new AbortController()
  searchRequest=request;interrupted.value=false
  // 局部失败只重查失败的站点，保留已返回的结果和展开的同名版本。
  const jobs=enabled.value.filter(s=>(!source||s.id===source)&&(!discover||s.builtin)&&(!retry||failedSources.value.includes(s.id)))
  if(!retry){
    results.value=[];expanded.value=[]
    if(pageRoot.value)pageRoot.value.scrollTop=0
  }
  page.value=n;failedSources.value=[];errors.value=[];message.value=''
  pending.value=jobs.slice();searched.value=!discover
  async function work(){
    while(jobs.length&&token===serial){
      const src=jobs.shift()!
      try{
        const list=await api<NovelResult[]>('/novel-sources/search',{source:src.id,query:word,page:n},request.signal)
        if(token===serial)results.value.push(...list)
      }catch(e){
        if(token===serial){
          failedSources.value.push(src.id)
          errors.value.push((sourceNames.value.get(src.id)||src.name)+' · '+friendlyError(e))
        }
      }
      finally{if(token===serial)pending.value=pending.value.filter(s=>s.id!==src.id)}
    }
  }
  await Promise.all(Array.from({length:Math.min(4,jobs.length)},work))
  if(token===serial)searchRequest=undefined
}
async function enable(){
  const token=serial,ids=builtins.value.map(s=>s.id)
  await api('/novel-sources/rules/change',{ids,enabled:true,generation:props.generation})
  if(token!==serial)return
  emit('changed');site.value='';running.value=false;listReady.value=false
  if(!awaitingQuery.value)query.value=''
  await refresh(true)
}
function clearFilters(){
  status.value=author.value=''
  searchField.value?.focus()
}
function chooseSource(id:string){
  site.value=site.value===id?'':id
  selectSite()
}
function selectSite(){
  author.value='';status.value=''
  if(!awaitingQuery.value)void search(1,!query.value.trim()&&!site.value)
}
async function check(key=''){
  const token=serial
  checking.value=true
  try{
    const r=await post('updates/check',{book_id:key})
    if(token!==serial)return
    checking.value=false
    message.value=(r.errors.length?'部分检查未完成，已确认新增 ':key?'本书检查完成，新增 ':'追更检查完成，合计新增 ')+r.added+' 章。'
    errors.value=r.errors
    if(await refresh()&&token===serial)emit('changed')
  }finally{if(token===serial)checking.value=false}
}
async function reloadList(){
  if(running.value||listLoading.value)return
  listTitle.value?.focus({preventScroll:true})
  if(await refresh()&&props.section==='updates')emit('changed')
}
async function follow(b:NetworkBook){
  const token=serial,origin=document.activeElement
  const enabled=!b.follow
  await post(b.id+'/follow',{enabled})
  if(token!==serial)return
  b.follow=enabled
  message.value='《'+b.title+'》'+(enabled?'已加入追更。':'已取消追更。')
  if(await refresh()&&token===serial)emit('changed')
  await nextTick()
  if(token===serial&&origin&&!origin.isConnected&&document.activeElement===document.body)
    pageRoot.value?.querySelector<HTMLButtonElement>('.online-filter [aria-pressed="true"]')?.focus()
}
async function schedule(){
  const token=serial
  const result=await post('updates/schedule',{enabled:!scheduled.value})
  if(token!==serial)return
  scheduled.value=result.enabled
  await refresh()
}
async function action(book_id:string,action:string,chapter_id=''){
  const token=serial
  const result=await post('downloads/action',{book_id,action,chapter_id})
  if(token!==serial)return
  if(!result.changed)message.value='当前没有可操作的章节，请检查书源授权和原站目录。'
  await poll()
}
function toggle(group:string){expanded.value=expanded.value.includes(group)?expanded.value.filter(k=>k!==group):[...expanded.value,group]}
function count(list:NovelTask[],status:string){return list.filter(t=>t.status===status).length}
function pausePoll(){
  window.clearTimeout(tick);pollRequest?.abort();pollRequest=undefined;polling.value=false
}
function visibility(){
  if(props.section!=='downloads')return
  if(hidden())pausePoll()
  else void poll()
}
document.addEventListener('visibilitychange',visibility)
watch(activePlatform,visibility)
watch(()=>props.inactive,inactive=>{
  // 阅读期间保留查询、页码、展开项和已返回的版本。未返回的来源仅在用户主动继续时重查。
  if(inactive&&pending.value.length){
    serial++;searchRequest?.abort();searchRequest=undefined
    interrupted.value=true
    failedSources.value.push(...pending.value.map(s=>s.id))
    errors.value.push('打开阅读时停止了 '+pending.value.length+' 个来源的搜索，其他结果已保留。')
    pending.value=[]
  }
  if(!inactive&&props.section==='updates')void refresh()
  visibility()
})
function stop(){
  serial++;listRequest++;pausePoll()
  searchRequest?.abort();searchRequest=undefined;interrupted.value=false
  pending.value=[];running.value=checking.value=false
  listLoading.value=listReady.value=scheduled.value=false;listError.value=''
  sources.value=[];books.value=[];results.value=[]
  failures=0;polled.value=false;pollError.value='';tasks.value=[]
}
watch(()=>[props.section,props.from?.id,props.generation],async()=>{
  stop()
  if(pageRoot.value)pageRoot.value.scrollTop=0
  failedSources.value=[];updateFilter.value='following';taskFilter.value='all'
  errors.value=[];message.value='';expanded.value=[];site.value=author.value=status.value='';searched.value=false
  awaitingQuery.value=props.section==='discover'&&!props.from&&!!props.initialQuery
  if(props.section==='discover')query.value=props.from?.title||props.initialQuery?.trim()||''
  if(props.section==='downloads')await poll()
  else await refresh(true)
},{immediate:true})
onBeforeUnmount(()=>{stop();document.removeEventListener('visibilitychange',visibility)})
defineExpose({refresh,sourceNames,sourcesById})
</script>
<template>
  <section ref="pageRoot" class="ui online-page novels">
    <div class="novel-body">
      <h1 v-if="!welcome" ref="listTitle" class="novel-heading" tabindex="-1">{{section==='discover'?'发现小说':section==='updates'?'我的追更':'下载管理'}}</h1>
      <div v-if="from&&section==='discover'" class="online-message">为《{{from.title}}》查找其他来源。原书来自{{sourceNames.get(from.source_id)||from.source_name}}，进度和笔记单独保留。 <button class="online-link" @click="emit('clear')">退出换源</button></div>
      <header v-if="section==='updates'" class="online-head">
        <div class="online-filter" role="group" aria-label="筛选追更">
          <button v-for="(label,k) in updateFilters" :key="k" :aria-pressed="updateFilter===k" @click="updateFilter=k">{{label}}</button>
        </div>
        <label class="online-actions"><input type="checkbox" :checked="scheduled" :disabled="updatesLocked" @click.prevent="run(schedule)">每 6 小时检查</label>
        <button class="primary" :disabled="updatesLocked||!followed.some(b=>b.source_enabled)" @click="run(()=>check())"><RefreshCw/>检查追更</button>
      </header>
      <header v-else-if="section==='downloads'" class="online-head">
        <div class="online-filter" role="group" aria-label="筛选下载任务">
          <button v-for="(label,k) in taskFilters" :key="k" :aria-pressed="taskFilter===k" @click="taskFilter=k">{{label}}</button>
        </div>
        <small v-if="polled">{{queues.length}} 本 · 已下载 {{count(tasks,'done')}} 章</small>
        <button :disabled="running||polling" @click="run(poll)"><RefreshCw/>刷新</button>
      </header>
      <template v-else-if="enabled.length">
        <form class="novel-search" role="search" @submit.prevent="search()">
          <label class="novel-keyword"><Search aria-hidden="true"/><input v-model="query" ref="searchField" type="search" aria-label="搜索网络小说" placeholder="搜索书名或作者" maxlength="160"></label>
          <button class="primary">搜索</button>
        </form>
        <div class="novel-source-line" role="group" aria-label="选择书源">
          <span>已启用 {{enabled.length}} 个{{from?'其他':''}}书源</span>
          <AppSelect v-model="site" label="搜索来源" :options="options" searchable search-placeholder="搜索书源名称" @change="selectSite"/>
          <button v-for="s in shortcuts" :key="s.id" :aria-pressed="site===s.id" :title="s.host" @click="chooseSource(s.id)">
            <Check v-if="site===s.id"/><span class="clip">{{sourceNames.get(s.id)||s.name}}</span>
            <small>{{s.allow_download?'可离线':'仅在线'}}</small>
          </button>
          <small v-if="!shortcuts.length">在光猫内阅读 · 各书源的离线权限见下方书目</small>
        </div>
        <div v-if="searched||results.length||author||status" class="online-filter result-filters" role="group" aria-label="筛选作品">
          <button v-for="(label,k) in {'':'全部作品',latest:'有更新信息',shelf:'已入架'}" :key="k" :aria-pressed="status===k" @click="status=k">{{label}}</button>
          <input v-model="author" type="search" placeholder="筛选作者" aria-label="筛选作者">
        </div>
      </template>
      <p class="online-message" v-if="message" role="status">{{message}}</p>
      <div v-if="errors.length" class="online-message online-warning novel-errors" role="alert">
        <div><p v-for="(e,index) in errors" :key="index">{{e}}</p></div>
        <button v-if="failedSources.length&&!changedQuery" :disabled="!!pending.length" @click="search(page,!searched,true)"><RefreshCw/>{{interrupted?'继续搜索':'重试失败来源'}}</button>
      </div>
      <p v-if="listLoading&&!listReady" class="online-message" role="status">{{section==='discover'?'正在读取书源…':'正在读取追更列表…'}}</p>
      <div v-else-if="listError" role="alert" class="online-message online-warning">
        {{listReady?'列表刷新失败，当前显示上次结果。':section==='discover'?'书源列表读取失败。':'追更列表读取失败。'}}{{listError}}
        <button :disabled="running" @click="reloadList">仅刷新列表</button>
      </div>

      <template v-if="section==='discover'">
        <template v-if="welcome">
          <section class="novel-welcome">
            <div>
              <h1>{{from?'尚未启用其他来源':'发现小说'}}</h1>
              <p v-if="!from&&builtins.length">启用后将访问 {{builtins.length}} 个内置书源。按书名或作者找书，在光猫里阅读、加入书架或追更。</p>
              <p v-else>在书源管理中选择要启用的{{from?'其他':''}}来源，或导入自己常用的书源。</p>
              <p v-if="awaitingQuery" class="clip" :title="query">待搜索《{{query}}》 · 启用书源后可确认搜索</p>
              <div class="online-actions">
                <button class="primary" v-if="!from&&builtins.length" :disabled="running" @click="run(enable)">启用内置书源<ArrowRight/></button>
                <button :class="!from&&builtins.length?'plain':'primary'" :disabled="running" @click="emit('sources')">管理与导入</button>
              </div>
            </div>
            <HarbourPrint class="diagram harbour-print" aria-hidden="true"/>
          </section>
          <div class="novel-guide">
            <section v-if="builtins.length">
              <h2>{{from?'其他内置书源':'内置书源'}}</h2>
              <ul class="novel-stations">
                <li v-for="s in builtins" :key="s.id">
                  <strong>{{s.name}}</strong>
                  <small>{{s.note?.split(' · ')[0]||s.host}}</small>
                  <span :class="{offline:s.allow_download}">{{s.allow_download?'支持离线':'仅在线'}}</span>
                </li>
              </ul>
            </section>
            <aside>
              <h2>官方平台</h2>
              <p>想读已经订阅的作品？打开平台官网，登录原站账号，接着读原站书架里的书。</p>
              <button class="online-link" @click="emit('platforms')">前往官方平台<ArrowRight/></button>
            </aside>
          </div>
        </template>
        <template v-else-if="enabled.length">
          <p v-if="pending.length" role="status" class="novel-pending">已返回 {{Math.max(0,sourceTotal-pending.length-failedSources.length)}} / {{sourceTotal}} 个书源 · 正在搜索 {{pending.map(s=>sourceNames.get(s.id)||s.name).join('、')}}…</p>
          <div v-if="grouped.length" class="novel-results-heading">
            <h2>{{searched?'搜索结果':'书源精选'}}</h2>
            <small v-if="searched&&submitted.word" class="clip" :title="submitted.word">“{{submitted.word}}”</small>
            <small role="status">{{grouped.length}} 项<template v-if="!pending.length&&sourceTotal"> · {{sourceTotal-failedSources.length}} 个书源已返回</template></small>
          </div>
          <div class="novel-results" :class="{searched}" :aria-busy="!!pending.length">
            <div v-for="[id,list] in grouped" :key="id" class="novel-result">
              <article v-for="({result:r,book,removed,inLibrary,offline,canRead},i) in expanded.includes(id)?list:list.slice(0,1)" :key="r.source+r.url"
                class="novel-row" :class="{'novel-alternate':i>0}" :aria-label="r.title+' · '+(sourceNames.get(r.source)||r.source_name)">
                <button v-if="!i" class="novel-cover" :aria-label="'查看《'+r.title+'》详情，'+(sourceNames.get(r.source)||r.source_name)" @click="emit('detail',r)"><Cover :book="cover(r)"/></button>
                <div class="novel-summary">
                  <h3 v-if="!i||r.title!==list[0].result.title" :title="r.title">{{r.title}}</h3>
                  <div class="novel-byline"><span v-if="!i&&r.author&&r.author!==r.source_name">{{r.author}}</span><span>{{sourceNames.get(r.source)||r.source_name}}</span></div>
                  <div class="novel-flags" v-if="!removed">
                    <span class="availability">{{book&&!book.source_enabled?'来源已停用':offline?'光猫阅读 · 支持离线':book?.downloaded?'暂不能新增下载':sourcesById.get(r.source)?.allow_download?'本书仅在线':'光猫阅读 · 仅在线'}}</span>
                    <span v-if="book?.current_missing">上次章节已移除</span>
                    <span v-if="book?.downloaded">已下载 {{book.downloaded}} 章</span>
                    <span v-if="book?.follow">追更中</span>
                    <strong v-if="book?.fresh">{{book.fresh}} 章新内容</strong>
                  </div>
                  <small v-else>已移入回收站 · 恢复后可阅读</small>
                  <p v-if="(r.description||book?.description)&&(!i||(r.description||book?.description)!==(list[0].result.description||list[0].book?.description))" class="novel-excerpt">{{r.description||book?.description}}</p>
                  <small v-if="book?.state?.updated_at&&book.current_title&&!book.current_missing" class="clip" :title="book.current_title">读至 · {{book.current_title}}</small>
                  <small v-if="r.latest||r.updated||book?.latest" class="clip" :title="r.latest||book?.latest||r.updated">最新 · {{r.latest||book?.latest||r.updated}}</small>
                  <button v-if="list.length>1&&r===list[0].result" class="online-link novel-versions" :aria-expanded="expanded.includes(id)" @click="toggle(id)">{{versionLabel(list)}}<ChevronUp v-if="expanded.includes(id)"/><ChevronDown v-else/></button>
                </div>
                <div class="online-actions">
                  <button v-if="canRead&&r.book_id" class="primary" @click="emit('open',r.book_id)">继续阅读</button>
                  <button :class="canRead?'online-link':'novel-view'" @click="emit('detail',r)">{{removed?'回收站 · 查看':inLibrary?'已入架 · 查看':'查看目录'}}<ArrowRight v-if="!canRead"/></button>
                </div>
              </article>
            </div>
          </div>
          <div v-if="!pending.length&&!grouped.length&&(!errors.length||results.length)" class="blank">
            <template v-if="author||status">
              <h2>没有符合筛选条件的书</h2><button @click="clearFilters">清除筛选</button>
            </template>
            <template v-else>
              <h2>{{awaitingQuery?'关键词已带入，点击搜索后才会发给书源':searched?'没有找到匹配的书':'搜索已启用的书源'}}</h2>
              <p>{{searched?'试试更短的书名、作者名，或换一个来源。':'输入书名或作者，搜索结果会显示在这里。'}}</p>
              <button class="online-link" @click="emit('platforms')">前往官方平台<ArrowRight/></button>
            </template>
          </div>
          <div class="online-actions pager" v-if="searched&&canPage">
            <button v-if="changedQuery" @click="search(1)">搜索新关键词</button>
            <template v-else>
              <button :disabled="page===1||!!pending.length" @click="search(page-1)">上一页</button><small>第 {{page}} 页</small>
              <button :disabled="!results.length||!!pending.length||page>=1000" @click="search(page+1)">下一页</button>
            </template>
          </div>
        </template>
      </template>

      <template v-else-if="section==='updates'">
        <p v-if="checking" role="status" class="online-message">正在检查目录…</p>
        <p class="novel-hint" v-if="listReady"><span>追更 {{followed.length}} 本</span><span>只在光猫运行时检查目录，不自动下载正文。</span></p>
        <article v-for="b in following" :key="b.id" class="novel-row novel-update">
          <button class="novel-cover" :aria-label="'查看《'+b.title+'》详情，'+(sourceNames.get(b.source_id)||b.source_name)" @click="emit('detail',b.id)"><Cover :book="cover(b)"/></button>
          <div class="novel-summary">
            <h3>{{b.title}} <strong v-if="b.fresh">{{b.fresh}} 章新内容</strong></h3>
            <div class="novel-byline"><span v-if="b.author&&b.author!==b.source_name">{{b.author}}</span><span>{{sourceNames.get(b.source_id)||b.source_name}}</span><span v-if="b.follow&&updateFilter==='all'">追更中</span></div>
            <p v-if="b.state?.updated_at&&b.current_title" class="clip" :title="b.current_title">读至 · {{b.current_title}}</p>
            <p v-if="b.latest" class="clip" :class="{newest:b.fresh}" :title="b.latest">最新 · {{b.latest}}</p>
            <div class="novel-flags">
              <span v-if="!b.fresh&&b.checked&&b.source_enabled&&!b.error">暂无新章</span>
              <span>{{b.checked?dateLabel(b.checked)+' 检查':'尚未检查'}}</span>
              <span v-if="b.downloaded">已下载 {{b.downloaded}} 章</span>
              <span v-else-if="b.source_enabled">{{b.allow_download?'支持离线':'仅在线阅读'}}</span>
              <span v-if="b.current_missing">原章节已移除，请从目录选择</span>
            </div>
            <small class="online-warning" v-if="b.error||!b.source_enabled">{{b.source_enabled?b.error:'来源已停用，可从目录打开已下载的章节。'}}</small>
          </div>
          <div class="online-actions">
            <button class="online-link" @click="emit('detail',b.id)">目录</button>
            <button v-if="b.source_enabled" class="plain" :disabled="updatesLocked" @click="run(()=>check(b.id))">{{b.error?'重试检查':'检查更新'}}</button>
            <button v-else class="plain" @click="emit('sources')">管理书源</button>
            <button class="plain" :disabled="updatesLocked||(!b.follow&&!b.source_enabled)" @click="run(()=>follow(b))">{{b.follow?'取消追更':'加入追更'}}</button>
            <button v-if="b.source_enabled&&!b.current_missing" class="primary" @click="emit('open',b.id)">继续阅读<ArrowRight/></button>
          </div>
        </article>
        <div class="blank" v-if="listReady&&!listError&&!listLoading&&!following.length">
          <BookOpen/><h2>{{updateFilter==='fresh'?'追更的书暂无新章节':updateFilter==='all'?'还没有网络小说':'还没有追更的书'}}</h2>
          <button v-if="updateFilter==='fresh'&&followed.length" @click="updateFilter='following'">查看追更中的书</button>
          <button v-else-if="books.length" @click="updateFilter='all'">从网络书籍中选择</button>
          <template v-else><p>把喜欢的网络小说加入书架，就能在这里追更。</p><button class="primary" @click="emit('discover')">去找书<ArrowRight/></button></template>
        </div>
      </template>

      <template v-else>
        <p v-if="pollError" class="online-message online-warning" role="alert">{{pollError}}</p>
        <p v-else-if="!polled" role="status">正在读取下载列表…</p>
        <section v-for="{id,list,visible,done,active,paused,failed,damaged,issue} in visibleQueues" :key="id" class="novel-queue"
          :class="{failed:failed||damaged,paused:paused&&!active,complete:done===list.length}">
          <article class="novel-row">
            <div class="novel-summary">
              <h3>{{list[0].title}} <span v-if="done===list.length" class="queue-done"><Check/>已完成</span></h3>
              <div class="novel-flags">
                <span>{{taskSource(list[0])}}</span><span>已下载 {{done}} / {{list.length}} 章</span>
                <span v-if="active">{{active}} 章进行中</span><span v-if="paused">{{paused}} 章暂停</span>
                <strong v-if="failed">{{failed}} 章失败</strong><strong v-if="damaged">{{damaged}} 章待修复</strong>
              </div>
              <progress :value="done" :max="list.length" :aria-label="list[0].title+'下载任务进度'" :aria-valuetext="'已下载 '+done+' / '+list.length+' 章'"/>
              <small class="queue-issue" v-if="issue">{{issue}}<template v-if="!expanded.includes(id)"> · 展开章节明细查看失败项</template></small>
            </div>
            <div class="online-actions">
              <button class="plain" v-if="visible.some(t=>t.status==='waiting'||t.status==='running')" :disabled="running||!!pollError" @click="run(()=>action(id,'pause'))">暂停</button>
              <button class="online-link" v-if="visible.some(t=>t.status==='paused'&&t.can_retry)" :disabled="running||!!pollError" @click="run(()=>action(id,'resume'))">继续</button>
              <button class="retry" v-if="visible.some(t=>t.status==='failed'&&t.can_retry)" :disabled="running||!!pollError" @click="run(()=>action(id,'retry'))">重试失败项</button>
              <button class="plain" @click="emit('detail',id)">查看目录</button>
              <button class="plain" :aria-expanded="expanded.includes(id)" @click="toggle(id)">{{expanded.includes(id)?'收起':'章节明细'}}<ChevronUp v-if="expanded.includes(id)"/><ChevronDown v-else/></button>
            </div>
          </article>
          <div class="novel-jobs" v-if="expanded.includes(id)">
            <article v-for="t in visible" :key="t.chapter_id">
              <div>{{t.chapter}}<small v-if="t.error&&t.status!=='done'" :class="{'online-warning':t.status==='failed'}">{{t.status==='failed'?'':'上次失败 · '}}{{t.error}}</small>
                <small v-if="t.damaged&&!t.can_retry">无法重下，可从备份恢复</small>
                <small v-else-if="!t.can_retry&&(t.status==='failed'||t.status==='paused')">{{t.missing?'原站已移除此章。':'请在书源管理中核对启用状态和离线授权。'}}</small>
              </div>
              <small :class="{'online-warning':t.status==='failed'}">{{t.damaged&&t.status==='failed'?'待修复':labels[t.status]}}</small>
              <button v-if="t.status!=='done'&&(t.can_retry||t.status==='waiting'||t.status==='running')" :disabled="running||!!pollError" @click="run(()=>action(id,t.status==='paused'?'resume':t.status==='failed'?'retry':'pause',t.chapter_id))">{{t.status==='paused'?'继续':t.status==='failed'?'重试':'暂停'}}</button>
            </article>
          </div>
        </section>
        <div v-if="polled&&!pollError&&!queues.length" class="blank">
          <Download/><h2>暂无下载任务</h2><p>打开支持离线的书，在详情里下载当前章、指定章节、未读章节或整本。</p>
          <button class="primary" @click="emit('discover')">去找书<ArrowRight/></button>
        </div>
        <div v-else-if="polled&&!pollError&&!visibleQueues.length" class="blank">
          <h2>没有符合条件的下载任务</h2><button @click="taskFilter='all'">查看全部任务</button>
        </div>
      </template>
    </div>
  </section>
</template>
<style scoped src="../novel-discovery.css"></style>
