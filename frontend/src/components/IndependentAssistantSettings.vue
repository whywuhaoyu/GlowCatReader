<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {cycleDialogFocus} from '../shelf_layout'
import {ChevronDown,RefreshCw,Monitor,Cloud,Power,LockKeyhole,BookOpen,PenLine,ArrowRight,ShieldCheck} from 'lucide-vue-next'
import {workbenchApi,workbenchError,type AssistantStatus} from '../workbench'

interface Config {provider:'local'|'external';base_url:string;model:string;has_key:boolean;key_detached:boolean;revision:string}
const props=defineProps<{generation:string}>()
const config=ref<Config>({provider:'local',base_url:'',model:'',has_key:false,key_detached:false,revision:''})
const saved=ref<Config>(),secret=ref(''),status=ref<AssistantStatus>()
const busy=ref(false),error=ref(''),notice=ref('')
const discard=ref<HTMLDialogElement>(),keyDialog=ref<HTMLDialogElement>()
const reuseDialog=ref<HTMLDialogElement>()
const endpoint=ref<HTMLInputElement>(),modelInput=ref<HTMLInputElement>(),providerControl=ref<HTMLElement>()
const invalid=ref<'endpoint'|'model'>()
const checking=ref(false)
const remote=computed(()=>config.value.provider==='external')
const changedAddress=computed(()=>!!saved.value?.has_key&&config.value.base_url.replace(/\/+$/,'')!==saved.value.base_url)
const detached=computed(()=>remote.value&&!!saved.value?.key_detached&&!secret.value)
const hiddenDraft=computed(()=>!remote.value&&!!saved.value&&(!!secret.value||config.value.base_url!==saved.value.base_url||config.value.model!==saved.value.model))
const endpointName=computed(()=>{
  try{return new URL(config.value.base_url).host}catch{return ''}
})
const sameService=computed(()=>saved.value?.provider===config.value.provider&&(!remote.value||
  config.value.base_url===saved.value.base_url&&config.value.model===saved.value.model))
const statusError=ref('')
// 两个工作区读写同一份配置，切换用途只更换发送范围说明。
const purpose=ref<'reading'|'writing'>('reading')
let pendingLeave:(()=>void)|undefined
const unsaved=computed(()=>!!saved.value&&(!!secret.value||saved.value.provider!==config.value.provider||
  saved.value.base_url!==config.value.base_url||saved.value.model!==config.value.model))
const transitioning=computed(()=>status.value?.phase==='starting'||status.value?.phase==='stopping')
const canSave=computed(()=>unsaved.value&&!busy.value&&!transitioning.value&&!(hiddenDraft.value&&saved.value?.provider==='local'))
const connectHint=computed(()=>{
  if(statusError.value)return '请先刷新状态，再核对助手是否正在运行。'
  if(!status.value)return '正在读取状态…'
  if(transitioning.value)return '等待当前操作完成后再更换配置。'
  if(unsaved.value)return '正在编辑，已保存的配置仍然有效。'
  if(saved.value?.key_detached)return '这份配置尚未关联密钥。请填写新密钥或核对已存密钥。'
  if(saved.value?.provider==='external'&&!saved.value.has_key)return '请先填写访问密钥并保存。'
  return ''
})
const modelName=computed(()=>status.value?.model.name||(saved.value?.provider==='external'?saved.value.model:'')||
  (checking.value?'正在核对模型…':statusError.value?'暂时无法读取模型名称':'尚未配置模型'))
const phaseLabel=computed(()=>({offline:'未启用',starting:'启用中',ready:'已启用',error:'暂不可用',stopping:'停用中'}[status.value?.phase||'offline']))
let disposed=false,sequence=0,statusSequence=0,statusTimer:ReturnType<typeof setTimeout>|undefined

function pollStatus(){
  clearTimeout(statusTimer)
  if(!disposed&&transitioning.value)statusTimer=setTimeout(()=>void readStatus(),1500)
}
async function readStatus(){
  clearTimeout(statusTimer)
  checking.value=true
  const current=sequence,request=++statusSequence
  try{
    const state=await workbenchApi<AssistantStatus>('/assistant/status')
    if(disposed||current!==sequence||request!==statusSequence)return
    statusError.value=''
    status.value=state
    pollStatus()
  }catch(e){
    if(!disposed&&current===sequence&&request===statusSequence){
      statusError.value=workbenchError(e)
      status.value=undefined
    }
  }finally{if(!disposed&&current===sequence&&request===statusSequence)checking.value=false}
}
function remember(value:Config){
  saved.value=value
  config.value={...value}
}
async function load(){
  clearTimeout(statusTimer)
  ++statusSequence
  const current=++sequence
  checking.value=false;saved.value=undefined;status.value=undefined;statusError.value='';secret.value='';error.value='';notice.value=''
  try{
    const setting=await workbenchApi<Config>('/assistant/config')
    if(disposed||current!==sequence)return
    remember(setting)
    await readStatus()
  }catch(e){if(!disposed&&current===sequence)error.value=workbenchError(e)}
}
async function perform(action:()=>Promise<void>){
  if(busy.value||transitioning.value||!saved.value)return
  const current=sequence,control=document.activeElement
  busy.value=true;error.value='';notice.value=''
  try{
    await action()
    if(!disposed&&current===sequence)await readStatus()
  }catch(e){if(!disposed&&current===sequence)error.value=workbenchError(e)}
  finally{
    if(!disposed&&current===sequence){
      busy.value=false
      await nextTick()
      if(document.activeElement===document.body&&control instanceof HTMLElement){
        if(control.isConnected&&!control.matches(':disabled'))control.focus({preventScroll:true})
        else providerControl.value?.querySelector<HTMLButtonElement>('[aria-pressed=true]')?.focus({preventScroll:true})
      }
    }
  }
}
function validateEndpoint(){
  const base=config.value.base_url
  if(!base)return '请填写接口地址。'
  let url:URL
  try{url=new URL(base)}catch{return '请填写完整的接口地址。'}
  if(!/^https?:\/\//i.test(base)||!url.hostname||url.username||url.password||/[?#\\\s]/.test(base))
    return '请填写不含账号、口令、空格和查询参数的接口地址。'
  if(url.protocol==='http:'&&!['localhost','127.0.0.1','[::1]'].includes(url.hostname))
    return '非本机接口请使用 HTTPS。'
  if(/\/chat\/completions\/*$/i.test(url.pathname))return '请去掉结尾的 /chat/completions，发送时会自动补全。'
  return ''
}
function submit(attach=false){
  if(!canSave.value&&!(attach&&detached.value&&!busy.value&&!transitioning.value))return
  if(remote.value){
    const issue=validateEndpoint()
    if(issue||!config.value.model){
      invalid.value=issue?'endpoint':'model'
      error.value=issue||'请填写模型名称。'
      const field=issue?endpoint.value:modelInput.value
      field?.focus()
      field?.scrollIntoView({block:'nearest'})
      return
    }
    if((attach||changedAddress.value)&&!secret.value){reuseDialog.value?.showModal();return}
  }
  void perform(save)
}
async function save(reuse=false){
  const {provider}=config.value
  // 改回本机模式时，仅保留此前保存的在线参数，不提交隐藏的试填值。
  const {base_url,model}=provider==='local'?saved.value!:config.value
  const generation=props.generation
  const stored=sameService.value&&saved.value&&secret.value?saved.value:
    await workbenchApi<Config>('/assistant/config',{generation,provider,base_url,model,revision:saved.value!.revision,reuse_key:reuse})
  if(disposed||generation!==props.generation)return
  remember(stored)
  if(provider==='external'&&secret.value){
    try{
      const keyed=await workbenchApi<Config>('/assistant/key',{generation,revision:stored.revision,key:secret.value})
      if(disposed||generation!==props.generation)return
      remember(keyed)
    }catch{
      await readStatus()
      throw new Error('密钥保存未确认。请核对当前配置，再重试。')
    }
  }
  secret.value=''
  notice.value=saved.value?.key_detached?'地址和模型已保存，原密钥尚未关联。':
    saved.value?.provider==='external'&&!saved.value.has_key?'地址和模型已保存，还需填写密钥。':'配置已保存，未发送阅读或写作内容。'
}
async function removeKey(){
  keyDialog.value?.close()
  const generation=props.generation
  const updated=await workbenchApi<Config>('/assistant/key/delete',{generation,revision:saved.value!.revision})
  if(disposed||generation!==props.generation)return
  remember(updated);secret.value='';notice.value='密钥已删除。'
}
function requestLeave(next:()=>void){
  if(busy.value||discard.value?.open||keyDialog.value?.open||reuseDialog.value?.open)return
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
watch([config,secret],()=>{notice.value='';error.value='';invalid.value=undefined},{deep:true,flush:'sync'})
watch(()=>props.generation,()=>{keepEditing();keyDialog.value?.close();reuseDialog.value?.close();busy.value=false;void load()})
onMounted(load)
onUnmounted(()=>{disposed=true;++sequence;clearTimeout(statusTimer);pendingLeave=undefined;secret.value=''})
defineExpose({unsaved,busy,requestLeave})
</script>

<template>
  <section class="assistant-settings" aria-label="阅读助手模型">
    <template v-if="saved">
      <header class="current-service">
        <div role="status">
          <component :is="saved.provider==='external'?Cloud:Monitor" aria-hidden="true"/>
          <div>
            <strong>已保存 · {{saved.provider==='external'?'在线模型':'本机模型'}}</strong>
            <span class="phase" :class="{ready:status?.phase==='ready'}">{{status?phaseLabel:checking?'读取中':'状态未知'}}</span>
            <p class="model-name" :title="modelName">{{modelName}}</p>
          </div>
        </div>
        <div class="service-controls">
          <button aria-label="刷新状态" :disabled="busy||checking" @click="readStatus"><RefreshCw aria-hidden="true"/>刷新状态</button>
          <button v-if="status?.phase!=='ready'" :disabled="busy||checking||!!connectHint" :aria-describedby="statusError||transitioning?'connection-note':'model-result'" data-pref="connection"
            @click="perform(async()=>{await workbenchApi('/assistant/connect',{generation})})">
            <Power aria-hidden="true"/>{{transitioning?phaseLabel+'…':'启用已保存配置'}}
          </button>
          <button v-else :disabled="busy||checking" data-pref="connection" @click="perform(async()=>{await workbenchApi('/assistant/disconnect',{generation})})"><Power aria-hidden="true"/>断开助手</button>
        </div>
        <p v-if="statusError" id="connection-note" class="save-error" role="alert">{{statusError}} {{connectHint}}</p>
        <p v-else-if="transitioning" id="connection-note" role="status">{{connectHint}}</p>
        <p v-else-if="status?.message&&status.phase==='error'" class="save-error" role="alert">{{status.message}}</p>
      </header>
      <div class="model-desk">
        <section>
          <div class="provider-choice">
            <h3>模型来源</h3>
            <div ref="providerControl" class="choice-switch" role="group" aria-label="模型来源">
              <button data-pref="local-model" :aria-pressed="!remote" :disabled="busy" @click="config.provider='local'">本机模型</button>
              <button data-pref="external-model" :aria-pressed="remote" :disabled="busy" @click="config.provider='external'">在线模型</button>
            </div>
          </div>
          <div v-if="!remote" class="local-info">
            <h4><Monitor aria-hidden="true"/>使用本机的 Ollama 模型</h4>
            <p>无需填写在线接口。阅读和写作共用这份配置，未启用助手也可以照常看书、写稿。</p>
            <p v-if="hiddenDraft" class="key-warning">在线模型还有试填内容。切回在线模型可继续编辑，保存本机模式只会保留上次保存的在线参数。</p>
          </div>
          <div v-else class="fields">
            <label><span>接口地址</span><input ref="endpoint" data-pref="endpoint" v-model.trim="config.base_url" :disabled="busy" :aria-invalid="invalid==='endpoint'" type="url" maxlength="2048" placeholder="兼容聊天补全协议的接口地址" autocomplete="off" spellcheck="false" aria-describedby="assistant-address-info"></label>
            <small id="assistant-address-info">非本机接口使用 HTTPS，不要加 /chat/completions。</small>
            <label><span>模型名称</span><input ref="modelInput" data-pref="model" v-model.trim="config.model" :disabled="busy" :aria-invalid="invalid==='model'" type="text" maxlength="200" placeholder="服务提供的模型名称" autocomplete="off" spellcheck="false"></label>
            <label><span>访问密钥</span><input data-pref="credential" v-model="secret" :disabled="busy" type="password" autocomplete="new-password" aria-describedby="assistant-key-info"></label>
            <div id="assistant-key-info" class="field-tip">
              <small v-if="changedAddress&&!secret" class="key-warning" role="status">接口地址已更改。请核实新服务是否可以使用原密钥。</small>
              <div v-else-if="detached">
                <small class="key-warning">此电脑有未关联的密钥。请核实来源，或输入新密钥替换它。</small>
                <button type="button" class="link" :disabled="busy||transitioning" @click="submit(true)">核对并沿用已存密钥</button>
              </div>
              <small v-else-if="config.has_key">已保存密钥。留空保留原密钥，输入新密钥后保存会替换原密钥。</small>
              <small v-else-if="saved.provider==='local'&&!secret">留空不会删除已存密钥。更换接口地址后需核对才能沿用。</small>
              <small v-else>密钥保存在 Windows 凭据管理器，不随书库备份。</small>
            </div>
          </div>
          <details class="advanced-models">
            <summary data-pref="model-consent">高级设置<ChevronDown aria-hidden="true"/></summary>
            <div class="advanced-body">
              <strong>在线发送与授权</strong>
              <p>首次在线发送、配置变更或恢复书库后，需要重新确认发送范围。长内容可能分段发送，产生多次调用和费用。</p>
              <p>密钥由 Windows 凭据管理器保管，不随书库备份。</p>
              <button v-if="remote&&(config.has_key||config.key_detached)" class="link" :disabled="busy||unsaved||transitioning" @click="keyDialog?.showModal()">删除密钥</button>
            </div>
          </details>
        </section>
        <aside class="purpose-intro">
          <div class="purpose-choice choice-switch" role="group" aria-label="查看助手的发送范围">
            <button data-pref="purpose" :aria-pressed="purpose==='reading'" @click="purpose='reading'"><BookOpen aria-hidden="true"/>阅读助手</button>
            <button data-pref="purpose" :aria-pressed="purpose==='writing'" @click="purpose='writing'"><PenLine aria-hidden="true"/>写作助手</button>
          </div>
          <div class="privacy" aria-live="polite">
            <h3>发送范围</h3>
            <p>阅读与写作共用一套模型配置。切换这里的说明不会更换模型。</p>
            <div class="send-path">
              <span>{{purpose==='reading'?'阅读提问':'写作请求'}}</span><ArrowRight aria-hidden="true"/><strong>{{remote?'在线服务':'本机模型'}}</strong>
            </div>
            <p v-if="purpose==='reading'">提问时会用到指定范围内的书籍片段、问题和必要对话。</p>
            <p v-else>写作时可能用到作品设定、相关人物、必要前情和本章正文。</p>
            <p class="disclosure"><component :is="remote?LockKeyhole:ShieldCheck" aria-hidden="true"/><span>{{remote?'保存配置不会发送正文。使用在线模型前，请确认接收方和发送范围。':'由本机模型处理，无需把正文发送到在线模型服务。'}}</span></p>
          </div>
        </aside>
      </div>
      <footer class="model-actions">
        <p v-if="error" id="model-result" role="alert" class="save-error">{{error}}</p>
        <p v-else id="model-result" role="status">{{busy?'正在处理，请稍候。':notice||
          (unsaved?'修改尚未保存，助手仍使用已存配置。':connectHint&&!transitioning&&!statusError?connectHint:'当前配置没有改动')}}</p>
        <div class="service-controls">
          <button v-if="unsaved" :disabled="busy" @click="discardChanges">取消修改</button>
          <button class="primary" :disabled="!canSave" @click="submit()">保存模型配置</button>
        </div>
      </footer>
    </template>
    <div v-else-if="error" class="load-failure">
      <p role="alert" class="save-error">{{error}}</p><button @click="load">重新读取配置</button>
    </div>
    <p v-else role="status" class="loading">正在读取助手配置…</p>
    <dialog ref="reuseDialog" class="discard-models" aria-label="确认密钥使用范围" @keydown.stop @keydown.tab="cycleDialogFocus">
      <h2>让这个接口使用已存密钥？</h2>
      <p>接口主机为 <strong>{{endpointName}}</strong>。使用在线助手时，这个服务会收到已保存的访问密钥。</p>
      <div class="row">
        <button autofocus @click="reuseDialog?.close()">返回修改</button>
        <button class="primary" @click="reuseDialog?.close();perform(()=>save(true))">确认沿用密钥</button>
      </div>
    </dialog>
    <dialog ref="keyDialog" class="discard-models" aria-label="删除已保存的密钥" @keydown.stop @keydown.tab="cycleDialogFocus">
      <h2>删除已保存的密钥？</h2>
      <p>将移除光猫阅读在此电脑上保存的访问密钥。下次使用在线模型需要重新填写，已保存的书籍和作品不受影响。</p>
      <div class="row">
        <button class="primary" autofocus @click="keyDialog?.close()">取消</button>
        <button :disabled="busy||transitioning" @click="perform(removeKey)">确认删除密钥</button>
      </div>
    </dialog>
    <dialog ref="discard" class="discard-models" aria-label="助手设置尚未保存" @cancel.prevent="keepEditing" @keydown.stop @keydown.tab="cycleDialogFocus">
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
.assistant-settings{container:assistant / inline-size;min-width:0;font:400 var(--desk-size)/1.65 var(--font-ui);overflow-wrap:anywhere;--space:var(--pref-space,18px)}
.assistant-settings :is(p,h3,h4){margin:0}
.assistant-settings strong,.assistant-settings h4{font-weight:600}
.assistant-settings :is(p,small){font-size:var(--desk-small);color:var(--ui-muted);text-wrap:pretty}
.assistant-settings :is(button,summary){white-space:nowrap}
.assistant-settings :is(input,button,summary){scroll-margin-block:12px 90px}
.assistant-settings .save-error,.assistant-settings .advanced-body .link{color:var(--danger)}
.assistant-settings .key-warning{color:var(--folio-rust)}
.current-service,.service-controls,.provider-choice,.model-actions,.load-failure{
  display:flex;align-items:center;justify-content:space-between;gap:8px 14px;flex-wrap:wrap
}
.current-service{padding-bottom:var(--space);border-bottom:1px solid var(--ui-line)}
.current-service>[role=status]{display:flex;align-items:center;gap:12px;min-width:0;flex:1 1 16em}
.current-service>[role=status] svg{flex:none;width:26px;height:26px;stroke-width:1.5;color:var(--ui-accent)}
.current-service>p{flex-basis:100%}
.current-service>[role=status]>div{min-width:0}
.assistant-settings .model-name{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.current-service .service-controls button{min-height:var(--control-height,36px)}
.current-service .phase{margin-left:12px;color:var(--ui-muted);font-size:var(--desk-small);white-space:nowrap}
.current-service .phase.ready{color:var(--ui-accent)}
.phase::before{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;background:currentColor;vertical-align:2px;margin-right:6px}
.service-controls{justify-content:flex-end;gap:8px}
.model-desk{
  display:grid;grid-template-columns:minmax(0,1.24fr) minmax(0,1fr);gap:clamp(24px,4cqi,46px);
  padding-block:calc(var(--space) * 1.15) var(--space);min-width:0
}
.model-desk>*{min-width:0}
.model-desk h3{font:600 var(--desk-subtitle)/1.45 var(--ink-serif)}
.assistant-settings .choice-switch{
  display:inline-flex;align-items:stretch;gap:2px;min-width:0;padding:2px;border:1px solid var(--ui-line);border-radius:6px;
  background:color-mix(in srgb,var(--ui-ink) 4%,var(--ui-page))
}
.assistant-settings .choice-switch button{padding:3px 12px;min-height:30px;font-size:var(--desk-size);border:1px solid transparent;background:transparent;color:var(--ui-muted)}
.assistant-settings .choice-switch button[aria-pressed=true]{background:var(--ui-accent);color:var(--ui-on-accent);font-weight:600}
.assistant-settings .choice-switch button[aria-pressed=false]:enabled:hover{background:var(--ui-hover);color:var(--ui-accent)}
.provider-choice{margin-bottom:var(--space)}
.local-info{display:grid;gap:8px}
.local-info h4,.send-path,.disclosure{display:flex;align-items:center;gap:10px}
.local-info svg,.send-path svg,.disclosure svg{width:17px;height:17px;flex:none;color:var(--ui-accent)}
.local-info p{font-size:var(--desk-size)}
.assistant-settings .fields{display:grid;gap:14px;grid-template-columns:minmax(0,1fr)}
.assistant-settings .fields label{display:grid;grid-template-columns:minmax(0,1fr);gap:6px;font:500 var(--desk-size)/1.55 var(--font-ui)}
.assistant-settings .fields input{height:var(--control-height,36px);font:400 var(--desk-size)/1.5 var(--font-ui);min-width:0;width:100%}
.fields input[aria-invalid=true]{border-color:var(--danger)}
.field-tip,.fields>small{margin-top:-10px}
.field-tip small{display:block}
.advanced-models{margin-top:var(--space);border-top:1px solid var(--ui-line)}
.advanced-models summary{cursor:pointer;display:flex;align-items:center;justify-content:space-between;list-style:none;gap:12px;font-weight:500;padding:13px 0}
.advanced-models[open] summary svg{transform:rotate(180deg)}
.advanced-models summary:hover{color:var(--ui-accent)}
.advanced-models summary:focus-visible,.discard-models button[autofocus]:focus{outline:2px solid var(--ui-focus);outline-offset:2px}
.advanced-body{display:grid;justify-items:start;gap:7px;padding:0 0 8px}
.purpose-intro{border-left:1px solid var(--ui-line);padding-left:clamp(24px,4cqi,46px)}
.privacy{display:grid;gap:12px;margin-top:var(--space)}
.privacy p{font-size:var(--desk-size);line-height:1.75}
.send-path{color:var(--ui-accent);border-block:1px solid var(--ui-line);padding-block:11px;gap:18px}
.privacy .disclosure{align-items:start;font-size:var(--desk-small)}
.disclosure svg{margin-top:3px}
.model-actions{position:sticky;bottom:0;background:var(--ui-page);border-top:1px solid var(--ui-line);padding:14px 0;z-index:1}
.model-actions p{flex:1 1 10em}
.assistant-settings .model-actions button{min-height:40px}
.model-window .model-actions{background:var(--ui-control)}
.model-window .assistant-settings{display:flex;flex-direction:column;flex:none;min-height:100%;padding-top:12px;--space:12px}
.model-window .assistant-settings>.model-actions{margin-top:auto}
.model-window .assistant-settings .model-desk{align-items:start}
.model-window .assistant-settings .purpose-intro{align-self:stretch}
.model-window .assistant-settings button[aria-pressed=true]{border-color:var(--ui-accent)}
.model-window .current-service{gap:8px}
@container assistant (max-width:53em){
  .model-desk{grid-template-columns:minmax(0,1fr);gap:var(--space);padding-block:var(--space)}
  .privacy{margin:10px 0 0;gap:6px}
  .purpose-intro{padding:var(--space) 0 0;border-top:1px solid var(--ui-line);border-left:0}
  .privacy h3{display:none}
  .privacy .send-path{border:none;padding-block:2px}
  .privacy p,.local-info p{font-size:var(--desk-small)}
  .assistant-settings .fields label{grid-template-columns:5.6em minmax(0,1fr);align-items:center;gap:10px}
  .field-tip,.fields>small{margin-left:calc(5.6 * var(--desk-size) + 10px)}
  .assistant-settings .fields{gap:12px}
  .advanced-models summary{padding:10px 0}
  .advanced-models:not([open]){margin-bottom:calc(var(--space)*-1)}
  .model-actions{padding-block:10px}
}
@container assistant (max-width:30em){
  .assistant-settings .fields label{grid-template-columns:minmax(0,1fr);gap:5px}
  .field-tip,.fields>small{margin-left:0}
  .service-controls{justify-content:start}
}
@media(forced-colors:active){
  .assistant-settings .choice-switch button[aria-pressed=true]{outline:2px solid Highlight;outline-offset:-2px}
}
.discard-models{
  margin:auto;width:min(430px,calc(100vw - 44px));padding:22px;border-radius:8px;
  border:1px solid var(--ui-line);background:var(--ui-control);color:var(--ui-ink);box-shadow:0 16px 52px #101b2324
}
.discard-models::backdrop{background:var(--folio-scrim)}
.discard-models .row{justify-content:flex-end;flex-wrap:wrap}

.discard-models h2{font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.discard-models p{font-size:var(--desk-size);margin:12px 0 20px;overflow-wrap:anywhere}
</style>
