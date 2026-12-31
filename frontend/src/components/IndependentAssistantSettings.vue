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
// 两个工作区读写同一份配置，切换用途只更换发送范围说明。
const purpose=ref<'reading'|'writing'>('reading')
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
      <div class="purpose-intro">
      <div class="purpose-choice" role="group" aria-label="查看助手的发送范围">
        <button :aria-pressed="purpose==='reading'" @click="purpose='reading'">阅读助手</button>
        <button :aria-pressed="purpose==='writing'" @click="purpose='writing'">写作助手</button>
      </div>
      <div class="privacy">
        <strong>阅读与写作共用一套模型配置</strong>
        <p v-if="purpose==='reading'">使用在线模型时，会发送指定范围内的书籍片段、问题和必要对话。</p>
        <p v-else>使用在线模型时，会发送作品设定、相关人物、必要前情和本章正文。</p>
      </div>
      </div>
      <header class="current-service">
        <div role="status">
          <strong>已保存 · {{saved.provider==='external'?'在线模型':'本机模型'}}</strong>
          <span class="phase" :class="{ready:status?.phase==='ready'}">{{status?phaseLabel:'状态未知'}}</span>
          <span class="model-name">{{status?.model.name||'尚未配置模型'}}</span>
        </div>
        <div class="row">
          <button class="compact" aria-label="刷新状态" title="刷新状态" :disabled="busy" @click="readStatus"><RefreshCw/></button>
          <button v-if="status?.phase!=='ready'" :disabled="busy||unsaved||transitioning" data-pref="connection" @click="perform(async()=>{await workbenchApi('/assistant/connect',{generation})})">{{transitioning?phaseLabel+'…':'启用已保存配置'}}</button>
          <button v-else :disabled="busy" data-pref="connection" @click="perform(async()=>{await workbenchApi('/assistant/disconnect',{generation})})">断开助手</button>
        </div>
      </header>
      <p v-if="statusError" class="save-error" role="alert">{{statusError}}</p>
      <p v-else-if="status?.message&&status.message!=='按需启用阅读助手。'" class="explanation">{{status.message}}</p>
      <div class="provider-choice">
        <strong>模型来源</strong>
        <div class="switcher" role="group" aria-label="模型来源">
          <button data-pref="local-model" :class="{active:config.provider==='local'}" :aria-pressed="config.provider==='local'" :disabled="busy" @click="config.provider='local'">本机模型</button>
          <button data-pref="external-model" :class="{active:config.provider==='external'}" :aria-pressed="config.provider==='external'" :disabled="busy" @click="config.provider='external'">在线模型</button>
        </div>
      </div>
      <p v-if="config.provider==='local'" class="explanation local-info">使用本机已配置的 Ollama 模型，无需填写在线接口。</p>
      <div v-else class="fields">
        <label><span>接口地址</span><input data-pref="endpoint" v-model.trim="config.base_url" :disabled="busy" type="url" maxlength="2048" placeholder="填写兼容聊天补全协议的接口地址" autocomplete="off" spellcheck="false"></label>
        <label><span>模型名称</span><input data-pref="model" v-model.trim="config.model" :disabled="busy" type="text" maxlength="200" placeholder="填写服务支持的模型名称" autocomplete="off" spellcheck="false"></label>
        <label><span>访问密钥</span><input data-pref="credential" v-model="secret" :disabled="busy" type="password" autocomplete="new-password" aria-describedby="assistant-key-info"></label>
        <div id="assistant-key-info" class="field-tip">
          <small v-if="changedAddress&&!secret" class="key-warning" role="status">接口地址已更改。留空会沿用现有密钥，请先核实新地址。</small>
          <small v-else-if="config.has_key">已保存密钥，留空即可保留。输入新密钥后保存会替换旧密钥。</small>
          <small v-else-if="saved.provider==='local'&&!secret">如本机已有密钥，留空会继续使用。请先核实接口地址。</small>
          <small v-else>密钥保存在 Windows 凭据管理器，不随书库备份。</small>
        </div>
      </div>
      <details class="advanced-models">
        <summary data-pref="model-consent">高级设置</summary>
        <div class="advanced-body">
          <strong>在线发送与授权</strong>
          <p>首次发送、配置变更或恢复书库后，需要重新确认发送范围。较长内容可能分段发送，产生多次调用和费用。</p>
          <p>非本机接口须使用 HTTPS。密钥由 Windows 凭据管理器保管，不随书库备份。</p>
          <button v-if="config.provider==='external'&&config.has_key" class="link" :disabled="busy||unsaved||transitioning" @click="keyDialog?.showModal()">删除密钥</button>
        </div>
      </details>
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
.assistant-settings{min-width:0;font-size:var(--desk-size);line-height:1.6;overflow-wrap:anywhere}
.assistant-settings strong{font-weight:600}
.purpose-choice{display:flex;gap:26px;border-bottom:1px solid var(--ui-line)}
.purpose-choice button{
  border:0;border-bottom:2px solid transparent;border-radius:0;background:none;
  padding:4px 1px 10px;margin-bottom:-1px;font-size:var(--desk-size);color:var(--ui-muted)
}
.purpose-choice button[aria-pressed=true]{color:var(--ui-accent);border-bottom-color:currentColor;font-weight:600}
.privacy{margin:17px 0;padding:12px 16px;background:var(--folio-paper);border-left:2px solid var(--ui-accent)}
.privacy strong{color:var(--ui-accent)}
.privacy p{margin-top:3px;color:var(--ui-muted)}
.current-service,.provider-choice,.model-actions,.load-failure{
  display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap
}
.current-service{padding-block:1px 5px}
.current-service>[role=status]{display:flex;gap:3px 14px;align-items:baseline;flex:1;min-width:160px;flex-wrap:wrap}
.current-service .model-name{flex-basis:100%}
.current-service span,.assistant-settings .explanation,.privacy p,.advanced-body,.model-actions p{font-size:var(--desk-small);color:var(--ui-muted)}
.phase::before{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;background:currentColor;vertical-align:2px;margin-right:5px}
.current-service .phase.ready{color:var(--ui-accent)}
.provider-choice{justify-content:flex-start;margin:16px 0 12px;padding-top:16px;border-top:1px solid var(--ui-line)}
.provider-choice strong{width:72px}
.provider-choice .switcher{gap:4px}
.provider-choice .switcher button{padding:6px 14px}
.provider-choice .switcher button.active{font-weight:600}
.assistant-settings .local-info{margin-left:88px}
.fields{display:grid;gap:12px;max-width:660px}
.assistant-settings .fields label{grid-template-columns:72px minmax(0,1fr);align-items:center;gap:16px}
.fields input{height:38px;scroll-margin-block:14px 78px}
.field-tip{margin-left:88px}
.field-tip .key-warning{font-weight:600;color:var(--folio-rust)}
.advanced-models{margin-top:18px;border-top:1px solid var(--ui-line)}
.advanced-models summary{cursor:pointer;width:fit-content;font-weight:500;padding:12px 0;scroll-margin-bottom:78px}
.advanced-models summary:hover{color:var(--ui-accent)}
.advanced-models summary:focus-visible{outline:2px solid var(--ui-focus);outline-offset:1px}
.advanced-body{display:grid;justify-items:start;gap:7px;padding:0 0 16px 18px}
.advanced-body strong{color:var(--ui-ink)}
.advanced-body .link{color:var(--danger);scroll-margin-bottom:78px}
.model-actions{position:sticky;bottom:0;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:13px 0;justify-content:flex-end}
.model-window .model-actions{background:var(--ui-control)}
.model-window .purpose-intro{display:flex;align-items:center;gap:8px 18px;flex-wrap:wrap;padding:14px 0}
.model-window .purpose-choice{display:flex;gap:0;border:1px solid var(--ui-line);border-radius:4px}
.model-window .purpose-choice button{padding:6px 10px;border:0;margin:0;border-radius:3px;font-size:var(--desk-small)}
.model-window .purpose-choice [aria-pressed=true]{color:var(--ui-control);background:var(--ui-accent)}
.model-window .privacy{margin:0;padding:0;background:none;border:0;flex:1 1 290px}
.model-window .privacy strong,.model-window .privacy p{font-size:var(--desk-small);margin:0}
.model-window .current-service{padding:8px 12px;background:var(--folio-paper);border:1px solid var(--ui-line);border-radius:4px}
.model-window .provider-choice{margin:12px 0;padding:0;border:0}
.model-window .fields{gap:9px}
.model-window .advanced-models{margin-top:12px}
.model-window .advanced-models summary{width:100%;padding:9px 0}
.model-window .model-actions{padding:10px 0}
.model-window .assistant-settings :is(input,button,summary){scroll-margin-block:8px 88px}
@media(max-height:640px){
  .model-window .purpose-intro{padding:9px 0}
  .model-window .current-service{padding:5px 10px}
  .model-window .provider-choice{margin:8px 0}
  .model-window .advanced-models{margin-top:8px}
  .model-window .fields{gap:6px}
  .model-window .model-actions{padding:7px 0}
}
.model-actions p{margin-right:auto;flex:1;min-width:140px;max-height:16vh;overflow:auto}
.model-actions p.save-error,.save-error{color:var(--danger)}
.load-failure,.loading{padding:26px 0}
.discard-models{
  margin:auto;width:min(430px,calc(100vw - 44px));padding:22px;border-radius:8px;
  border:1px solid var(--ui-line);background:var(--ui-control);color:var(--ui-ink);box-shadow:0 16px 52px #101b2324
}
.discard-models::backdrop{background:var(--folio-scrim)}
.discard-models h2{font:600 19px/1.5 var(--ink-serif);padding:0}
.discard-models p{margin:12px 0 20px;color:var(--ui-muted)}
.discard-models .row{justify-content:flex-end;flex-wrap:wrap}
@media(max-height:700px){
  .purpose-choice button{padding-block:1px 7px}
  .provider-choice{margin:9px 0;padding-top:9px}
  .fields{gap:8px}
  .fields input{height:34px}
  .privacy{margin:10px 0;padding:8px 12px}
  .advanced-models{margin-top:10px}
  .advanced-models summary,.model-actions{padding-block:9px}
}
@media(max-width:660px){
  .assistant-settings .fields label{grid-template-columns:1fr;gap:5px}
  .field-tip,.assistant-settings .local-info{margin-left:0}
}
</style>
