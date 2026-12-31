<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {Archive,FolderOpen,Import,RefreshCw,Upload,X} from 'lucide-vue-next'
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
      <div class="archive-current">
        <div>
          <h3 data-pref="library-location">当前书库</h3>
          <p class="archive-location" :title="root">{{root}}</p>
        </div>
        <button v-if="desktop" data-pref="open-library" class="link" :disabled="busy" @click="work('正在打开数据目录',()=>native('open_data'))"><FolderOpen aria-hidden="true"/>打开数据目录</button>
      </div>
      <div class="archive-create">
        <div>
          <p>保存书籍、作品、托管漫画和已下载的离线页面。平台登录状态和模型密钥不会导出。</p>
          <label class="row"><input type="checkbox" data-pref="linked-originals" v-model="linked" :disabled="busy">同时备份引用漫画的原文件</label>
          <small>{{linked?'已勾选，将复制原件，备份可能较大。':'未勾选，只记录漫画路径，不含原文件。换机前请另存原件。'}}</small>
        </div>
        <button data-pref="backup" class="primary" :disabled="busy" @click="work('正在创建备份',backup)"><Archive aria-hidden="true"/>创建备份</button>
      </div>
    </div>
    <p v-if="busy&&!preview" role="status">{{task}}，请保持窗口打开。</p>
    <p v-if="message" class="accent" role="status">{{message}}</p>
    <details v-if="skipped.length" class="archive-location">
      <summary>有 {{skipped.length}} 个未被引用的附件未打包，原文件保留在本机</summary>
      <div v-for="file in skipped" :key="file">{{file}}</div>
    </details>
    <p v-if="error&&!preview" role="alert" class="error-text">{{error}}</p>
    <div class="archive-history">
      <div class="archive-title">
        <div class="row">
          <h3>历史备份与恢复</h3>
          <small>共 {{saved.length}} 份</small>
          <button :disabled="busy" class="compact" aria-label="刷新备份" title="刷新备份" @click="work('正在读取备份记录',refresh)"><RefreshCw/></button>
        </div>
        <div class="row wrap">
          <button :disabled="busy||(!desktop&&!path)" data-pref="restore" @click="inspect('restore')"><Upload aria-hidden="true"/>从文件恢复</button>
          <button class="link" :disabled="busy||(!desktop&&!path)" data-pref="migration" @click="inspect('migration')"><Import aria-hidden="true"/>导入分拣包</button>
        </div>
      </div>
      <input v-if="!desktop" v-model.trim="path" :disabled="busy" aria-label="备份或分拣包路径" placeholder="输入本机 ZIP 或分拣包的完整路径">
      <div class="archive-table">
        <div class="archive-row archive-labels"><span>备份时间</span><span>包含范围</span><span>文件大小</span><span>操作</span></div>
        <p v-if="!saved.length&&!busy&&!error" class="archive-empty">还没有本机备份。创建后可以在这里核对和恢复。</p>
        <div v-for="b in saved" :key="b.path" class="archive-row">
          <span>{{date(b.created_at)}}</span>
          <div class="archive-file">
            <div class="archive-scope" :title="b.preservation?.material_error||b.label">{{b.preservation?.material_error?'保全归档 · 资料异常':b.preservation?.online_chapters?'保全归档 · '+b.preservation.online_chapters+' 章异常':b.preservation?'保全归档':(b.label||'原件范围待核对')}}</div>
            <small class="clip" :title="b.path">{{fileName(b.path)}}</small>
          </div>
          <span>{{size(b.bytes)}}</span>
          <button v-if="!b.preservation" class="link" :disabled="busy" @click="inspect('restore',b)">核对并恢复</button>
          <small v-else title="仅用于保留原始记录，不能直接恢复">仅供保全</small>
        </div>
      </div>
      <small>恢复前可先核对备份内容。迁入旧书架请选择分拣包，迁入的网络订阅默认暂停。</small>
    </div>
    <dialog ref="dialog" class="archive-window" :aria-label="active" @cancel.prevent="closePreview">
      <section v-if="preview" class="sheet">
        <header class="sheet-top">
          <h2>{{restoring?'确认恢复本地备份':'核对分拣包'}}</h2>
          <button class="compact" :disabled="busy" @click="closePreview" aria-label="关闭预览"><X/></button>
        </header>
        <div class="sheet-body">
          <div v-if="preview.preservation" class="archive-warning" role="alert">
            <strong>已保全，尚未切换书库</strong>
            <p>{{preview.preservation.message}}</p>
            <p class="muted archive-identity">{{preview.preservation.name}}</p>
          </div>
          <dl>
            <dt>{{restoring?'备份名称':'分拣包名称'}}</dt><dd class="archive-identity">{{fileName(preview.path)}}</dd>
            <dt>创建时间</dt><dd>{{date(preview.created_at)}}</dd>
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
              <dt>恢复位置</dt><dd>本机书库数据目录</dd>
            </template>
            <template v-else-if="preview.summary"><dt>迁入记录</dt><dd>{{preview.summary}}</dd></template>
          </dl>
          <p v-if="preview.comic_linked_chapters" class="archive-warning">有 {{preview.comic_linked_chapters}} 章漫画引用原位置，请另行保留原件。原件移动后需要重新定位。</p>
          <p v-if="preview.preservation">切换后网络来源将暂停，平台登录状态不随备份迁移。</p>
          <template v-else-if="restoring">
            <p>程序会先备份当前书库，并保留原有数据目录。恢复后，小说和漫画网络来源都会暂停，平台登录状态不随备份迁移。</p>
            <p class="archive-warning">确认后将切换到这份备份。备份创建后的阅读进度和编辑内容不会合并到恢复后的书库。</p>
          </template>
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
.data-panel{container-type:inline-size;font-size:14px;line-height:1.7}
.data-panel>p{overflow-wrap:anywhere}
.archive-tools,.archive-history{display:grid;gap:16px;min-width:0;grid-template-columns:minmax(0,1fr)}
.archive-current,.archive-create,.archive-title{
  display:flex;align-items:center;justify-content:space-between;gap:12px 22px
}
.archive-current>div,.archive-create>div{min-width:0}
.archive-tools h3,.archive-history h3{font-size:16px}
.archive-tools p{color:var(--ui-muted);max-width:42em}
.archive-current .archive-location{margin-top:4px;font-size:14px;user-select:all}
.archive-create{padding-bottom:6px}
.archive-create label{width:fit-content;margin-top:9px;cursor:pointer}
.archive-create small{display:block;margin:3px 0 0 26px}
.archive-create .primary{padding:10px 19px}
.archive-history{border-top:1px solid var(--ui-line);padding-top:24px;gap:14px}
.archive-title{flex-wrap:wrap}
.archive-title .row{gap:8px}
.archive-title h3{margin-right:4px}
.archive-table{min-width:0}
.archive-row{
  display:grid;grid-template-columns:162px minmax(0,1fr) 90px 88px;align-items:center;
  gap:14px;padding:15px 0;font-size:14px;font-variant-numeric:tabular-nums;
  border-bottom:1px solid var(--ui-line)
}
.archive-row>:last-child{justify-self:end}
.archive-labels{font-size:13px;color:var(--ui-muted);padding-block:6px 10px}
.archive-file{min-width:0}
.archive-scope,.archive-identity,.archive-location{overflow-wrap:anywhere;user-select:text}
.archive-file small{display:block;font-size:12px;margin-top:3px}
.archive-empty{padding:30px 0;text-align:center;color:var(--ui-muted);border-bottom:1px solid var(--ui-line)}
.archive-identity{font-weight:600}
.archive-location{font-size:13px;line-height:1.75;color:var(--ui-muted)}
.archive-location summary{width:fit-content;cursor:pointer;user-select:none}
.archive-location summary:hover{color:var(--ui-accent)}
.archive-window {margin:auto;padding:0;color:var(--ui-ink);background:transparent;width:min(560px,calc(100vw - 48px));max-height:none;overflow:visible;border:0;font:inherit}
.archive-window::backdrop {background:var(--folio-scrim)}
.archive-window .sheet {width:100%;max-height:calc(100dvh - 44px);border-radius:8px}
.archive-window .sheet>.sheet-top,.archive-window .sheet>.sheet-actions {padding:13px 22px}
.archive-window .sheet>.sheet-top h2 {font:600 20px/1.6 var(--ink-serif);padding:0}
.archive-window .sheet>.sheet-body {gap:14px;padding:18px 22px;overscroll-behavior:contain;font-size:14px;line-height:1.7}
.archive-window p,.archive-window dd {margin:0}
.archive-window dl {display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 20px;border:1px solid var(--ui-line);border-radius:4px;padding:12px 15px;margin:0;font-variant-numeric:tabular-nums}
.archive-window dt,.archive-window .muted {color:var(--ui-muted);font-size:13px}
.archive-window .archive-location p {margin-top:5px;user-select:text}
.archive-window .archive-warning {padding:2px 0 2px 12px;border-left:2px solid var(--folio-rust);color:var(--folio-rust)}
.archive-window .sheet-body>* {flex:none;overflow-wrap:anywhere}
.archive-window .archive-result {flex:none;max-height:22vh;overflow:auto;overflow-wrap:anywhere;font-size:14px;line-height:1.6;padding:10px 22px;background:var(--ui-surface);border-top:1px solid var(--ui-line)}
.archive-window .archive-result+.sheet-actions {border-top:0}
@container(max-width:700px){
  .archive-tools{gap:12px}
  .archive-create{padding-bottom:2px}
  .archive-history{gap:10px;padding-top:18px}
  .archive-current,.archive-create,.archive-title{gap:9px 14px}
  .archive-tools p{font-size:13px}
  .archive-create .primary{padding:8px 14px}
  .archive-row{grid-template-columns:138px minmax(0,1fr) 72px 78px;gap:10px;padding:10px 0;font-size:13px}
  .archive-row button,.archive-title button{font-size:13px}
}
@container(max-width:560px){
  .archive-labels{display:none}
  .archive-table{border-top:1px solid var(--ui-line)}
  .archive-row:not(.archive-labels){grid-template-columns:minmax(0,1fr) auto auto;gap:4px 12px;padding:11px 0}
  .archive-row .archive-file{grid-area:1/1/2/-1}
  .archive-row>span{color:var(--ui-muted)}
}
@container(max-width:440px){
  .archive-current,.archive-create{align-items:flex-start;flex-direction:column}
}
@media(max-height:650px){
  .archive-window .sheet>.sheet-body {padding-block:12px;gap:10px}
  .archive-window .sheet>.sheet-top,.archive-window .sheet>.sheet-actions {padding-block:10px}
  .archive-window dl{padding-block:10px;gap:4px 16px}
}
</style>
