<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {Archive,FolderOpen,HardDrive,Import,RefreshCw,Upload,X} from 'lucide-vue-next'
import {api,native,pickFile} from '../api'

const props=defineProps<{generation:string;root:string;flush:()=>Promise<void>}>()
const emit=defineEmits<{restored:[]}>()
type FileItem={name:string;bytes:number;path:string;created_at?:string;label?:string;preservation?:{restorable:false}}
type Preview={fingerprint:string;created_at:string;files:number;bytes:number;summary?:string;existing?:boolean;comic_download_files?:number;comic_linked_chapters?:number}
const saved=ref<FileItem[]>([]),busy=ref(false),message=ref(''),error=ref(''),path=ref(''),preview=ref<Preview>()
const mode=ref<'restore'|'migration'>('restore')
const active=computed(()=>mode.value==='restore'?'恢复备份':'导入分拣包')
const linked=ref(false)
const desktop=!!window.__TAURI__
const size=(n:number)=>n>1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'
const date=(s?:string)=>s&&Number.isFinite(Date.parse(s))
  ?new Date(s).toLocaleString('zh-CN',{hour12:false}):'无时间记录'
const fileName=(file:string)=>file.split(/[\\/]/).pop()||file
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
  message.value='备份已保存并通过校验，大小为 '+size(result.bytes)+'。'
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
  if(kind==='restore')await refresh()
}
onMounted(()=>work(refresh))
</script>

<template>
  <section class="ui stack data-panel">
    <div class="archive-tools">
      <section>
        <h2><Archive/>本地备份</h2>
        <p>保存书籍、作品、托管漫画和离线页面。未勾选下方选项时，请另存引用原位置的漫画。</p>
        <label class="row"><input type="checkbox" v-model="linked">备份中也包含引用原位置的漫画</label>
        <div class="row wrap">
          <button class="primary" :disabled="busy" @click="work(backup)">创建完整备份</button>
          <button v-if="desktop" :disabled="busy" @click="work(()=>native('open_data'))"><FolderOpen/>打开数据目录</button>
        </div>
      </section>
      <section>
        <h2><Import/>恢复与迁入</h2>
        <p>选择光猫阅读的备份，核对离线页数再恢复。迁入旧书架时请选择分拣包，订阅默认暂停。模型密钥不会随备份导出。</p>
        <input v-if="!desktop" v-model.trim="path" aria-label="备份或分拣包路径" placeholder="输入本机 ZIP 或分拣包的完整路径">
        <div class="row wrap">
          <button :disabled="busy" @click="work(()=>inspect('restore'))"><Upload/>从文件恢复</button>
          <button :disabled="busy" @click="work(()=>inspect('migration'))"><Import/>导入分拣包</button>
        </div>
      </section>
    </div>
    <details class="archive-location"><summary><HardDrive/>查看本地数据路径</summary>{{root}}</details>
    <p v-if="busy" role="status">正在核对数据和文件，请保持窗口打开。</p>
    <p v-if="message" class="accent" role="status">{{message}}</p>
    <p v-if="error&&!preview" role="alert" class="error-text">{{error}}</p>
    <div class="row between archive-title">
      <h2>备份记录</h2>
      <div class="row"><small>共 {{saved.length}} 份</small><button :disabled="busy" class="compact" aria-label="刷新备份" @click="work(refresh)"><RefreshCw/></button></div>
    </div>
    <div class="archive-table">
      <div class="archive-row archive-labels"><span>文件</span><span>创建时间</span><span>大小</span><span>操作</span></div>
      <p v-if="!saved.length" class="archive-empty">还没有本机备份。创建后可以在这里核对和恢复。</p>
      <div v-for="b in saved" :key="b.path" class="archive-row">
        <div class="archive-file"><Archive/><div class="clip">
          <div class="clip">{{b.preservation?'保全归档':(b.label||'本机备份')}}</div>
          <small class="clip" :title="fileName(b.path)">{{fileName(b.path)}}</small>
        </div></div>
        <span>{{date(b.created_at)}}</span>
        <span>{{size(b.bytes)}}</span>
        <button v-if="!b.preservation" class="link" :disabled="busy" @click="work(()=>inspect('restore',b.path))">核对并恢复</button>
        <small v-else title="仅用于保留原始记录，不能直接恢复">仅供保全</small>
      </div>
    </div>
    <div v-if="preview" class="window-layer ui" @keydown.esc.stop="!busy&&(preview=undefined)">
      <section role="dialog" aria-modal="true" :aria-label="active" class="sheet">
        <div class="sheet-top"><h2>{{active}}</h2><button class="compact" :disabled="busy" @click="preview=undefined" aria-label="关闭预览"><X/></button></div>
        <div class="sheet-body">
          <strong class="archive-identity">{{fileName(path)}}</strong>
          <details class="archive-location"><summary>查看完整路径</summary>{{path}}</details>
          <div class="row wrap"><span>{{date(preview.created_at)}}</span><span>{{preview.files}} 个文件</span><span>{{size(preview.bytes)}}</span></div>
          <div v-if="mode==='restore'&&preview.comic_download_files!==undefined" class="archive-coverage">
            <p>离线漫画共 {{preview.comic_download_files}} 页</p>
            <p v-if="preview.comic_linked_chapters" class="muted">另有 {{preview.comic_linked_chapters}} 章引用原位置，恢复后需要保留对应原件。</p>
          </div>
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

<style scoped>
.data-panel{container-type:inline-size}
.archive-tools{
  display:grid;grid-template-columns:1fr 1fr;padding:24px 0;
  border-block:1px solid var(--ui-line)
}
.archive-tools section{display:flex;flex-direction:column;gap:14px;min-width:0;padding-right:26px}
.archive-tools section+section{border-left:1px solid var(--ui-line);padding:0 0 0 26px}
.data-panel .archive-tools h2,.data-panel .archive-title h2{display:flex;align-items:center;gap:9px;font-size:17px;padding:0}
.archive-tools h2 svg,.archive-file>svg{color:var(--ui-accent)}
.archive-tools p,.archive-tools label{font-size:14px;color:var(--ui-muted);line-height:1.85}
.archive-tools section>div:last-child{margin-top:auto}
.archive-identity,.archive-location{overflow-wrap:anywhere}
.archive-location{font-size:13px;line-height:1.8;color:var(--ui-muted)}
.archive-location summary{width:fit-content;cursor:pointer;user-select:none}
.archive-location summary svg{vertical-align:middle;margin-right:6px}
.archive-location summary:hover{color:var(--ui-accent)}
.archive-title{margin-top:12px}
.archive-table{border:1px solid var(--ui-line);border-radius:7px;overflow:hidden}
.archive-row{display:grid;grid-template-columns:minmax(0,1fr) 160px 90px 92px;align-items:center;gap:12px;padding:14px 18px;font-size:14px;font-variant-numeric:tabular-nums}
.archive-row+.archive-row{border-top:1px solid var(--ui-line)}
.archive-row>:last-child{justify-self:end}
.archive-labels{font-size:13px;color:var(--ui-muted);background:var(--nav-bg);padding-block:10px}
.archive-file{display:flex;align-items:center;gap:12px;min-width:0}
.archive-file small{display:block;font-size:12px;margin-top:3px}
.archive-empty{padding:38px 16px;text-align:center;font-size:14px;color:var(--ui-muted)}
.archive-coverage{line-height:1.8}
@container(max-width:740px){
  .archive-tools{grid-template-columns:1fr;padding:18px 0;gap:18px}
  .archive-tools section{padding:0;gap:10px}
  .archive-tools section+section{border:none;border-top:1px solid var(--ui-line);padding:18px 0 0}
  .archive-labels{display:none}
  .archive-row:not(.archive-labels){grid-template-columns:minmax(0,1fr) auto auto;gap:5px 12px;padding:12px}
  .archive-row .archive-file{grid-column:1/-1}
  .archive-row>span{font-size:13px;color:var(--ui-muted)}
}
</style>
