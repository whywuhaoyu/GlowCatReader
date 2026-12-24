<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref} from 'vue'
import {ArrowLeft,FileText,Upload} from 'lucide-vue-next'
import {api} from '../api'
import {friendlyError,kindNames,sourceBase,testLabels,type RuleRow,type SourceTest} from '../online'
import AppSelect from './AppSelect.vue'
import FollowImpact from './FollowImpact.vue'
const props=defineProps<{comic:boolean;generation:string}>()
const emit=defineEmits<{back:[message?:string]}>()
const base=sourceBase(props.comic)+'/rules'
const tabs={files:'本地文件',paste:'粘贴文本',url:'网址导入'}
const mode=ref<keyof typeof tabs>('files')
const file=ref<HTMLInputElement>(),label=ref(''),paste=ref(''),links=ref(''),query=ref('')
const busy=ref(false),message=ref(''),testing=ref(false),filter=ref('全部状态')
const rows=ref<RuleRow[]>([])
const impact=ref<InstanceType<typeof FollowImpact>>()
const discard=ref<HTMLDialogElement>(),textInput=ref<HTMLTextAreaElement>()
const switchPreview=ref(false),touched=ref(false),tested=ref(new Set<number>())
const hasDraft=computed(()=>!!(paste.value.trim()||links.value.trim()||rows.value.length))
let nextAction:(()=>void)|undefined
function askDiscard(next:()=>void,switching=false){
  if(discard.value?.open)return
  nextAction=next;switchPreview.value=switching;discard.value?.showModal()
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
function invalidate(){
  if(rows.value.length){rows.value=[];message.value='输入已修改，请重新读取规则。'}
}
const filters=['全部状态','可导入','重复来源','不兼容','检测失败'].map(value=>({value,label:value}))
const choices=[{value:'skip',label:'跳过'},{value:'update',label:'更新'},{value:'copy',label:'另存'}]
const selected=computed(()=>rows.value.filter(r=>r.checked&&!r.error))
// 勾选也可用于检测。标记为跳过的重复行不计入实际导入数。
const imports=computed(()=>selected.value.filter(r=>!r.duplicate||r.action!=='skip'))
const conflict=computed(()=>{
  const ids=new Map<string,number>()
  for(const row of imports.value){
    if(row.action!=='update')continue
    if(!row.targetId)return {rows:[row.index],reason:'请为第 '+row.index+' 条选择更新目标。'}
    const first=ids.get(row.targetId)
    if(first)return {rows:[first,row.index],reason:'第 '+first+'、'+row.index+' 条指向同一来源，请分别选择或另存。'}
    ids.set(row.targetId,row.index)
  }
})
const results=ref<HTMLElement>()
async function revealConflict(){
  filter.value='全部状态'
  await nextTick()
  const control=results.value?.querySelector<HTMLElement>('.rule-conflict .app-select-trigger')
  control?.focus({preventScroll:true})
  control?.scrollIntoView({block:'center'})
}
function targetOptions(row:RuleRow){
  return (row.targets||[]).map(t=>({
    value:t.id,label:t.id.slice(0,8)+' · '+t.name,
    description:(t.enabled?'已启用':'已停用')+' · '+(t.allow_download?'已允许下载':'未允许下载')
  }))
}
async function chooseAction(row:RuleRow,event:Event){
  row.checked=row.action!=='skip'
  if(row.action!=='update')return
  const tr=(event.target as HTMLElement)?.closest('tr')
  await nextTick()
  tr?.nextElementSibling?.scrollIntoView({block:'nearest'})
}
const visible=computed(()=>rows.value.filter(r=>filter.value==='全部状态'||
  (filter.value==='可导入'&&!r.error&&!r.duplicate)||(filter.value==='重复来源'&&r.duplicate)||
  (filter.value==='不兼容'&&r.error)||(filter.value==='检测失败'&&r.test?.error)))
const checkable=computed(()=>visible.value.filter(r=>!r.error))
const shown=computed(()=>checkable.value.filter(r=>r.checked))
const all=computed(()=>!!checkable.value.length&&shown.value.length===checkable.value.length)
const review=ref<HTMLDialogElement>(),operation=ref<'检测'|'导入'>('检测')
const outside=computed(()=>{
  const current=new Set(shown.value)
  return (operation.value==='检测'?selected.value:imports.value).filter(r=>!current.has(r))
})
function requestBatch(action:'检测'|'导入'){
  if(testing.value){cancelled=true;return}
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
function toggleAll(){const flag=!all.value;for(const r of checkable.value)r.checked=flag}
function switchMode(next:keyof typeof tabs){
  if(next===mode.value||busy.value)return
  const change=()=>{
    mode.value=next;rows.value=[];message.value=label.value='';filter.value='全部状态'
  }
  if(rows.value.length)askDiscard(change,true)
  else change()
}
let cancelled=false,unmounted=false
onBeforeUnmount(()=>{cancelled=unmounted=true})
async function preview(){
  if(busy.value)return
  const files=Array.from(file.value?.files||[])
  if(mode.value==='files'&&!files.length)return
  if(file.value)file.value.value=''
  cancelled=false;busy.value=true;message.value='';rows.value=[];filter.value='全部状态';tested.value.clear();touched.value=false
  try{
    if(files.reduce((n,f)=>n+f.size,0)>4*1024*1024)throw Error('单批本地文件总量不能超过 4 MB。')
    const batch=mode.value==='files'?files:mode.value==='url'?links.value.trim().split(/\r?\n/).map(s=>s.trim()).filter(Boolean):[paste.value]
    if(!batch.length||batch.length>20)throw Error('单次请选择 1 至 20 份文件或链接。')
    label.value=mode.value==='files'?(files.length===1?files[0].name:files.length+' 个文件'):tabs[mode.value]
    const seen=new Set<string>()
    for(const [i,input] of batch.entries()){
      if(cancelled)return
      try{
        const body=mode.value==='url'?{url:input}:{content:typeof input==='string'?input:await input.text()}
        const list=await api<RuleRow[]>(base+'/preview',body)
        if(rows.value.length+list.length>500){message.value='单次最多 500 条，后续内容请分批导入。';break}
        for(const r of list){
          const id=r.kind+'|'+String(r.rule?.bookSourceUrl||r.rule?.url||'').replace(/\/+$/,'')
          if(!r.error&&seen.has(id))r.duplicate=true
          if(!r.error)seen.add(id)
          rows.value.push({...r,index:rows.value.length+1,checked:!r.error&&!r.duplicate,action:'skip',
            targetId:r.targets?.length===1?r.targets[0].id:''})
        }
      }catch(e){
        rows.value.push({index:rows.value.length+1,name:typeof input==='string'?tabs[mode.value]+' '+(i+1):input.name,
          error:friendlyError(e),checked:false,action:'skip'})
      }
    }
  }catch(e){message.value=friendlyError(e)}
  finally{busy.value=false}
}
async function test(){
  if(busy.value||!selected.value.length)return
  testing.value=busy.value=true;cancelled=false
  const list=selected.value,word=query.value.trim()
  tested.value.clear();touched.value=true
  for(const [i,row] of list.entries()){
    if(cancelled)break
    message.value='正在检测 '+(i+1)+' / '+list.length+' · '+row.name
    try{row.test=await api<SourceTest>(base+'/try',{query:word,rule:row.rule})}
    catch(e){row.test={level:'failed',stage:'检测',error:friendlyError(e)}}
    tested.value.add(row.index)
  }
  message.value=cancelled?'已停止后续检测。':'检测结束。可导入只表示格式兼容，实际阅读能力以检测结果为准。'
  testing.value=busy.value=false
}
async function apply(){
  if(busy.value||!imports.value.length||conflict.value)return
  busy.value=true;message.value=''
  try{
    // 重复行明确选择跳过时，即使同批前一行被取消勾选，也不要把它当成新来源。
    const items=imports.value.map(r=>({rule:r.rule,action:r.action,
      ...(r.action==='update'?{target_id:r.targetId,target_revision:r.target_revision}:{})}))
    const targets=items.flatMap(item=>item.target_id?[item.target_id]:[])
    if(!props.comic&&targets.length&&!await impact.value?.confirm(targets))return
    if(unmounted)return
    const result=await api<{saved:string[];skipped:number}>(base+'/import',{generation:props.generation,items})
    const skipped=result.skipped+selected.value.length-items.length
    emit('back','已导入或更新 '+result.saved.length+' 条，跳过 '+skipped+' 条。新来源默认停用。')
  }catch(e){message.value=friendlyError(e)}
  finally{busy.value=false}
}
</script>
<template>
  <section class="ui online-page rule-import">
    <header class="online-head"><h1>批量导入{{comic?'漫画源':'书源'}}</h1>
      <button :disabled="busy" @click="requestSourceLeave(()=>emit('back'))"><ArrowLeft/>返回管理</button>
    </header>
    <nav class="rule-method" aria-label="导入方式">
      <button v-for="(title,id) in tabs" :key="id" :aria-current="id===mode?'page':undefined" :disabled="busy" @click="switchMode(id)">{{title}}</button>
    </nav>
    <input ref="file" type="file" accept=".json,application/json" multiple hidden @change="preview">
    <div class="rule-source">
      <template v-if="mode==='files'">
        <FileText/><span>{{label||(comic?'光猫漫画 JSON 或阅读 3 图片规则':'阅读 3 静态小说 JSON')}}</span>
        <small v-if="rows.length">已读取 {{rows.length}} 条规则</small><small v-else>支持多文件，单批最多 500 条</small>
        <button :disabled="busy" @click="file?.click()"><Upload v-if="!rows.length"/>{{rows.length?'重新选择':'选择文件'}}</button>
      </template>
      <template v-else>
        <textarea ref="textInput" :disabled="busy" v-if="mode==='paste'" v-model="paste" spellcheck="false" aria-label="规则 JSON" placeholder="粘贴单条 JSON 对象或多条规则的 JSON 数组" @input="invalidate"/>
        <textarea v-else ref="textInput" :disabled="busy" v-model="links" spellcheck="false" aria-label="规则链接" placeholder="每行一个公开 HTTPS JSON 链接，请勿填写私有订阅或带密钥的链接" @input="invalidate"/>
        <button :disabled="busy||!(mode==='paste'?paste.trim():links.trim())" @click="preview">{{mode==='url'?'下载并读取规则':'读取规则'}}</button>
      </template>
    </div>
    <small class="rule-hint">{{mode==='url'?'下载并读取时访问所填网址，请勿填写含密钥的链接。':mode==='paste'?'粘贴内容仅在本机预检。':'本地文件仅在本机预检。'}}检测时才连接规则中的阅读站点。</small>
    <p class="online-message" role="status" v-if="message">{{message}}</p>
    <div class="online-head">
      <strong>导入预览</strong><small role="status">已选 {{selected.length}} 条<template v-if="selected.length!==shown.length">，其中 {{selected.length-shown.length}} 条不在当前列表</template></small>
      <input v-if="rows.length" class="rule-query" :disabled="busy" v-model="query" aria-label="检测关键词" placeholder="检测关键词（选填）" maxlength="160">
      <AppSelect v-model="filter" label="预览状态" :options="filters" :disabled="!rows.length"/>
      <button :disabled="!testing&&(busy||!selected.length)" @click="requestBatch('检测')">{{testing?'停止检测':'检测选中项'}}</button>
    </div>
    <div v-if="rows.length" ref="results" class="rule-results">
      <table class="online-table">
        <thead><tr><th><input type="checkbox" aria-label="选择当前显示的兼容规则" :checked="all" :indeterminate="!!shown.length&&!all" :disabled="busy||!checkable.length" @change="toggleAll"></th>
          <th>来源名称</th><th>类型</th><th>兼容性</th><th>检测结果</th><th>重复处理</th>
        </tr></thead>
        <tbody><template v-for="r in visible" :key="r.index"><tr :class="{'rule-conflict':conflict?.rows.includes(r.index)}">
          <td><input type="checkbox" v-model="r.checked" :disabled="busy||!!r.error" :aria-label="'选择 '+r.name"></td>
          <td><span class="rule-index" v-if="conflict?.rows.includes(r.index)">第 {{r.index}} 条 · </span>{{r.name}}<small v-if="r.host">{{r.host}}</small></td><td>{{r.kind?kindNames[r.kind]||r.kind:'—'}}</td>
          <td :class="r.error?'online-warning':'rule-ok'">{{r.error?'不兼容':'兼容'}}</td>
          <td><template v-if="r.test"><small v-if="touched&&!tested.has(r.index)">上次结果 · 本轮未测</small>{{testLabels[r.test.level]}} · {{r.test.stage}}<small>{{r.test.error||r.test.sample}}</small></template>
            <template v-else>{{r.error||(r.duplicate?(r.target_revision?'书库已存在':'本批已存在相同来源'):'可导入')}}</template>
          </td>
          <td><AppSelect v-if="r.duplicate" v-model="r.action" :options="r.targets?.length?choices:choices.filter(item=>item.value!=='update')" label="重复处理" :disabled="busy" @change="chooseAction(r,$event)"/><span v-else>—</span></td>
        </tr>
        <tr v-if="r.action==='update'" class="rule-target" :class="{'rule-conflict':conflict?.rows.includes(r.index)}"><td colspan="6">
          <div>
            <strong>更新目标</strong>
            <AppSelect v-if="(r.targets?.length||0)>1" :model-value="r.targetId||''" @update:model-value="r.targetId=$event"
              :options="targetOptions(r)" label="更新目标" placeholder="选择要覆盖的副本" :disabled="busy"/>
            <span v-else>{{targetOptions(r)[0]?.label}}</span>
            <small>更新后该来源将停用，并重置下载授权和检测记录。</small>
          </div>
        </td></tr></template></tbody>
      </table>
      <p v-if="!visible.length" class="blank">没有匹配的规则</p>
    </div>
    <div v-else class="blank">
      <FileText/><h2>{{busy?'正在读取规则…':'读取后可逐条选择'}}</h2>
      <p>支持公开 HTTPS、CSS、XPath 和基础 JSONPath。脚本、登录、解密及不完整的规则会列出具体原因。</p>
    </div>
    <footer>
      <small role="status" :class="{'online-warning':conflict}">
        <template v-if="conflict">{{conflict.reason}} <button class="online-link" @click="revealConflict">定位冲突</button></template>
        <template v-else>
          <template v-if="selected.length">将导入 {{imports.length}} 条<template v-if="selected.length>imports.length">，跳过 {{selected.length-imports.length}} 条</template>。</template>
          新来源默认关闭，启用后可联网搜索。
        </template>
      </small>
      <button :disabled="busy" @click="requestSourceLeave(()=>emit('back'))">取消</button>
      <button class="primary" :disabled="busy||!imports.length||!!conflict" @click="requestBatch('导入')">导入选中项</button>
    </footer>
    <FollowImpact v-if="!comic" ref="impact"/>
    <dialog ref="review" class="ui new-work" aria-label="核对筛选外的规则">
      <section class="sheet">
        <header class="sheet-top"><h2>核对{{operation}}范围</h2></header>
        <div class="sheet-body">
          <p>以下 {{outside.length}} 条规则不在当前列表，仍将{{operation}}。{{operation==='检测'?'检测会访问规则中的站点。':''}}</p>
          <ul class="rule-review">
            <li v-for="r in outside" :key="r.index">{{r.name}} · {{r.host}}<template v-if="operation==='导入'&&r.action==='update'"> · 更新现有来源</template></li>
          </ul>
        </div>
        <footer class="sheet-actions">
          <button autofocus @click="review?.close();filter='全部状态'">返回核对</button>
          <button class="primary" @click="executeBatch">继续{{operation}} {{operation==='检测'?selected.length:imports.length}} 条</button>
        </footer>
      </section>
    </dialog>
    <dialog ref="discard" class="ui new-work" aria-label="核对未完成的导入" @cancel.prevent="resolveDiscard(false)">
      <section class="sheet">
        <header class="sheet-top"><h2>{{switchPreview?'切换导入方式？':'放弃本次导入？'}}</h2></header>
        <div class="sheet-body"><p>{{switchPreview?'切换后将清空当前预览和选择。':'尚未导入的规则、输入和选择将被清空。'}}</p></div>
        <footer class="sheet-actions"><button autofocus @click="resolveDiscard(false)">留在此处</button><button @click="resolveDiscard(true)">{{switchPreview?'放弃预览并切换':'放弃并离开'}}</button></footer>
      </section>
    </dialog>
  </section>
</template>
<style scoped>
.ui.rule-import{display:flex;flex-direction:column;gap:0}
.rule-import>*{flex:none}
.rule-import h1,.rule-source small,.rule-import footer small{margin-right:auto}
.rule-source,.rule-import>footer,.rule-method{display:flex;align-items:center;gap:14px}
.rule-method{border-bottom:1px solid var(--ui-line);gap:28px}
.rule-method button{border:none;padding:6px 0 13px;background:none;border-radius:0;border-bottom:2px solid transparent}
.rule-method button[aria-current]{color:var(--ui-accent);border-bottom-color:currentColor}
.rule-hint{margin-bottom:12px;line-height:1.5}
.rule-source{margin:14px 0 6px;background:var(--ui-surface);padding:12px 16px;border-radius:6px}
.rule-source span{max-width:45%;overflow-wrap:anywhere}
.rule-import .online-head .rule-query{width:170px}
.rule-results{min-height:130px;overflow:auto;flex:1;border-top:1px solid var(--ui-line);scroll-padding-top:48px}
.rule-review{line-height:1.8;max-height:38vh;overflow:auto;overflow-wrap:anywhere}
.rule-results .rule-conflict{background:color-mix(in srgb,var(--danger) 6%,var(--ui-page))}
.rule-index{color:var(--danger);font-weight:600}
.rule-import>footer>button{flex:none}
.rule-results table{border:1px solid var(--ui-line);border-top:0;table-layout:fixed}
.rule-results th{position:sticky;top:0;z-index:1}
.rule-results :is(th,td):first-child{width:42px;text-align:center}
.rule-results th:nth-child(3){width:96px}.rule-results th:nth-child(4){width:84px}.rule-results th:last-child{width:115px}
.rule-results .rule-ok{color:var(--ui-accent)}
.rule-target td>div{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap;text-align:left;overflow-wrap:anywhere}
.rule-target td>div>:nth-child(2){flex:1 1 220px;min-width:0;max-width:100%}
.rule-target strong{font-size:13px}
.rule-target small{max-width:100%;white-space:normal}
.rule-import>footer{border-top:1px solid var(--ui-line);padding-top:16px;margin-top:auto}
.rule-import>.blank{flex:1;min-height:160px;padding-block:18px}
.rule-results .blank{min-height:100px;padding-block:16px}
@media(max-height:680px){
  .rule-import .rule-source{margin:8px 0;padding:8px 12px}
  .rule-import .rule-source textarea{height:54px;min-height:54px}
  .rule-import .online-head{margin-bottom:10px}
  .rule-import .rule-hint{margin-bottom:8px}
  .rule-target td>div{gap:6px 10px}
  .rule-import>footer{padding-top:8px}
}
</style>
