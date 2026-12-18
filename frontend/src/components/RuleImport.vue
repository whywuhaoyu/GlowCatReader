<script setup lang="ts">
import {computed,onBeforeUnmount,ref} from 'vue'
import {ArrowLeft,FileText,Upload} from 'lucide-vue-next'
import {api} from '../api'
import {friendlyError,kindNames,sourceBase,testLabels,type RuleRow,type SourceTest} from '../online'
import AppSelect from './AppSelect.vue'
const props=defineProps<{comic:boolean;generation:string}>()
const emit=defineEmits<{back:[message?:string]}>()
const base=sourceBase(props.comic)+'/rules'
const tabs={files:'本地文件',paste:'粘贴文本',url:'网址导入'}
const mode=ref<keyof typeof tabs>('files')
const file=ref<HTMLInputElement>(),label=ref(''),paste=ref(''),links=ref(''),query=ref('')
const busy=ref(false),message=ref(''),testing=ref(false),filter=ref('全部状态')
const rows=ref<RuleRow[]>([])
const filters=['全部状态','可导入','重复来源','不兼容','检测失败'].map(value=>({value,label:value}))
const choices=[{value:'skip',label:'跳过'},{value:'update',label:'更新'},{value:'copy',label:'另存'}]
const selected=computed(()=>rows.value.filter(r=>r.checked&&!r.error))
const visible=computed(()=>rows.value.filter(r=>filter.value==='全部状态'||
  (filter.value==='可导入'&&!r.error&&!r.duplicate)||(filter.value==='重复来源'&&r.duplicate)||
  (filter.value==='不兼容'&&r.error)||(filter.value==='检测失败'&&r.test?.error)))
const checkable=computed(()=>visible.value.filter(r=>!r.error))
const all=computed(()=>!!checkable.value.length&&checkable.value.every(r=>r.checked))
function toggleAll(){const flag=!all.value;for(const r of checkable.value)r.checked=flag}
function switchMode(next:keyof typeof tabs){
  mode.value=next;rows.value=[];message.value=label.value='';filter.value='全部状态'
}
let cancelled=false
onBeforeUnmount(()=>{cancelled=true})
async function preview(){
  if(busy.value)return
  const files=Array.from(file.value?.files||[])
  if(mode.value==='files'&&!files.length)return
  if(file.value)file.value.value=''
  cancelled=false;busy.value=true;message.value='';rows.value=[];filter.value='全部状态'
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
          const id=r.kind+'|'+String(r.rule?.bookSourceUrl||r.rule?.url||'').replace(/\/$/,'')
          if(!r.error&&seen.has(id))r.duplicate=true
          if(!r.error)seen.add(id)
          rows.value.push({...r,index:rows.value.length+1,checked:!r.error&&!r.duplicate,action:'skip'})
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
  if(testing.value){cancelled=true;return}
  testing.value=busy.value=true;cancelled=false
  const list=selected.value
  for(const [i,row] of list.entries()){
    if(cancelled)break
    message.value='正在检测 '+(i+1)+' / '+list.length+' · '+row.name
    try{row.test=await api<SourceTest>(base+'/try',{query:query.value,rule:row.rule})}
    catch(e){row.test={level:'failed',stage:'检测',error:friendlyError(e)}}
  }
  message.value=cancelled?'已停止后续检测。':'检测结束。可导入只表示格式兼容，实际阅读能力以检测结果为准。'
  testing.value=busy.value=false
}
async function apply(){
  busy.value=true;message.value=''
  try{
    const items=selected.value.map(r=>({rule:r.rule,action:r.action}))
    const result=await api<{saved:string[];skipped:number}>(base+'/import',{generation:props.generation,items})
    emit('back','已导入或更新 '+result.saved.length+' 条，跳过 '+result.skipped+' 条。新来源默认停用。')
  }catch(e){message.value=friendlyError(e)}
  finally{busy.value=false}
}
</script>
<template>
  <section class="ui online-page rule-import">
    <header class="online-head"><h1>批量导入{{comic?'漫画源':'书源'}}</h1>
      <button :disabled="busy" @click="emit('back')"><ArrowLeft/>返回管理</button>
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
        <textarea :disabled="busy" v-if="mode==='paste'" v-model="paste" spellcheck="false" aria-label="规则 JSON" placeholder="粘贴单条 JSON 对象或多条规则的 JSON 数组" @input="rows=[]"/>
        <textarea v-else :disabled="busy" v-model="links" spellcheck="false" aria-label="规则链接" placeholder="每行一个公开 HTTPS JSON 链接，请勿填写私有订阅或带密钥的链接" @input="rows=[]"/>
        <button :disabled="busy||!(mode==='paste'?paste.trim():links.trim())" @click="preview">读取规则</button>
      </template>
    </div>
    <p class="online-message" role="status" v-if="message">{{message}}</p>
    <div class="online-head">
      <strong>导入预览</strong><small>已选 {{selected.length}} 条</small>
      <input v-if="rows.length" class="rule-query" v-model="query" aria-label="检测关键词" placeholder="检测关键词（选填）" maxlength="160">
      <AppSelect v-model="filter" label="预览状态" :options="filters"/>
      <button :disabled="!testing&&(busy||!selected.length)" @click="test">{{testing?'停止检测':'检测选中项'}}</button>
    </div>
    <div v-if="rows.length" class="rule-results">
      <table class="online-table">
        <thead><tr><th><input type="checkbox" aria-label="选中可导入项" :checked="all" :disabled="busy||!checkable.length" @change="toggleAll"></th>
          <th>来源名称</th><th>类型</th><th>兼容性</th><th>检测结果</th><th>重复处理</th>
        </tr></thead>
        <tbody><tr v-for="r in visible" :key="r.index">
          <td><input type="checkbox" v-model="r.checked" :disabled="busy||!!r.error" :aria-label="'选择 '+r.name"></td>
          <td>{{r.name}}<small>{{r.host}}</small></td><td>{{r.kind?kindNames[r.kind]||r.kind:'—'}}</td>
          <td :class="r.error?'online-warning':'rule-ok'">{{r.error?'不兼容':'兼容'}}</td>
          <td><template v-if="r.test">{{testLabels[r.test.level]}} · {{r.test.stage}}<small>{{r.test.error||r.test.sample}}</small></template>
            <template v-else>{{r.error||(r.duplicate?'已存在（重复）':'可导入')}}</template>
          </td>
          <td><AppSelect v-if="r.duplicate" v-model="r.action" :options="choices" label="重复处理" :disabled="busy" @change="r.checked=r.action!=='skip'"/><span v-else>—</span></td>
        </tr></tbody>
      </table>
      <p v-if="!visible.length" class="blank">没有匹配的规则</p>
    </div>
    <div v-else class="blank">
      <FileText/><h2>{{busy?'正在读取规则…':'读取后可逐条选择'}}</h2>
      <p>支持公开 HTTPS、CSS、XPath 和基础 JSONPath。脚本、登录、解密及不完整的规则会列出具体原因。点击检测后才会访问对应站点。</p>
    </div>
    <footer><small>新来源默认关闭，启用后可联网搜索。</small>
      <button :disabled="busy" @click="emit('back')">取消</button>
      <button class="primary" :disabled="busy||!selected.length" @click="apply">导入选中项</button>
    </footer>
  </section>
</template>
<style scoped>
.ui.rule-import{display:flex;flex-direction:column;gap:0}
.rule-import>*{flex:none}
.rule-import h1,.rule-source small,.rule-import footer small{margin-right:auto}
.rule-source,.rule-import footer,.rule-method{display:flex;align-items:center;gap:14px}
.rule-method{border-bottom:1px solid var(--ui-line);gap:28px}
.rule-method button{border:none;padding:6px 0 13px;background:none;border-radius:0;border-bottom:2px solid transparent}
.rule-method button[aria-current]{color:var(--ui-accent);border-bottom-color:currentColor}
.rule-source{margin:20px 0 24px;background:var(--ui-surface);padding:12px 16px;border-radius:6px}
.rule-source span{max-width:45%;overflow-wrap:anywhere}
.rule-import .online-head .rule-query{width:170px}
.rule-results{min-height:160px;overflow:auto;flex:1;border-top:1px solid var(--ui-line)}
.rule-results table{border:1px solid var(--ui-line);border-top:0;table-layout:fixed}
.rule-results th{position:sticky;top:0;z-index:1}
.rule-results :is(th,td):first-child{width:42px;text-align:center}
.rule-results th:nth-child(3){width:96px}.rule-results th:nth-child(4){width:84px}.rule-results th:last-child{width:115px}
.rule-results .rule-ok{color:var(--ui-accent)}
.rule-import footer{border-top:1px solid var(--ui-line);padding-top:16px;margin-top:auto}
.rule-import>.blank{flex:1}
</style>
