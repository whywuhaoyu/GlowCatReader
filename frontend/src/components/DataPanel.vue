<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {Archive,FolderOpen,HardDrive,Import,RefreshCw,Upload,X} from 'lucide-vue-next'
import {api,ApiError,native,pickFile} from '../api'

const props=defineProps<{generation:string;root:string;flush:()=>Promise<void>}>()
const emit=defineEmits<{restored:[message:string,uncertain?:boolean]}>()
type FileItem={name:string;bytes:number;path:string;created_at?:string;label?:string;skipped_assets?:string[];preservation?:{restorable:false;online_chapters?:number;material_error?:string}}
type Action='restore'|'migration'
type Report={fingerprint:string;created_at:string;files:number;bytes:number;summary?:string;existing?:boolean;comic_download_files?:number;comic_download_pages?:number;comic_archive_files?:number;comic_partial_pages?:number;comic_missing_pages?:number;comic_linked_chapters?:number;comic_copied_chapters?:number}
type Preservation={code:string;confirmation:string;name:string;message:string}
type Preview=Report&{kind:Action;path:string;archiveBytes?:number;preservation?:Preservation}
const saved=ref<FileItem[]>([]),message=ref(''),error=ref(''),path=ref(''),preview=ref<Preview>()
const task=ref(''),busy=computed(()=>!!task.value)
const dialog=ref<HTMLDialogElement>(),cancel=ref<HTMLButtonElement>()
const restoring=computed(()=>preview.value?.kind==='restore')
const active=computed(()=>restoring.value?'恢复备份':'导入分拣包')
const linked=ref(false),skipped=ref<string[]>([])
const desktop=!!window.__TAURI__
const size=(n:number)=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?Math.ceil(n/1024)+' KB':n+' B'
const date=(s?:string)=>s&&Number.isFinite(Date.parse(s))
  ?new Date(s).toLocaleString('zh-CN',{hour12:false}):'无时间记录'
const fileName=(file:string)=>file.split(/[\\/]/).pop()||file
let trigger:HTMLElement|undefined
async function work(label:string,action:()=>Promise<void>){
  if(busy.value)return
  task.value=label
  error.value='';message.value='';skipped.value=[]
  try{await action()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{task.value=''}
}
async function refresh(){saved.value=await api('/backups')}
async function backup(){
  await props.flush()
  const result=await api<FileItem>('/comics/export',{linked:linked.value})
  message.value='备份已保存并通过校验，压缩包大小为 '+size(result.bytes)+'。'+(result.label||'原件范围待核对')
  skipped.value=result.skipped_assets||[]
  await refresh()
}
async function inspect(kind:Action,row?:FileItem){
  if(busy.value||preview.value)return
  trigger=document.activeElement instanceof HTMLElement?document.activeElement:undefined
  await work('正在核对文件',async()=>{
    const selected=row?.path||(desktop?await pickFile(kind==='restore'?'zip':'migration'):path.value)
    if(!selected)return
    const report=await api<Report>('/'+kind+'/preview',{path:selected,...(kind==='migration'?{generation:props.generation}:{})})
    // 提交使用已核对的路径、操作类型和指纹，表单中的其他输入不参与恢复。
    preview.value={...report,kind,path:selected,archiveBytes:row?.bytes}
  })
  await nextTick()
  if(preview.value&&dialog.value){
    dialog.value.showModal()
    cancel.value?.focus({preventScroll:true})
  }else if(trigger?.isConnected)trigger.focus({preventScroll:true})
}
function closePreview(){
  if(busy.value)return
  dialog.value?.close()
  const preserved=!!preview.value?.preservation
  preview.value=undefined;error.value=''
  if(preserved)void work('正在更新保全记录',refresh)
  if(trigger?.isConnected)trigger.focus({preventScroll:true})
}
async function commit(){
  const current=preview.value
  if(!current||current.existing||busy.value||error.value)return
  const {kind,path,fingerprint}=current
  await work(kind==='restore'?'正在恢复备份':'正在导入分拣包',async()=>{
    await props.flush()
    let result:{message:string}
    try{
      result=await api('/'+kind+'/commit',{fingerprint,generation:props.generation,path,confirmation:current.preservation?.confirmation})
    }catch(e){
      if(kind==='restore'&&e instanceof ApiError&&(!e.responseComplete||(e.status??0)>=500)){
        // 切库和客户端收到应答之间可能断开。先停旧端同步，核对代次后再允许编辑。
        dialog.value?.close()
        preview.value=undefined
        emit('restored','书库已切换，但未收到完整的恢复结果。请核对书架和备份记录。',true)
        return
      }
      const info=e instanceof ApiError&&e.status===409?e.detail as Preservation:undefined
      if(kind!=='restore'||info?.code!=='preservation_required'||!info.confirmation)throw e
      current.preservation=info
      return
    }
    dialog.value?.close()
    preview.value=undefined
    emit('restored',result.message||'操作已完成。')
  })
  // 核对后发生变动时，必须先重新预览，再允许提交。
  if(error.value||current.preservation){
    await nextTick()
    cancel.value?.focus()
    if(current.preservation&&!error.value)dialog.value?.querySelector('.sheet-body')?.scrollTo(0,0)
  }
}
onMounted(()=>work('正在读取备份记录',refresh))
onBeforeUnmount(()=>dialog.value?.close())
defineExpose({busy})
</script>

<template>
  <section class="ui stack data-panel">
    <div class="archive-tools">
      <section>
        <h2><Archive/>本地备份</h2>
        <p>保存书籍、作品、托管漫画和已下载的离线页面。{{linked?'将同时复制引用原位置的漫画原件。':'引用原位置的漫画只保存位置，原件请另存。'}}</p>
        <label class="row"><input type="checkbox" v-model="linked" :disabled="busy">备份中也包含引用原位置的漫画</label>
        <div class="row wrap">
          <button class="primary" :disabled="busy" @click="work('正在创建备份',backup)">创建备份</button>
          <button v-if="desktop" :disabled="busy" @click="work('正在打开数据目录',()=>native('open_data'))"><FolderOpen/>打开数据目录</button>
        </div>
      </section>
      <section>
        <h2><Import/>恢复与迁入</h2>
        <p>选择光猫阅读的备份，核对离线页数再恢复。迁入旧书架时请选择分拣包，订阅默认暂停。平台登录状态和模型密钥不会随备份导出。</p>
        <input v-if="!desktop" v-model.trim="path" :disabled="busy" aria-label="备份或分拣包路径" placeholder="输入本机 ZIP 或分拣包的完整路径">
        <div class="row wrap">
          <button :disabled="busy||(!desktop&&!path)" @click="inspect('restore')"><Upload/>从文件恢复</button>
          <button :disabled="busy||(!desktop&&!path)" @click="inspect('migration')"><Import/>导入分拣包</button>
        </div>
      </section>
    </div>
    <p v-if="busy&&!preview" role="status">{{task}}，请保持窗口打开。</p>
    <p v-if="message" class="accent" role="status">{{message}}</p>
    <details v-if="skipped.length" class="archive-location">
      <summary>有 {{skipped.length}} 个未被引用的附件未打包，原文件保留在本机</summary>
      <div v-for="file in skipped" :key="file">{{file}}</div>
    </details>
    <p v-if="error&&!preview" role="alert" class="error-text">{{error}}</p>
    <details class="archive-location"><summary><HardDrive/>查看本地数据路径</summary>{{root}}</details>
    <div class="row between archive-title">
      <h2>备份记录</h2>
      <div class="row"><small>共 {{saved.length}} 份</small><button :disabled="busy" class="compact" aria-label="刷新备份" @click="work('正在读取备份记录',refresh)"><RefreshCw/></button></div>
    </div>
    <div class="archive-table">
      <div class="archive-row archive-labels"><span>文件</span><span>创建时间</span><span>压缩包大小</span><span>操作</span></div>
      <p v-if="!saved.length&&!busy&&!error" class="archive-empty">还没有本机备份。创建后可以在这里核对和恢复。</p>
      <div v-for="b in saved" :key="b.path" class="archive-row">
        <div class="archive-file"><Archive/><div class="clip">
          <div class="archive-scope" :title="b.preservation?.material_error||b.label">{{b.preservation?.material_error?'保全归档 · 资料异常':b.preservation?.online_chapters?'保全归档 · '+b.preservation.online_chapters+' 章异常':b.preservation?'保全归档':(b.label||'原件范围待核对')}}</div>
          <small class="clip" :title="b.path">{{fileName(b.path)}}</small>
        </div></div>
        <span>{{date(b.created_at)}}</span>
        <span>{{size(b.bytes)}}</span>
        <button v-if="!b.preservation" class="link" :disabled="busy" @click="inspect('restore',b)">核对并恢复</button>
        <small v-else title="仅用于保留原始记录，不能直接恢复">仅供保全</small>
      </div>
    </div>
    <dialog ref="dialog" class="archive-window" :aria-label="active" @cancel.prevent="closePreview">
      <section v-if="preview" class="sheet">
        <header class="sheet-top">
          <h2>{{active}}</h2>
          <button class="compact" :disabled="busy" @click="closePreview" aria-label="关闭预览"><X/></button>
        </header>
        <div class="sheet-body">
          <div>
            <div v-if="preview.preservation" class="archive-warning" role="alert">
              <strong>已保全，尚未切换书库</strong>
              <p>{{preview.preservation.message}}</p>
              <p class="muted archive-identity">{{preview.preservation.name}}</p>
            </div>
            <strong class="archive-identity">{{date(preview.created_at)}} 创建的{{restoring?'备份':'分拣包'}}</strong>
            <p class="muted clip" :title="fileName(preview.path)">{{fileName(preview.path)}}</p>
          </div>
          <dl>
            <template v-if="preview.archiveBytes!==undefined"><dt>压缩包大小</dt><dd>{{size(preview.archiveBytes)}}</dd></template>
            <dt>{{restoring?'备份内容':'附件'}}</dt>
            <dd>{{preview.files}} 个文件，解压后 {{size(preview.bytes)}}</dd>
            <template v-if="restoring">
              <dt>漫画文件</dt>
              <dd>
                <span v-if="preview.comic_download_pages!=null">离线漫画共 {{preview.comic_download_pages}} 页</span>
                <span v-if="preview.comic_download_files!=null">{{preview.comic_download_pages!=null?'，':''}}下载文件 {{preview.comic_download_files}} 份</span>
                <span v-if="preview.comic_archive_files">（含 {{preview.comic_archive_files}} 份整卷归档）</span>
                <div v-if="preview.comic_partial_pages">未完成的章节另存有 {{preview.comic_partial_pages}} 页</div>
                <div v-if="preview.comic_missing_pages" class="error-text">有 {{preview.comic_missing_pages}} 页离线文件缺失</div>
                <div v-if="preview.comic_copied_chapters">另有 {{preview.comic_copied_chapters}} 话已复制入库</div>
              </dd>
            </template>
            <template v-else-if="preview.summary"><dt>迁入记录</dt><dd>{{preview.summary}}</dd></template>
          </dl>
          <p v-if="preview.comic_linked_chapters" class="archive-warning">有 {{preview.comic_linked_chapters}} 章漫画引用原位置，请另行保留原件。原件移动后需要重新定位。</p>
          <p v-if="preview.preservation">切换后网络来源将暂停，平台登录状态不随备份迁移。</p>
          <p v-else-if="restoring">恢复后会切换到这份备份，小说和漫画网络来源都会暂停，平台登录状态不随备份迁移。程序会先备份当前书库，原有数据目录也会保留。</p>
          <p v-else-if="preview.existing">这份分拣包已经导入，未重复写入。</p>
          <p v-else>只迁入上方列出的记录。迁入的网络订阅默认暂停。</p>
          <details class="archive-location">
            <summary>查看完整路径与校验值</summary>
            <p>{{preview.path}}</p><p>SHA-256　{{preview.fingerprint}}</p>
          </details>
        </div>
        <p v-if="busy" role="status" class="archive-result">{{task}}，请保持窗口打开。</p>
        <p v-if="error" role="alert" class="archive-result error-text">{{error}}</p>
        <footer class="sheet-actions">
          <button ref="cancel" :disabled="busy" autofocus @click="closePreview">{{error?'返回重新核对':preview.existing?'关闭':'取消'}}</button>
          <button v-if="!preview.existing&&!error" :key="preview.preservation?.confirmation" :disabled="busy" class="primary" @click="commit">{{busy?'处理中…':preview.preservation?'已核对保全，继续恢复':'确认'+active}}</button>
        </footer>
      </section>
    </dialog>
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
.archive-identity,.archive-location{overflow-wrap:anywhere;user-select:text}
.archive-identity{display:block;font-size:15px;margin-bottom:3px}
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
.archive-scope{white-space:normal;overflow-wrap:anywhere}
.archive-file small{display:block;font-size:12px;margin-top:3px}
.archive-empty{padding:38px 16px;text-align:center;font-size:14px;color:var(--ui-muted)}
.archive-window {margin:auto;padding:0;color:var(--ui-ink);background:transparent;width:min(560px,calc(100vw - 48px));max-height:none;overflow:visible;border:0;font:inherit}
.archive-window::backdrop {background:rgb(12 20 18 / 27%)}
.archive-window .sheet {width:100%;max-height:calc(100dvh - 44px)}
.archive-window .sheet>.sheet-top,.archive-window .sheet>.sheet-actions {padding:13px 22px}
.archive-window .sheet>.sheet-top h2 {font-size:17px;padding:0}
.archive-window .sheet>.sheet-body {gap:14px;padding:18px 22px;overscroll-behavior:contain;font-size:14px;line-height:1.7}
.archive-window p,.archive-window dd {margin:0}
.archive-window dl {display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 20px;border-block:1px solid var(--ui-line);padding:12px 0;margin:0;font-variant-numeric:tabular-nums}
.archive-window dt,.archive-window .muted {color:var(--ui-muted);font-size:13px}
.archive-window .archive-location p {margin-top:5px;user-select:text}
.archive-window .archive-warning {padding:3px 12px;border-left:3px solid var(--ui-accent);background:var(--ui-surface)}
.archive-window .sheet-body>* {flex:none;overflow-wrap:anywhere}
.archive-window .archive-result {flex:none;max-height:22vh;overflow:auto;overflow-wrap:anywhere;font-size:14px;line-height:1.6;padding:10px 22px;background:var(--ui-surface);border-top:1px solid var(--ui-line)}
.archive-window .archive-result+.sheet-actions {border-top:0}
@container(min-width:640px) and (max-width:800px){
  .archive-tools{padding-block:16px}
  .archive-tools section{gap:10px;padding-right:18px}
  .archive-tools section+section{padding-left:18px}
  .archive-tools p,.archive-tools label{font-size:13px;line-height:1.7}
  .archive-row{grid-template-columns:minmax(0,1fr) 144px 74px 84px;gap:10px;padding:12px 14px;font-size:13px}
  .archive-row button{font-size:13px}
  .archive-title{margin-top:2px}
}
@container(max-width:639.99px){
  .archive-tools{grid-template-columns:1fr;padding:18px 0;gap:18px}
  .archive-tools section{padding:0;gap:10px}
  .archive-tools section+section{border:none;border-top:1px solid var(--ui-line);padding:18px 0 0}
  .archive-labels{display:none}
  .archive-row:not(.archive-labels){grid-template-columns:minmax(0,1fr) auto auto;gap:5px 12px;padding:12px}
  .archive-row .archive-file{grid-column:1/-1}
  .archive-row>span{font-size:13px;color:var(--ui-muted)}
}
</style>
