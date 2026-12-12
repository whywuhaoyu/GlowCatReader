<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {RefreshCw} from 'lucide-vue-next'
import {workbenchApi,workbenchError,type AssistantStatus} from '../workbench'

interface Config {provider:'local'|'external';base_url:string;model:string;has_key:boolean}
const props=defineProps<{generation:string}>()
const config=ref<Config>({provider:'local',base_url:'',model:'',has_key:false})
const saved=ref<Config>(),secret=ref(''),status=ref<AssistantStatus>()
const busy=ref(false),error=ref(''),notice=ref('')
const discard=ref<HTMLDialogElement>(),keyDialog=ref<HTMLDialogElement>()
const changedAddress=computed(()=>!!saved.value?.has_key&&config.value.base_url!==saved.value.base_url)
const statusError=ref('')
let pendingLeave:(()=>void)|undefined
const unsaved=computed(()=>!!saved.value&&(!!secret.value||saved.value.provider!==config.value.provider||
  saved.value.base_url!==config.value.base_url||saved.value.model!==config.value.model))
const transitioning=computed(()=>status.value?.phase==='starting'||status.value?.phase==='stopping')
const phaseLabel=computed(()=>({offline:'未启用',starting:'启用中',ready:'已启用',error:'暂不可用',stopping:'停用中'}[status.value?.phase||'offline']))
let disposed=false,sequence=0,statusSequence=0,statusTimer:ReturnType<typeof setTimeout>|undefined

function pollStatus(){
  clearTimeout(statusTimer)
  if(!disposed&&transitioning.value)statusTimer=setTimeout(()=>void readStatus(),1500)
}
async function readStatus(){
  clearTimeout(statusTimer)
  const current=sequence,request=++statusSequence
  try{
    const state=await workbenchApi<AssistantStatus>('/assistant/status')
    if(disposed||current!==sequence||request!==statusSequence)return
    statusError.value=''
    status.value=state
    pollStatus()
  }catch(e){if(!disposed&&current===sequence&&request===statusSequence)statusError.value=workbenchError(e)}
}
function remember(value:Config){
  saved.value=value
  config.value={...value}
}
async function load(){
  clearTimeout(statusTimer)
  ++statusSequence
  const current=++sequence
  saved.value=undefined;status.value=undefined;statusError.value='';secret.value='';error.value='';notice.value=''
  try{
    const setting=await workbenchApi<Config>('/assistant/config')
    if(disposed||current!==sequence)return
    remember(setting)
    await readStatus()
  }catch(e){if(!disposed&&current===sequence)error.value=workbenchError(e)}
}
async function perform(action:()=>Promise<void>){
  if(busy.value||transitioning.value||!saved.value)return
  const current=sequence
  busy.value=true;error.value='';notice.value=''
  try{
    await action()
    if(!disposed&&current===sequence)await readStatus()
  }catch(e){if(!disposed&&current===sequence)error.value=workbenchError(e)}
  finally{if(!disposed&&current===sequence)busy.value=false}
}
async function save(){
  const {provider,base_url,model}=config.value
  if(provider==='external'&&(!base_url.trim()||!model.trim()))throw new Error('请填写在线接口地址和模型名称。')
  const generation=props.generation
  const stored=await workbenchApi<Config>('/assistant/config',{generation,provider,base_url,model})
  if(disposed||generation!==props.generation)return
  remember(stored)
  if(provider==='external'&&secret.value){
    try{
      const keyed=await workbenchApi<Config>('/assistant/key',{generation,key:secret.value})
      if(disposed||generation!==props.generation)return
      remember(keyed)
    }catch{
      throw new Error('接口地址和模型名称已保存，密钥未确认保存。请检查后重试。')
    }
  }
  secret.value=''
  notice.value='配置已保存，未发送阅读或写作内容。'
}
async function removeKey(){
  keyDialog.value?.close()
  const generation=props.generation
  const updated=await workbenchApi<Config>('/assistant/key/delete',{generation})
  if(disposed||generation!==props.generation)return
  remember(updated);secret.value='';notice.value='密钥已删除。'
}
function requestLeave(next:()=>void){
  if(busy.value||discard.value?.open||keyDialog.value?.open)return
  if(!unsaved.value){next();return}
  pendingLeave=next
  discard.value?.showModal()
}
function keepEditing(){
  pendingLeave=undefined
  discard.value?.close()
}
function discardChanges(){
  const next=pendingLeave
  keepEditing()
  if(saved.value)config.value={...saved.value}
  secret.value='';error.value='';notice.value=''
  next?.()
}
watch([config,secret],()=>{notice.value='';error.value=''},{deep:true,flush:'sync'})
watch(()=>props.generation,()=>{keepEditing();keyDialog.value?.close();busy.value=false;void load()})
onMounted(load)
onUnmounted(()=>{disposed=true;++sequence;clearTimeout(statusTimer);pendingLeave=undefined;secret.value=''})
defineExpose({unsaved,busy,requestLeave})
</script>

<template>
  <section class="assistant-settings" aria-label="阅读助手模型">
    <template v-if="saved">
      <header class="current-service">
        <div role="status">
          <strong>已保存 · {{saved.provider==='external'?'在线模型':'本机模型'}}</strong>
          <span>{{status?.model.name||'尚未配置模型'}} · {{status?phaseLabel:'状态未知'}}</span>
        </div>
        <div class="row">
          <button class="compact" aria-label="刷新状态" title="刷新状态" :disabled="busy" @click="readStatus"><RefreshCw/></button>
          <button v-if="status?.phase!=='ready'" :disabled="busy||unsaved||transitioning" @click="perform(async()=>{await workbenchApi('/assistant/connect',{generation})})">{{transitioning?phaseLabel+'…':'启用已保存配置'}}</button>
          <button v-else :disabled="busy" @click="perform(async()=>{await workbenchApi('/assistant/disconnect',{generation})})">断开助手</button>
        </div>
      </header>
      <p v-if="statusError" class="save-error" role="alert">{{statusError}}</p>
      <p v-else-if="status?.message&&status.message!=='按需启用阅读助手。'" class="explanation">{{status.message}}</p>
      <div class="provider-choice">
        <strong>模型来源</strong>
        <div class="switcher" role="group" aria-label="模型来源">
          <button :class="{active:config.provider==='local'}" :aria-pressed="config.provider==='local'" :disabled="busy" @click="config.provider='local'">本机模型</button>
          <button :class="{active:config.provider==='external'}" :aria-pressed="config.provider==='external'" :disabled="busy" @click="config.provider='external'">在线模型</button>
        </div>
      </div>
      <p v-if="config.provider==='local'" class="explanation">使用本机已配置的 Ollama 模型，无需填写在线接口。</p>
      <div v-else class="fields">
        <label><span>接口地址</span><input v-model.trim="config.base_url" :disabled="busy" type="url" maxlength="2048" placeholder="https://example.com/v1" autocomplete="off"></label>
        <label><span>模型名称</span><input v-model.trim="config.model" :disabled="busy" type="text" maxlength="200" placeholder="填写服务支持的模型名称" autocomplete="off"></label>
        <label><span>访问密钥</span><input v-model="secret" :disabled="busy" type="password" :placeholder="config.has_key?'已设置，留空保留现有密钥':'尚未设置，填写访问密钥'" autocomplete="new-password"></label>
        <div class="field-tip">
          <small v-if="changedAddress&&!secret" class="key-warning" role="status">接口地址已更改。留空会沿用现有密钥，请先核实新地址。</small>
          <small v-else>使用兼容聊天补全协议的接口。密钥保存在 Windows 凭据管理器，不随书库备份。</small>
          <button v-if="config.has_key" class="link" :disabled="busy||unsaved||transitioning" @click="keyDialog?.showModal()">删除密钥</button>
        </div>
      </div>
      <p class="privacy">阅读和写作共用本程序的设置。在线模型会收到选定的片段和必要对话。首次发送、配置变更或恢复书库后，请重新确认范围。</p>
      <footer class="model-actions">
        <p v-if="error" role="alert" class="save-error">{{error}}</p>
        <p v-else-if="notice" role="status">{{notice}}</p>
        <p v-else-if="busy" role="status">正在处理，请稍候。</p>
        <p v-else-if="unsaved" role="status">修改尚未保存</p>
        <div class="row">
          <button v-if="unsaved" :disabled="busy" @click="discardChanges">取消修改</button>
          <button class="primary" :disabled="busy||!unsaved||transitioning" @click="perform(save)">保存模型配置</button>
        </div>
      </footer>
    </template>
    <div v-else-if="error" class="load-failure">
      <p role="alert" class="save-error">{{error}}</p><button @click="load">重新读取配置</button>
    </div>
    <p v-else role="status" class="loading">正在读取助手配置…</p>
    <dialog ref="keyDialog" class="discard-models" aria-label="删除已保存的密钥" @keydown.stop>
      <h2>删除已保存的密钥？</h2>
      <p>将移除光猫阅读在此电脑上保存的访问密钥。下次使用在线模型需要重新填写，已保存的书籍和作品不受影响。</p>
      <div class="row">
        <button class="primary" autofocus @click="keyDialog?.close()">取消</button>
        <button :disabled="busy||transitioning" @click="perform(removeKey)">确认删除密钥</button>
      </div>
    </dialog>
    <dialog ref="discard" class="discard-models" aria-label="助手设置尚未保存" @cancel.prevent="keepEditing" @keydown.stop>
      <h2>助手设置尚未保存</h2>
      <p>离开后会丢失这次未保存的输入。可以继续编辑，保存后再离开。</p>
      <div class="row">
        <button class="primary" autofocus @click="keepEditing">继续编辑</button>
        <button @click="discardChanges">放弃修改并离开</button>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.assistant-settings{min-width:0;font-size:14px;line-height:1.65;overflow-wrap:anywhere}
.assistant-settings strong{font-weight:600}
.current-service,.provider-choice,.model-actions,.field-tip,.load-failure{
  display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap
}
.current-service{padding:14px 0 8px}
.current-service>[role=status]{display:flex;gap:4px 12px;align-items:baseline;flex:1;min-width:130px;flex-wrap:wrap}
.current-service span,.explanation,.field-tip,.privacy,.model-actions p{font-size:13px;color:var(--ui-muted)}
.field-tip .key-warning{font-weight:600;color:var(--ui-ink)}
.provider-choice{justify-content:flex-start;margin:16px 0 12px;padding-top:16px;border-top:1px solid var(--ui-line)}
.provider-choice strong{width:72px}
.provider-choice .switcher{gap:4px}
.provider-choice .switcher button{padding:6px 14px}
.fields{display:grid;gap:12px}
.assistant-settings .fields label{grid-template-columns:72px minmax(0,1fr);align-items:center;gap:16px}
.fields input{height:37px;scroll-margin-block:14px 78px}
.field-tip{padding-left:88px;gap:6px 10px}
.field-tip small{flex:1}
.field-tip button{font-size:13px}
.privacy{padding:16px 0;max-width:64em}
.model-actions{position:sticky;bottom:0;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:12px 0;justify-content:flex-end}
.model-window .model-actions{background:var(--ui-control)}
.model-actions p{margin-right:auto;flex:1;min-width:160px;max-height:16vh;overflow:auto}
.model-actions p.save-error,.save-error{color:#b33e31}
:root[data-theme=dark] .assistant-settings .save-error{color:#ff9a89}
.load-failure,.loading{padding:26px 0}
.discard-models{width:min(430px,calc(100vw - 44px));padding:22px;border-radius:10px;border:1px solid var(--ui-line);background:var(--ui-control);color:var(--ui-ink);box-shadow:0 16px 52px #101b2324}
.discard-models::backdrop{background:rgb(12 20 18 / 27%)}
.discard-models h2{font-size:17px;padding:0}
.discard-models p{margin:12px 0 20px;color:var(--ui-muted)}
.discard-models .row{justify-content:flex-end}
@media(max-height:700px){
  .provider-choice{margin:10px 0;padding-top:10px}
  .fields{gap:8px}
  .privacy{padding:10px 0}
  .current-service,.model-actions{padding-block:8px}
}
</style>
