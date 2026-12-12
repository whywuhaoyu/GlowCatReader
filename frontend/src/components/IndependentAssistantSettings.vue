<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {workbenchApi,workbenchError,type AssistantStatus} from '../workbench'

interface Config {provider:'local'|'external';base_url:string;model:string;has_key:boolean}
const props=defineProps<{generation:string}>()
const config=ref<Config>({provider:'local',base_url:'',model:'',has_key:false})
const status=ref<AssistantStatus>(),secret=ref(''),busy=ref(false),error=ref(''),notice=ref('')
const savedConfig=ref(''),savedProvider=ref<'local'|'external'>('local')
const configSnapshot=()=>JSON.stringify({provider:config.value.provider,base_url:config.value.base_url,model:config.value.model})
const unsaved=computed(()=>!!savedConfig.value&&(savedConfig.value!==configSnapshot()||!!secret.value))
const transitioning=computed(()=>status.value?.phase==='starting'||status.value?.phase==='stopping')
const phaseLabel=computed(()=>({offline:'服务未启用',starting:'服务启用中',ready:'服务已启用',error:'服务暂不可用',stopping:'服务停用中'}[status.value?.phase||'offline']))
let disposed=false,sequence=0,statusSequence=0,statusTimer:ReturnType<typeof setTimeout>|undefined
function pollStatus(){clearTimeout(statusTimer);if(!disposed&&transitioning.value)statusTimer=setTimeout(()=>void readStatus(),1500)}
async function readStatus(){
  clearTimeout(statusTimer);const current=sequence,request=++statusSequence
  try{const state=await workbenchApi<AssistantStatus>('/assistant/status');if(disposed||current!==sequence||request!==statusSequence)return;status.value=state;pollStatus()}
  catch(e){if(!disposed&&current===sequence&&request===statusSequence)error.value=workbenchError(e)}
}
async function load(){
  clearTimeout(statusTimer);++statusSequence;const current=++sequence
  try{const [setting,state]=await Promise.all([workbenchApi<Config>('/assistant/config'),workbenchApi<AssistantStatus>('/assistant/status')]);if(disposed||current!==sequence)return;config.value=setting;status.value=state;savedProvider.value=setting.provider;savedConfig.value=configSnapshot();pollStatus()}
  catch(e){if(!disposed&&current===sequence)error.value=workbenchError(e)}
}
async function perform(action:()=>Promise<void>,reloadConfig=false){
  if(busy.value||transitioning.value)return;const generation=props.generation;busy.value=true;error.value='';notice.value=''
  try{await action();if(!disposed&&generation===props.generation){if(reloadConfig)await load();else await readStatus()}}catch(e){if(!disposed&&generation===props.generation)error.value=workbenchError(e)}finally{if(!disposed&&generation===props.generation)busy.value=false}
}
async function save(){
  if(config.value.provider==='external'&&(!config.value.base_url.trim()||!config.value.model.trim()))throw new Error('请填写在线接口地址和模型名称。')
  const generation=props.generation
  await workbenchApi('/assistant/config',{generation,provider:config.value.provider,base_url:config.value.base_url,model:config.value.model})
  if(disposed||generation!==props.generation)return
  if(config.value.provider==='external'&&secret.value){await workbenchApi('/assistant/key',{generation,key:secret.value});if(disposed||generation!==props.generation)return;secret.value=''}
  if(config.value.provider==='local')secret.value=''
  notice.value='模型配置已保存，尚未发送资料。生成前仍需主动启用并确认发送范围。'
}
async function removeKey(){
  const generation=props.generation
  await workbenchApi('/assistant/key/delete',{generation});if(disposed||generation!==props.generation)return;config.value.has_key=false;secret.value='';notice.value='密钥已删除。'
}
watch(()=>props.generation,()=>{secret.value='';busy.value=false;status.value=undefined;error.value='';notice.value='';void load()})
onMounted(load)
onUnmounted(()=>{disposed=true;++sequence;clearTimeout(statusTimer);secret.value=''})
defineExpose({unsaved,busy})
</script>
<template>
<section class="settings" aria-label="阅读助手模型">
  <div class="current-service" role="status"><span>已保存来源：{{savedProvider==='external'?'在线模型':'本机模型'}}</span><small>{{status?.model.name||'尚未配置模型'}} · {{phaseLabel}}</small></div>
  <label class="label">模型来源</label>
  <div class="segments" role="group" aria-label="模型来源">
    <button :class="{active:config.provider==='local'}" :aria-pressed="config.provider==='local'" :disabled="busy" @click="config.provider='local'">本机模型</button>
    <button :class="{active:config.provider==='external'}" :aria-pressed="config.provider==='external'" :disabled="busy" @click="config.provider='external'">在线模型</button>
  </div>
  <p class="hint">{{config.provider==='local'?'本机模式使用 InkDesk 已有的 Ollama 模型。':'在线模式使用你填写的接口。首次发送前会说明资料范围。'}}</p>
  <div v-if="config.provider==='external'" class="fields">
    <header><strong>在线接口配置</strong><small>兼容聊天补全协议</small></header>
    <label>接口地址<input v-model.trim="config.base_url" :disabled="busy" type="url" placeholder="https://example.com/v1" autocomplete="off"/><small>填写服务提供的聊天补全接口基础地址。</small></label>
    <label>模型名称<input v-model.trim="config.model" :disabled="busy" type="text" placeholder="填写服务支持的模型名称" autocomplete="off"/></label>
    <label>访问密钥 <small>{{config.has_key?'已设置，留空保留现有密钥':'尚未设置'}}</small><input v-model="secret" :disabled="busy" type="password" :placeholder="config.has_key?'填写新密钥以更换':'填写访问密钥'" autocomplete="new-password"/></label>
    <button v-if="config.has_key" :disabled="busy||transitioning" @click="perform(removeKey)">删除密钥</button>
  </div>
  <p class="security-note">阅读和写作只使用闲卷的助手设置。在线发送包含本次所选资料片段和必要对话，首次使用或配置变更后需要确认。密钥由 Windows 凭据管理器保存，不进入普通备份。恢复备份后，需要重新启用助手并确认在线发送范围。</p>
  <p v-if="unsaved" class="muted" role="status">配置尚未保存。切换选项不会自动启用模型或发送内容。</p><p v-if="error" class="save-error" role="alert">{{error}}</p><p v-if="notice" role="status">{{notice}}</p>
  <div class="actions"><button class="primary" :disabled="busy||transitioning" @click="perform(save,true)">保存模型配置</button>
    <button v-if="status?.phase!=='ready'" :disabled="busy||unsaved||transitioning" @click="perform(async()=>{await workbenchApi('/assistant/connect',{generation})})">{{status?.phase==='starting'?'正在启用…':status?.phase==='stopping'?'正在停用…':'启用已保存配置'}}</button>
    <button v-else :disabled="busy" @click="perform(async()=>{await workbenchApi('/assistant/disconnect',{generation})})">断开助手</button><button :disabled="busy" @click="readStatus">刷新状态</button></div>
  <p v-if="status?.message" class="muted">{{status.message}}</p>
</section>
</template>
<style scoped>
.settings{display:grid;gap:14px}.settings p{margin:0;line-height:1.7}.muted,.hint,small{color:var(--ui-muted);font-size:calc(12px * var(--font-scale,1))}.label,.fields label{font-weight:600}.segments{display:flex;gap:3px;padding:3px;background:var(--ui-surface);border:1px solid var(--ui-line);border-radius:var(--radius-control);max-width:320px}.segments button{flex:1;border:0;background:transparent}.segments .active{background:var(--ui-ink);color:var(--ui-on-accent)}.hint{padding:12px;border:1px solid var(--ui-line);border-radius:var(--radius-control)}.fields{display:grid;gap:16px;padding:18px;border:1px solid var(--ui-line);border-radius:var(--radius-control)}.fields label{display:grid;gap:8px}.fields label small{font-weight:400}.fields input{width:100%}.fields>button{justify-self:start}.actions{display:flex;gap:8px;flex-wrap:wrap}
.settings{min-width:0;gap:16px}.settings .segments{border-radius:6px}.settings .segments button{min-height:36px;border:0!important;border-radius:4px!important;box-shadow:none}.settings .segments button.active{background:var(--ui-ink)!important;color:var(--ui-on-accent)!important}.settings .hint,.settings .security-note{padding:12px 14px;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-surface);color:var(--ui-muted);font-size:calc(12px * var(--font-scale,1))}.settings .fields{border-radius:8px;padding:20px;gap:18px}.settings .fields header{display:flex;justify-content:space-between;align-items:center;gap:12px;padding-bottom:14px;border-bottom:1px solid var(--ui-line)}.settings .fields input{min-width:0;min-height:40px;padding:8px 10px;border-radius:6px!important;font:inherit}.settings .actions button,.settings .fields>button{border-radius:min(var(--radius-control),6px)!important;min-height:36px}
:global(.settings-surface #settings-reading-assistant){background:var(--ui-control);border-radius:8px!important}
.settings .fields{background:var(--ui-control)}
.settings .segments button.active{background:var(--ui-control)!important;color:var(--ui-ink)!important;box-shadow:0 0 0 1px var(--ui-line)}.settings .fields input{min-height:36px}.settings .hint,.settings .security-note{background:transparent}.settings .fields{border-radius:6px}.settings .fields header{flex-wrap:wrap}
.current-service{display:flex;justify-content:space-between;align-items:baseline;gap:8px 20px;flex-wrap:wrap;padding-bottom:12px;border-bottom:1px solid var(--ui-line);font-size:calc(12px * var(--font-scale,1))}.current-service small{overflow-wrap:anywhere}.settings .fields label>small{font-weight:400}.settings .save-error{color:var(--danger,#a33d35)}
</style>
