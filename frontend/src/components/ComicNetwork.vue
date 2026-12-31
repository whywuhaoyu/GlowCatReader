<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {cycleDialogFocus} from '../shelf_layout'
import {supportsComicUpdates} from '../comic_pages'
import ResultPager from './ResultPager.vue'
import DownloadLedger,{type Transfer} from './DownloadLedger.vue'
import {canShow,coverMode,inPrivate,privacy,privacyVersion,type Rating} from '../privacy'
import {BookOpen,ChevronDown,Download,FolderOpen,Pause,Play,RefreshCw,X} from 'lucide-vue-next'
import {api,native} from '../api'
import AppSelect from './AppSelect.vue'

const steps=['站点','搜索','详情','目录','图片']
const step=ref(1),fieldRules=ref<Record<string,any>>({}),sample=ref(''),verified=ref<any>()
const fields:Record<number,Record<string,string>>={
  2:{search:'搜索地址，关键词用 {query} 代替',results:'结果列表',resultsTitle:'漫画名称',resultsUrl:'详情链接'},
  3:{title:'作品名称（可选）',author:'作者（可选）',description:'简介（可选）'},
  4:{chapters:'章节列表',chaptersTitle:'章节名称',chaptersUrl:'章节链接'},
  5:{images:'图片列表',imagesUrl:'图片地址'}
}
const props=defineProps<{generation?:string;tab:'updates'|'downloads'|'detail'|'editor',inactive?:boolean,comic?:any,library?:{id:string;favorite:number;trashed:number;count:number;downloads:number;archived_downloads?:number}[]}>()
const emit=defineEmits<{manage:[];downloads:[];updates:[];import:[];refresh:[],open:[id:string],trash:[id:string],read:[id:string,chapterId:string]}>()
const types:Record<string,string>={site:'自定义站点',opds:'Komga / Kavita / OPDS',webdav:'WebDAV',direct:'文件直链'}
const labels:Record<string,string>={running:'下载中',waiting:'等待中',done:'已完成',paused:'已暂停',failed:'失败',cancelled:'已取消'}
const example={format:'html',search:'/search?q={query}',results:'.//a[@class="book"]',resultsTitle:'text',resultsUrl:'@href',chapters:'.//a[@class="chapter"]',chaptersTitle:'text',chaptersUrl:'@href',images:'.//img[@class="page"]',imagesUrl:'@src',reverse:false}
const jsonExample={format:'json',search:'/api/search?q={query}',results:'data.items',resultsTitle:'title',resultsUrl:'url',chapters:'data.chapters',chaptersTitle:'name',chaptersUrl:'url',images:'data.pages',imagesUrl:'url',reverse:false}
const pageRoot=ref<HTMLElement>()
const rawUpdates=ref<any[]>([]),rawTasks=ref<any[]>([]),chosen=ref<string[]>([])
type Volume={id:string;source_id:string;rating?:Rating;title:string;status:string;received:number;total:number;error:string;extension:string;chapters:{title:string;pages:number;sha256:string}[];comic_id:string;offline:''|'available'|'missing'|'trashed'|'detached';can_reacquire:boolean}
const offlineLabels={available:'可离线阅读',missing:'本机文件缺失，无法离线阅读',trashed:'漫画已移入回收站',detached:'原漫画已不在书架'}
const rawVolumes=ref<Volume[]>([])
const area=computed(()=>inPrivate.value?'private':'notice')
function allowed(row:{comic_id?:string;source_id?:string;rating?:Rating}){
  return canShow({id:row.comic_id,source_id:row.source_id,rating:row.rating},'comic',area.value)
}
const updates=computed(()=>rawUpdates.value.filter(allowed))
const tasks=computed(()=>rawTasks.value.filter(allowed))
const volumes=computed(()=>rawVolumes.value.filter(allowed))
const page=ref(1),volumePage=ref(1),chapterPages=ref<Record<string,number>>({}),pageSize=ref(24),freshOnly=ref(false)
function turn(n:number){
  page.value=n
  if(pageRoot.value)pageRoot.value.scrollTop=0
}
function listPage<T>(items:T[],index:number,size:number){
  const start=(Math.max(1,Math.min(index,Math.ceil(items.length/size)))-1)*size
  return items.slice(start,start+size)
}
const proof=ref<{url:string;title:string}>(),proofDialog=ref<HTMLDialogElement>()
function previewPage(t:Volume,index:number,page:number){
  proof.value={url:'/api/comics/downloads/volumes/'+encodeURIComponent(t.id)+'/preview/'+index+'/'+page,
    title:t.chapters[index].title+' · 第 '+(page+1)+' 页'}
  proofDialog.value?.showModal()
}
const form=ref<any>({}),modal=ref(''),message=ref(''),error=ref(''),busy=ref(false)
const sheet=ref<HTMLDialogElement>(),sourceName=ref<HTMLInputElement>()
watch(modal,async value=>{
  sheet.value?.close()
  if(!value)return
  await nextTick()
  if(modal.value!==value)return
  sheet.value?.showModal()
  if(value==='source')sourceName.value?.focus()
})
const discardSource=ref<HTMLDialogElement>()
const afterDiscard=ref<()=>void>()
let sourceEdited=false
function closeSheet(after?:()=>void){
  if(busy.value||discardSource.value?.open)return
  if(modal.value==='source'&&sourceEdited){
    afterDiscard.value=after
    discardSource.value?.showModal()
    return
  }
  modal.value='';form.value={}
  after?.()
}
function resolveSource(discard:boolean){
  const after=afterDiscard.value
  afterDiscard.value=undefined
  discardSource.value?.close()
  if(!discard)return
  sourceEdited=false
  closeSheet(after)
}
const location=ref(''),filter=ref(''),showLocation=ref(false)
const taskFilters=computed(()=>{
  const totals=new Map<string,number>()
  for(const task of [...volumes.value,...tasks.value])totals.set(task.status,(totals.get(task.status)??0)+1)
  return Object.entries({'':'全部',...labels,ready:'待入架'}).map(([key,label])=>({
    key,label,count:key?(totals.get(key)??0):volumes.value.length+tasks.value.length
  }))
})
const sub=computed(()=>rawUpdates.value.find(x=>x.comic_id===props.comic?.id))
const volumeResults=computed(()=>volumes.value.filter(t=>!filter.value||t.status===filter.value))
const available=computed(()=>props.comic?.chapters.filter((c:any)=>!c.downloaded&&!c.missing)||[])
const tasksShown=computed(()=>tasks.value.filter(t=>!filter.value||t.status===filter.value))
const free=ref<number|null>(null),used=ref(0)
const latestFirst=ref(false),pollError=ref('')
watch([filterResults,inPrivate,privacyVersion],()=>{
  chapterPages.value={};page.value=volumePage.value=1
  proofDialog.value?.close();proof.value=undefined
  message.value=error.value=''
})
function filterResults(){return [freshOnly.value,filter.value,latestFirst.value,props.tab]}

type NetworkActivity={generation:string;scheduled:boolean;paused:boolean}
const activity=ref<NetworkActivity>()
async function toggleActivity(key:'scheduled'|'paused'){
  const current=activity.value,id=serial
  if(!current||key==='paused'&&outdated.value)return
  const result=await get('activity',{generation:current.generation,[key]:!current[key]})
  if(id!==serial)return
  activity.value=result
  if(key==='paused')await pollAfterAction()
}
const collection=computed(()=>new Map(props.library?.map(item=>[item.id,item])))
const subscriptions=computed(()=>updates.value.filter(u=>u.favorite&&supportsComicUpdates(u.mode)).sort((a,b)=>
  (!latestFirst.value?Number(!!b.added)-Number(!!a.added):0)||b.updated_at.localeCompare(a.updated_at)))
const checkable=computed(()=>subscriptions.value.filter(u=>u.enabled))
const withUpdates=computed(()=>subscriptions.value.filter(s=>s.added>0).length)
const shownFollows=computed(()=>subscriptions.value.filter(u=>!freshOnly.value||u.added>0))
const groups=computed(()=>{
  const map=new Map<string,any[]>()
  for(const row of tasksShown.value){
    const tasks=map.get(row.comic_id)||[]
    tasks.push(row);map.set(row.comic_id,tasks)
  }
  return Array.from(map,([id,items])=>({id,items:items.sort((a,b)=>Number(b.status==='failed')-Number(a.status==='failed')||a.position-b.position),title:items[0].series,
    complete:collection.value.has(id)?Math.max(0,(collection.value.get(id)?.downloads??0)-(collection.value.get(id)?.archived_downloads??0)):items.filter(t=>t.status==='done'&&!t.missing).length,
    archived:collection.value.get(id)?.archived_downloads||0,total:collection.value.get(id)?.count??items.length}))
})
const date=(s:string)=>s?new Date(s).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'尚未检查'
const size=(n:number)=>n>=1073741824?(n/1073741824).toFixed(1)+' GB':n<1024*1024?Math.round(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'
const get=(url:string,body?:any)=>api('/comics/'+url,body)
let tick=0,serial=0,updatesSeq=0,failures=0
const activityError=ref(''),loaded=ref(false),polling=ref(false)
const outdated=computed(()=>!!pollError.value||!!activityError.value||!loaded.value)
let pending:Promise<void>|undefined,controller:AbortController|undefined,unfocused=false
function requestSourceLeave(next:()=>void){
  if(modal.value==='source')closeSheet(next)
  else next()
}
defineExpose({requestSourceLeave,edit})
let testRevision=0
let drafts:Partial<Record<'html'|'json',Record<string,any>>>={}
// 只记是否编辑，不另行复制或持久化表单内的登录信息。
watch([form,fieldRules],()=>{if(modal.value==='source')sourceEdited=true},{deep:true,flush:'sync'})
watch([form,fieldRules,sample,step,modal],()=>{
  testRevision++;verified.value=undefined
  if(modal.value==='source')error.value=''
},{deep:true,flush:'sync'})
watch(modal,current=>{
  if(!current){drafts={};fieldRules.value={};sample.value=''}
},{flush:'sync'})
function switchFormat(format:'html'|'json'){
  const previous=fieldRules.value.format==='json'?'json':'html'
  if(format===previous||busy.value)return
  drafts[previous]={...fieldRules.value}
  fieldRules.value={...(drafts[format]||(format==='json'?jsonExample:example))}
}
async function testField(){
  verified.value=undefined
  const revision=++testRevision
  try{
    const result=await get('sources/check-rule',{source:{...form.value,rules:fieldRules.value},step:step.value,query:sample.value})
    if(revision===testRevision)verified.value=result
  }catch(e){
    if(revision===testRevision)error.value=steps[step.value-1]+'测试失败，请重试。'+(e instanceof Error?e.message:'')
  }
}
async function run(handler:()=>Promise<void>,keepResults=false){
  if(busy.value)return
  busy.value=true
  if(!keepResults)error.value=message.value=''
  const current=serial
  try{await handler()}catch(e){if(current===serial)error.value=e instanceof Error?e.message:'操作失败'}
  finally{if(current===serial)busy.value=false}
}
const visible=()=>props.tab==='downloads'&&!props.inactive&&!document.hidden&&!unfocused
// 操作期间的轮询可能还是提交前的快照。先废弃它，再读取操作后的实际队列。
function pollAfterAction(){
  controller?.abort()
  pending=undefined
  if(!visible())pollError.value='任务状态已变化，返回后将重新读取。'
  return poll()
}
function poll():Promise<void>{
  if(pending)return pending
  if(!visible())return Promise.resolve()
  clearTimeout(tick)
  const id=serial,signal=(controller=new AbortController()).signal
  polling.value=true
  pending=Promise.allSettled([
    api<any[]>('/comics/downloads',undefined,signal),
    api<Volume[]>('/comics/downloads/volumes',undefined,signal),
    activity.value?Promise.resolve(activity.value):api<NetworkActivity>('/comics/activity',undefined,signal)
  ]).then(([result,files,queue])=>{
    if(id!==serial||signal.aborted)return
    if(queue.status==='fulfilled'){
      activity.value??=queue.value
      activityError.value=''
    }else activityError.value='暂时无法读取队列开关，正在重试。'
    if(result.status==='fulfilled'){
      const complete=new Set(rawTasks.value.filter(t=>t.status==='done').map(t=>t.chapter_id))
      if(result.value.some(t=>t.status==='done'&&!complete.has(t.chapter_id)))emit('refresh')
      rawTasks.value=result.value
    }
    if(files.status==='fulfilled')rawVolumes.value=files.value
    if(result.status==='fulfilled'&&files.status==='fulfilled'){
      loaded.value=true;pollError.value=''
    }else{
      const detail=files.status==='rejected'?files.reason?.message:''
      pollError.value=detail?.startsWith('整卷下载队列')?detail:
        (loaded.value?'下载列表刷新失败，部分内容仍为上次结果。':'下载列表读取失败。')+'正在重试。'
    }
    failures=pollError.value||activityError.value?Math.min(failures+1,4):0
  }).finally(()=>{
    if(id!==serial||controller?.signal!==signal)return
    pending=undefined;controller=undefined;polling.value=false
    if(visible())tick=window.setTimeout(poll,1500*2**Math.max(0,failures-1))
  })
  return pending
}
function visibility(){
  if(!visible()){clearTimeout(tick);controller?.abort()}
  else void poll()
}
function blur(){unfocused=true;visibility()}
function focus(){unfocused=false;visibility()}
onMounted(()=>{
  document.addEventListener('visibilitychange',visibility)
  window.addEventListener('blur',blur)
  window.addEventListener('focus',focus)
})
async function usage(){
  const id=serial
  const dir=await get('downloads/location')
  if(id!==serial)return
  location.value=dir.path;free.value=dir.free;used.value=dir.used
}
function reset(){
  serial++;clearTimeout(tick);controller?.abort();controller=undefined;pending=undefined
  polling.value=false;failures=0;loaded.value=false;rawTasks.value=[];rawVolumes.value=[];showLocation.value=false
  activity.value=undefined;activityError.value=pollError.value='';filter.value='';busy.value=false;modal.value='';form.value={}
}
async function changeQueue(path:string,body:object){
  const id=serial
  try{return await get(path,body)}
  finally{if(id===serial)await pollAfterAction()}
}
async function volumeAction(item:Volume,action:'pause'|'retry'|'add'){
  if(outdated.value||action==='retry'&&privacy.value.localOnly)return
  const id=serial
  const result=await changeQueue('downloads/volumes/action',{id:item.id,action,generation:activity.value?.generation})
  if(id!==serial)return
  if(result.id&&action==='add'){emit('refresh');emit('open',result.id)}
}
async function refreshUpdates(){
  const id=serial,seq=++updatesSeq
  const result=await get('updates')
  if(id===serial&&seq===updatesSeq)rawUpdates.value=result
}
watch(()=>props.library,()=>{
  if(props.tab==='updates'&&!busy.value)void refreshUpdates().catch(()=>{error.value='追更状态暂时无法刷新，请重新打开追更页。'})
})
watch([()=>props.tab,()=>props.comic?.id,()=>props.comic?.favorite,()=>props.inactive,inPrivate,privacyVersion],()=>{
  reset()
  if(props.inactive)return
  run(async()=>{
    if(props.tab==='updates'){
      const id=serial
      activity.value=undefined
      const result=await get('activity')
      if(id!==serial)return
      activity.value=result
    }
    if(props.tab==='downloads'){
      void poll()
      await usage()
    }else if(props.tab==='detail'||props.tab==='updates')await refreshUpdates()
  })
},{immediate:true,flush:'sync'})
onBeforeUnmount(()=>{
  sheet.value?.close()
  document.removeEventListener('visibilitychange',visibility)
  window.removeEventListener('blur',blur)
  window.removeEventListener('focus',focus)
  reset()
})
function edit(src?:any){
  const item=src?{...src}:{kind:'opds',enabled:false,name:'',url:''}
  form.value={...item}
  step.value=1;sample.value='';verified.value=null
  drafts={}
  fieldRules.value={...(item.rules?.search?item.rules:example)}
  error.value=message.value=''
  sourceEdited=false
  modal.value='source'
}
async function save(){
  const body={...form.value,generation:props.generation,rules:form.value.kind==='site'?fieldRules.value:{}}
  const saved=await get('sources/save',body)
  emit('refresh')
  form.value={};modal.value='';message.value=saved.allow_download===false?
    (body.kind==='direct'&&body.enabled?'文件直链已保存。在发现漫画中点击「查看下载」核对许可与文件信息。':'已保存。仅在原站明确允许下载时，到漫画源管理中确认授权。'):body.enabled?'已保存来源，可测试连接或前往发现漫画。':'已保存来源，启用后可测试连接。'
}
async function check(id=''){
  const generation=serial
  const list=id?[id]:checkable.value.map(u=>u.comic_id)
  if(!list.length){message.value='暂无可检查的连载，请核对收藏和来源状态。';return}
  const issues:string[]=[]
  let added=0,lastRefresh=0
  for(const key of list){
    if(generation!==serial)return
    try{
      const result=await get('updates/check',{id:key})
      added+=result.added;issues.push(...result.errors)
    }catch(e){
      if(list.length===1)throw e
      issues.push(e instanceof Error?e.message:'检查失败')
    }
    if(generation!==serial)return
    if(key===list.at(-1)||Date.now()-lastRefresh>1500){
      await refreshUpdates()
      if(generation!==serial)return
      lastRefresh=Date.now()
    }
  }
  if(added)emit('refresh')
  message.value='检查完成，新增 '+added+' 话。'
  error.value=issues.length?(id?issues.join(' · '):issues.length+' 部检查失败，请查看对应作品的提示。'):''
}
async function download(id:string,chapters?:string[],onlyNew=false){
  const r=await get('downloads',{id,chapters,new:onlyNew})
  modal.value=''
  message.value=r.task?'已将整卷加入下载管理。':r.count||r.queued?
    '新增排队 '+r.count+' 话'+(r.queued?'，已有 '+r.queued+' 话在队列中':'')+'。':'没有待下载章节。'
  emit('refresh')
}
async function setDir(reset=false){
  const path=reset?'':(await native<string[]>('pick_comics',{folder:true}))[0]
  if(!reset&&!path)return
  const dir=await get('downloads/location',{path})
  location.value=dir.path;free.value=dir.free;used.value=dir.used
  message.value='新任务将写入所选目录，原有文件保持原位置。'
}
function action(t:any,status:string){
  if(outdated.value||status==='waiting'&&privacy.value.localOnly)return
  run(()=>changeQueue('downloads/action',{chapter_id:t.chapter_id,status,generation:props.generation}))
}
function batch(status:'pause'|'paused'|'failed',bookId?:string){
  if(outdated.value||status!=='pause'&&privacy.value.localOnly)return
  const keys=tasksShown.value.filter(t=>!bookId||t.comic_id===bookId).filter(t=>status==='pause'?['running','waiting'].includes(t.status):t.status===status&&t.can_retry!==0&&t.can_retry!==false).map(t=>t.chapter_id)
  if(!keys.length)return
  run(()=>changeQueue('downloads/action',{generation:props.generation,chapter_ids:keys,status:status==='pause'?'paused':'waiting',from_status:status==='pause'?undefined:status}))
}
const groupPage=computed(()=>listPage(groups.value,page.value,pageSize.value))
const transfers=computed<Transfer[]>(()=>groupPage.value.map(({id,items,title,complete,archived,total})=>{
  const row=items[0],failed=items.filter(t=>t.status==='failed').length
  const active=items.some(t=>['running','waiting'].includes(t.status))
  const paused=items.some(t=>t.status==='paused')
  const canResume=(status:string)=>items.some(t=>t.status===status&&t.can_retry!==0&&t.can_retry!==false)
  return {id,book:{id,title,author:'',format:'漫画',source_id:row.source_id,rating:row.rating,source_name:row.source_name,cover_url:null},
    done:complete,total,label:failed?failed+' 话失败':active?activity.value?.paused?'队列暂停':'正在下载':paused?'已暂停':complete===total&&total?'已完成':'下载明细',
    warning:!!failed,pause:active,resume:canResume('paused'),retry:canResume('failed'),
    note:[items.length+' 个任务',archived&&'撤下后保留 '+archived+' 话'].filter(Boolean).join(' · ')}
}))
function choose(kind:string){chosen.value=available.value.filter((c:any)=>kind==='all'||kind==='unread'&&!c.is_read||kind==='new'&&c.is_new).map((c:any)=>c.id)}
</script>

<template>
<section ref="pageRoot" class="cn" :class="{'cn-editor':tab==='editor','cn-library':tab==='updates'||tab==='downloads','cn-detail':tab==='detail'}">
  <div v-if="!modal&&(busy||error||message)" class="cn-feedback" role="status">{{busy?'正在处理，请稍候…':[message,error].filter(Boolean).join(' ')}}</div>
  <template v-if="tab==='editor'"></template>
  <template v-else-if="tab==='updates'">
    <div class="cn-heading">
      <div><p>{{activity?.scheduled?'每六小时检查一次已启用来源中的收藏连载。':'仅在你主动检查时查找新话。'}}</p></div>
      <label class="cn-check" v-if="activity"><input type="checkbox" :disabled="busy" :checked="activity.scheduled" @change="run(()=>toggleActivity('scheduled'))"/>后台追更</label>
      <button class="primary" :disabled="busy||privacy.localOnly||!checkable.length" @click="run(()=>check())"><RefreshCw/>全部检查更新</button>
    </div>
    <div v-if="subscriptions.length" class="cn-actions cn-filter" role="group" aria-label="追更排序">
      <button :aria-pressed="!latestFirst" @click="latestFirst=false">有新话优先</button>
      <button :aria-pressed="latestFirst" @click="latestFirst=true">按更新时间</button>
      <button :aria-pressed="freshOnly" @click="freshOnly=!freshOnly">只看有新话</button>
      <small>共 {{subscriptions.length}} 部 · {{withUpdates}} 部有新话</small>
    </div>
    <article v-for="u in listPage(shownFollows,page,pageSize)" :key="u.comic_id" class="cn-row cn-follow">
      <button class="cn-jacket" :aria-label="'查看《'+u.title+'》章节'" @click="emit('open',u.comic_id)">
        <img v-if="coverMode(u,'comic')!=='hide'" loading="lazy" :class="{'cn-muted-cover':coverMode(u,'comic')==='blur'}" :src="'/api/comics/cover/'+u.comic_id" alt=""/>
        <BookOpen v-else/>
      </button>
      <div class="cn-title">
        <h2>{{u.title}} <span v-if="u.added">新增 {{u.added}} 话</span></h2>
        <small>{{u.source}}{{u.completed==null?'':u.completed?' · 已完结':' · 连载中'}} · {{u.total-u.read_count?'还有 '+(u.total-u.read_count)+' 话未读':u.completed?'已看完':'已追平'}} · 离线 {{u.downloaded}} / {{u.total}} 话</small>
        <p><template v-if="u.current_title">读到 {{u.current_title}} · 第 {{u.page+1}} 页　</template><template v-if="u.latest">最新 {{u.latest}}</template></p>
        <small :class="{'cn-warning':!u.enabled}">{{u.enabled?'':'来源已停用 · '}}{{u.last_success?'上次成功检查 '+date(u.last_success):'暂无成功检查记录'}}</small>
        <small v-if="u.renamed||u.withdrawn||u.revised" class="cn-changes">
          <span v-if="u.renamed">改名 {{u.renamed}} 话</span><span v-if="u.withdrawn">撤下 {{u.withdrawn}} 话</span>
          <span v-if="u.current_missing">上次阅读的话已撤下</span><span v-if="u.revised">{{u.revised}} 话页序变化，保留了本机副本</span>
        </small>
        <small v-if="u.error" class="cn-warning">{{u.error}}</small>
      </div>
      <div class="cn-actions">
        <button v-if="u.enabled" :disabled="busy||privacy.localOnly" @click="run(()=>check(u.comic_id))">{{u.error?'重试检查':'检查更新'}}</button>
        <button v-if="!u.enabled" @click="emit('manage')">管理图源</button>
        <button v-if="u.added&&u.allow_download" :disabled="!u.enabled||busy" @click="run(()=>download(u.comic_id,undefined,true))">下载新增</button>
        <button @click="emit('open',u.comic_id)">查看章节</button>
        <button v-if="u.next_unread&&u.read_count" class="primary" @click="emit('read',u.comic_id,u.next_unread)">阅读下一未读话</button>
      </div>
    </article>
    <ResultPager v-if="shownFollows.length>12" :total="shownFollows.length" :size="pageSize" :page="page" @page="turn" @size="pageSize=$event;turn(1)"/>
    <div v-if="freshOnly&&subscriptions.length&&!shownFollows.length" class="ui blank"><h2>追更的漫画暂无新话</h2><button @click="freshOnly=false">查看全部追更</button></div>
    <div v-if="!busy&&!error&&!subscriptions.length" class="ui blank">
      <RefreshCw aria-hidden="true"/><h2>还没有追更的漫画</h2>
      <p>在「发现漫画」中收藏连载，新话和检查结果会显示在这里。</p>
    </div>
  </template>
  <template v-else-if="tab==='downloads'">
    <div class="cn-heading">
      <div>
        <small v-if="location">离线文件占用 {{size(used)}} · 当前磁盘剩余 {{free===null?'暂不可用':size(free)}}</small>
      </div>
      <div class="cn-actions">
        <button v-if="activity" :disabled="busy||outdated" @click="run(()=>toggleActivity('paused'))">
          <Play v-if="activity.paused"/><Pause v-else/>{{activity.paused?'继续下载队列':'暂停下载队列'}}
        </button>
        <button :disabled="polling" @click="poll"><RefreshCw/>{{pollError||activityError?'重试读取任务':'刷新任务'}}</button>
        <button :aria-expanded="showLocation" @click="showLocation=!showLocation"><FolderOpen/>下载位置<ChevronDown/></button>
      </div>
    </div>
    <section v-if="showLocation" class="cn-location" aria-label="下载位置">
      <div>
        <p dir="ltr">{{location||'暂时无法读取下载位置'}}</p>
        <small>更改目录只影响新任务，原有文件保持原位置。</small>
      </div>
      <div class="cn-actions">
        <button :disabled="busy" @click="run(usage)">刷新占用</button>
        <button :disabled="busy" @click="run(()=>setDir())">选择下载目录</button>
        <button :disabled="busy" @click="run(()=>setDir(true))">恢复默认</button>
      </div>
    </section>
    <nav class="cn-actions cn-filter" aria-label="任务状态">
      <button v-for="{key,label,count} in taskFilters" :key="key" :aria-pressed="filter===key" @click="filter=key">
        {{label}}<small v-if="count" aria-hidden="true">{{count}}</small>
      </button>
      <small v-if="loaded">当前结果 · {{volumeResults.length}} 卷 · {{tasksShown.length}} 话</small>
    </nav>
    <div v-if="activity?.paused" role="status" class="cn-feedback">下载队列已暂停。继续队列后，单独暂停的章节仍会保留。</div>
    <div v-if="pollError" class="cn-feedback" role="alert">{{pollError}}</div>
    <div v-if="activityError" class="cn-feedback" role="alert">{{activityError}}</div>
    <div v-if="outdated&&loaded" class="cn-feedback" role="status">任务状态待核对，刷新成功后可继续操作。</div>
    <div v-if="!loaded&&!pollError" class="cn-feedback" role="status">正在读取下载列表…</div>
    <section v-if="volumeResults.length" class="cn-group">
      <h3>整卷下载</h3>
      <article class="cn-row" v-for="t in listPage(volumeResults,volumePage,12)" :key="t.id">
        <div class="cn-title"><strong>{{t.title}}</strong>
          <small :class="{'cn-warning':t.status==='failed'}">{{t.status==='ready'?'已校验 · 待入架':labels[t.status]}} · {{size(t.received)}} / {{t.total?size(t.total):'大小未知'}}</small>
          <small v-if="t.error" class="cn-warning">{{t.error}}</small>
          <small v-if="t.offline">{{offlineLabels[t.offline]}}{{t.offline==='missing'&&!t.can_reacquire?'。请先启用来源并核对下载授权。':''}}</small>
          <progress v-if="t.status==='running'" :aria-label="'下载 '+t.title" :max="t.total||1" :value="t.total?t.received:undefined"/>
          <details v-if="t.chapters.length"><summary>{{t.extension.slice(1).toUpperCase()}} · {{t.chapters.length}} 章 · {{t.chapters.reduce((sum,c)=>sum+c.pages,0)}} 页 · 查看页序和校验值</summary>
            <div v-for="(c,i) in t.chapters" :key="i" class="cn-actions">
              <small>{{i+1}}. {{c.title}} · {{c.pages}} 页</small>
              <template v-if="t.status==='ready'">
                <button @click="previewPage(t,i,0)">预览首页</button>
                <button v-if="c.pages>1" @click="previewPage(t,i,c.pages-1)">预览末页</button>
              </template>
            </div>
            <small>SHA-256 · {{t.chapters[0].sha256}}</small>
          </details>
        </div>
        <button v-if="t.status==='ready'" class="primary" :disabled="busy||outdated||!activity" @click="run(()=>volumeAction(t,'add'))">确认入架</button>
        <template v-else-if="t.status==='done'">
          <button v-if="t.offline==='trashed'" @click="emit('trash',t.comic_id)">前往回收站</button>
          <button v-else-if="t.offline==='missing'&&!t.can_reacquire" @click="emit('manage')">管理漫画源</button>
          <button v-else-if="t.offline!=='detached'" @click="emit('open',t.comic_id)">{{t.offline==='missing'?'前往详情重新获取':'查看章节'}}</button>
        </template>
        <button v-else-if="['waiting','running'].includes(t.status)" :disabled="busy||outdated||!activity" @click="run(()=>volumeAction(t,'pause'))">暂停</button>
        <button v-else :disabled="busy||outdated||privacy.localOnly||!activity" @click="run(()=>volumeAction(t,'retry'))">重新下载</button>
      </article>
    </section>
    <ResultPager v-if="volumeResults.length>12" :total="volumeResults.length" :size="12" :page="volumePage" label="整卷分页" fixed @page="volumePage=$event;pageRoot?.scrollTo(0,0)"/>
    <dialog ref="proofDialog" class="ui new-work cn-preview" aria-label="入架前预览" @close="proof=undefined">
      <div class="sheet" v-if="proof">
        <header class="sheet-top"><h2>{{proof.title}}</h2><button class="icon" aria-label="关闭预览" @click="proofDialog?.close()"><X/></button></header>
        <div class="sheet-body"><img :src="proof.url" alt="预览加载失败，请确认卷册完整后再入架。"></div>
      </div>
    </dialog>
    <h3 v-if="tasksShown.length">按话下载</h3>
    <div v-if="tasksShown.length" class="cn-actions cn-batch">
      <small>仅操作筛选内的 {{groups.length}} 部漫画，共 {{tasksShown.length}} 话</small>
      <button :disabled="busy||outdated||!tasksShown.some(t=>['waiting','running'].includes(t.status))" @click="batch('pause')">暂停筛选内任务</button>
      <button :disabled="busy||outdated||privacy.localOnly||!tasksShown.some(t=>t.status==='paused'&&t.can_retry!==0&&t.can_retry!==false)" @click="batch('paused')">继续已暂停</button>
      <button :disabled="busy||outdated||privacy.localOnly||!tasksShown.some(t=>t.status==='failed'&&t.can_retry!==0&&t.can_retry!==false)" @click="batch('failed')">重试失败任务</button>
    </div>
    <DownloadLedger v-if="groupPage.length" family="comic" :entries="transfers" :busy="busy||outdated"
      @action="(id,action)=>batch(action==='retry'?'failed':action==='resume'?'paused':'pause',id)" @detail="emit('open',$event)" v-slot="{id}">
     <template v-for="group in groupPage" :key="group.id">
      <section v-if="group.id===id" class="cn-group">
    <article v-for="t in listPage(group.items,chapterPages[group.id]||1,24)" :key="t.chapter_id" class="cn-row">
      <div class="cn-title"><strong>{{t.title}}</strong>
        <small :class="{'cn-warning':t.status==='failed'}">{{activity?.paused&&t.status==='waiting'?'队列暂停':labels[t.status]}} · {{t.done}} / {{t.page_count}} 页 · {{size(t.size)}} {{t.speed?size(t.speed)+'/s':''}}</small>
        <progress v-if="!['done','cancelled'].includes(t.status)" :aria-label="'下载 '+t.title" :max="t.page_count||1" :value="t.page_count?t.done:undefined"/>
        <small v-if="t.error" class="cn-warning">{{t.error}}</small>
        <small v-if="t.retry_reason&&t.retry_reason!==t.error" class="cn-warning">{{t.retry_reason}}</small>
        <small v-else-if="t.missing&&t.status!=='done'">原站已撤下这一话，暂时无法继续下载</small>
      </div>
      <button v-if="t.status==='done'" @click="emit('read',t.comic_id,t.chapter_id)"><BookOpen/>阅读</button>
      <template v-else><button v-if="['running','waiting'].includes(t.status)" :disabled="busy||outdated" @click="action(t,'paused')"><Pause/>暂停</button>
        <button v-else :disabled="busy||outdated||privacy.localOnly||t.can_retry===0||t.can_retry===false" @click="action(t,'waiting')"><Play/>{{t.status==='failed'?'重试':'继续'}}</button>
        <button v-if="t.status!=='cancelled'" :disabled="busy||outdated" @click="action(t,'cancelled')">取消</button></template>
    </article>
        <ResultPager v-if="group.items.length>24" :total="group.items.length" :size="24" :page="chapterPages[group.id]||1" label="分话明细" fixed @page="chapterPages[group.id]=$event"/>
      </section>
     </template>
    </DownloadLedger>
    <ResultPager v-if="groups.length>12" :total="groups.length" :size="pageSize" :page="page" label="漫画任务分页" @page="turn" @size="pageSize=$event;turn(1)"/>
    <div v-if="loaded&&!pollError&&!tasksShown.length&&!volumeResults.length" class="ui blank">
      <Download aria-hidden="true"/>
      <template v-if="filter&&(tasks.length||volumes.length)">
        <h2>当前筛选下没有任务</h2>
        <button @click="filter=''">查看全部任务</button>
      </template>
      <template v-else>
        <h2>暂无下载任务</h2>
        <p>在支持离线阅读的漫画详情中，选择要下载的章节或整部漫画。</p>
      </template>
    </div>
  </template>
  <div v-else-if="sub" class="cn-actions">
    <small v-if="!sub.enabled">来源已停用，已下载的章节仍可阅读。</small>
    <small v-if="!sub.allow_download">此来源仅支持在线阅读。</small>
    <button v-if="sub.mode==='file'&&sub.allow_download" :disabled="!sub.enabled||!available.length||busy" @click="run(()=>download(comic.id))">{{available.length?'重新获取文件':'已离线保存'}}</button>
    <template v-else-if="sub.mode!=='file'">
      <button v-if="sub.allow_download" :disabled="!sub.enabled||!available.length" @click="choose('unread');modal='chapters'"><Download/>{{available.length?'下载章节':'已全部下载'}}</button>
      <template v-if="supportsComicUpdates(sub.mode)"><button :disabled="busy||privacy.localOnly||!sub.enabled" @click="run(()=>check(comic.id))"><RefreshCw/>检查更新</button>
      <label v-if="comic.favorite&&sub.allow_download" class="cn-check"><input type="checkbox" :checked="!!sub.auto" :disabled="busy||!sub.enabled" @change="run(async()=>{await get('updates/auto',{id:comic.id,auto:!sub.auto});await refreshUpdates()})"/>自动下载新话</label></template>
    </template>
  </div>

  <dialog ref="discardSource" class="cm-dialog" aria-labelledby="cm-source-discard" @cancel.prevent="resolveSource(false)" @keydown.tab="cycleDialogFocus">
    <header><h2 id="cm-source-discard">放弃未保存的漫画源设置？</h2></header>
    <div class="cm-dialog-body">离开后，本次填写的来源信息和规则不会保留。</div>
    <footer><button autofocus class="primary" @click="resolveSource(false)">继续编辑</button>
      <button @click="resolveSource(true)">{{afterDiscard?'放弃修改并离开':'放弃修改'}}</button></footer>
  </dialog>
  <Teleport to="body">
      <dialog v-if="modal" ref="sheet" class="modal cn-overlay" aria-modal="true" aria-label="漫画网络设置"
        @cancel.prevent="closeSheet()" @keydown.tab="cycleDialogFocus" @click.self="closeSheet()">
        <header><h2>{{modal==='chapters'?'下载章节':form.id?'编辑漫画源':'新建漫画源'}}</h2>
          <button aria-label="关闭" :disabled="busy" @click="closeSheet()"><X/></button></header>
        <div class="modal-scroll cn-form">
          <p v-if="error||busy" role="status">{{busy?'正在处理…':error}}</p>
          <template v-if="modal==='source'">
            <label>来源类型<AppSelect v-model="form.kind" label="来源类型" :disabled="!!form.id" :options="Object.keys(types).map(value=>({value,label:types[value]}))"/></label>
            <label>名称<input ref="sourceName" autofocus v-model.trim="form.name" placeholder="例如 我的漫画服务器"/></label>
            <label>{{form.kind==='direct'?'漫画文件直链':'来源地址'}}<input v-model.trim="form.url" type="url" :placeholder="form.kind==='opds'?'https://example.org/opds/v1.2/catalog':'https://example.org/'"/></label>
            <small v-if="form.kind==='opds'">请填写 OPDS 1.x 目录地址，支持按页读取扩展。Kavita 地址里的密钥用 {token} 代替。</small>
            <small v-if="form.kind==='direct'">支持公开的 ZIP、CBZ、RAR、CBR、7Z、CB7 或 PDF 直链，最大 4 GB。启用后请在发现漫画核对许可和大小。关联过整卷的直链需另建来源才能更换文件。</small>
            <label>额外图片域名<input v-model.trim="form.domains" placeholder="如 img.example.org，多个域名用英文逗号分隔"/></label>
            <label v-if="['opds','webdav'].includes(form.kind)" class="cn-check"><input type="checkbox" v-model="form.lan"/>这是我信任的局域网服务器（允许 HTTP）</label>
            <template v-if="form.kind==='site'">
              <nav class="cn-actions" aria-label="漫画源配置步骤">
                <button v-for="(title,i) in steps" :key="title" :aria-pressed="step===i+1" :disabled="busy" @click="step=i+1;verified=null;error=''">{{i+1}} {{title}}</button>
              </nav>
              <div class="cn-actions" v-if="step===1"><strong>站点类型</strong>
                <button :aria-pressed="fieldRules.format!=='json'" :disabled="busy" @click="switchFormat('html')">HTML 网页</button>
                <button :aria-pressed="fieldRules.format==='json'" :disabled="busy" @click="switchFormat('json')">JSON 接口</button>
              </div>
              <small>{{fieldRules.format==='json'?'使用点分字段路径，例如 data.items。当前对象可用 . 表示。':'使用 ElementPath 路径，例如 .//a、@href 或 text。只提取页面已有内容。'}}</small>
              <label v-if="step>1">测试关键词<input v-model="sample" placeholder="填写能搜到结果的关键词"/></label>
              <label v-for="(name,key) in fields[step]" :key="key">{{name}}<input v-model="fieldRules[key]"/></label>
              <label v-if="step===4" class="cn-check"><input type="checkbox" v-model="fieldRules.reverse"/>将倒序章节改为正序</label>
              <div class="cn-actions"><button :disabled="busy||!form.name||!form.url" @click="run(testField)">测试{{steps[step-1]}}</button>
              <button v-if="step<5" :disabled="busy" @click="step++;verified=null;error=''">下一步</button></div>
              <div v-if="verified" role="status">{{verified.message}}</div>
              <img v-if="verified?.cover" :src="verified.cover" alt="测试章节首图"/>
            </template>
            <details><summary>本机登录凭据（可选）</summary>
              <p>留空保留当前凭据。更换或清空后会暂停下载，需重新确认离线许可。凭据由 Windows 加密保存在本机，不随书库备份。</p>
              <label>账号<input v-model="form.user" :disabled="form.clear" autocomplete="off"/></label>
              <label>密码<input v-model="form.password" :disabled="form.clear" type="password" autocomplete="new-password"/></label>
              <label>密钥<input v-model="form.token" :disabled="form.clear" type="password" autocomplete="new-password"/></label>
              <label class="cn-check"><input v-model="form.clear" type="checkbox" :disabled="!!(form.user||form.password||form.token)"/>清空本机凭据</label>
            </details>
            <label class="cn-check"><input v-model="form.enabled" type="checkbox"/>启用来源</label>
            <small v-if="form.kind!=='direct'">新增、复制或更改来源地址与规则后，需在漫画源管理中另行确认下载授权。</small>
          </template>
          <template v-else>
            <div class="cn-actions"><button @click="choose('all')">整部</button><button @click="choose('unread')">未读</button><button @click="choose('new')">新增</button><button @click="chosen=[]">清空选择</button></div>
            <label v-for="chapter in available" :key="chapter.id" class="cn-check"><input type="checkbox" v-model="chosen" :value="chapter.id"/>{{chapter.title}}</label>
          </template>
        </div>
        <footer><button :disabled="busy" @click="closeSheet()">取消</button>
          <button v-if="modal==='source'" class="primary" :disabled="busy||!form.name?.trim()||!form.url?.trim()" @click="run(save)">保存来源</button>
          <button v-else-if="modal==='chapters'" class="primary" :disabled="busy||!chosen.length" @click="run(()=>download(comic.id,chosen))">下载已选 {{chosen.length}} 话</button>
        </footer>
      </dialog>
  </Teleport>
</section>
</template>

<style scoped>
dialog.cn-overlay{inset:var(--window-chrome-height,0px) 0 0;margin:auto;padding:0;max-width:calc(100% - 32px);max-height:calc(100% - var(--window-chrome-height,0px) - 32px)}
dialog.cn-overlay:not([open]){display:none}
dialog.cn-overlay::backdrop{background:rgb(0 0 0 / 28%)}
.cn{width:100%;min-width:0;min-height:0;overflow:auto;padding:22px clamp(22px,4vw,64px) 28px;flex:1}
.cn-muted-cover{filter:blur(12px)}
.cn-changes span+span::before{content:" · "}
.cn-jacket{overflow:hidden}
.cn-library{padding-inline:var(--folio-inset,32px)}
.cn-group summary{cursor:pointer;color:var(--ui-accent);font-size:13px}
.cn-preview img{display:block;max-width:100%;max-height:72vh;object-fit:contain;margin:auto}
.cn-preview h2{overflow-wrap:anywhere}
.cn-detail{overflow:visible;padding:8px 0 0}
.cn-heading,.cn-row,.cn-actions,.cn-check{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.cn-heading{justify-content:space-between;margin-bottom:18px}
.cn-heading h1{margin:0;font:600 23px/1.45 var(--ink-serif,'SimSun',serif)}
.cn>h3,.cn-group>h3{margin:20px 0 8px;font-size:16px;font-weight:600;line-height:1.5}
.cn>.blank{min-height:clamp(240px,49vh,460px)}
.cn-heading>div:first-child,.cn-title{flex:1;min-width:170px;overflow-wrap:anywhere}
.cn-heading p,.cn small,.cn-form small,.cn-form p{display:block;font-size:13px;color:var(--ui-muted);line-height:1.6}
.cn-heading p{margin:5px 0 0}
.cn-library{container-type:inline-size;scrollbar-gutter:stable}
.cn-heading>div>small{margin-top:4px}
.cn-location{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding:14px 18px;margin:0 0 16px;background:var(--ui-surface);border:1px solid var(--ui-line)}
.cn-location p{font:14px/1.65 var(--font-ui);margin:0 0 3px;overflow-wrap:anywhere;user-select:text}
.cn-library .cn-filter{gap:5px;border-bottom:1px solid var(--ui-line);padding-bottom:14px}
.cn-library .cn-filter>small,.cn-library .cn-batch>button:first-of-type{margin-left:auto}
.cn-library .cn-filter button{gap:6px;font-size:13px;min-height:31px;padding:4px 11px;border:0;border-radius:4px;background:none}
.cn-library .cn-filter button:hover{background:var(--ui-hover)}
.cn-library .cn-filter button[aria-pressed=true]{color:var(--ui-on-accent);background:var(--ui-accent)}
.cn-library .cn-filter button small{font-size:12px;font-variant-numeric:tabular-nums;color:inherit}
.cn-follow .cn-title h2{font:600 21px/1.5 var(--ink-serif);margin:0}
.cn-follow .cn-title h2 span{display:inline-block;vertical-align:middle;font:500 13px/1.5 var(--font-ui);color:var(--folio-rust);margin-left:5px}
.cn-follow .cn-title p{font-size:14px;margin:3px 0;line-height:1.6}
.cn-follow .cn-title p:empty{display:none}
.cn .cn-row small.cn-warning,.cn .cn-feedback[role=alert]{color:var(--danger)}
.cn .cn-row .cn-jacket{border:0;padding:0;background:transparent;box-shadow:var(--cover-shadow,1px 4px 8px #1b27251c);margin-right:10px}
.cn .cn-row .cn-jacket img{display:block;width:82px;height:114px;border-radius:3px;object-fit:cover}
.cn-follow>.cn-actions{flex-direction:row;justify-content:flex-end;max-width:38%}
.cn-library .cn-row:not(.cn-follow) .cn-title strong{font-size:16px;font-weight:550}
@container(max-width:830px){
  .cn-library .cn-filter{gap:4px}
  .cn-library .cn-filter button{padding:4px 8px}
  .cn-library .cn-heading button,.cn-library .cn-row button:not(.cn-jacket){padding:5px 9px;font-size:13px}
  .cn-follow>.cn-actions{max-width:150px;align-items:stretch;flex-direction:column}
  .cn .cn-row .cn-jacket img{width:70px;height:98px}
  .cn-follow .cn-title h2{font-size:18px}
}
@media(max-height:660px){
  .cn-library{padding-block:14px}
  .cn-library .cn-heading{margin-bottom:10px}
  .cn-library .cn-filter{padding-bottom:10px}
  .cn-library .cn-row{padding-block:12px}
}
.cn .cn-check,.cn-form label.cn-check{display:inline-flex;flex-flow:row nowrap;gap:7px;font-size:14px}
.cn .cn-check{white-space:nowrap}
.cn-form label.cn-check{justify-self:start;overflow-wrap:anywhere}
.cn .cn-check input[type=checkbox],.cn-form .cn-check input[type=checkbox]{flex:0 0 15px;width:15px;height:15px;margin:0;accent-color:var(--accent)}
.cn-actions+.cn-feedback{margin:12px 0}
.cn-actions{gap:7px}
.cn-batch{margin:8px 0 14px}
.cn-group{min-width:0}
.cn-group .cn-row{display:flex;align-items:center;gap:7px;flex-wrap:wrap;padding:11px 0}
.cn-group .cn-row>.cn-title{flex:1 1 142px;line-height:1.6}
.cn-group .cn-row>button{padding:5px 8px;font-size:13px}
.cn-group .cn-row strong{font-weight:500}
.cn-actions button[aria-pressed="true"]{background:var(--ui-surface);color:var(--ui-accent);border-color:var(--ui-accent)}
.cn-row{padding:15px 4px;border-bottom:1px solid var(--ui-line)}
.cn-title{display:grid;gap:4px}
.cn-title progress{width:min(100%,480px);height:5px;accent-color:var(--ui-accent);appearance:none;margin:4px 0}
.cn-title progress::-webkit-progress-bar{background:var(--ui-line)}
.cn-title progress::-webkit-progress-value{background:var(--ui-accent)}
.cn-title progress:indeterminate{appearance:auto}
.cn-feedback{margin:0 0 10px;color:var(--ui-ink);font-size:13px;overflow-wrap:anywhere}
.cn-form{display:grid;gap:13px;padding:20px 24px}
.cn-form label:not(.cn-check){display:grid;gap:4px}
.cn-form details label{margin-top:9px}
.cn-form summary,.cn-check{cursor:pointer}
.cn-form img{max-width:100%;justify-self:center}
.cn-form textarea{font:13px/1.5 Consolas,monospace}
</style>
