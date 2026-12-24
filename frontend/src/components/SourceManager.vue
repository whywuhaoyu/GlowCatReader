<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {ArrowDown,ArrowUp,CheckCheck,Download,Plus,Search,Upload,X} from 'lucide-vue-next'
import {api,native} from '../api'
import {dateLabel,friendlyError,kindNames,sourceBase,testLabels,type Source,type SourceTest} from '../online'
import AppSelect from './AppSelect.vue'
import RuleImport from './RuleImport.vue'
import FollowImpact from './FollowImpact.vue'
const props=defineProps<{comic?:boolean}>()
const emit=defineEmits<{edit:[site?:Source];changed:[]}>()
const base=sourceBase(!!props.comic)+'/rules'
const ruleImport=ref<InstanceType<typeof RuleImport>>()
function requestSourceLeave(next:()=>void){
  if(ruleImport.value)ruleImport.value.requestSourceLeave(next)
  else next()
}
const searchInput=ref<HTMLInputElement>()
const generation=ref(''),rows=ref<Source[]>([]),chosen=ref<string[]>([])
const ready=ref(false),busy=ref(false),importing=ref(false),testing=ref(false),query=ref(''),term=ref('')
const error=ref(''),message=ref(''),filter=ref('全部状态')
const auth=ref<HTMLDialogElement>(),pending=ref<Source>()
const filters=['全部状态','已启用','未启用','可阅读','检测失败','未检测'].map(value=>({value,label:value}))
const siteKey=(source:Source)=>source.kind+'|'+source.url.replace(/\/+$/,'')
const sameSite=computed(()=>{
  const seen=new Set<string>(),duplicates=new Set<string>()
  for(const source of rows.value){
    if(source.builtin)continue
    const key=siteKey(source)
    if(seen.has(key))duplicates.add(key)
    seen.add(key)
  }
  return duplicates
})
const visible=computed(()=>rows.value.filter(s=>[s.name,s.host,s.note,s.kind].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()))
  .filter(s=>filter.value==='全部状态'||filter.value==='已启用'&&s.enabled||filter.value==='未启用'&&!s.enabled||
    filter.value==='可阅读'&&s.test?.level==='readable'||filter.value==='检测失败'&&s.test?.error||filter.value==='未检测'&&!s.test))
const checked=computed(()=>visible.value.length>0&&visible.value.every(s=>chosen.value.includes(s.id)))
const selected=computed(()=>rows.value.filter(s=>chosen.value.includes(s.id)))
const exportable=computed(()=>selected.value.filter(s=>s.exportable))
const shownSelection=computed(()=>selected.value.filter(s=>visible.value.includes(s)))
const hidden=computed(()=>selected.value.length-shownSelection.value.length)
const impact=ref<InstanceType<typeof FollowImpact>>(),review=ref<HTMLDialogElement>()
const actions={test:'检测',enable:'启用',disable:'停用',export:'导出规则'}
type BatchAction=keyof typeof actions
const pendingAction=ref<BatchAction>('test')
const reviewList=ref<Source[]>([]),visibleIds=ref<string[]>([]),tested=ref(new Set<string>()),testingStarted=ref(false)
const allowed=(s:Source)=>pendingAction.value!=='export'||s.exportable
const visibleTargets=computed(()=>reviewList.value.filter(s=>visibleIds.value.includes(s.id)&&allowed(s)))
function batch(action:BatchAction){
  if(busy.value)return
  pendingAction.value=action
  reviewList.value=selected.value.slice()
  visibleIds.value=shownSelection.value.map(s=>s.id)
  if(hidden.value)review.value?.showModal()
  else executeBatch(false)
}
function executeBatch(current:boolean){
  const list=current?visibleTargets.value:reviewList.value.filter(allowed)
  if(busy.value||!list.length)return
  review.value?.close()
  const ids=list.map(s=>s.id),action=pendingAction.value
  void run(()=>action==='test'?test(list):action==='export'?saveRules(ids):change(ids,{enabled:action==='enable'}))
}
let stop=false
onBeforeUnmount(()=>{stop=true})
async function run(fn:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=message.value=''
  try{await fn()}catch(e){error.value=friendlyError(e)}
  finally{busy.value=false}
}
function toggleAll(){
  const ids=visible.value.map(s=>s.id)
  chosen.value=checked.value?chosen.value.filter(id=>!ids.includes(id)):Array.from(new Set([...chosen.value,...ids]))
}
async function refresh(){
  ready.value=false;error.value=''
  try{
    if(!generation.value)generation.value=(await api('/bootstrap')).generation
    rows.value=await api<Source[]>(props.comic?base:sourceBase(false))
    const available=new Set(rows.value.map(s=>s.id))
    chosen.value=chosen.value.filter(id=>available.has(id))
    ready.value=true
  }catch(e){error.value=friendlyError(e)}
}
function finish(msg=''){
  importing.value=false
  void run(async()=>{
    message.value=msg
    if(msg)emit('changed')
    await refresh()
  })
}
async function change(ids:string[],data:{enabled?:boolean;allow_download?:boolean}){
  if(!props.comic&&data.enabled===false&&!await impact.value?.confirm(ids))return
  rows.value=await api<Source[]>(base+'/change',{ids,generation:generation.value,...data})
  emit('changed')
}
function downloadPermission(site:Source){
  if(site.allow_download!==false){void run(()=>change([site.id],{allow_download:false}));return}
  pending.value=site;auth.value?.showModal()
}
function grant(){
  auth.value?.close()
  if(pending.value)void run(()=>change([pending.value!.id],{allow_download:true}))
}
async function move(site:Source,n:number){
  const ids=rows.value.map(s=>s.id),i=ids.indexOf(site.id)
  ids.splice(i,1);ids.splice(i+n,0,site.id)
  rows.value=await api(base+'/order',{ids})
}
async function test(list:Source[]){
  const word=term.value.trim()
  stop=false;testing.value=true;testingStarted.value=true;tested.value.clear()
  try{
    for(const [i,s] of list.entries()){
      if(stop)break
      message.value='正在检测 '+(i+1)+' / '+list.length+' · '+s.name
      try{s.test=await api<SourceTest>(base+'/test',{source:s.id,query:word});s.test.checked=new Date().toISOString()}
      catch(e){s.test={level:'failed',stage:'检测',error:friendlyError(e)}}
      tested.value.add(s.id)
    }
    message.value=stop?'已停止后续检测。':'本轮 '+list.filter(s=>s.test?.level==='readable').length+' 个来源可阅读，检测不会自动启用来源。'
  }finally{testing.value=false}
}
async function saveRules(ids:string[]){
  const data=await api(base+'/export',{ids})
  if(!data.length)throw Error('选中项没有可导出的公开规则。')
  const body=JSON.stringify(data,null,2),filename=props.comic?'光猫漫画源.json':'光猫小说书源.json'
  if(window.__TAURI__){
    const saved=await native<string|null>('save_markdown_export',{filename,body,format:'json'})
    message.value=saved?'已导出 '+data.length+' 条公开规则至「'+saved.split(/[\\/]/).pop()+'」，不含设备凭据。':'已取消导出。'
    return
  }else{
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([body],{type:'application/json'}))
    a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  message.value='已发起 '+data.length+' 条公开规则的下载，不含设备凭据。'
}
onMounted(()=>run(refresh))
defineExpose({refresh,requestSourceLeave})
</script>
<template>
  <RuleImport v-if="importing" ref="ruleImport" :generation="generation" :comic="!!comic" @back="finish"/>
  <section v-else class="ui online-page source-manager">
    <header class="online-head"><h1>{{comic?'漫画源管理':'书源管理'}}</h1>
      <small><template v-if="ready">已启用 {{rows.filter(s=>s.enabled).length}} / {{rows.length}}</template></small>
      <label class="online-query"><Search/><input ref="searchInput" type="search" v-model="query" placeholder="搜索来源或域名" aria-label="搜索来源或域名"></label>
      <button v-if="comic" @click="emit('edit')" :disabled="busy||!ready"><Plus/>添加来源</button>
      <button class="primary" :disabled="busy||!ready||!generation" @click="importing=true"><Upload/>批量导入</button>
    </header>
    <div v-if="ready" class="online-filter">
      <AppSelect v-model="filter" :options="filters" label="来源状态"/>
      <input v-model="term" :disabled="busy" class="test-query" maxlength="160" aria-label="检测关键词" placeholder="检测关键词（选填）">
      <button :disabled="!testing&&(busy||!selected.length)" @click="testing?stop=true:batch('test')"><CheckCheck/>{{testing?'停止检测':'检测选中项'}}</button>
      <button :disabled="busy||!chosen.length" @click="batch('enable')">启用</button>
      <button :disabled="busy||!chosen.length" @click="batch('disable')">停用</button>
      <button :disabled="busy||!exportable.length" title="选中导入的公开规则后导出，不含凭据" @click="batch('export')"><Download/>导出规则</button>
      <small v-if="chosen.length">已选 {{chosen.length}}<template v-if="hidden">，其中 {{hidden}} 项不在当前列表</template></small>
    </div>
    <p v-if="message" class="online-message" role="status">{{message}}</p>
    <p v-if="error" class="online-message online-warning" role="alert">
      {{error}} <button v-if="!ready" :disabled="busy" @click="searchInput?.focus({preventScroll:true});run(refresh)">仅刷新列表</button>
    </p>
    <p v-else-if="!ready" role="status" class="online-message">正在读取来源…</p>
    <table v-if="ready" class="online-table">
      <thead><tr><th><input type="checkbox" :disabled="!visible.length||busy" :checked="checked" :indeterminate="!!shownSelection.length&&!checked" aria-label="选择当前显示的全部来源" @change="toggleAll"></th>
        <th>来源名称</th><th>检测结果</th><th>离线阅读</th><th>管理</th>
      </tr></thead>
      <tbody>
        <tr v-for="(s,i) in visible" :key="s.id">
          <td><input type="checkbox" :aria-label="'选择 '+s.name" v-model="chosen" :value="s.id" :disabled="busy"></td>
          <td><strong>{{s.name}}</strong> <span class="online-tag" v-if="s.enabled">已启用</span>
            <small>{{kindNames[s.kind]||s.language||'内置'}} · {{s.host}}<template v-if="!s.builtin&&sameSite.has(siteKey(s))"> · {{s.id.slice(0,8)}}</template></small><small v-if="s.note">{{s.note}}</small></td>
          <td><template v-if="s.test">
            <small v-if="testingStarted&&!tested.has(s.id)">上次结果 · 本轮未测</small>
            <span :class="s.test.error?'online-warning':'online-tag'">{{testLabels[s.test.level]}} · {{s.test.stage}}</span>
            <small>{{s.test.error||s.test.sample}}</small><small>{{dateLabel(s.test.checked)}}</small>
          </template><small v-else>尚未检测</small></td>
          <td><span v-if="s.builtin">{{s.allow_download?'支持':'仅在线'}}</span>
            <button v-else class="online-link" :disabled="busy" @click="downloadPermission(s)">{{s.allow_download===false?'确认授权':'关闭离线'}}</button></td>
          <td><div class="online-actions">
            <button :disabled="busy" @click="run(()=>test([s]))">检测</button>
            <button :disabled="busy" class="source-toggle" :aria-pressed="s.enabled" @click="run(()=>change([s.id],{enabled:!s.enabled}))">{{s.enabled?'停用':'启用'}}</button>
            <button v-if="comic&&!s.builtin&&s.kind!=='legado'" :disabled="busy" @click="emit('edit',s)">编辑</button>
            <button v-if="comic&&!s.builtin&&s.kind!=='legado'" :disabled="busy" @click="emit('edit',{...s,id:'',enabled:false,name:s.name+' 副本'})">复制</button>
            <button class="icon" aria-label="上移来源" :disabled="busy||!i||visible.length!==rows.length" @click="run(()=>move(s,-1))"><ArrowUp/></button>
            <button class="icon" aria-label="下移来源" :disabled="busy||i===rows.length-1||visible.length!==rows.length" @click="run(()=>move(s,1))"><ArrowDown/></button>
          </div></td>
        </tr>
      </tbody>
    </table>
    <div v-if="ready&&!visible.length&&!busy" class="blank">
      没有符合条件的来源。
      <button v-if="query||filter!=='全部状态'" @click="query='';filter='全部状态'">查看全部来源</button>
    </div>
    <p class="source-help">检测会访问所选站点并尝试读取首章。停用后停止联网和追更，保留已下载的内容。{{comic?'手动添加支持 OPDS、WebDAV、静态站点和文件直链。':'当前支持阅读 3 的常用静态文本规则。'}}</p>
    <FollowImpact v-if="!comic" ref="impact"/>
    <dialog class="ui new-work" ref="review" aria-label="核对已选来源">
      <section class="sheet">
        <header class="sheet-top"><h2>核对{{actions[pendingAction]}}范围</h2></header>
        <div class="sheet-body">
          <p>已选 {{reviewList.length}} 项，其中 {{reviewList.length-visibleIds.length}} 项不在当前列表。</p>
          <ul class="selection-review">
            <li v-for="s in reviewList" :key="s.id">{{s.name}} · {{s.host}} · {{s.id.slice(0,8)}} · {{visibleIds.includes(s.id)?'当前可见':'已隐藏'}}{{allowed(s)?'':' · 不可导出，将跳过'}}</li>
          </ul>
        </div>
        <footer class="sheet-actions">
          <button autofocus @click="review?.close()">取消</button>
          <button :disabled="!visibleTargets.length" @click="executeBatch(true)">仅操作当前可见项（{{visibleTargets.length}}）</button>
          <button class="primary" @click="executeBatch(false)">{{actions[pendingAction]}}全部可操作项（{{reviewList.filter(allowed).length}}）</button>
        </footer>
      </section>
    </dialog>
    <dialog class="ui new-work" ref="auth">
      <section class="sheet"><header class="sheet-top"><h2>确认来源允许下载</h2><button class="icon" aria-label="关闭" @click="auth?.close()"><X/></button></header>
        <div class="sheet-body"><p>「{{pending?.name}}」由你导入。请核对原站许可，仅在允许保存到本机时启用离线功能。此操作不会自动下载。</p></div>
        <footer class="sheet-actions"><button @click="auth?.close()">仅在线阅读</button><button class="primary" @click="grant">已确认允许下载</button></footer>
      </section>
    </dialog>
  </section>
</template>
<style scoped>
.ui.source-manager .test-query{width:165px;font-size:13px}
.source-manager .online-filter{gap:5px}
.source-manager .online-filter button:not(:disabled){border:1px solid var(--ui-line)}
.source-manager .online-table{table-layout:fixed}
.ui.source-manager{padding-top:0;scroll-padding-top:52px}
.source-manager>.online-head{padding-top:24px}
.source-manager .online-table th{position:sticky;top:0;z-index:1;box-shadow:inset 0 -1px var(--ui-line)}
.source-manager .online-actions .source-toggle[aria-pressed=false]{color:var(--ui-accent);background:var(--chosen);border-color:transparent;font-weight:600}
.source-manager .online-actions .source-toggle[aria-pressed=false]:not(:disabled):hover{background:var(--online-focus)}
.source-manager .online-warning button{margin-left:8px}
.source-manager th:first-child{width:42px}
.source-manager th:nth-child(4){width:100px}
.source-manager th:last-child{width:230px}
.selection-review{line-height:1.8;max-height:40vh;overflow:auto;overflow-wrap:anywhere}
.source-manager .sheet-actions{flex-wrap:wrap}
.source-help{padding:20px 0;color:var(--ui-muted);line-height:1.75;font-size:13px}
@container (max-width:820px){.source-manager th:last-child{width:138px}.source-manager th:nth-child(4){width:82px}.source-manager .online-table :is(td,th){padding:9px 6px}}
</style>
