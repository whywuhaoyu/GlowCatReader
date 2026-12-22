<script setup lang="ts">
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {BookOpen,ChevronDown,ChevronUp,Download,RefreshCw,Search,Settings2} from 'lucide-vue-next'
import {api} from '../api'
import {normalize} from '../book_shelf'
import {activePlatform} from '../platforms'
import {dateLabel,friendlyError,type NetworkBook,type NovelResult,type NovelTask,type Source} from '../online'
import AppSelect from './AppSelect.vue'
const props=defineProps<{generation:string;section:'discover'|'updates'|'downloads';from?:NetworkBook}>()
const emit=defineEmits<{detail:[target:string|NovelResult];open:[key:string];sources:[];changed:[];clear:[]}>()
const sources=ref<Source[]>([]),books=ref<NetworkBook[]>([]),tasks=ref<NovelTask[]>([])
const query=ref(''),author=ref(''),site=ref(''),status=ref(''),results=ref<NovelResult[]>([])
const expanded=ref<string[]>([]),pending=ref<string[]>([]),errors=ref<string[]>([]),message=ref('')
const running=ref(false),scheduled=ref(false),searched=ref(false),page=ref(1),showAll=ref(false)
const labels={waiting:'等待中',running:'下载中',paused:'已暂停',done:'已完成',failed:'失败'}
const enabled=computed(()=>sources.value.filter(s=>s.enabled&&s.id!==props.from?.source_id))
const options=computed(()=>[{value:'',label:'全部来源'},...enabled.value.map(s=>({value:s.id,label:s.name}))])
const submitted=ref({word:'',source:''})
const changedQuery=computed(()=>submitted.value.word!==query.value.trim()||submitted.value.source!==site.value)
const onShelf=(r:NovelResult)=>!!r.book_id&&!r.removed
const checking=ref(false),refreshFailed=ref(false)
const pollError=ref(''),polled=ref(false),polling=ref(false)
let pollRequest:AbortController|undefined,failures=0
const canPage=computed(()=>enabled.value.some(s=>s.kind==='legado'&&(!site.value||site.value===s.id)))
const grouped=computed(()=>{
  const groups=new Map<string,NovelResult[]>()
  // 首页轮流展示各站作品，慢站返回时仍按书源管理中的顺序排列。
  const ranked=searched.value?results.value:[]
  if(!searched.value){
    const feeds=new Map<string,NovelResult[]>()
    for(const s of enabled.value)if(s.builtin)feeds.set(s.id,[])
    let longest=0
    for(const r of results.value)longest=Math.max(longest,feeds.get(r.source)?.push(r)??0)
    for(let i=0;i<longest;i++)for(const feed of feeds.values())if(feed[i])ranked.push(feed[i])
  }
  for(const r of ranked){
    if(author.value&&!normalize(r.author||'').includes(normalize(author.value)))continue
    if(status.value==='latest'&&!r.latest&&!r.updated||status.value==='shelf'&&!onShelf(r))continue
    const id=r.author?normalize(r.title)+'|'+normalize(r.author):r.source+'|'+r.url
    const list=groups.get(id)||[]
    list.push(r);groups.set(id,list)
  }
  return Array.from(groups.entries())
})
const following=computed(()=>books.value.filter(b=>!b.removed&&(showAll.value||b.follow)).sort((a,b)=>b.fresh-a.fresh))
const queues=computed(()=>{
  const out=new Map<string,NovelTask[]>()
  for(const t of tasks.value){const list=out.get(t.book_id)||[];list.push(t);out.set(t.book_id,list)}
  return Array.from(out.entries())
})
let serial=0,tick=0
const post=(route:string,params:object={})=>api('/online-books/'+route,{generation:props.generation,...params})
async function refresh(){
  const token=serial
  const data=await api<{items:NetworkBook[];scheduled:boolean}>('/online-books')
  if(token!==serial)return
  books.value=data.items;scheduled.value=data.scheduled;refreshFailed.value=false
}
async function poll(){
  if(pollRequest||props.section!=='downloads'||document.hidden||activePlatform.value)return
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
      if(!document.hidden&&!activePlatform.value)tick=window.setTimeout(poll,1600*2**Math.min(failures,3))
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
async function search(n=1,discover=false){
  if(n!==1&&changedQuery.value)n=1
  if(n===1)submitted.value={word:query.value.trim(),source:site.value}
  const {word,source}=submitted.value,token=++serial
  const jobs=enabled.value.filter(s=>(!source||s.id===source)&&(!discover||s.builtin))
  page.value=n;results.value=[];expanded.value=[];errors.value=[];message.value=''
  pending.value=jobs.map(s=>s.name);searched.value=!discover
  async function work(){
    while(jobs.length&&token===serial){
      const src=jobs.shift()!
      try{
        const list=await api<NovelResult[]>('/novel-sources/search',{source:src.id,query:word,page:n})
        if(token===serial)results.value.push(...list)
      }catch(e){if(token===serial)errors.value.push(src.name+' · '+friendlyError(e))}
      finally{if(token===serial)pending.value=pending.value.filter(s=>s!==src.name)}
    }
  }
  await Promise.all(Array.from({length:Math.min(4,jobs.length)},work))
}
async function enable(){
  const ids=sources.value.filter(s=>s.builtin).map(s=>s.id)
  await api('/novel-sources/rules/change',{ids,enabled:true,generation:props.generation})
  sources.value=await api('/novel-sources')
  emit('changed');site.value=query.value='';running.value=false;await search(1,true)
}
function selectSite(){
  author.value='';status.value=''
  void search(1,!query.value.trim()&&!site.value)
}
async function check(key=''){
  const token=serial
  checking.value=true;refreshFailed.value=false
  try{
    const r=await post('updates/check',{book_id:key})
    if(token!==serial)return
    checking.value=false;message.value='检查完成，新增 '+r.added+' 章。';errors.value=r.errors
    try{await refresh();if(token===serial)emit('changed')}
    catch{if(token===serial)refreshFailed.value=true}
  }finally{if(token===serial)checking.value=false}
}
async function reloadAfterCheck(){
  if(running.value)return
  const token=serial
  running.value=true
  try{await refresh();if(token===serial)emit('changed')}
  catch{if(token===serial)refreshFailed.value=true}
  finally{if(token===serial)running.value=false}
}
async function follow(b:NetworkBook){
  await post(b.id+'/follow',{enabled:!b.follow});await refresh();emit('changed')
}
async function schedule(){
  await post('updates/schedule',{enabled:!scheduled.value});await refresh()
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
  if(document.hidden||activePlatform.value)pausePoll()
  else void poll()
}
document.addEventListener('visibilitychange',visibility)
watch(activePlatform,visibility)
function stop(){
  serial++;pausePoll();pending.value=[];running.value=checking.value=refreshFailed.value=false
  failures=0;polled.value=false;pollError.value='';tasks.value=[]
}
watch(()=>[props.section,props.from?.id,props.generation],async()=>{
  stop();const token=serial
  errors.value=[];message.value='';expanded.value=[];site.value=author.value=status.value='';searched.value=false
  try{
    if(props.section==='discover'){
      query.value=props.from?.title||''
      sources.value=await api<Source[]>('/novel-sources')
      if(token!==serial)return
      if(enabled.value.length)void search(1,!props.from)
      else results.value=[]
    }else if(props.section==='updates')await refresh()
    else await poll()
  }catch(e){if(token===serial)errors.value=[friendlyError(e)]}
},{immediate:true})
onBeforeUnmount(()=>{stop();document.removeEventListener('visibilitychange',visibility)})
defineExpose({refresh})
</script>
<template>
  <section class="ui online-page novels">
    <header class="online-head">
      <h1>{{section==='discover'?'发现小说':section==='updates'?'我的追更':'下载管理'}}</h1>
      <small v-if="section==='discover'">已启用 {{enabled.length}} 个{{from?'其他':''}}来源</small>
      <small v-else-if="section==='updates'">追更 {{books.filter(s=>s.follow).length}} 本</small>
      <small v-else-if="polled">{{queues.length}} 本 · 已下载 {{count(tasks,'done')}} 章</small>
      <button v-if="section==='discover'" @click="emit('sources')"><Settings2/>管理书源</button>
      <template v-if="section==='updates'">
        <label class="online-actions"><input type="checkbox" :checked="scheduled" :disabled="running" @change="run(schedule)">每 6 小时检查</label>
        <button :disabled="running||!books.some(b=>b.follow)" @click="run(()=>check())"><RefreshCw/>检查追更</button>
      </template>
      <button v-if="section==='downloads'" :disabled="running||polling" @click="run(poll)"><RefreshCw/>刷新</button>
    </header>
    <template v-if="section==='discover'">
      <div v-if="from" class="online-message">为《{{from.title}}》查找其他来源。原书来自{{from.source_name}}，进度和笔记单独保留。 <button class="online-link" @click="emit('clear')">退出换源</button></div>
      <form class="novel-search" @submit.prevent="search()">
        <AppSelect v-model="site" label="搜索来源" :options="options" searchable @change="selectSite"/>
        <input v-model="query" type="search" aria-label="搜索网络小说" placeholder="搜索书名或作者" maxlength="160">
        <button class="primary" :disabled="!enabled.length"><Search/>搜索</button>
      </form>
      <div class="online-filter" v-if="enabled.length">
        <button v-for="(label,k) in {'':'全部作品',latest:'有更新信息',shelf:'已入架'}" :key="k" :aria-pressed="status===k" @click="status=k">{{label}}</button>
        <input v-model="author" type="search" placeholder="筛选作者" aria-label="筛选作者">
      </div>
      <p v-if="pending.length" role="status" class="online-message">正在搜索 {{pending.join('、')}}…</p>
      <div v-if="!enabled.length" class="blank">
        <BookOpen/><h2>{{from?'尚未启用其他来源':'选择你的第一份书源'}}</h2>
        <p>内置来源有中文名著、原创奇幻、悬疑故事和日文小说。可在「管理书源」按站启用，或导入阅读 3 静态规则。</p>
        <div class="online-actions"><button class="primary" v-if="!from&&sources.some(s=>s.builtin)" :disabled="running" @click="run(enable)">启用内置书源</button><button @click="emit('sources')">管理与导入</button></div>
      </div>
      <h3 v-else-if="grouped.length">{{searched?'搜索结果':'书源精选'}} · {{grouped.length}} 项</h3>
      <div v-for="[id,list] in grouped" :key="id" class="novel-result">
        <article v-for="r in expanded.includes(id)?list:list.slice(0,1)" :key="r.source+r.url">
          <div><h3>{{r.title}}</h3><small>{{r.author&&r.author!==r.source_name?r.author+' · ':''}}{{r.source_name}}</small></div>
          <span v-if="r.updated||r.latest">{{r.latest||r.updated}}</span>
          <button v-if="list.length>1&&r===list[0]" class="online-link" @click="toggle(id)">{{list.length}} 个来源<ChevronUp v-if="expanded.includes(id)"/><ChevronDown v-else/></button>
          <button @click="emit('detail',r)">{{r.removed?'回收站 · 查看':onShelf(r)?'已入架 · 查看':'查看目录'}}</button>
        </article>
      </div>
      <p v-if="enabled.length&&!pending.length&&!grouped.length" class="blank">{{searched?'没有符合条件的结果，可换个关键词再试。':'输入书名，搜索已启用的书源。'}}</p>
      <div class="online-actions pager" v-if="searched&&canPage">
        <button v-if="changedQuery" @click="search(1)">搜索新关键词</button>
        <template v-else>
          <button :disabled="page===1||!!pending.length" @click="search(page-1)">上一页</button><small>第 {{page}} 页</small>
          <button :disabled="!results.length||!!pending.length||page>=1000" @click="search(page+1)">下一页</button>
        </template>
      </div>
    </template>
    <template v-if="section==='updates'">
      <p v-if="checking" role="status" class="online-message">正在检查目录…</p>
      <p v-if="refreshFailed" role="alert" class="online-warning">已检查，列表刷新失败。<button :disabled="running" @click="reloadAfterCheck">仅刷新列表</button></p>
      <div class="online-filter">
        <button :aria-pressed="!showAll" @click="showAll=false">追更中</button><button :aria-pressed="showAll" @click="showAll=true">全部网络书籍</button>
        <small>只在光猫运行时检查目录，不自动下载正文。</small>
      </div>
      <article v-for="b in following" :key="b.id">
        <div><h3>{{b.title}} <span class="online-tag" v-if="b.fresh">{{b.fresh}} 章新内容</span></h3>
          <small>{{b.source_name}} · 最新 {{b.latest}} · {{dateLabel(b.checked)||'尚未检查'}}</small>
          <small class="online-warning" v-if="b.error||!b.source_enabled">{{b.source_enabled?b.error:'来源已停用'}}</small>
        </div>
        <div class="online-actions"><button @click="emit('detail',b.id)">目录</button>
          <button :disabled="running||!b.source_enabled" @click="run(()=>check(b.id))">检查更新</button>
          <button :disabled="running||!b.source_enabled" @click="run(()=>follow(b))">{{b.follow?'取消追更':'加入追更'}}</button>
          <button class="primary" @click="emit('open',b.id)">继续阅读</button>
        </div>
      </article>
      <div class="blank" v-if="!following.length"><RefreshCw/><h2>还没有{{showAll?'网络小说':'追更的书'}}</h2>
        <button v-if="!showAll&&books.length" @click="showAll=true">从网络书籍中选择</button><p v-else>在「发现小说」中选择作品，加入书架后即可追更。</p>
      </div>
    </template>
    <template v-if="section==='downloads'">
      <p v-if="pollError" class="online-warning" role="alert">{{pollError}}</p>
      <p v-else-if="!polled" role="status">正在读取下载列表…</p>
      <div v-for="[id,list] in queues" :key="id" class="novel-queue">
        <article>
          <div><h3>{{list[0].title}}</h3><small>{{list[0].source_name}} · 已下载 {{count(list,'done')}} / {{list.length}} 章{{list.some(t=>t.damaged)?' · '+list.filter(t=>t.damaged).length+' 章待修复':''}}{{list.some(t=>t.status==='failed'&&!t.damaged)?' · '+list.filter(t=>t.status==='failed'&&!t.damaged).length+' 章失败':''}}</small></div>
          <progress :value="count(list,'done')" :max="list.length" aria-label="整本下载进度"/>
          <div class="online-actions">
            <button v-if="count(list,'waiting')+count(list,'running')" @click="run(()=>action(id,'pause'))">暂停</button>
            <button v-if="list.some(t=>t.status==='paused'&&t.can_retry)" @click="run(()=>action(id,'resume'))">继续</button>
            <button v-if="list.some(t=>t.status==='failed'&&t.can_retry)" @click="run(()=>action(id,'retry'))">重试失败项</button>
            <button @click="emit('detail',id)">查看目录</button>
            <button @click="toggle(id)">{{expanded.includes(id)?'收起':'章节明细'}}</button>
          </div>
        </article>
        <template v-if="expanded.includes(id)">
          <article v-for="t in list" :key="t.chapter_id"><div>{{t.chapter}}<small v-if="t.error" class="online-warning">{{t.error}}</small></div>
            <small v-if="t.damaged&&!t.can_retry">无法重下，可从备份恢复</small>
            <small>{{t.damaged&&t.status==='failed'?'待修复':labels[t.status]}}</small><button v-if="t.status!=='done'&&(t.can_retry||t.status==='waiting'||t.status==='running')" @click="run(()=>action(id,t.status==='paused'?'resume':t.status==='failed'?'retry':'pause',t.chapter_id))">{{t.status==='paused'?'继续':t.status==='failed'?'重试':'暂停'}}</button>
          </article>
        </template>
      </div>
      <div v-if="polled&&!pollError&&!queues.length" class="blank"><Download/><h2>暂无下载任务</h2><p>打开书籍详情，在允许离线的来源中选择当前章、指定章节、未读章节或整本。</p></div>
    </template>
    <p class="online-message" v-if="message" role="status">{{message}}</p>
    <p v-for="e in errors" :key="e" class="online-message online-warning" role="alert">{{e}}</p>
  </section>
</template>
<style scoped>
.novels .novel-search{display:grid;grid-template-columns:minmax(148px,22%) 1fr auto;gap:10px;margin-bottom:18px}
.novels .online-filter input{width:174px;margin-left:auto}
.novels article{display:flex;align-items:center;gap:14px;padding:17px 0;border-bottom:1px solid var(--ui-line)}
.novels article>div:first-child{flex:1;min-width:90px;overflow-wrap:anywhere}
.novels article small{display:block;font-size:13px;line-height:1.7;margin-top:4px}
.novels article>span{color:var(--ui-accent);max-width:30%;font-size:13px;overflow-wrap:anywhere}
.novels progress{max-width:18%;accent-color:var(--ui-accent)}
.novels .pager{justify-content:center;padding-top:18px}
</style>
