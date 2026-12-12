<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {Archive,FolderOpen,HardDrive,Import,RefreshCw,Upload,X} from 'lucide-vue-next'
import {api,native,pickFile} from '../api'

const props=defineProps<{generation:string;root:string;flush:()=>Promise<void>}>()
const emit=defineEmits<{restored:[]}>()
type FileItem={name:string;bytes:number;path:string;created_at:string;sha256:string}
type Preview={fingerprint:string;created_at:string;files:number;bytes:number;summary?:string;existing?:boolean}
const saved=ref<FileItem[]>([]),busy=ref(false),message=ref(''),error=ref(''),path=ref(''),preview=ref<Preview>()
const mode=ref<'restore'|'migration'>('restore')
const active=computed(()=>mode.value==='restore'?'恢复备份':'导入分拣包')
const linked=ref(false)
const desktop=!!window.__TAURI__
const size=(n:number)=>n>1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'
const date=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})
async function work(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true
  error.value='';message.value=''
  try{await action()}catch(e){error.value=String(e instanceof Error?e.message:e)}
  finally{busy.value=false}
}
async function refresh(){saved.value=await api('/backups')}
async function backup(){
  await props.flush()
  const result=await api<FileItem>('/comics/export',{linked:linked.value})
  message.value='已核对备份完整性，保存至 '+result.path
  await refresh()
}
async function inspect(kind:'restore'|'migration',file=''){
  mode.value=kind
  const selected=file||(desktop?await pickFile(kind==='restore'?'zip':'migration'):path.value)
  if(!selected)return
  path.value=selected
  preview.value=await api('/'+kind+'/preview',{path:selected,...(kind==='migration'?{generation:props.generation}:{})})
}
async function commit(){
  if(!preview.value)return
  const fingerprint=preview.value.fingerprint
  const kind=mode.value
  await props.flush()
  const result=await api('/'+kind+'/commit',{fingerprint,generation:props.generation,path:path.value})
  preview.value=undefined
  message.value=result.message||'操作已完成'
  emit('restored')
}
onMounted(()=>work(refresh))
</script>

<template>
  <section class="ui stack data-panel">
    <div class="row between wrap">
      <h2>本地数据</h2>
      <button v-if="desktop" :disabled="busy" @click="work(()=>native('open_data'))"><FolderOpen/>打开数据目录</button>
    </div>
    <div class="row muted"><HardDrive/><span style="overflow-wrap:anywhere">{{root}}</span></div>
    <p class="muted">备份包括书籍、作品、托管漫画和已下载的离线页面。未勾选时，引用原位置的漫画需要单独保留。模型密钥不会随备份导出。</p>
    <label class="row"><input type="checkbox" v-model="linked">备份中也包含引用原位置的漫画</label>
    <input v-if="!desktop" v-model.trim="path" aria-label="备份或分拣包路径" placeholder="选择本机备份或输入分拣包的完整路径">
    <div class="row wrap">
      <button class="primary" :disabled="busy" @click="work(backup)"><Archive/>创建完整备份</button>
      <button :disabled="busy" @click="work(()=>inspect('restore'))"><Upload/>从文件恢复</button>
      <button :disabled="busy" @click="work(()=>inspect('migration'))"><Import/>导入分拣包</button>
      <button :disabled="busy" @click="work(refresh)" class="compact" aria-label="刷新备份"><RefreshCw/></button>
    </div>
    <p v-if="busy" role="status">正在核对本机数据和文件，请保持窗口打开。</p>
    <p v-if="message" class="accent" role="status" style="overflow-wrap:anywhere">{{message}}</p>
    <p v-if="error" role="alert" class="error-text">{{error}}</p>
    <h3>本机备份</h3>
    <small v-if="!saved.length">还没有本机备份。</small>
    <div v-for="b in saved" :key="b.name" class="list-row">
      <Archive/><div class="grow clip" :title="b.name">{{date(b.created_at)}}<br><small>{{b.name}}</small></div>
      <small>{{size(b.bytes)}}</small>
      <button :disabled="busy" @click="work(()=>inspect('restore',b.path))">核对并恢复</button>
    </div>
    <div v-if="preview" class="window-layer ui" @keydown.esc.stop="!busy&&(preview=undefined)">
      <section role="dialog" aria-modal="true" :aria-label="active" class="sheet">
        <div class="sheet-top"><h2>{{active}}</h2><button class="compact" :disabled="busy" @click="preview=undefined" aria-label="关闭预览"><X/></button></div>
        <div class="sheet-body">
          <p style="overflow-wrap:anywhere">{{path}}</p>
          <div class="row wrap"><span>{{date(preview.created_at)}}</span><span>{{preview.files}} 个文件</span><span>{{size(preview.bytes)}}</span></div>
          <p v-if="preview.summary">{{preview.summary}}</p>
          <p v-if="mode==='restore'">恢复将切换到这份备份中的记录。软件会先备份当前数据，原有目录仍会保留。</p>
          <p v-if="preview.existing">这份数据已导入，无需重复操作。</p>
          <small style="overflow-wrap:anywhere">SHA-256　{{preview.fingerprint}}</small>
          <p v-if="error" role="alert" class="error-text">{{error}}</p>
        </div>
        <div class="sheet-actions">
          <button :disabled="busy" @click="preview=undefined">取消</button>
          <button :disabled="busy||preview.existing" class="primary" @click="work(commit)">{{busy?'处理中…':'确认'+active}}</button>
        </div>
      </section>
    </div>
  </section>
</template>
