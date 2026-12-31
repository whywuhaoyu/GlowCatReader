<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowLeft,ClipboardPaste,FileText,Link2,Upload} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import {dateLabel,friendlyError,kindNames,sourceBase,testLabels,type RuleRow,type SourceTest} from '../online'
import {centerError,centerLoading,entryMap,getGroup,groups,joinGroup,loadCenter} from '../source_center'
import {flushPreferences} from '../preferences_sync'
import {privacy,showRestricted} from '../privacy'
import AppSelect from './AppSelect.vue'
import FollowImpact from './FollowImpact.vue'
import ResultPager from './ResultPager.vue'
import RuleComparison from './RuleComparison.vue'

const props=defineProps<{comic:boolean;generation:string}>()
const emit=defineEmits<{back:[message?:string]}>()
const base=sourceBase(props.comic)+'/rules'
const prefix=props.comic?'comic:':'novel:'
const tabs={files:'本地文件',paste:'粘贴文本',url:'网址导入'}
const mode=ref<keyof typeof tabs>('files')
const methodIcons={files:FileText,paste:ClipboardPaste,url:Link2}
const reading=ref(''),dragging=ref(false),editing=ref(false)
const file=ref<HTMLInputElement>(),label=ref(''),paste=ref(''),links=ref(''),query=ref('')
const busy=ref(false),message=ref(''),testing=ref(false)
const currentTargets=ref(true),unconfirmed=ref(false)
type PreviewRow=RuleRow & {origin?:string}
const rows=ref<PreviewRow[]>([]),inspecting=ref<PreviewRow>()
const impact=ref<InstanceType<typeof FollowImpact>>()
const discard=ref<HTMLDialogElement>(),textInput=ref<HTMLTextAreaElement>()
const discardReason=ref<'leave'|'change'|'replace'>('leave')
const touched=ref(false),tested=ref(new Set<number>())
const hasDraft=computed(()=>!!(paste.value.trim()||links.value.trim()||rows.value.length))
let nextAction:(()=>void)|undefined
function askDiscard(next:()=>void,why:typeof discardReason.value='leave'){
  if(discard.value?.open)return
  nextAction=next;discardReason.value=why;discard.value?.showModal()
}
function resolveDiscard(drop:boolean){
  const next=nextAction
  nextAction=undefined;discard.value?.close()
  if(drop)next?.()
  else textInput.value?.focus({preventScroll:true})
}
function requestSourceLeave(next:()=>void){
  if(busy.value){message.value='请等待本次操作结束，或先停止检测。';return}
  if(hasDraft.value)askDiscard(next)
  else next()
}
defineExpose({requestSourceLeave,hasDraft})

const filter=ref('全部状态'),language=ref(''),genre=ref(''),page=ref(1),size=ref(24)
const results=ref<HTMLElement>(),groupId=ref(''),newName=ref('')
function reason(row:RuleRow){
  if(/个人服务器|手动添加|手动配置/.test(row.error))return '需手动配置'
  if(/脚本|JavaScript|动态|解密|凭据|签名参数|登录|请求头|不能访问|站外|以外的域名/.test(row.error))return '不允许执行'
  if(/缺少|请填写/.test(row.error))return '缺少字段'
  return '暂不兼容'
}
const filters=computed(()=>{
  const states=['全部状态','可导入','可识别','部分兼容','重复来源','不兼容',
    ...new Set(available.value.filter(r=>r.error).map(reason)),'检测失败','已选中']
  return states.map(value=>({value,label:value}))
})
const choices=[{value:'skip',label:'跳过'},{value:'update',label:'更新'},{value:'copy',label:'另存'}]
function targets(row:RuleRow){
  if(!currentTargets.value)return []
  return (row.targets||[]).filter(t=>{
    const item=entryMap.value.get(prefix+t.id)
    return item&&item.exportable&&(item.rating!=='adult'||showRestricted.value)
  })
}
function targetOptions(row:RuleRow){
  return targets(row).map(t=>({
    value:t.id,label:t.id.slice(0,8)+' · '+t.name,
    description:(t.enabled?'已启用':'已停用')+' · '+(t.allow_download?'已允许下载':'未允许下载')
  }))
}
const available=computed(()=>rows.value.filter(r=>r.rating!=='adult'||showRestricted.value))
const languages=computed(()=>[...new Set(available.value.flatMap(r=>r.language?[r.language]:[]))].sort())
const genres=computed(()=>[...new Set(available.value.flatMap(r=>r.genres||[]))].sort())
const selected=computed(()=>available.value.filter(r=>r.checked&&!r.error))
const testable=computed(()=>selected.value.filter(r=>r.rating!=='adult'))
// 重复行可单独勾选用于检测，只有明确选择另存或更新才写入。
const imports=computed(()=>selected.value.filter(r=>!r.duplicate||r.action!=='skip'))
const conflict=computed(()=>{
  const ids=new Map<string,number>()
  for(const row of imports.value){
    if(row.action!=='update')continue
    if(!row.targetId||!targets(row).some(t=>t.id===row.targetId)){
      return {rows:[row.index],reason:'请为第 '+row.index+' 条选择有效的更新目标。'}
    }
    const first=ids.get(row.targetId)
    if(first)return {rows:[first,row.index],reason:'第 '+first+'、'+row.index+' 条要更新同一来源，请分别选择或另存。'}
    ids.set(row.targetId,row.index)
  }
})
const groupError=computed(()=>{
  if(!groupId.value)return ''
  if(!privacy.value.allowGroups&&imports.value.some(r=>r.rating==='adult'||
      r.action==='update'&&entryMap.value.get(prefix+r.targetId)?.rating==='adult'))return '当前设置不允许把受限来源加入组合。'
  if(groupId.value!=='+')return getGroup(groupId.value)?'':'所选组合已移除，请重新选择。'
  if(!newName.value.trim())return '请填写新组合名称。'
  return groups.value.some(g=>g.name===newName.value.trim())?'已有同名组合，请改名或选择现有组合。':''
})
const counts=computed(()=>{
  const errors=available.value.filter(r=>r.error).length
  const duplicates=available.value.filter(r=>!r.error&&r.duplicate).length
  const partial=available.value.filter(r=>!r.error&&!r.duplicate&&r.warnings?.length).length
  return {errors,duplicates,partial,ready:available.value.length-errors-duplicates-partial,hidden:rows.value.length-available.value.length}
})
const filtered=computed(()=>available.value.filter(r=>{
  if(language.value&&r.language!==language.value||genre.value&&!r.genres?.includes(genre.value))return false
  switch(filter.value){
    case '可导入':return !r.error&&!r.duplicate
    case '可识别':return !r.error&&!r.duplicate&&!r.warnings?.length
    case '部分兼容':return !r.error&&!r.duplicate&&!!r.warnings?.length
    case '重复来源':return r.duplicate
    case '不兼容':return !!r.error
    case '检测失败':return !!r.test?.error
    case '已选中':return r.checked
    case '全部状态':return true
    default:return !!r.error&&reason(r)===filter.value
  }
}))
const visible=computed(()=>filtered.value.slice((page.value-1)*size.value,page.value*size.value))
const checkable=computed(()=>visible.value.filter(r=>!r.error))
const shown=computed(()=>checkable.value.filter(r=>r.checked))
const all=computed(()=>!!checkable.value.length&&shown.value.length===checkable.value.length)
const matching=computed(()=>filtered.value.filter(r=>!r.error&&(!r.duplicate||r.action!=='skip')))
function turn(n:number){
  page.value=n
  if(results.value)results.value.scrollTop=0
}
function resetFilters(){filter.value='全部状态';language.value=genre.value='';turn(1)}
watch([language,genre,filter,size],()=>turn(1),{flush:'sync'})
watch(()=>filtered.value.length,n=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(n/size.value)))})
watch(showRestricted,enabled=>{
  if(enabled)return
  inspecting.value=undefined
  for(const row of rows.value)if(row.rating==='adult'||row.targetId&&!targets(row).some(t=>t.id===row.targetId)){
    row.checked=false;row.targetId='';row.action='skip'
  }
  message.value=''
  resetFilters()
})
async function revealConflict(){
  const target=conflict.value?.rows.at(-1)
  resetFilters()
  const index=filtered.value.findIndex(r=>r.index===target)
  turn(Math.max(1,Math.floor(index/size.value)+1))
  await nextTick()
  const control=results.value?.querySelector<HTMLElement>('.rule-conflict .app-select-trigger')
  control?.focus({preventScroll:true})
  control?.scrollIntoView({block:'center'})
}
async function chooseAction(row:RuleRow,event:Event){
  row.checked=row.action!=='skip'
  if(row.action!=='update')return
  const tr=(event.target as HTMLElement)?.closest('tr')
  await nextTick()
  tr?.nextElementSibling?.scrollIntoView({block:'nearest'})
}
function toggleAll(){const flag=!all.value;for(const r of checkable.value)r.checked=flag}
function selectOnly(list:RuleRow[]){
  const chosen=new Set(list)
  for(const r of rows.value)r.checked=chosen.has(r)
}
function invalidate(){
  if(rows.value.length){rows.value=[];message.value='输入已修改，请重新读取规则。'}
  else message.value=''
}
function clearDraft(){
  paste.value=links.value=label.value=query.value=groupId.value=newName.value=''
  unconfirmed.value=false
  rows.value=[];inspecting.value=undefined;editing.value=false
  nextAction=undefined
}
function toggleEditor(){
  editing.value=!editing.value
  if(editing.value)void nextTick(()=>textInput.value?.focus())
}
function switchMode(next:keyof typeof tabs){
  if(next===mode.value||busy.value)return
  const change=()=>{
    clearDraft();mode.value=next;message.value='';resetFilters()
    void nextTick(()=>textInput.value?.focus())
  }
  if(hasDraft.value)askDiscard(change,'change')
  else change()
}


let cancelled=false,unmounted=false,controller:AbortController|undefined
function stop(){cancelled=true;controller?.abort()}
onBeforeUnmount(()=>{unmounted=true;stop();clearDraft()})
function fileChanged(){
  const files=Array.from(file.value?.files||[])
  if(file.value)file.value.value=''
  if(files.length)replaceFiles(files)
}
function drag(event:DragEvent){
  if(!event.dataTransfer?.types.includes('Files'))return
  event.preventDefault()
  event.dataTransfer.dropEffect=busy.value?'none':'copy'
  dragging.value=!busy.value
}
function leave(event:DragEvent){
  if(!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node|null))dragging.value=false
}
function drop(event:DragEvent){
  dragging.value=false
  const files=Array.from(event.dataTransfer?.files||[])
  if(!files.length)return
  event.preventDefault()
  if(busy.value)return
  replaceFiles(files)
}
function replaceFiles(files:File[]){
  const change=()=>{clearDraft();mode.value='files';void preview(files)}
  if(hasDraft.value)askDiscard(change,'replace')
  else change()
}
async function preview(files:File[]=[]){
  if(busy.value)return
  const remote=mode.value==='url'
  const batch=mode.value==='files'?files:remote?links.value.trim().split(/\r?\n/).map(s=>s.trim()).filter(Boolean):[paste.value]
  if(!batch.length||batch.length>20){message.value='单次请选择 1 至 20 份文件或链接。';return}
  if(files.reduce((n,f)=>n+f.size,0)>4*1024*1024){message.value='单批本地文件总量不能超过 4 MB。';return}
  if(remote&&privacy.value.localOnly){message.value='仅本地阅读下无法读取网址，请改用文件或粘贴 JSON。';return}
  cancelled=false;busy.value=true;message.value='';resetFilters();tested.value.clear();touched.value=false
  controller=new AbortController()
  const seen=new Set<string>(),next:PreviewRow[]=[]
  try{
    for(const [i,input] of batch.entries()){
      if(cancelled)return
      reading.value='正在读取 '+(i+1)+' / '+batch.length+'…'
      try{
        const body=remote?{url:input}:{content:typeof input==='string'?input:await readFile(input)}
        const list=await api<RuleRow[]>(base+'/preview',body,controller.signal)
        if(next.length+list.length>500)throw RangeError()
        const origin=batch.length>1?(typeof input==='string'?'网址 '+(i+1):input.name):''
        for(const r of list){
          // 同一域名可提供多个检索入口。与保存时共用服务端规范化后的身份。
          if(!r.error&&r.signature){
            if(seen.has(r.signature))r.duplicate=true
            seen.add(r.signature)
          }
          next.push({...r,origin,index:next.length+1,checked:!r.error&&!r.duplicate&&r.rating!=='adult',action:'skip'})
        }
      }catch(e){
        if(cancelled)return
        if(e instanceof RangeError||next.length===500)throw Error('本批超过 500 条，请分批读取，尚未导入任何内容。')
        next.push({index:next.length+1,name:typeof input==='string'?tabs[mode.value]+' '+(i+1):input.name,
          error:friendlyError(e),checked:false,action:'skip'})
      }
    }
    if(next.some(r=>r.targets?.length)){
      await loadCenter()
      if(cancelled)return
      currentTargets.value=!centerError.value&&!centerLoading.value
      if(!currentTargets.value)message.value='已有来源未能刷新。仍可另存，更新前请重新读取。'
    }else currentTargets.value=true
    if(cancelled)return
    for(const r of next){
      const available=targets(r)
      r.targetId=available.length===1?available[0].id:''
    }
    label.value=mode.value==='files'?(files.length===1?files[0].name:files.length+' 个文件'):tabs[mode.value]
    rows.value=next;editing.value=false;unconfirmed.value=false
    if(!next.length)message.value='没有可读取的规则。'
  }catch(e){if(!cancelled)message.value=friendlyError(e)}
  finally{
    if(cancelled&&!unmounted)message.value='已停止读取，未更改原有来源。'
    busy.value=false;reading.value='';controller=undefined
  }
}
async function readFile(input:File){
  const bytes=await input.arrayBuffer()
  try{return new TextDecoder('utf-8',{fatal:true}).decode(bytes)}
  catch{throw Error('无法按 UTF-8 读取此文件，请检查编码。')}
}

const review=ref<HTMLDialogElement>(),operation=ref<'检测'|'导入'>('检测')
const outside=computed(()=>{
  const current=new Set(shown.value)
  return (operation.value==='检测'?testable.value:imports.value).filter(r=>!current.has(r))
})
function requestBatch(action:'检测'|'导入'){
  if(testing.value){stop();return}
  if(busy.value)return
  operation.value=action
  if(outside.value.length)review.value?.showModal()
  else executeBatch()
}
function executeBatch(){
  review.value?.close()
  if(operation.value==='检测')void test()
  else void apply()
}
async function test(){
  if(busy.value||!testable.value.length||privacy.value.localOnly)return
  testing.value=busy.value=true;cancelled=false
  const list=testable.value,word=query.value.trim()
  controller=new AbortController()
  tested.value.clear();touched.value=true
  try{
    for(const [i,row] of list.entries()){
      if(cancelled||privacy.value.localOnly)break
      if(!testable.value.includes(row))continue
      message.value='正在检测 '+(i+1)+' / '+list.length
      try{row.test=await api<SourceTest>(base+'/try',{query:word,rule:row.rule},controller.signal)}
      catch(e){
        if(cancelled)break
        row.test={level:'failed',stage:'检测',error:friendlyError(e)}
      }
      row.test.checked=new Date().toISOString()
      tested.value.add(row.index)
      if(i+1<list.length)await new Promise<void>(resolve=>setTimeout(resolve,350))
    }
    message.value=(cancelled?'已停止后续检测。':'检测结束。')+'本轮检测 '+tested.value.size+' 条，检测不会启用来源。'
  }finally{testing.value=busy.value=false;controller=undefined}
}
async function groupResult(ids:string[]){
  if(!groupId.value||!ids.length)return ''
  // 规则已独立提交。组合失败时只重试分组，不能再把同一批当成新规则导入。
  await loadCenter()
  const keys=ids.map(id=>prefix+id)
  const entries=keys.map(k=>entryMap.value.get(k))
  if(unmounted||centerLoading.value||centerError.value||entries.some(s=>!s))return '来源列表尚未刷新，请稍后在来源中心加入组合。'
  if(entries.some(s=>s?.rating==='adult')&&(!privacy.value.allowGroups||!showRestricted.value))return '分级设置已变化，未加入组合。'
  try{
    const group=joinGroup(groupId.value==='+'?'':groupId.value,keys,newName.value.trim())
    try{await flushPreferences()}catch{return '组合保留在本机，尚未同步到书库。'}
    return '已加入「'+group.name+'」。'
  }catch(e){return '未加入组合。'+friendlyError(e)}
}
async function apply(){
  if(busy.value||unconfirmed.value||!imports.value.length||conflict.value||groupError.value)return
  busy.value=true;message.value=''
  try{
    const list=imports.value
    const items=list.map(r=>({rule:r.rule,action:r.action,
      ...(r.action==='update'?{target_id:r.targetId,target_revision:r.target_revision}:{})}))
    const targets=items.flatMap(item=>item.target_id?[item.target_id]:[])
    if(!props.comic&&targets.length&&!await impact.value?.confirm(targets))return
    if(unmounted||conflict.value||groupError.value||imports.value!==list)return
    const result=await api<{saved:string[];skipped:number}>(base+'/import',{generation:props.generation,items})
    const updated=result.saved.filter(id=>targets.includes(id)).length
    const ignored=rows.value.length-result.saved.length
    const note='新增 '+(result.saved.length-updated)+' 条，更新 '+updated+' 条，未导入 '+ignored+' 条。'
    const group=await groupResult(result.saved).catch(()=>'组合状态未确认，请在来源中心核对。')
    if(!unmounted){clearDraft();emit('back',note+group+'新增及更新的来源均已停用。')}
  }catch(e){
    unconfirmed.value=e instanceof ApiError&&!e.responseComplete
    message.value=unconfirmed.value?'保存结果未确认，请先到来源中心核对，避免重复导入。':friendlyError(e)
  }finally{busy.value=false}
}
</script>
<template>
  <section class="ui online-page harbor rule-import" :class="{'has-preview':rows.length,'is-dragging':dragging}"
    @dragover="drag" @dragleave="leave" @drop="drop">
    <header class="rule-banner">
      <button class="compact" title="返回来源中心" aria-label="返回管理" :disabled="busy" @click="requestSourceLeave(()=>emit('back'))"><ArrowLeft/></button>
      <h1 class="harbor-primary">导入{{comic?'漫画图源':'小说书源'}}</h1>
      <ol class="rule-stages" aria-label="导入进度">
        <li :aria-current="rows.length?undefined:'step'">1　读取规则</li>
        <li :aria-current="rows.length?'step':undefined">2　核对并导入</li>
      </ol>
    </header>
    <nav class="top-tabs rule-method" aria-label="导入方式">
      <button v-for="(title,id) in tabs" :key="id" :aria-current="id===mode?'page':undefined" :disabled="busy" @click="switchMode(id)">
        <component :is="methodIcons[id]"/>{{title}}
      </button>
      <div v-if="mode==='files'&&rows.length" class="rule-filename">
        <span>{{label}}</span><button class="online-link" :disabled="busy" @click="file?.click()">重新选择</button>
      </div>
      <div v-else-if="rows.length" class="rule-filename">
        <button class="online-link" :disabled="busy" @click="toggleEditor">{{editing?'收起输入':mode==='url'?'编辑网址':'编辑文本'}}</button>
      </div>
    </nav>
    <input ref="file" type="file" accept=".json,.txt,application/json,text/plain" multiple hidden @change="fileChanged">
    <section v-if="!rows.length||editing" class="rule-input">
      <div v-if="mode==='files'" class="rule-drop">
        <svg class="rule-folio" viewBox="0 0 102 86" aria-hidden="true" fill="none">
          <g stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round">
            <path d="m12 25 41-13 18 56-41 13Z" fill="var(--chosen)"/>
            <path d="M28 17 74 8l11 59-46 9Z" fill="var(--ui-control)"/>
            <path d="M42 11h34l14 14v46H42Z" fill="var(--folio-paper)"/>
            <path d="M76 11v14h14M51 35h28m-28 7h22m-22 7h26m-26 7h12"/>
            <path stroke-width="2" d="M10 54h19m-9.5-9.5v19"/>
          </g>
        </svg>
        <h2>{{dragging?'松开即可读取':'拖入一个或多个规则文件'}}</h2>
        <p>支持 UTF-8 编码的 JSON 和 TXT，每批最多 20 个文件，共 4 MB、500 条规则。</p>
        <button class="primary" :disabled="busy" @click="file?.click()"><Upload/>选择文件</button>
      </div>
      <div v-else class="rule-text">
        <textarea ref="textInput" :disabled="busy" v-if="mode==='paste'" v-model="paste"
          spellcheck="false" aria-label="规则 JSON" placeholder="粘贴单条规则、JSON 数组或含 sources 字段的规则包" @input="invalidate"/>
        <textarea v-else ref="textInput" :disabled="busy" v-model="links" spellcheck="false" aria-label="规则链接"
          placeholder="每行一个公开 HTTPS JSON 地址，最多 20 个" @input="invalidate"/>
        <button :class="{primary:!rows.length}" :disabled="busy||!(mode==='paste'?paste.trim():links.trim())||mode==='url'&&privacy.localOnly"
          @click="preview()">{{mode==='url'?'下载并读取规则':'读取规则'}}</button>
      </div>
      <div v-if="!rows.length" class="rule-hints">
        <p>{{mode==='url'?(privacy.localOnly?'仅本地阅读下不可下载规则，可改用本地文件。':'读取时访问所填网址，请勿使用登录链接、私有订阅或含密钥的地址。'):'文件和文本仅在本机读取，选择检测后才会访问来源。'}}</p>
        <p>{{comic?'可导入光猫公开配置和阅读 3 静态图片规则。':'可导入阅读 3 静态小说规则。'}}支持 CSS、XPath 和基础 JSONPath。含脚本、登录或解密的规则不执行。</p>
      </div>
    </section>
    <p class="rule-notice" role="status" v-if="message||reading">
      {{reading||message}}<button class="online-link" v-if="reading" @click="stop">停止读取</button>
    </p>
    <template v-if="rows.length">
      <div class="rule-summary">
        <h2>导入预览</h2>
        <span role="status">共 {{rows.length}} 条　可识别 {{counts.ready}}　部分兼容 {{counts.partial}}　重复 {{counts.duplicates}}　<span :class="{'online-warning':counts.errors}">不兼容 {{counts.errors}}</span><template v-if="counts.hidden">　已隐藏 {{counts.hidden}}</template></span>
        <div class="rule-filters">
          <AppSelect v-model="filter" label="预览状态" :options="filters"/>
          <select v-if="languages.length" v-model="language" aria-label="规则语言">
            <option value="">全部语言</option><option v-for="v in languages" :key="v" :value="v">{{v}}</option>
          </select>
          <select v-if="genres.length" v-model="genre" aria-label="规则题材">
            <option value="">全部题材</option><option v-for="v in genres" :key="v" :value="v">{{v}}</option>
          </select>
        </div>
      </div>
      <div class="rule-batch">
        <strong>已选 {{selected.length}} 条<small v-if="selected.length!==shown.length">（页外 {{selected.length-shown.length}} 条）</small></strong>
        <button class="online-link" :disabled="busy||!matching.length" @click="selectOnly(matching)">只选匹配项 {{matching.length}}</button>
        <button class="online-link" :disabled="busy||!selected.length" @click="selectOnly([])">取消选择</button>
        <div class="rule-test">
          <input class="rule-query" :disabled="busy||privacy.localOnly" v-model="query" aria-label="检测关键词" placeholder="检测关键词（选填）" maxlength="160">
          <button :title="privacy.localOnly?'已开启仅本地阅读，无法联网检测来源':undefined" :disabled="!testing&&(busy||!testable.length||privacy.localOnly)" @click="requestBatch('检测')">{{testing?'停止检测':privacy.localOnly?'仅本地阅读':'检测选中项'}}</button>
        </div>
      </div>
      <div ref="results" class="rule-results">
        <table class="online-table">
          <thead><tr>
            <th><input type="checkbox" aria-label="选择当前显示的兼容规则" :checked="all" :indeterminate="!!shown.length&&!all" :disabled="busy||!checkable.length" @change="toggleAll"></th>
            <th>来源名称</th><th class="rule-kind">语言与类型</th><th>兼容性</th><th>检测与说明</th><th>重复处理</th>
          </tr></thead>
          <tbody>
            <template v-for="r in visible" :key="r.index">
              <tr :class="{'rule-conflict':conflict?.rows.includes(r.index),'will-add':r.checked&&!r.error}">
                <td><input type="checkbox" v-model="r.checked" :disabled="busy||!!r.error" :aria-label="'选择 '+r.name"></td>
                <td>
                  <div class="rule-name">
                    <span class="rule-monogram" aria-hidden="true">{{r.error?'?':Array.from(r.name)[0]}}</span>
                    <div>
                      <span class="rule-index" v-if="conflict?.rows.includes(r.index)">第 {{r.index}} 条 · </span>
                      <button v-if="r.rule" class="rule-inspect" :aria-label="'核对 '+r.name" @click="inspecting=r">{{r.name}}</button>
                      <span v-else>{{r.name}}</span>
                      <small v-if="r.host||r.origin" class="rule-origin" :title="r.origin">{{[r.host,r.origin].filter(Boolean).join(' · ')}}</small>
                      <small class="compact-kind" v-if="r.kind">{{r.language||'未标注'}} · {{kindNames[r.kind]||r.kind}}</small>
                    </div>
                  </div>
                </td>
                <td class="rule-kind">{{r.language||'—'}}<small v-if="r.kind">{{kindNames[r.kind]||r.kind}}</small></td>
                <td :class="r.error?'online-warning':'rule-ok'">
                  {{r.error?reason(r):r.warnings?.length?'部分兼容':'可识别'}}
                  <small v-if="r.duplicate">重复来源</small><small v-if="r.rating==='adult'">成人向</small>
                </td>
                <td>
                  <template v-if="r.test"><small v-if="touched&&!tested.has(r.index)">上次结果 · 本轮未测</small>{{testLabels[r.test.level]}} · {{r.test.stage}}<small>{{dateLabel(r.test.checked)}} · {{r.test.error||r.test.sample}}</small></template>
                  <template v-else-if="!r.error&&r.rating==='adult'">须导入并单独确认启用后才能检测。</template>
                  <template v-else>{{r.error||(r.duplicate?(r.target_revision?'书库已存在':'本批已存在相同来源'):'尚未检测')}}</template>
                  <small v-if="r.warnings?.length">{{r.warnings.join(' · ')}}</small>
                </td>
                <td>
                  <AppSelect v-if="r.duplicate" v-model="r.action" :options="targets(r).length?choices:choices.filter(item=>item.value!=='update')" label="重复处理" :disabled="busy" @change="chooseAction(r,$event)"/>
                  <button class="online-link" v-else-if="r.rule" @click="inspecting=r">查看规则</button><span v-else>—</span>
                </td>
              </tr>
              <tr v-if="r.action==='update'" class="rule-target" :class="{'rule-conflict':conflict?.rows.includes(r.index)}">
                <td colspan="6">
                  <div>
                    <strong>更新目标</strong>
                    <AppSelect v-if="targets(r).length>1" :model-value="r.targetId||''" @update:model-value="r.targetId=$event"
                      :options="targetOptions(r)" label="更新目标" placeholder="选择要更新的副本" :disabled="busy"/>
                    <span v-else>{{targetOptions(r)[0]?.label||'请重新读取规则'}}</span>
                    <button class="online-link" v-if="r.targetId" @click="inspecting=r">对照改动</button>
                    <small>将停用此来源，重置下载授权和检测记录。</small>
                  </div>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
        <div v-if="!visible.length" class="blank">
          {{!available.length?'当前分级设置已隐藏全部规则。':'没有匹配的规则。'}}
          <button v-if="available.length" @click="resetFilters">查看全部规则</button>
        </div>
      </div>
      <ResultPager v-if="filtered.length>12" :page="page" :size="size" :total="filtered.length" label="导入预览分页" @page="turn" @size="size=$event"/>
    </template>
    <footer>
      <div class="rule-decision" role="status">
        <span v-if="unconfirmed" class="online-warning">保存结果未确认，重新读取后才能再次提交。</span>
        <template v-else-if="conflict"><span class="online-warning">{{conflict.reason}}</span> <button class="online-link" @click="revealConflict">定位冲突</button></template>
        <span v-else-if="groupError" class="online-warning">{{groupError}}</span>
        <template v-else>
          <p v-if="rows.length">将导入 {{imports.length}} 条<template v-if="selected.length>imports.length">，跳过 {{selected.length-imports.length}} 条</template></p>
          <small>{{rows.length?'识别仅校验格式，导入后须单独启用。':'新来源默认停用，不会自动下载。'}}</small>
        </template>
      </div>
      <div v-if="rows.length" class="rule-group">
        <select v-model="groupId" aria-label="导入后加入组合" :disabled="busy">
          <option value="">不加入组合</option><option value="+">新建组合</option>
          <option v-for="g in groups" :value="g.id" :key="g.id">加入「{{g.name}}」</option>
        </select>
        <input v-if="groupId==='+'" v-model="newName" :disabled="busy" maxlength="48" aria-label="新组合名称" placeholder="新组合名称">
      </div>
      <div class="rule-actions">
        <button :disabled="busy" @click="requestSourceLeave(()=>emit('back'))">取消</button>
        <button class="primary" :disabled="busy||unconfirmed||!imports.length||!!conflict||!!groupError" @click="requestBatch('导入')">导入选中项</button>
      </div>
    </footer>
    <FollowImpact v-if="!comic" ref="impact"/>
    <RuleComparison v-if="inspecting" :row="inspecting" :targets="targets(inspecting)" :prefix="prefix" @close="inspecting=undefined"/>
    <dialog ref="review" class="ui new-work" aria-label="核对筛选外的规则">
      <section class="sheet">
        <header class="sheet-top"><h2>核对{{operation}}范围</h2></header>
        <div class="sheet-body">
          <p>以下 {{outside.length}} 条不在当前页，仍将{{operation}}。{{operation==='检测'?'检测会访问规则中的站点。':''}}</p>
          <ul class="rule-review">
            <li v-for="r in outside" :key="r.index">第 {{r.index}} 条　{{r.name}} · {{r.host}}<template v-if="operation==='导入'&&r.action==='update'"> · 更新现有来源</template></li>
          </ul>
        </div>
        <footer class="sheet-actions">
          <button autofocus @click="review?.close();resetFilters()">返回核对</button>
          <button class="primary" @click="executeBatch">继续{{operation}} {{operation==='检测'?testable.length:imports.length}} 条</button>
        </footer>
      </section>
    </dialog>
    <dialog ref="discard" class="ui new-work" aria-label="核对未完成的导入" @cancel.prevent="resolveDiscard(false)">
      <section class="sheet">
        <header class="sheet-top"><h2>{{discardReason==='change'?'切换导入方式？':discardReason==='replace'?'重新读取文件？':'放弃本次导入？'}}</h2></header>
        <div class="sheet-body"><p>{{discardReason==='leave'?'尚未导入的规则、输入和选择将被清空。':'当前输入、预览和选择将被替换，已保存的来源不受影响。'}}</p></div>
        <footer class="sheet-actions"><button autofocus @click="resolveDiscard(false)">留在此处</button>
          <button @click="resolveDiscard(true)">{{discardReason==='change'?'放弃预览并切换':discardReason==='replace'?'读取新文件':'放弃并离开'}}</button>
        </footer>
      </section>
    </dialog>
  </section>
</template>
<style scoped>
.ui.rule-import{
  display:flex;flex-direction:column;min-width:0;padding:clamp(16px,2.65vh,28px) var(--folio-gutter) 14px;
  margin:0 auto;width:100%;max-width:1560px;scrollbar-gutter:auto;--small:calc(13px * var(--font-scale))
}
.ui.rule-import.is-dragging{outline:2px dashed var(--ui-accent);outline-offset:-8px;background:var(--chosen)}
.rule-import>*{flex:none}
.rule-banner,.rule-stages,.rule-summary,.rule-filters,.rule-batch,.rule-test,.rule-name,.rule-group,.rule-actions,
.rule-text,.rule-filename,.rule-import>footer,.rule-target td>div{display:flex;align-items:center;min-width:0;gap:10px}
.rule-banner,.rule-batch,.rule-summary,.rule-target td>div,.rule-import>footer{flex-wrap:wrap}
.rule-banner{gap:12px;margin-bottom:7px}
.rule-banner .compact{padding:4px;margin-left:-5px;color:var(--ui-muted)}
.rule-banner .compact svg{width:18px;height:18px}
.rule-stages{padding:0;gap:20px;margin:0 0 0 auto;list-style:none;font-size:var(--small);color:var(--ui-muted)}
.rule-stages li[aria-current]{color:var(--ui-accent);font-weight:600}
.rule-method .rule-filename{margin-left:auto;max-width:48%}
.rule-method .rule-filename span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--ui-muted)}
.rule-method .rule-filename button{flex:none;font-size:var(--small)}
.rule-input{min-width:0;width:min(780px,100%);margin:clamp(30px,10vh,126px) auto 30px}
.rule-drop,.rule-text{background:var(--ui-surface);border-radius:6px}
.rule-drop{
  display:flex;flex-direction:column;align-items:center;text-align:center;gap:12px;padding:clamp(22px,5vh,52px) 18px;
  border:1px dashed color-mix(in srgb,var(--ui-muted) 52%,var(--ui-line))
}
.rule-import.is-dragging .rule-drop{border-color:var(--ui-accent)}
.ui.rule-import .rule-drop .rule-folio{width:92px;height:76px;color:var(--ui-accent);margin-bottom:3px}
.rule-drop h2{font:600 calc(21px * var(--font-scale))/1.5 var(--ink-serif)}
.rule-drop p,.rule-hints,.rule-decision small,.rule-notice{font-size:var(--small);line-height:1.7;color:var(--ui-muted)}
.rule-drop button{margin-top:7px;padding-inline:22px}
.rule-hints{margin-top:18px}
.rule-text{padding:18px;flex-direction:column;align-items:flex-end;gap:14px}
.rule-text textarea{min-height:124px;height:clamp(150px,24vh,240px);max-height:38vh;font:14px/1.5 Consolas,monospace}
.has-preview .rule-input{margin:12px 0 0;width:100%}
.has-preview .rule-text{padding:0;flex-direction:row;align-items:center;background:none}
.has-preview .rule-text textarea{min-height:38px;height:48px;resize:vertical}
.has-preview .rule-text button{flex:none}
.rule-notice{display:flex;align-items:center;gap:12px;color:var(--ui-accent);margin-block:6px;overflow-wrap:anywhere}
.rule-summary{gap:8px 12px;padding:12px 0;justify-content:space-between}
.rule-summary h2{font:600 calc(17px * var(--font-scale))/1.5 var(--ink-serif)}
.rule-summary>span{font-size:var(--small);margin-right:auto;line-height:1.6;color:var(--ui-muted);font-variant-numeric:tabular-nums}
.rule-filters,.rule-test,.rule-group{gap:8px;font-size:var(--small)}
.rule-filters select,.rule-group select{width:auto;min-width:94px;max-width:150px;padding:6px 9px;overflow:hidden;text-overflow:ellipsis}
.rule-filters select{background-color:transparent}
.rule-import .rule-batch{font-size:var(--small);gap:8px 14px;padding:6px 10px;border-radius:4px;border:1px solid var(--ui-line);background:var(--nav-bg)}
.rule-batch strong{display:flex;align-items:center;gap:6px;font-weight:600;font-variant-numeric:tabular-nums}
.rule-batch strong::before{content:'';height:7px;width:7px;border-radius:100%;background:var(--ui-accent)}
.rule-batch strong small{color:var(--ui-muted);font:inherit;font-weight:400}
.rule-test{margin-left:auto}
.rule-import .rule-test .rule-query{width:166px}
.rule-batch :is(input,button){min-height:30px;padding-block:4px}
.rule-import .rule-results{min-height:142px;overflow:auto;flex:1;margin-top:6px;scroll-padding-top:46px;overscroll-behavior:contain}
.rule-review{line-height:1.8;max-height:38vh;overflow:auto;overflow-wrap:anywhere;margin-top:6px}
.rule-results .will-add:not(.rule-conflict){background:color-mix(in srgb,var(--chosen) 55%,transparent)}
.rule-results .rule-conflict{background:color-mix(in srgb,var(--danger) 6%,var(--ui-page))}
.rule-index{color:var(--danger);font-weight:600}
.rule-results table{table-layout:fixed;font-size:var(--desk-size)}
.rule-results .online-table :is(td,th){padding:9px 10px}
.rule-results .online-table th{position:sticky;top:0;z-index:1;background:var(--ui-page);font-size:var(--small)}
.rule-results :is(th,td):first-child{width:36px;text-align:center}
.rule-results :is(th,td):nth-child(2){width:31%}
.rule-results th:nth-child(3){width:12%}
.rule-results th:nth-child(4){width:12%}
.rule-results th:last-child{width:120px}
.rule-results .online-table td small{margin-top:2px;line-height:1.45;font-size:calc(12px * var(--font-scale))}
.rule-results .rule-ok{color:var(--ui-accent)}
.rule-name>div{min-width:0;overflow-wrap:anywhere}
.rule-name .rule-origin{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.rule-monogram{
  width:25px;height:30px;display:flex;align-items:center;justify-content:center;flex:none;
  background:var(--ui-control);border:1px solid var(--ui-line);border-radius:2px;box-shadow:0 1px 2px #23282516;
  font:600 14px/1.4 var(--ink-serif);color:var(--ui-accent)
}
.rule-import .rule-inspect{
  padding:0;border:none;min-height:0;background:none;font:600 calc(16px * var(--font-scale))/1.45 var(--ink-serif);
  text-align:left;display:inline;white-space:normal;overflow-wrap:anywhere;color:var(--ui-ink)
}
.rule-inspect:hover,.rule-inspect:focus-visible{text-decoration:underline;text-underline-offset:3px}
.rule-results .compact-kind{display:none}
.rule-results .rule-target td{width:auto;text-align:left;padding-left:44px}
.rule-target td>div{gap:6px 12px;text-align:left;overflow-wrap:anywhere}
.rule-target td>div>:nth-child(2){flex:1 1 220px;min-width:0;max-width:100%}
.rule-target strong{font-size:var(--small)}
.rule-target small{max-width:100%;white-space:normal}
.rule-import>footer{border-top:1px solid var(--ui-line);padding-top:12px;margin-top:auto}
.rule-decision{margin-right:auto;min-width:0;flex:1 1 150px}
.rule-decision>p{font-size:var(--desk-size);color:var(--ui-ink);margin-bottom:2px}
.rule-group input{width:145px}
.rule-actions{margin-left:auto}
.rule-group+.rule-actions{margin-left:0}
.rule-results .blank{min-height:100px;padding-block:16px}
@container (max-width:880px){
  .rule-test .rule-query{max-width:142px}
  .rule-import .rule-batch{gap:6px 10px}
  .rule-results .online-table :is(th,td){padding:8px 6px}
  .rule-results .rule-kind,.rule-results .rule-monogram{display:none}
  .rule-results .compact-kind{display:block}
  .rule-results th:nth-child(4){width:15%}
  .rule-results th:last-child{width:104px}
  .rule-filters select{max-width:120px}
}
@container (max-width:630px){
  .rule-stages,.rule-method .rule-filename span{display:none}
  .rule-test{margin-left:0}
  .rule-banner{margin-bottom:2px}
  .rule-import .rule-method,.rule-import .rule-batch{column-gap:10px}
  .rule-import .rule-method button{gap:4px}
  .rule-import .rule-method button svg{display:none}
  .rule-group{flex-wrap:wrap}
  .rule-results .online-table :is(th,td){padding-inline:4px}
  .rule-results th:nth-child(4){width:16%}
  .rule-results th:last-child{width:86px}
  .rule-results .rule-target td{padding-left:24px}
}
@media(max-height:700px){
  .ui.rule-import{padding-block:12px}
  .rule-banner{margin-bottom:2px}
  .rule-input{margin-block:5vh}
  .rule-method button{min-height:30px;padding-block:2px 8px}
  .has-preview .rule-summary{padding:7px 0}
  .has-preview .rule-results :is(th,td){padding-block:6px}
  .has-preview>footer{padding-top:8px}
  .has-preview .rule-text textarea{height:38px;padding-block:6px}
  .has-preview .rule-text textarea:focus{height:68px}
  .has-preview .rule-input{margin-top:8px}
  .ui.rule-import .result-pager{padding-block:6px}
}
</style>
