<script setup lang="ts">
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowLeft, ArrowDown,ArrowUp,BookOpen,CloudDownload,Copy,Download,FolderOpen,Globe2,Library,Pause,Play,Plus,RefreshCw,Search,Settings2,Upload,X} from 'lucide-vue-next'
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
const props=defineProps<{tab:'discover'|'updates'|'downloads'|'sources'|'detail',comic?:any,library?:{id:string;favorite:number;trashed:number;count:number;downloads:number}[]}>()
const emit=defineEmits<{refresh:[],open:[id:string],trash:[id:string],read:[id:string,chapterId:string]}>()
const types:Record<string,string>={pepper:'中文漫画',xkcd:'中文漫画',site:'自定义站点',opds:'Komga / Kavita / OPDS',webdav:'WebDAV',direct:'文件直链'}
const labels:Record<string,string>={running:'下载中',waiting:'等待中',done:'已完成',paused:'已暂停',failed:'失败',cancelled:'已取消'}
const example={format:'html',search:'/search?q={query}',results:'.//a[@class="book"]',resultsTitle:'text',resultsUrl:'@href',chapters:'.//a[@class="chapter"]',chaptersTitle:'text',chaptersUrl:'@href',images:'.//img[@class="page"]',imagesUrl:'@src',reverse:false}
const jsonExample={format:'json',search:'/api/search?q={query}',results:'data.items',resultsTitle:'title',resultsUrl:'url',chapters:'data.chapters',chaptersTitle:'name',chaptersUrl:'url',images:'data.pages',imagesUrl:'url',reverse:false}
const sources=ref<any[]>([]),rows=ref<any[]>([]),updates=ref<any[]>([]),tasks=ref<any[]>([]),chosen=ref<string[]>([])
const form=ref<any>({}),preview=ref<any>(),file=ref<HTMLInputElement>(),modal=ref(''),message=ref(''),error=ref(''),busy=ref(false)
const query=ref(''),selected=ref(''),folder=ref(''),folderStack=ref<string[]>([]),folderName=ref(''),location=ref(''),ruleUrl=ref(''),filter=ref('')
const sub=computed(()=>updates.value.find(x=>x.comic_id===props.comic?.id))
const active=computed(()=>sources.value.filter(s=>s.enabled))
const available=computed(()=>props.comic?.chapters.filter((c:any)=>!c.downloaded)||[])
const tasksShown=computed(()=>tasks.value.filter(t=>!filter.value||t.status===filter.value))
const free=ref<number|null>(null),used=ref(0),recentSearch=ref<string[]>([]),recentSources=ref<string[]>([])
const collapsed=ref(new Set<string>()),latestFirst=ref(false),pollError=ref('')
type NetworkActivity={generation:string;scheduled:boolean;paused:boolean}
const activity=ref<NetworkActivity>()
async function toggleActivity(key:'scheduled'|'paused'){
  const current=activity.value,id=serial
  if(!current)return
  const result=await get('activity',{generation:current.generation,[key]:!current[key]})
  if(id!==serial)return
  activity.value=result
  if(key==='paused')await poll()
}
const pendingSources=ref<string[]>([]),failedSources=ref<Record<string,string>>({})
const collection=computed(()=>new Map(props.library?.map(item=>[item.id,item])))
const subscriptions=computed(()=>updates.value.filter(u=>u.favorite).sort((a,b)=>
  (!latestFirst.value?Number(!!b.added)-Number(!!a.added):0)||b.updated_at.localeCompare(a.updated_at)))
const groups=computed(()=>{
  const map=new Map<string,any[]>()
  for(const row of tasksShown.value){
    const tasks=map.get(row.comic_id)||[]
    tasks.push(row);map.set(row.comic_id,tasks)
  }
  return Array.from(map,([id,items])=>({id,items:items.sort((a,b)=>a.position-b.position),title:items[0].series,
    complete:collection.value.get(id)?.downloads??0,total:collection.value.get(id)?.count??items.length}))
})
const historyKey='inkdesk.comics.discovery'
function recordSearch(term='',id=''){
  if(term&&!/[:/\\?=&]/.test(term))recentSearch.value=[term,...recentSearch.value.filter(q=>q!==term)].slice(0,6)
  if(id)recentSources.value=[id,...recentSources.value.filter(s=>s!==id)].slice(0,4)
  try{localStorage.setItem(historyKey,JSON.stringify({terms:recentSearch.value,sources:recentSources.value}))}catch{}
}
function clearSearch(){
  recentSearch.value=[];recentSources.value=[];recordSearch()
}
function resultState(row:any){
  const item=collection.value.get(row.comic_id)
  return row.mode==='folder'?'浏览目录':(item?.trashed??row.trashed)?'前往回收站':(item?.favorite??row.favorite)?'已收藏 · 查看':row.comic_id?'已入架 · 查看':row.mode==='file'?'下载入架':'收藏并查看'
}
const builtIn=(s:any)=>['pepper','xkcd'].includes(s.kind)
const date=(s:string)=>s?new Date(s).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'尚未检查'
const size=(n:number)=>n>=1073741824?(n/1073741824).toFixed(1)+' GB':n<1024*1024?Math.round(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'
const get=(url:string,body?:any)=>api('/comics/'+url,body)
let tick=0,serial=0,searchSeq=0,pollSeq=0,updatesSeq=0,lastTerm=''
function loadHistory(){
  try{
    const saved=JSON.parse(localStorage.getItem(historyKey)||'{}')
    if(Array.isArray(saved.terms))recentSearch.value=saved.terms.filter((v:unknown)=>typeof v==='string').slice(0,6)
    if(Array.isArray(saved.sources))recentSources.value=saved.sources.filter((id:unknown)=>active.value.some(s=>s.id===id)).slice(0,4)
  }catch{}
}
function enrich(){
  const id=++searchSeq
  for(const row of rows.value){
    row.loading=true
    get('sources/search',{source:row.source}).then(r=>{
      if(id===searchSeq&&r.items[0])Object.assign(row,r.items[0])
      if(id===searchSeq&&r.error)row.error=r.error
    }).catch(()=>{if(id===searchSeq)row.error='暂时无法更新，点击搜索重试'}).finally(()=>{row.loading=false})
  }
}
async function testField(){
  verified.value=await get('sources/check-rule',{source:{...form.value,rules:fieldRules.value},step:step.value,query:sample.value})
}
async function run(handler:()=>Promise<void>,keepResults=false){
  if(busy.value)return
  busy.value=true
  if(!keepResults)error.value=message.value=''
  const current=serial
  try{await handler()}catch(e){if(current===serial)error.value=e instanceof Error?e.message:'操作失败'}
  finally{if(current===serial)busy.value=false}
}
async function poll(){
  const id=serial,sequence=++pollSeq
  const result=await get('downloads')
  if(serial!==id||sequence!==pollSeq)return
  const complete=new Set(tasks.value.filter(t=>t.status==='done').map(t=>t.chapter_id))
  if(result.some((t:any)=>t.status==='done'&&!complete.has(t.chapter_id)))emit('refresh')
  tasks.value=result;pollError.value=''
}
async function usage(){
  const id=serial
  const dir=await get('downloads/location')
  if(id!==serial)return
  location.value=dir.path;free.value=dir.free;used.value=dir.used
}
function reset(){
  serial++;searchSeq++;clearInterval(tick);failedSources.value={};pendingSources.value=[];pollError.value='';filter.value='';busy.value=false;modal.value='';rows.value=[];folderStack.value=[];selected.value=folder.value=query.value='';form.value={}
}
async function refreshUpdates(){
  const id=serial,seq=++updatesSeq
  const result=await get('updates')
  if(id===serial&&seq===updatesSeq)updates.value=result
}
watch(()=>props.library,()=>{
  if(props.tab==='updates'&&!busy.value)void refreshUpdates().catch(()=>{error.value='追更状态暂时无法刷新，请重新打开追更页。'})
})
watch(()=>[props.tab,props.comic?.id],()=>{
  reset()
  run(async()=>{
    if(props.tab==='downloads'||props.tab==='updates'){
      const id=serial
      activity.value=undefined
      const result=await get('activity')
      if(id!==serial)return
      activity.value=result
    }
    if(props.tab==='downloads'){
      const id=serial
      await poll()
      if(id!==serial)return
      tick=window.setInterval(()=>poll().catch(()=>{if(id===serial)pollError.value='下载列表暂时无法刷新，正在重试。'}),1500)
      await usage()
    }else if(props.tab==='detail'||props.tab==='updates')await refreshUpdates()
    else{
      sources.value=await get('sources')
      if(props.tab==='discover'){
        loadHistory()
        rows.value=active.value.filter(builtIn).map(s=>({title:s.name,author:s.author,source:s.id,url:s.url,mode:'series'}))
        enrich()
      }
    }
  })
},{immediate:true})
onBeforeUnmount(reset)
function edit(src?:any){
  const item=src?{...src}:{kind:'opds',enabled:false,name:'',url:''}
  form.value={...item}
  step.value=1;sample.value='';verified.value=null
  fieldRules.value={...(item.rules?.search?item.rules:example)}
  error.value=message.value=''
  modal.value='source'
}
async function save(){
  const body={...form.value,rules:form.value.kind==='site'?fieldRules.value:{}}
  await get('sources/save',body)
  sources.value=await get('sources')
  if(props.tab==='discover')selected.value=sources.value.find(s=>s.url===body.url)?.id||''
  form.value={};modal.value='';message.value=body.enabled?'已保存来源，可测试连接或前往发现漫画。':'已保存来源，启用后可测试连接。'
}
async function move(i:number,delta:number){
  const sorted=sources.value.slice(), [src]=sorted.splice(i,1)
  sorted.splice(i+delta,0,src)
  await get('sources/reorder',{ids:sorted.map(s=>s.id)})
  sources.value=sorted
}
function readRule(data:any){
  const {url,name,domains,kind,rules}=data
  if(!['site','opds','webdav','direct'].includes(kind)||!url)throw Error('请选择 InkDesk 漫画源 JSON 文件')
  edit({url,name,domains,kind,rules,enabled:false,lan:false})
}
async function importRule(){
  const input=file.value?.files?.[0]
  if(!input)return
  if(file.value)file.value.value=''
  if(input.size>32768)throw Error('规则文件不能超过 32 KB')
  readRule(JSON.parse(await input.text()))
}
function exportRule(src:any){
  const {name,kind,url,domains,rules}=src
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify({name,kind,url,domains,rules},null,2)],{type:'application/json'}))
  a.download=name+'.json';a.click();window.setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
async function search(source='',path='',test=false,retry=false){
  if(!path&&!retry)folderStack.value=[]
  const seq=++searchSeq,term=test?'':retry?lastTerm:query.value.trim()
  const ids=source?[source]:active.value.map(s=>s.id)
  if(!ids.length){message.value='暂无启用的来源，请前往漫画源管理。';return}
  if(!test){
    if(!retry){
      lastTerm=term
      if(!path)recordSearch(term,source)
      folder.value=path;rows.value=[];failedSources.value={}
    }
    pendingSources.value=[...ids]
  }
  await Promise.all(ids.map(async key=>{
    let result
    try{result=await get('sources/search',{source:key,folder:path,test,query:term})}
    catch(e){result={items:[],error:e instanceof Error?e.message:'来源连接失败'}}
    if(seq!==searchSeq)return
    pendingSources.value=pendingSources.value.filter(id=>id!==key)
    if(result.error)failedSources.value[key]=(sources.value.find(s=>s.id===key)?.name||'来源')+' · '+result.error
    else delete failedSources.value[key]
    if(!test){
      if(retry&&!result.error)rows.value=rows.value.filter(item=>item.source!==key)
      rows.value.push(...result.items)
    }else if(!result.error)message.value='已连接，可读取 '+result.items.length+' 条记录。'
  }))
  if(seq!==searchSeq)return
  if(test)sources.value=await get('sources')
  else if(!rows.value.length&&!Object.keys(failedSources.value).length)message.value='没有匹配的漫画，试试其他关键词或来源。'
  error.value=test?(failedSources.value[source]||''):Object.values(failedSources.value).join(' · ')
}
async function open(item:any){
  if(item.mode==='folder'){
    selected.value=item.source;folderStack.value.push(folder.value);folderName.value=item.title;query.value=''
    await search(item.source,item.url);return
  }
  recordSearch('',item.source)
  if(item.comic_id){
    if(collection.value.get(item.comic_id)?.trashed??item.trashed)emit('trash',item.comic_id)
    else emit('open',item.comic_id)
    return
  }
  const id=serial
  const result=await get('sources/add',{source:item.source,item})
  if(serial===id){item.comic_id=result.id;item.favorite=true;emit('refresh');emit('open',result.id)}
}
async function check(id=''){
  const generation=serial
  const list=id?[id]:subscriptions.value.filter(u=>u.enabled&&['series','webimages'].includes(u.mode)).map(u=>u.comic_id)
  if(!list.length){message.value='暂无可检查的连载，请核对收藏和来源状态。';return}
  const issues:string[]=[]
  let added=0,lastRefresh=0
  for(const key of list){
    if(generation!==serial)return
    const result=await get('updates/check',{id:key})
    added+=result.added;issues.push(...result.errors)
    if(generation!==serial)return
    if(key===list.at(-1)||Date.now()-lastRefresh>1500){
      await refreshUpdates()
      if(generation!==serial)return
      lastRefresh=Date.now()
    }
  }
  if(added)emit('refresh')
  message.value='检查完成，新增 '+added+' 话。';error.value=issues.join(' · ')
}
async function download(id:string,chapters?:string[],onlyNew=false){
  const r=await get('downloads',{id,chapters,new:onlyNew})
  modal.value='';message.value=r.count?'已提交 '+r.count+' 话，详情见下载管理。':'没有待下载章节。';emit('refresh')
}
async function setDir(reset=false){
  const path=reset?'':(await native<string[]>('pick_comics',{folder:true}))[0]
  if(!reset&&!path)return
  const dir=await get('downloads/location',{path})
  location.value=dir.path;free.value=dir.free;used.value=dir.used
  message.value='新任务将写入所选目录，原有文件保持原位置。'
}
function action(t:any,status:string){run(async()=>{await get('downloads/action',{chapter_id:t.chapter_id,status});await poll()})}
function batch(status:'pause'|'paused'|'failed'){
  const keys=tasksShown.value.filter(t=>status==='pause'?['running','waiting'].includes(t.status):t.status===status).map(t=>t.chapter_id)
  if(!keys.length)return
  run(async()=>{
    await get('downloads/action',{chapter_ids:keys,status:status==='pause'?'paused':'waiting',from_status:status==='pause'?undefined:status})
    await poll()
  })
}
function choose(kind:string){chosen.value=available.value.filter((c:any)=>kind==='all'||kind==='unread'&&!c.is_read||kind==='new'&&c.is_new).map((c:any)=>c.id)}
</script>

<template>
<section class="cn" :class="{'cn-detail':tab==='detail'}">
  <div v-if="!modal&&(busy||error||message)" class="cn-feedback" role="status">{{busy?(pendingSources.length?'仍在搜索 '+pendingSources.length+' 个来源…':'正在处理，请稍候…'):[message,error].filter(Boolean).join(' ')}}</div>
  <template v-if="tab==='discover'">
    <div class="cn-heading"><div><h1>发现漫画</h1><p>从已启用的来源中搜索，收藏后可在线阅读和追更。</p></div>
      <button @click="edit({kind:'direct',url:'',name:'',enabled:true})"><Plus/>添加文件直链</button></div>
    <form class="cn-search" @submit.prevent="run(()=>search(selected))">
      <AppSelect v-model="selected" :disabled="busy" label="搜索来源" :options="[{value:'',label:'全部来源'},...active.map(s=>({value:s.id,label:s.name}))]" @change="run(()=>search(selected))"/>
      <input v-model.trim="query" type="search" aria-label="搜索网络漫画" placeholder="搜索漫画名称、作者或目录文件名"/>
      <button class="primary" :disabled="busy"><Search/>搜索</button>
    </form>
    <div class="cn-actions cn-history" v-if="!folder&&(recentSearch.length||recentSources.length)">
      <small>最近使用</small>
      <button v-for="id in recentSources" :key="id" :disabled="busy" @click="selected=id;query='';run(()=>search(id))">{{active.find(s=>s.id===id)?.name}}</button>
      <button v-for="term in recentSearch" :key="term" :title="term" :disabled="busy" @click="query=term;run(()=>search(selected))">{{term}}</button>
      <button class="cm-link" @click="clearSearch">清除记录</button>
    </div>
    <div v-if="Object.keys(failedSources).length" class="cn-actions"><button v-for="id in Object.keys(failedSources)" :key="id" :disabled="busy" @click="run(()=>search(id,folder,false,true))">重试 {{sources.find(s=>s.id===id)?.name}}</button></div>
    <p v-if="!busy&&!rows.length&&!error&&!message" class="empty-small">{{active.length?'请选择来源或输入关键词搜索漫画。':'暂无启用的来源，请前往漫画源管理。'}}</p>
    <div class="cn-actions" v-if="folder"><button @click="run(()=>search(selected,folderStack.pop()||''))"><ArrowLeft/>返回</button>{{folderName}}</div>
    <div class="cn-grid">
      <article v-for="(row,i) in rows" :key="row.source+'-'+i" class="cn-card">
        <img v-if="row.cover" class="cn-cover" :src="row.cover" :alt="row.title+' 封面'"/>
        <div v-else class="cn-symbol"><FolderOpen v-if="row.mode==='folder'"/><Library v-else-if="row.mode==='file'"/><BookOpen v-else/></div>
        <div class="cn-title"><strong>{{row.title}}</strong><small>{{row.author||sources.find(s=>s.id===row.source)?.name}} · {{types[sources.find(s=>s.id===row.source)?.kind]}}</small><small v-if="row.loading">正在读取来源…</small><small v-else-if="row.latest">最新 · {{row.latest}}</small><small v-if="row.error">{{row.error}}</small></div>
        <div class="cn-actions"><button :disabled="busy" class="primary" @click="run(()=>open(row),row.mode!=='folder')">{{resultState(row)}}</button>
        <button v-if="!['file','folder'].includes(row.mode)" :disabled="busy" @click="run(async()=>{preview=await get('sources/preview',{source:row.source,item:row});modal='preview'})">预览</button></div>
      </article>
    </div>
  </template>
  <template v-else-if="tab==='sources'">
    <div class="cn-heading"><div><h1>漫画源管理</h1><p>启用的来源可用于搜索。停用来源后仍可阅读已下载的章节。</p></div>
      <div class="cn-actions"><input ref="file" type="file" accept=".json" hidden @change="run(importRule)"/>
        <button @click="file?.click()"><Upload/>导入规则</button><button @click="ruleUrl='';modal='load'">链接导入</button>
        <button class="primary" @click="edit()"><Plus/>添加来源</button></div></div>
    <article v-for="(src,i) in sources" :key="src.id" class="cn-row">
      <Globe2/><div class="cn-title"><strong>{{src.name}}</strong><small>{{types[src.kind]}} · {{src.note||src.url}}</small>
      <small>{{date(src.checked)}} {{src.error|| (src.checked?'连接正常':'')}}</small></div>
      <div class="cn-actions">
        <button class="icon" :disabled="!i" aria-label="上移来源" @click="run(()=>move(i,-1))"><ArrowUp/></button>
        <button class="icon" :disabled="i===sources.length-1" aria-label="下移来源" @click="run(()=>move(i,1))"><ArrowDown/></button>
        <button v-if="!builtIn(src)" aria-label="复制来源" @click="edit({...src,id:undefined,enabled:false,name:src.name+' 副本'})"><Copy/></button>
        <button v-if="!builtIn(src)" @click="exportRule(src)">导出</button><button v-if="!builtIn(src)" @click="edit(src)"><Settings2/>编辑</button>
        <button :disabled="!src.enabled||busy" @click="run(()=>search(src.id,'',true))">测试连接</button>
        <button :aria-pressed="!!src.enabled" @click="run(async()=>{await get('sources/save',{...src,enabled:!src.enabled});sources=await get('sources')})">{{src.enabled?'停用':'启用'}}</button>
      </div>
    </article>
  </template>
  <template v-else-if="tab==='updates'">
    <div class="cn-heading"><div><h1>我的追更</h1><p>{{activity?.scheduled?'每六小时检查一次已启用来源中的收藏连载。':'仅在你主动检查时查找新话。'}}</p></div>
      <label class="cn-check" v-if="activity"><input type="checkbox" :disabled="busy" :checked="activity.scheduled" @change="run(()=>toggleActivity('scheduled'))"/>后台追更</label>
      <button :aria-pressed="latestFirst" @click="latestFirst=!latestFirst">{{latestFirst?'按更新时间':'有新话优先'}}</button>
      <button class="primary" :disabled="busy||!subscriptions.length" @click="run(()=>check())"><RefreshCw/>全部检查更新</button></div>
    <article v-for="u in subscriptions" :key="u.comic_id" class="cn-row">
      <img loading="lazy" :src="'/api/comics/cover/'+u.comic_id" alt=""/>
      <div class="cn-title"><strong>{{u.title}}{{u.completed==null?'':u.completed?' · 已完结':' · 连载中'}}{{u.added?' · 新增 '+u.added+' 话':''}}</strong>
        <small>{{u.source}} · 最新 {{u.latest}} · {{u.total-u.read_count?'还有 '+(u.total-u.read_count)+' 话未读':u.completed?'已看完':'已追平'}} · 离线 {{u.downloaded}} / {{u.total}} 话</small>
        <small v-if="u.current_title">上次阅读 {{u.current_title}} · 第 {{u.page+1}} 页</small>
        <small>{{u.enabled?'':'来源已停用 · '}}{{u.last_success?'上次成功检查 '+date(u.last_success):'暂无成功检查记录'}}</small>
        <small v-if="u.error">{{u.error}}</small>
      </div>
      <button v-if="u.next_unread&&u.read_count" @click="emit('read',u.comic_id,u.next_unread)">阅读下一未读话</button>
      <button @click="emit('open',u.comic_id)">查看章节</button><button v-if="u.added" :disabled="!u.enabled||busy" @click="run(()=>download(u.comic_id,undefined,true))">下载新增</button>
    </article>
    <div v-if="!busy&&!subscriptions.length" class="empty-small">还没有收藏网络漫画，可前往「发现漫画」添加。</div>
  </template>
  <template v-else-if="tab==='downloads'">
    <div class="cn-heading"><div><h1>下载管理</h1><p class="cn-location" :title="location" dir="ltr">{{location}}</p><small>离线文件占用 {{size(used)}} · 当前磁盘剩余 {{free===null?'暂不可用':size(free)}}</small></div><div class="cn-actions">
      <button v-if="activity" :disabled="busy" @click="run(()=>toggleActivity('paused'))">
        <Play v-if="activity.paused"/><Pause v-else/>{{activity.paused?'继续下载队列':'暂停下载队列'}}
      </button>
      <button :disabled="busy" @click="run(usage)"><RefreshCw/>刷新占用</button>
      <button @click="run(()=>setDir())"><FolderOpen/>选择下载目录</button><button @click="run(()=>setDir(true))">恢复默认</button></div></div>
    <div class="cn-actions"><button v-for="(label,key) in {'':'全部',...labels}" :key="key" :aria-pressed="filter===key" @click="filter=String(key)">{{label}}</button></div>
    <div v-if="activity?.paused" role="status" class="cn-feedback">下载队列已暂停。继续队列后，单独暂停的章节仍会保留。</div>
    <div v-if="pollError" class="cn-feedback" role="alert">{{pollError}}</div>
    <div v-if="tasksShown.length" class="cn-actions cn-batch">
      <small>当前结果 · {{groups.length}} 部，{{tasksShown.length}} 话</small>
      <button :disabled="busy||!tasksShown.some(t=>['waiting','running'].includes(t.status))" @click="batch('pause')">批量暂停</button>
      <button :disabled="busy||!tasksShown.some(t=>t.status==='paused')" @click="batch('paused')">继续已暂停</button>
      <button :disabled="busy||!tasksShown.some(t=>t.status==='failed')" @click="batch('failed')">重试失败任务</button>
    </div>
    <section v-for="group in groups" :key="group.id" class="cn-group">
      <button class="cn-summary" :aria-expanded="!collapsed.has(group.id)" @click="collapsed.has(group.id)?collapsed.delete(group.id):collapsed.add(group.id)">
        <span>{{collapsed.has(group.id)?'▸':'▾'}} {{group.title}}</span><small>{{group.complete===group.total?'全部已下载':'已下载 '+group.complete+' / '+group.total+' 话'}} · {{group.items.length}} 个任务</small>
      </button>
      <template v-if="!collapsed.has(group.id)">
    <article v-for="t in group.items" :key="t.chapter_id" class="cn-row">
      <CloudDownload/><div class="cn-title"><strong>{{t.title}}</strong><small>{{activity?.paused&&t.status==='waiting'?'队列暂停':labels[t.status]}} · {{t.done}} / {{t.page_count}} 页 · {{size(t.size)}} {{t.speed?size(t.speed)+'/s':''}} {{t.error}}</small>
      <progress :max="t.page_count" :value="t.done"/></div>
      <button v-if="t.status==='done'" @click="emit('read',t.comic_id,t.chapter_id)"><BookOpen/>阅读</button>
      <template v-else><button v-if="['running','waiting'].includes(t.status)" @click="action(t,'paused')"><Pause/>暂停</button>
        <button v-else @click="action(t,'waiting')"><Play/>{{t.status==='failed'?'重试':'继续'}}</button>
        <button v-if="t.status!=='cancelled'" @click="action(t,'cancelled')">取消</button></template>
    </article>
      </template>
    </section>
    <div v-if="!busy&&!tasksShown.length" class="empty-small">暂无对应下载任务。在漫画详情中可下载整部或选择章节。</div>
  </template>
  <div v-else-if="sub" class="cn-actions">
    <small v-if="!sub.enabled">来源已停用，已下载的章节仍可阅读。</small>
    <button v-if="sub.mode==='file'" :disabled="!sub.enabled||!available.length||busy" @click="run(()=>download(comic.id))">{{available.length?'重新获取文件':'已离线保存'}}</button>
    <template v-else>
      <button :disabled="!sub.enabled||!available.length" @click="choose('unread');modal='chapters'"><Download/>{{available.length?'下载章节':'已全部下载'}}</button>
      <template v-if="['series','webimages'].includes(sub.mode)"><button :disabled="busy||!sub.enabled" @click="run(()=>check(comic.id))"><RefreshCw/>检查更新</button>
      <label v-if="comic.favorite" class="cn-check"><input type="checkbox" :checked="!!sub.auto" :disabled="busy||!sub.enabled" @change="run(async()=>{await get('updates/auto',{id:comic.id,auto:!sub.auto});await refreshUpdates()})"/>自动下载新话</label></template>
    </template>
  </div>

  <Teleport to="body">
    <div v-if="modal" class="modal-backdrop cn-overlay" @keydown.esc="modal=''" @click.self="modal=''">
      <section class="modal" role="dialog" aria-modal="true" aria-label="漫画网络设置">
        <header><h2>{{modal==='chapters'?'下载章节':modal==='load'?'从链接导入漫画源':modal==='preview'?'漫画预览':form.id?'编辑漫画源':'新建漫画源'}}</h2>
          <button aria-label="关闭" @click="modal='';form={}"><X/></button></header>
        <div class="modal-scroll cn-form">
          <p v-if="error||busy" role="status">{{busy?'正在处理…':error}}</p>
          <template v-if="modal==='source'">
            <label>来源类型<AppSelect v-model="form.kind" label="来源类型" :disabled="!!form.id" :options="Object.keys(types).filter(k=>!['pepper','xkcd'].includes(k)).map(value=>({value,label:types[value]}))"/></label>
            <label>名称<input v-model.trim="form.name" placeholder="例如 我的漫画服务器"/></label>
            <label>{{form.kind==='direct'?'漫画文件直链':'来源地址'}}<input v-model.trim="form.url" type="url" :placeholder="form.kind==='opds'?'https://example.org/opds/v1.2/catalog':'https://example.org/'"/></label>
            <small v-if="form.kind==='opds'">请填写 OPDS 1.x 目录地址，支持按页读取扩展。Kavita 地址里的密钥用 {token} 代替。</small>
            <small v-if="form.kind==='direct'">支持公开的 ZIP、CBZ、RAR、CBR、7Z、CB7 或 PDF 直链，最大 4 GB。保存后在发现漫画选择该来源即可下载。</small>
            <label>额外图片域名<input v-model.trim="form.domains" placeholder="如 img.example.org，多个域名用英文逗号分隔"/></label>
            <label v-if="['opds','webdav'].includes(form.kind)" class="cn-check"><input type="checkbox" v-model="form.lan"/>这是我信任的局域网服务器（允许 HTTP）</label>
            <template v-if="form.kind==='site'">
              <nav class="cn-actions" aria-label="漫画源配置步骤">
                <button v-for="(title,i) in steps" :key="title" :aria-pressed="step===i+1" :disabled="busy" @click="step=i+1;verified=null;error=''">{{i+1}} {{title}}</button>
              </nav>
              <div class="cn-actions" v-if="step===1"><strong>站点类型</strong>
                <button :aria-pressed="fieldRules.format!=='json'" @click="fieldRules={...example}">HTML 网页</button>
                <button :aria-pressed="fieldRules.format==='json'" @click="fieldRules={...jsonExample}">JSON 接口</button>
              </div>
              <small>{{fieldRules.format==='json'?'使用点分字段路径，例如 data.items。当前对象可用 . 表示。':'使用 ElementPath 路径，例如 .//a、@href 或 text。只提取页面已有内容。'}}</small>
              <label v-if="step>1">测试关键词<input v-model="sample" placeholder="填写能搜到结果的关键词"/></label>
              <label v-for="(name,key) in fields[step]" :key="key">{{name}}<input v-model="fieldRules[key]" @input="verified=null"/></label>
              <label v-if="step===4" class="cn-check"><input type="checkbox" v-model="fieldRules.reverse"/>将倒序章节改为正序</label>
              <div class="cn-actions"><button :disabled="busy||!form.name||!form.url" @click="run(testField)">测试{{steps[step-1]}}</button>
              <button v-if="step<5" :disabled="busy" @click="step++;verified=null;error=''">下一步</button></div>
              <div v-if="verified" role="status">{{verified.message}}</div>
              <img v-if="verified?.cover" :src="verified.cover" alt="测试章节首图"/>
            </template>
            <details><summary>本机登录凭据（可选）</summary>
              <p>留空保留已有凭据。如需更换请完整输入，凭据由当前 Windows 用户加密保存在本机，不包含在备份中。</p>
              <label>账号<input v-model="form.user" autocomplete="off"/></label>
              <label>密码<input v-model="form.password" type="password" autocomplete="new-password"/></label>
              <label>密钥<input v-model="form.token" type="password" autocomplete="new-password"/></label>
              <label class="cn-check"><input v-model="form.clear" type="checkbox"/>清空本机凭据</label>
            </details>
            <label class="cn-check"><input v-model="form.enabled" type="checkbox"/>启用来源</label>
          </template>
          <template v-else-if="modal==='load'"><label>规则地址<input type="url" v-model.trim="ruleUrl" placeholder="https://example.org/source.json"/></label>
            <small>仅导入公开的 JSON 配置，导入后请核对域名和规则，再手动启用。</small></template>
          <template v-else-if="modal==='preview'"><strong>{{preview.chapters}} 话 · {{preview.first}} · {{preview.pages}} 页</strong><img :src="preview.cover" alt="首话预览"/></template>
          <template v-else>
            <div class="cn-actions"><button @click="choose('all')">整部</button><button @click="choose('unread')">未读</button><button @click="choose('new')">新增</button><button @click="chosen=[]">清空选择</button></div>
            <label v-for="chapter in available" :key="chapter.id" class="cn-check"><input type="checkbox" v-model="chosen" :value="chapter.id"/>{{chapter.title}}</label>
          </template>
        </div>
        <footer><button @click="modal='';form={}">{{modal==='preview'?'关闭':'取消'}}</button>
          <button v-if="modal==='source'" class="primary" :disabled="busy||!form.name?.trim()||!form.url?.trim()" @click="run(save)">保存来源</button>
          <button v-else-if="modal==='load'" class="primary" :disabled="busy||!ruleUrl" @click="run(async()=>readRule(await get('sources/load',{url:ruleUrl})))">读取规则</button>
          <button v-else-if="modal==='chapters'" class="primary" :disabled="busy||!chosen.length" @click="run(()=>download(comic.id,chosen))">下载已选 {{chosen.length}} 话</button>
        </footer>
      </section>
    </div>
  </Teleport>
</section>
</template>

<style scoped>
.cn{width:100%;min-width:0;min-height:0;overflow:auto;padding:22px clamp(22px,4vw,64px) 28px;flex:1}
.cn-detail{overflow:visible;padding:8px 0 0}
.cn-heading,.cn-row,.cn-actions,.cn-search,.cn-check{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.cn-heading{justify-content:space-between;margin-bottom:20px}
.cn-heading>div:first-child,.cn-title{flex:1;min-width:170px;overflow-wrap:anywhere}
.cn-heading p,.cn small,.cn-form small,.cn-form p{display:block;font-size:13px;color:var(--ui-muted);line-height:1.6}
.cn-heading p{margin:5px 0 0}
.cn-heading .cn-location{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cn .cn-check{display:inline-flex;flex-flow:row nowrap;gap:7px;font-size:14px;white-space:nowrap}
.cn .cn-check input[type=checkbox]{flex:0 0 15px;width:15px;height:15px;margin:0;accent-color:var(--accent)}
.cn-actions+.cn-feedback{margin:12px 0}
.cn-actions{gap:7px}
.cn-history{margin-bottom:14px}
.cn-history button{max-width:min(240px,100%);overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.cn-batch{margin:14px 0}
.cn-group{margin:10px 0}
.cn-group .cn-summary{width:100%;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;text-align:left;padding:10px 12px;background:var(--ui-surface);overflow-wrap:anywhere}
.cn-summary span{font-weight:600;min-width:0}
.cn-group .cn-row{padding:12px 18px}
.cn-actions button[aria-pressed="true"]{background:var(--ui-surface);border-color:var(--accent)}
.cn-search{margin-bottom:18px}
.cn-search>input{flex:1;min-width:160px}
.cn-row{padding:15px 4px;border-bottom:1px solid var(--ui-line)}
.cn-row>svg{width:22px;height:22px;color:var(--ui-muted);margin-right:4px}
.cn-row img{width:48px;height:64px;border-radius:4px;object-fit:cover}
.cn-title{display:grid;gap:4px}
.cn-title progress{width:min(100%,480px);height:6px;accent-color:var(--accent)}
.cn-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(290px,100%),1fr));gap:16px;margin-top:14px}
.cn-card{display:flex;align-items:center;flex-wrap:wrap;gap:14px;padding:18px;background:var(--ui-control);border:1px solid var(--ui-line);border-radius:var(--radius-control,8px)}
.cn-card>.cn-actions{width:100%}
.cn-cover{width:92px;height:110px;border-radius:4px;object-fit:cover}
.cn-symbol{display:grid;place-items:center;width:44px;height:54px;border:1px solid var(--ui-line);background:var(--ui-surface);border-radius:4px;color:var(--accent)}
.cn-feedback{margin:0 0 10px;color:var(--ui-ink);font-size:13px;overflow-wrap:anywhere}
.cn-form{display:grid;gap:13px;padding:20px 24px}
.cn-form label:not(.cn-check){display:grid;gap:4px}
.cn-form details label{margin-top:9px}
.cn-form summary,.cn-check{cursor:pointer}
.cn-form img{max-width:100%;justify-self:center}
.cn-form textarea{font:13px/1.5 Consolas,monospace}
</style>
