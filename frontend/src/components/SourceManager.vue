<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {ArrowDown,ArrowUp,ArrowUpDown,CheckCheck,ChevronDown,Download,Plus,Search,Upload,X} from 'lucide-vue-next'
import {api,native} from '../api'
import {dateLabel,friendlyError,kindNames,sourceBase,testLabels,type Source,type SourceTest} from '../online'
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
const error=ref(''),message=ref(''),filter=ref('全部状态'),sorting=ref(false)
// /rules/order 要求所有来源一次提交，和启停、导出共用 Keys 的数量上限。
const ruleLimit=500
const orderBlocked=computed(()=>rows.value.length>ruleLimit)
const auth=ref<HTMLDialogElement>(),pending=ref<Source>()
const current=ref(''),expanded=ref(''),importButton=ref<HTMLButtonElement>()
const filters=[
  {value:'全部状态',label:'全部',match:(_s:Source)=>true},
  {value:'已启用',label:'已启用',match:(s:Source)=>s.enabled},
  {value:'未启用',label:'未启用',match:(s:Source)=>!s.enabled},
  {value:'可阅读',label:'可阅读',match:(s:Source)=>s.test?.level==='readable'},
  {value:'检测失败',label:'检测失败',match:(s:Source)=>s.test?.level==='failed'||!!s.test?.error},
  {value:'未检测',label:'未检测',match:(s:Source)=>!s.test}
]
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
const matched=computed(()=>{
  const word=query.value.trim().toLowerCase()
  return word?rows.value.filter(s=>[s.name,s.host,s.note,s.kind,kindNames[s.kind]].join(' ').toLowerCase().includes(word)):rows.value
})
const groups=computed(()=>filters.map(item=>({...item,count:matched.value.filter(item.match).length})))
const visible=computed(()=>matched.value.filter(filters.find(f=>f.value===filter.value)!.match))
const active=computed(()=>visible.value.find(s=>s.id===current.value)??visible.value[0])
const displayed=computed(()=>props.comic?(active.value?[active.value]:[]):visible.value)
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
  void run(async()=>{
    if(action==='test')return test(list)
    if(ids.length>ruleLimit)throw Error('一次最多可'+actions[action]+' '+ruleLimit+' 个来源。当前选中 '+ids.length+' 个可操作来源，请分批选择。')
    return action==='export'?saveRules(ids):change(ids,{enabled:action==='enable'})
  })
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
    if(orderBlocked.value)sorting.value=false
    const available=new Set(rows.value.map(s=>s.id))
    chosen.value=chosen.value.filter(id=>available.has(id))
    ready.value=true
  }catch(e){error.value=friendlyError(e)}
}
function finish(msg=''){
  importing.value=false
  void run(async()=>{
    message.value=msg
    if(msg){
      emit('changed')
      query.value='';filter.value='全部状态';sorting.value=false
    }
    const before=new Map(rows.value.map(s=>[s.id,s.name]))
    await refresh()
    if(msg&&props.comic)current.value=rows.value.find(s=>before.get(s.id)!==s.name)?.id??current.value
  }).then(()=>nextTick(()=>importButton.value?.focus({preventScroll:true})))
}
async function change(ids:string[],data:{enabled?:boolean;allow_download?:boolean}){
  if(!props.comic&&data.enabled===false&&!await impact.value?.confirm(ids))return
  rows.value=await api<Source[]>(base+'/change',{ids,generation:generation.value,...data})
  if(data.enabled!==undefined)message.value='已'+(data.enabled?'启用':'停用')+' '+ids.length+' 个来源。'
  else message.value=data.allow_download?'已允许该来源离线保存，未自动下载。':'已关闭该来源的离线下载，已下载内容会保留。'
  emit('changed')
}
function sourceIntro(s:Source){
  const kind=kindNames[s.kind]||s.language||(s.builtin?'内置来源':'自定义来源')
  return !s.note?kind:s.note.startsWith(kind)?s.note:kind+' · '+s.note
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
  if(orderBlocked.value||visible.value.length!==rows.value.length)return
  const ids=rows.value.map(s=>s.id),i=ids.indexOf(site.id)
  if(i<0||i+n<0||i+n>=ids.length)return
  ids.splice(i,1);ids.splice(i+n,0,site.id)
  rows.value=await api(base+'/order',{generation:generation.value,ids})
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
  <section v-else class="ui online-page source-manager" :class="{'comic-sources':comic}">
    <header class="online-head">
      <h1>{{comic?'漫画源管理':'书源管理'}}</h1>
      <small><template v-if="ready">已启用 {{rows.filter(s=>s.enabled).length}} / {{rows.length}}</template></small>
      <label class="online-query"><Search/><input ref="searchInput" type="search" v-model="query" placeholder="搜索来源或域名" aria-label="搜索来源或域名"></label>
      <button v-if="comic" title="支持 OPDS、WebDAV、静态站点和文件直链" @click="emit('edit')" :disabled="busy||!ready"><Plus/>添加来源</button>
      <button class="primary" ref="importButton" :title="comic?'支持漫画 JSON 和阅读 3 图片规则':'支持阅读 3 的常用静态文本规则'" :disabled="busy||!ready||!generation" @click="importing=true"><Upload/>批量导入</button>
    </header>
    <div v-if="ready" class="source-tools">
      <nav aria-label="来源状态">
        <button v-for="item in groups" :key="item.value" :aria-pressed="filter===item.value" @click="filter=item.value">
          {{item.label}}<small>{{item.count}}</small>
        </button>
      </nav>
      <input v-model="term" :disabled="busy" class="test-query" maxlength="160" aria-label="检测关键词" placeholder="检测关键词（选填）">
      <button v-if="rows.length>1" :aria-pressed="sorting" :disabled="busy||orderBlocked" class="plain" @click="sorting=!sorting">
        <ArrowUpDown/>{{sorting?'完成排序':'调整顺序'}}
      </button>
    </div>
    <p v-if="ready" class="source-help">
      <template v-if="orderBlocked">共 {{rows.length}} 个来源，超过排序上限 {{ruleLimit}} 个。排序需要一次提交全部来源，无法按筛选结果分批排序。</template>
      <template v-if="sorting&&visible.length!==rows.length">排序前需要显示全部来源。<button class="online-link" @click="query='';filter='全部状态'">清除筛选</button></template>
      <template v-else>勾选可批量操作。停用会暂停下载、关闭{{comic?'自动下载':'追更'}}，已下载内容会保留。手动检测仍会访问站点。</template>
    </p>
    <p v-if="message" class="online-message" role="status">{{message}}</p>
    <p v-if="error" class="online-message online-warning" role="alert">
      {{error}} <button v-if="!ready" :disabled="busy" @click="searchInput?.focus({preventScroll:true});run(refresh)">仅刷新列表</button>
    </p>
    <p v-else-if="!ready" role="status" class="online-message">正在读取来源…</p>
    <div v-if="ready" class="source-scroll" :class="{'source-split':comic&&visible.length}">
      <aside v-if="comic&&visible.length" class="source-index" aria-label="漫画源列表">
        <label>
          <input type="checkbox" :disabled="busy" :checked="checked" :indeterminate="!!shownSelection.length&&!checked" @change="toggleAll">
          选择当前显示的全部来源
        </label>
        <div v-for="site in visible" :key="site.id" :class="{viewing:active?.id===site.id}">
          <input type="checkbox" :aria-label="'选择 '+site.name" v-model="chosen" :value="site.id" :disabled="busy">
          <button :aria-pressed="active?.id===site.id" @click="current=site.id">
            <strong>{{site.name}}</strong>
            <small>{{site.enabled?'已启用':'未启用'}} · <span :class="{'online-warning':site.test?.level==='failed'}">{{site.test?testLabels[site.test.level]:'尚未检测'}}</span></small>
          </button>
        </div>
      </aside>
      <div v-if="visible.length" class="source-record" :class="{'source-profile':comic}">
      <table class="online-table" :role="comic?'presentation':undefined" :class="{'show-order':sorting}">
        <thead v-if="!comic"><tr>
          <th><input type="checkbox" :disabled="!visible.length||busy" :checked="checked" :indeterminate="!!shownSelection.length&&!checked" aria-label="选择当前显示的全部来源" @change="toggleAll"></th>
          <th>来源名称</th><th>检测结果</th><th>离线阅读</th><th>管理</th>
        </tr></thead>
        <tbody>
          <template v-for="s in displayed" :key="s.id">
          <tr :class="{selected:chosen.includes(s.id)}">
            <td v-if="!comic"><input type="checkbox" :aria-label="'选择 '+s.name" v-model="chosen" :value="s.id" :disabled="busy"></td>
            <td class="source-name">
              <h2 v-if="comic">{{s.name}}</h2>
              <button v-else class="source-more" :aria-expanded="expanded===s.id" @click="expanded=expanded===s.id?'':s.id">
                {{s.name}}<ChevronDown/>
              </button>
              <span class="source-allowed" v-if="s.enabled">已启用</span><span class="source-inactive" v-else>未启用</span>
              <small>{{s.host}}<template v-if="!s.builtin&&sameSite.has(siteKey(s))"> · {{s.id.slice(0,8)}}</template></small>
              <small v-if="comic">{{sourceIntro(s)}}</small>
            </td>
            <td class="source-health">
              <h3 v-if="comic">检测结果</h3>
              <template v-if="s.test">
                <small v-if="testingStarted&&!tested.has(s.id)">上次结果 · 本轮未测</small>
                <span class="test-level" :class="{'online-warning':s.test.level==='failed','source-allowed':s.test.level==='readable'}">{{testLabels[s.test.level]}} · {{s.test.stage}}</span>
                <small v-if="s.test.error||comic&&s.test.sample">{{s.test.error||s.test.sample}}</small>
                <small v-if="s.test.checked">{{dateLabel(s.test.checked)}}</small>
              </template><small v-else>尚未检测</small>
            </td>
            <td>
              <h3 v-if="comic">离线阅读</h3>
              <span v-if="s.builtin" :class="s.allow_download?'source-allowed':'muted'">{{s.allow_download?'支持离线':'仅在线'}}</span>
              <template v-else>
                <span>{{s.allow_download===false?'仅在线':'离线已开'}}</span>
                <button class="online-link" :disabled="busy" @click="downloadPermission(s)">{{s.allow_download===false?'确认授权':'关闭离线'}}</button>
              </template>
            </td>
            <td><div class="online-actions">
              <button :disabled="busy" @click="run(()=>test([s]))">检测</button>
              <button :disabled="busy" class="source-toggle" :aria-pressed="s.enabled" @click="run(()=>change([s.id],{enabled:!s.enabled}))">{{comic?(s.enabled?'停用此来源':'启用此来源'):(s.enabled?'停用':'启用')}}</button>
              <template v-if="comic&&!s.builtin&&s.kind!=='legado'">
                <button :disabled="busy" @click="emit('edit',s)">编辑</button>
                <button :disabled="busy" @click="emit('edit',{...s,id:'',enabled:false,name:s.name+' 副本'})">复制</button>
              </template>
              <template v-if="sorting">
                <button class="icon" aria-label="上移来源" :disabled="busy||s.id===rows[0]?.id||visible.length!==rows.length" @click="run(()=>move(s,-1))"><ArrowUp/></button>
                <button class="icon" aria-label="下移来源" :disabled="busy||s.id===rows.at(-1)?.id||visible.length!==rows.length" @click="run(()=>move(s,1))"><ArrowDown/></button>
              </template>
            </div></td>
          </tr>
          <tr v-if="!comic&&expanded===s.id" class="source-extra">
            <td colspan="5">
              <dl>
                <div><dt>来源类型</dt><dd>{{kindNames[s.kind]||s.language||'内置'}}</dd></div>
                <div><dt>规则导出</dt><dd>{{s.exportable?'可导出公开规则':'不支持导出'}}</dd></div>
                <div v-if="s.test?.sample"><dt>最近样本</dt><dd>{{s.test.sample}}</dd></div>
                <div v-if="s.note"><dt>来源说明</dt><dd>{{s.note}}</dd></div>
              </dl>
            </td>
          </tr>
          </template>
        </tbody>
      </table>
      </div>
      <div v-if="!visible.length&&!busy" class="blank">
        <p>{{rows.length?'没有符合条件的来源。':'暂时没有来源。'}}</p>
        <button v-if="query||filter!=='全部状态'" @click="query='';filter='全部状态';searchInput?.focus()">查看全部来源</button>
      </div>
    </div>
    <footer v-if="chosen.length||testing" class="source-batch" aria-label="批量操作">
      <small role="status" v-if="chosen.length">已选 {{chosen.length}} 项<template v-if="hidden">，其中 {{hidden}} 项不在当前列表</template></small>
      <button v-if="chosen.length" class="online-link" :disabled="busy" @click="chosen=[];searchInput?.focus({preventScroll:true})">清空选择</button>
      <div class="online-actions">
        <button :disabled="!testing&&(busy||!selected.length)" @click="testing?stop=true:batch('test')"><CheckCheck/>{{testing?'停止检测':'检测选中项'}}</button>
        <template v-if="chosen.length">
          <button :disabled="busy" @click="batch('enable')">启用选中项</button>
          <button :disabled="busy" @click="batch('disable')">停用选中项</button>
          <button :disabled="busy||!exportable.length" title="只导出可分享的公开规则，不含凭据" @click="batch('export')"><Download/>导出规则</button>
        </template>
      </div>
    </footer>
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
    <dialog class="ui new-work" ref="auth" aria-label="确认来源允许下载">
      <section class="sheet"><header class="sheet-top"><h2>确认来源允许下载</h2><button class="icon" aria-label="关闭" @click="auth?.close()"><X/></button></header>
        <div class="sheet-body"><p>请核对「{{pending?.name}}」的原站许可。只有在平台明确允许保存到本机时，才可启用离线功能。此操作不会自动下载。</p><p v-if="pending?.host" class="source-host">{{pending.host}}</p></div>
        <footer class="sheet-actions"><button autofocus @click="auth?.close()">仅在线阅读</button><button class="primary" @click="grant">已确认允许下载</button></footer>
      </section>
    </dialog>
  </section>
</template>
<style scoped>
.ui.source-manager{display:flex;flex-direction:column}
.source-manager>*{flex:none}
.source-tools,.source-batch{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
.source-tools>nav{display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin-right:auto}
.source-tools>nav button{background:none;border:0;border-radius:4px;gap:6px;padding:4px 10px;min-height:31px;font-size:13px}
.source-tools>nav button small{color:inherit;font-variant-numeric:tabular-nums;font-size:12px}
.source-tools>nav button[aria-pressed=true]{background:var(--ui-accent);color:var(--ui-on-accent);font-weight:600}
.source-tools>nav button[aria-pressed=false]:hover{background:var(--ui-hover)}
.source-tools>button.plain{font-size:13px;padding:4px 8px}
.source-tools .test-query{width:151px;font-size:13px;padding-inline:10px}
.source-tools button[aria-pressed=true]{background:var(--chosen);color:var(--ui-accent)}
.source-help{margin:12px 0 16px;color:var(--ui-muted);line-height:1.6;font-size:13px}
.source-help button{margin-left:8px}
.source-manager .source-scroll{display:grid;grid-template-columns:minmax(0,1fr);flex:1;min-height:160px;border-top:1px solid var(--ui-line);grid-template-rows:minmax(0,1fr)}
.source-scroll .source-record,.source-index{min-height:0;overflow:auto;scroll-padding-top:48px}
.source-scroll .blank{overflow:auto}
.source-manager .source-split{grid-template-columns:clamp(222px,30%,350px) minmax(0,1fr)}
.source-index{border-right:1px solid var(--ui-line)}
.source-index>label,.source-index>div{display:flex;align-items:center;flex-direction:row;gap:12px;padding:0 12px;border-bottom:1px solid var(--ui-line)}
.source-index>label{min-height:41px;position:sticky;top:0;z-index:1;background:var(--ui-page);font-size:13px;color:var(--ui-muted);margin:0}
.source-index div.viewing{background:var(--chosen);box-shadow:inset 3px 0 var(--ui-accent)}
.source-index>div:hover:not(.viewing){background:var(--ui-hover)}
.source-index button{flex:1;min-width:0;background:none;border:0;text-align:left;align-items:start;flex-direction:column;padding:13px 0;gap:5px}
.source-index button strong{font-weight:550;font-size:15px;text-align:left;overflow-wrap:anywhere;white-space:normal}
.source-index button small{font-size:13px;color:var(--ui-muted)}
.source-profile{padding:clamp(12px,2vh,28px) clamp(18px,3.4vw,48px);scroll-padding:12px}
.source-profile .online-table,.source-profile tbody,.source-profile .online-table tr{display:block;background:transparent}
.source-profile .online-table tr:is(:hover,:focus-within){background:none}
.source-profile .online-table td{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 14px;padding:16px 0}
.source-profile .online-table td:last-child{border-bottom:0}
.source-profile .online-table td.source-name{padding-top:0}
.source-profile .online-table td.source-name small{width:100%;font-size:14px}
.source-profile .online-table h2{font:600 clamp(22px,2vw,30px)/1.5 var(--ink-serif);margin:0}
.source-profile .online-table h3{font-size:15px;min-width:100px;font-weight:550;margin:0 auto 0 0}
.source-profile td .online-actions button{padding:6px 14px;font-size:14px}
.source-record:not(.source-profile) td .online-link{display:block}
.source-scroll .source-name .source-more{display:inline-flex;max-width:100%;min-height:26px;font-size:15px;color:var(--ui-ink);background:none;border:none;padding:1px 0;white-space:normal;overflow-wrap:anywhere;gap:4px;font-weight:550;text-align:left;margin-right:8px}
.source-more>svg{width:14px;flex:none;color:var(--ui-muted)}
.source-more[aria-expanded=true]>svg{transform:rotate(180deg)}
.source-scroll .source-name .source-more:is(:hover,[aria-expanded=true]){color:var(--ui-accent)}
.source-name>span{font-size:12px;white-space:nowrap}
.source-scroll .source-extra td{padding:0 10px 14px 54px}
.source-scroll .source-extra dl{margin:0;display:flex;gap:12px 32px;padding:14px 20px;flex-wrap:wrap;background:var(--ui-surface);border:1px solid var(--ui-line);line-height:1.65;font-size:13px}
.source-extra dt{color:var(--ui-muted)}
.source-extra dd{margin:0}
.source-scroll .test-level{font-size:13px}
.source-scroll .test-level::before{content:'';display:inline-block;width:6px;height:6px;background:currentColor;vertical-align:2px;margin-right:6px}
.source-scroll .online-table :is(td,th) input[type=checkbox],.source-index input[type=checkbox]{flex:none;width:16px;height:16px;min-height:0;padding:0;accent-color:var(--ui-accent);cursor:pointer}
.source-scroll .online-table{table-layout:fixed}
.source-scroll th{position:sticky;top:0;z-index:1;box-shadow:inset 0 -1px var(--ui-line)}
.source-scroll th:first-child{width:44px}
.source-scroll th:nth-child(3){width:26%}
.source-scroll th:nth-child(4){width:110px}
.source-scroll th:last-child{width:152px}
.source-scroll .show-order th:last-child{width:208px}
.source-record:not(.source-profile) tbody .selected{background:color-mix(in srgb,var(--chosen) 60%,transparent)}
.source-scroll td .online-actions{gap:5px}
.source-scroll td .online-actions button{min-height:31px}
.source-scroll .source-toggle[aria-pressed=false]{color:var(--ui-accent);background:var(--chosen);border-color:transparent;font-weight:600}
.source-scroll .source-toggle[aria-pressed=false]:enabled:hover{background:var(--online-focus)}
.source-allowed{color:var(--ui-accent)}
.source-inactive{color:var(--ui-muted);font-size:12px;white-space:nowrap}
.source-batch{padding-top:12px;border-top:1px solid var(--ui-line)}
.source-batch .online-actions{margin-left:auto}
.source-batch>small{color:var(--ui-ink);font-size:14px}
.source-manager .online-warning button{margin-left:8px}
.source-manager .source-host{overflow-wrap:anywhere;font-size:14px;color:var(--ui-muted)}
.selection-review{line-height:1.8;max-height:40vh;overflow:auto;overflow-wrap:anywhere}
.source-manager .sheet-actions{flex-wrap:wrap}
@container (max-width:850px){
  .source-scroll th:first-child{width:36px}
  .source-scroll th:last-child,.source-scroll .show-order th:last-child{width:130px}
  .source-scroll th:nth-child(4){width:82px}
  .source-record:not(.source-profile) .online-table :is(td,th){padding:9px 6px}
  .source-index>div,.source-index>label{gap:8px;padding-inline:10px}
  .source-index button{padding:10px 0}
  .source-profile .online-table td{padding-block:12px}
  .source-tools>nav button{padding:4px 6px;gap:4px}
  .source-tools>nav{gap:0}
  .source-tools .test-query{width:144px;padding-inline:6px}
  .source-manager label.online-query{width:215px}
  .source-scroll .source-extra dl{gap:12px 22px}
  .source-scroll .online-actions button{padding:4px 7px}
  .source-batch,.source-tools{gap:6px 10px}
  .source-batch .online-actions button{padding:6px 8px}
}
@media(max-height:680px){
  .ui.source-manager{padding-block:14px}
  .source-manager>.online-head{margin-bottom:10px}
  .source-profile .online-table td{padding-block:10px}
  .source-manager .online-message{margin:0 0 8px}
  .source-help{margin:6px 0 9px}
  .source-batch{padding-top:8px}
}
</style>
