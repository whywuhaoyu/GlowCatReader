<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowRight,BookOpen,Check,ChevronDown,ChevronUp,Download,RefreshCw} from 'lucide-vue-next'
import {api} from '../api'
import {sourceLabels} from '../book_shelf'
import {activePlatform} from '../platforms'
import {dateLabel,friendlyError,type NetworkBook,type NovelTask} from '../online'
import {canShow,coverMode,inPrivate,privacy,privacyVersion} from '../privacy'
import Cover from './Cover.vue'
import ResultPager from './ResultPager.vue'

const props=defineProps<{generation:string;section:'updates'|'downloads';catalog:NetworkBook[];inactive?:boolean}>()
const emit=defineEmits<{detail:[target:string];open:[key:string];sources:[];discover:[];changed:[]}>()
const savedBooks=ref<NetworkBook[]>([]),savedTasks=ref<NovelTask[]>([])
const listTitle=ref<HTMLElement>(),pageRoot=ref<HTMLElement>()
const expanded=ref<string[]>([]),errors=ref<string[]>([]),message=ref('')
const running=ref(false),scheduled=ref(false)
const page=ref(1),pageSize=ref(24),chapterPages=ref<Record<string,number>>({})
const area=computed(()=>inPrivate.value?'private':'notice')
const books=computed(()=>savedBooks.value.filter(b=>canShow(b,'novel',area.value)))
const tasks=computed(()=>savedTasks.value.filter(t=>canShow(t,'novel',area.value)))
const updateFilters={following:'追更中',fresh:'有新章节',all:'全部网络书籍'}
const taskFilters={all:'全部任务',active:'进行中',paused:'已暂停',failed:'失败',done:'已完成'}
const updateFilter=ref<keyof typeof updateFilters>('following'),taskFilter=ref<keyof typeof taskFilters>('all')
const labels={waiting:'等待中',running:'下载中',paused:'已暂停',done:'已完成',failed:'失败'}
const catalogById=computed(()=>new Map(props.catalog.map(b=>[b.id,b])))
// 即便本机封面地址也可能委托书源联网取图，找书和详情统一使用本地题名插画。
function cover(b:NetworkBook){return {...b,cover_url:null}}
const sourceNames=computed(()=>sourceLabels([...props.catalog,...books.value]))
function taskSource(task:NovelTask){
  const source=catalogById.value.get(task.book_id)?.source_id
  return source&&sourceNames.value.get(source)||task.source_name
}
const checking=ref(false),listReady=ref(false),listLoading=ref(false),listError=ref('')
const updatesLocked=computed(()=>running.value||!listReady.value||listLoading.value||!!listError.value)
const pollError=ref(''),polled=ref(false),polling=ref(false)
let pollRequest:AbortController|undefined,failures=0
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
  }).sort((a,b)=>Number(!!b.active)-Number(!!a.active)||Number(!!(b.failed||b.damaged))-Number(!!(a.failed||a.damaged))||
    Number(a.done===a.list.length)-Number(b.done===b.list.length))
})
const visibleQueues=computed(()=>queues.value.filter(q=>q.visible.length))
let serial=0,tick=0,listRequest=0
const total=computed(()=>props.section==='updates'?following.value.length:visibleQueues.value.length)
const start=computed(()=>(page.value-1)*pageSize.value)
const updatePage=computed(()=>following.value.slice(start.value,start.value+pageSize.value))
const downloadPage=computed(()=>visibleQueues.value.slice(start.value,start.value+pageSize.value))
function go(n:number){
  page.value=n
  if(pageRoot.value)pageRoot.value.scrollTop=0
  listTitle.value?.focus({preventScroll:true})
}
function chapterPage(id:string,count:number){
  return Math.min(chapterPages.value[id]||1,Math.max(1,Math.ceil(count/24)))
}
function chapterSlice(id:string,rows:NovelTask[]){
  const first=(chapterPage(id,rows.length)-1)*24
  return rows.slice(first,first+24)
}
watch(total,n=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(n/pageSize.value)))})
watch([taskFilter,updateFilter],()=>{
  page.value=1;chapterPages.value={};expanded.value=[];message.value='';errors.value=[]
})
const hidden=()=>props.inactive||document.hidden||!!activePlatform.value
const post=(route:string,params:object={})=>api('/online-books/'+route,{generation:props.generation,...params})
async function refresh(){
  if(props.section==='downloads')return false
  const request=++listRequest
  listLoading.value=true;listError.value=''
  try{
    const data=await api<{items:NetworkBook[];scheduled:boolean}>('/online-books')
    if(request!==listRequest)return false
    savedBooks.value=data.items.filter(b=>!b.removed)
    scheduled.value=data.scheduled
    listReady.value=true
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
    if(savedTasks.value.filter(t=>t.status==='done').length!==list.filter(t=>t.status==='done').length)emit('changed')
    savedTasks.value=list;pollError.value='';polled.value=true;failures=0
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
async function check(key=''){
  const token=serial
  const list=key?[key]:followed.value.filter(b=>b.source_enabled).map(b=>b.id)
  if(!list.length)return
  checking.value=true
  const issues:string[]=[]
  let added=0
  try{
    // 手动检查仅包括当前书架。切换私密状态后不再发送余下的请求。
    for(const book_id of list){
      try{
        const r=await post('updates/check',{book_id})
        added+=r.added;issues.push(...r.errors)
      }catch(e){
        if(list.length===1)throw e
        issues.push(friendlyError(e))
      }
      if(token!==serial)return
    }
    checking.value=false
    message.value=(issues.length?'部分检查未完成，已确认新增 ':key?'本书检查完成，新增 ':'追更检查完成，合计新增 ')+added+' 章。'
    errors.value=key?issues:issues.length?['有 '+issues.length+' 本检查未完成，可在对应书目查看原因并重试。']:[]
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
  if(!inactive&&props.section==='updates')void refresh()
  visibility()
})
function stop(){
  serial++;listRequest++;pausePoll()
  running.value=checking.value=false
  listLoading.value=listReady.value=scheduled.value=false;listError.value=''
  savedBooks.value=[];savedTasks.value=[]
  failures=0;polled.value=false;pollError.value=''
}
watch([()=>props.section,()=>props.generation,inPrivate,privacyVersion],async()=>{
  stop()
  page.value=1;chapterPages.value={}
  if(pageRoot.value)pageRoot.value.scrollTop=0
  updateFilter.value='following';taskFilter.value='all'
  errors.value=[];message.value='';expanded.value=[]
  if(props.section==='downloads')await poll()
  else await refresh()
},{immediate:true,flush:'sync'})
onBeforeUnmount(()=>{stop();document.removeEventListener('visibilitychange',visibility)})
defineExpose({refresh,sourceNames})
</script>
<template>
  <section ref="pageRoot" class="ui online-page novels">
    <div class="novel-body">
      <h2 ref="listTitle" class="novel-heading" tabindex="-1">{{section==='updates'?'小说追更':'小说下载'}}</h2>
      <header v-if="section==='updates'" class="online-head">
        <div class="online-filter" role="group" aria-label="筛选追更">
          <button v-for="(label,k) in updateFilters" :key="k" :aria-pressed="updateFilter===k" @click="updateFilter=k">{{label}}</button>
        </div>
        <label class="online-actions"><input type="checkbox" :checked="scheduled" :disabled="updatesLocked" @click.prevent="run(schedule)">每 6 小时检查</label>
        <button class="primary" :disabled="updatesLocked||privacy.localOnly||!followed.some(b=>b.source_enabled)" @click="run(()=>check())"><RefreshCw/>检查追更</button>
      </header>
      <header v-else-if="section==='downloads'" class="online-head">
        <div class="online-filter" role="group" aria-label="筛选下载任务">
          <button v-for="(label,k) in taskFilters" :key="k" :aria-pressed="taskFilter===k" @click="taskFilter=k">{{label}}</button>
        </div>
        <small v-if="polled">{{queues.length}} 本 · 已下载 {{count(tasks,'done')}} 章</small>
        <button :disabled="running||polling" @click="run(poll)"><RefreshCw/>刷新</button>
      </header>
      <p class="online-message" v-if="message" role="status">{{message}}</p>
      <div v-if="errors.length" class="online-message online-warning novel-errors" role="alert">
        <div><p v-for="(e,index) in errors" :key="index">{{e}}</p></div>
      </div>
      <p v-if="listLoading&&!listReady" class="online-message" role="status">正在读取追更列表…</p>
      <div v-else-if="listError" role="alert" class="online-message online-warning">
        {{listReady?'列表刷新失败，当前显示上次结果。':'追更列表读取失败。'}}{{listError}}
        <button :disabled="running" @click="reloadList">仅刷新列表</button>
      </div>

      <template v-if="section==='updates'">
        <p v-if="checking" role="status" class="online-message">正在检查目录…</p>
        <p class="novel-hint" v-if="listReady"><span>追更 {{followed.length}} 本</span><span>只在光猫运行时检查目录，不自动下载正文。</span></p>
        <article v-for="b in updatePage" :key="b.id" class="novel-row novel-update">
          <button class="novel-cover" :aria-label="'查看《'+b.title+'》详情，'+(sourceNames.get(b.source_id)||b.source_name)" @click="emit('detail',b.id)"><Cover v-if="coverMode(b,'novel')==='show'" :book="cover(b)"/><BookOpen v-else/></button>
          <div class="novel-summary">
            <h3>{{b.title}} <strong v-if="b.fresh">{{b.fresh}} 章新内容</strong></h3>
            <div class="novel-byline"><span v-if="b.author&&b.author!==b.source_name">{{b.author}}</span><span>{{sourceNames.get(b.source_id)||b.source_name}}</span><span v-if="b.follow&&updateFilter==='all'">追更中</span></div>
            <p v-if="b.state?.updated_at&&b.current_title" class="clip" :title="b.current_title">读至 · {{b.current_title}}</p>
            <p v-if="b.latest" class="clip" :class="{newest:b.fresh}" :title="b.latest">最新 · {{b.latest}}</p>
            <div class="novel-flags">
              <span v-if="!b.fresh&&b.checked&&b.source_enabled&&!b.error">暂无新章</span>
              <span v-if="b.last_success&&b.last_success!==b.checked">上次成功 {{dateLabel(b.last_success)}}</span>
              <span v-if="b.withdrawn">{{b.withdrawn}} 章撤下</span>
              <span v-if="b.renamed">{{b.renamed}} 章改名</span>
              <span v-if="b.finished">已完结</span>
              <span>{{b.checked?dateLabel(b.checked)+' 检查':'尚未检查'}}</span>
              <span v-if="b.downloaded">已下载 {{b.downloaded}} 章</span>
              <span v-else-if="b.source_enabled">{{b.allow_download?'支持离线':'仅在线阅读'}}</span>
              <span v-if="b.current_missing">原章节已移除，请从目录选择</span>
            </div>
            <small class="online-warning" v-if="b.error||!b.source_enabled">{{b.source_enabled?b.error:'来源已停用，可从目录打开已下载的章节。'}}</small>
          </div>
          <div class="online-actions">
            <button class="online-link" @click="emit('detail',b.id)">目录</button>
            <button v-if="b.source_enabled" class="plain" :disabled="updatesLocked||privacy.localOnly" @click="run(()=>check(b.id))">{{b.error?'重试检查':'检查更新'}}</button>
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
        <section v-for="{id,list,visible,done,active,paused,failed,damaged,issue} in downloadPage" :key="id" class="novel-queue"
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
            <article v-for="t in chapterSlice(id,visible)" :key="t.chapter_id">
              <div>{{t.chapter}}<small v-if="t.error&&t.status!=='done'" :class="{'online-warning':t.status==='failed'}">{{t.status==='failed'?'':'上次失败 · '}}{{t.error}}</small>
                <small v-if="t.damaged&&!t.can_retry">无法重下，可从备份恢复</small>
                <small v-else-if="!t.can_retry&&(t.status==='failed'||t.status==='paused')">{{t.missing?'原站已移除此章。':'请在书源管理中核对启用状态和离线授权。'}}</small>
              </div>
              <small :class="{'online-warning':t.status==='failed'}">{{t.damaged&&t.status==='failed'?'待修复':labels[t.status]}}</small>
              <button v-if="t.status!=='done'&&(t.can_retry||t.status==='waiting'||t.status==='running')" :disabled="running||!!pollError" @click="run(()=>action(id,t.status==='paused'?'resume':t.status==='failed'?'retry':'pause',t.chapter_id))">{{t.status==='paused'?'继续':t.status==='failed'?'重试':'暂停'}}</button>
            </article>
            <ResultPager v-if="visible.length>24" :page="chapterPage(id,visible.length)" :total="visible.length" :size="24" fixed label="章节明细分页" @page="chapterPages[id]=$event"/>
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
      <ResultPager v-if="total>12" :page="page" :total="total" :size="pageSize" @page="go" @size="pageSize=$event;go(1)"/>
    </div>
  </section>
</template>
<style scoped src="../novel-discovery.css"></style>
<style scoped>
.novel-heading:focus{outline:none}
</style>
