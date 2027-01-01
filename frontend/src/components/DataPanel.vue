<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {cycleDialogFocus} from '../shelf_layout'
import {Archive,FolderOpen,Import,RefreshCw,Upload,X,Database,FileCheck2,TriangleAlert,ChevronDown,CheckCircle2} from 'lucide-vue-next'
import {api,ApiError,native,pickFile} from '../api'

const props=defineProps<{generation:string;root:string;flush:()=>Promise<void>}>()
const emit=defineEmits<{restored:[message:string,verifySwitch?:boolean]}>()
type FileItem={name:string;bytes:number;path:string;created_at?:string;label?:string;skipped_assets?:string[];preservation?:{restorable:false;online_chapters?:number;material_error?:string}}
type Action='restore'|'migration'
type Report={fingerprint:string;created_at:string;files:number;bytes:number;summary?:string;existing?:boolean;comic_download_files?:number;comic_download_pages?:number;comic_archive_files?:number;comic_partial_pages?:number;comic_missing_pages?:number;comic_linked_chapters?:number;comic_copied_chapters?:number}
type Preservation={code:string;confirmation:string;name:string;message:string}
type Preview=Report&{kind:Action;path:string;archiveBytes?:number;preservation?:Preservation}
const saved=ref<FileItem[]>([]),message=ref(''),error=ref(''),path=ref(''),preview=ref<Preview>()
const task=ref(''),busy=computed(()=>!!task.value)
const listFailed=ref(false),received=ref(false),lastSaved=ref('')
const loadedAt=(row:FileItem)=>Date.parse(row.created_at||'')||0
const history=computed(()=>[...saved.value].sort((a,b)=>loadedAt(b)-loadedAt(a)))
const count=computed(()=>saved.value.filter(item=>!item.preservation).length)
const shortRoot=computed(()=>{
  if(props.root.startsWith('\\\\'))return props.root
  const fields=props.root.split(/[\\/]/).filter(Boolean)
  return fields.length>3?fields[0]+' / … / '+fields.slice(-2).join(' / '):props.root
})
const dialog=ref<HTMLDialogElement>(),cancel=ref<HTMLButtonElement>()
const restoring=computed(()=>preview.value?.kind==='restore')
const active=computed(()=>restoring.value?'恢复备份':'导入分拣包')
const linked=ref(false),skipped=ref<string[]>([])
const desktop=!!window.__TAURI__
const size=(n:number)=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?Math.ceil(n/1024)+' KB':n+' B'
const date=(s?:string)=>s&&Number.isFinite(Date.parse(s))
  ?new Date(s).toLocaleString('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).replaceAll('/','-'):'无时间记录'
const fileName=(file:string)=>file.split(/[\\/]/).pop()||file
const checkingFile=ref('')
let trigger:HTMLElement|undefined
function clearReceipt(){
  message.value=''
  skipped.value=[]
  lastSaved.value=''
}
async function work(label:string,action:()=>Promise<void>){
  if(busy.value)return
  const control=document.activeElement
  task.value=label
  error.value=''
  checkingFile.value=''
  if(action===backup)clearReceipt()
  try{await action()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{
    task.value=''
    await nextTick()
    if(control instanceof HTMLElement&&control.isConnected&&document.activeElement===document.body)control.focus({preventScroll:true})
  }
}
async function refresh(){
  try{
    saved.value=await api<FileItem[]>('/backups')
    listFailed.value=false
    received.value=true
  }catch{
    // 导出已完成后，列表刷新可能单独失败。保留校验通过的结果，避免重复创建。
    listFailed.value=true
  }
}
async function backup(){
  await props.flush()
  let result:FileItem
  try{result=await api<FileItem>('/comics/export',{linked:linked.value})}
  catch(e){
    if(e instanceof ApiError&&!e.responseComplete){
      await refresh()
      throw new Error('未能确认备份是否生成。请先刷新并核对备份时间，再决定是否重新创建。')
    }
    throw e
  }
  lastSaved.value=result.path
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
    // 取消系统选取时保留刚刚的创建结果。开始核对文件后，反馈只说明这一次操作。
    clearReceipt()
    checkingFile.value=row?.path||''
    const report=await api<Report>('/'+kind+'/preview',{path:selected,...(kind==='migration'?{generation:props.generation}:{})})
    // 提交使用已核对的路径、操作类型和指纹，表单中的其他输入不参与恢复。
    preview.value={...report,kind,path:selected,archiveBytes:row?.bytes}
  })
  await nextTick()
  if(preview.value&&dialog.value){
    dialog.value.showModal()
    cancel.value?.focus({preventScroll:true})
  }else if(trigger?.isConnected){
    trigger.focus({preventScroll:true})
    if(error.value&&row)trigger.closest('.archive-row')?.scrollIntoView({block:'nearest'})
  }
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
    emit('restored',result.message||'操作已完成。',kind==='restore')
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
  <section class="ui data-panel">
    <div class="archive-current">
      <Database class="library-symbol" aria-hidden="true"/>
      <div>
        <h2 data-pref="library-location">当前书库</h2>
        <details class="root-details archive-location" v-if="root!==shortRoot">
          <summary :title="root"><span>{{shortRoot}}</span><ChevronDown aria-hidden="true"/><span>完整路径</span></summary>
          <p>{{root}}</p>
        </details>
        <p v-else class="archive-location">{{root}}</p>
      </div>
      <button v-if="desktop" data-pref="open-library" :disabled="busy" @click="work('正在打开数据目录',()=>native('open_data'))"><FolderOpen aria-hidden="true"/>打开数据目录</button>
    </div>
    <div class="archive-tools">
      <section class="archive-create">
        <h2>创建书库备份</h2>
        <p>保存图书、阅读进度、笔记、手稿、入库漫画和离线页面。平台登录状态和模型密钥不会导出。</p>
        <label class="attach-choice">
          同时备份引用漫画的原文件
          <input type="checkbox" role="switch" data-pref="linked-originals" v-model="linked" :disabled="busy" aria-describedby="originals-note">
        </label>
        <small id="originals-note">{{linked?'会把这些原件一并复制到备份中，文件可能较大。':'只记录引用漫画的路径。换机前请另存原件。'}}</small>
        <div class="tool-action">
          <button data-pref="backup" class="primary" :disabled="busy" @click="work('正在创建备份',backup)"><Archive aria-hidden="true"/>{{task==='正在创建备份'?'正在创建…':'创建备份'}}</button>
        </div>
      </section>
      <section class="archive-receive">
        <h2>恢复或迁入</h2>
        <p>两种操作都会先核对文件。确认前不会写入书库。</p>
        <input v-if="!desktop" v-model.trim="path" :disabled="busy" aria-label="备份或分拣包路径" placeholder="本机 ZIP 或分拣包的完整路径">
        <dl>
          <dt>备份文件</dt><dd>切换整份书库，备份后的进度和修改不会合并。</dd>
          <dt>分拣包</dt><dd>只迁入核对过的记录和附件，网络订阅默认暂停。</dd>
        </dl>
        <div class="tool-action">
          <button :disabled="busy||(!desktop&&!path)" data-pref="restore" @click="inspect('restore')"><Upload aria-hidden="true"/>从文件恢复</button>
          <button :disabled="busy||(!desktop&&!path)" data-pref="migration" @click="inspect('migration')"><Import aria-hidden="true"/>导入分拣包</button>
        </div>
      </section>
    </div>
    <div v-if="!checkingFile&&!preview&&(busy||error)||message||skipped.length" class="archive-feedback">
      <p v-if="busy&&!preview" role="status">{{task}}，请保持窗口打开。</p>
      <p v-if="message" class="receipt" role="status"><CheckCircle2 aria-hidden="true"/>{{message}}</p>
      <details v-if="skipped.length" class="archive-location">
        <summary>有 {{skipped.length}} 个未被引用的附件未打包，原文件保留在本机</summary>
        <div v-for="file in skipped" :key="file">{{file}}</div>
      </details>
      <p v-if="error&&!preview" role="alert" class="error-text">{{error}}</p>
    </div>
    <section class="archive-history">
      <header class="archive-title">
        <h2>历史备份与恢复</h2>
        <small v-if="received">{{listFailed?'上次读取 ':''}}{{count}} 份备份{{saved.length>count?' · '+(saved.length-count)+' 份保全归档':''}}</small>
        <button :disabled="busy" aria-label="刷新备份" @click="work('正在读取备份记录',refresh)"><RefreshCw aria-hidden="true"/>刷新</button>
      </header>
      <p v-if="listFailed" role="alert" class="error-text">{{lastSaved?'备份已生成，未能刷新列表。请使用「刷新」核对，无需重复创建。':'未能读取最新备份记录。请稍后刷新。'}}</p>
      <div class="archive-table">
        <div v-if="saved.length" class="archive-row archive-labels"><span>备份时间</span><span>包含范围</span><span>文件大小</span><span>操作</span></div>
        <div v-if="received&&!saved.length&&!listFailed" class="archive-empty">
          <Archive aria-hidden="true"/><strong>还没有本机备份</strong>
          <p>第一份备份会保存在书库的 backups 文件夹。换机前，记得把备份复制到另一台设备。</p>
        </div>
        <div v-for="(b,index) in history" :key="b.path" class="archive-row" :class="{fresh:lastSaved===b.path}">
          <span :id="'archive-date-'+index">{{date(b.created_at)}}</span>
          <div class="archive-file">
            <div class="archive-scope">
              {{b.preservation?.material_error?'保全归档 · 资料异常':b.preservation?.online_chapters?'保全归档 · '+b.preservation.online_chapters+' 章异常':b.preservation?'保全归档':(b.label||'未读取到完整清单，请先核对文件')}}
            </div>
            <small :title="b.path" :id="'archive-name-'+index" class="archive-name"><span>{{fileName(b.path).slice(0,-12)}}</span><span>{{fileName(b.path).slice(-12)}}</span></small>
            <p v-if="error&&!preview&&checkingFile===b.path" :id="'archive-error-'+index" role="alert" class="error-text">{{error}}</p>
          </div>
          <span>{{size(b.bytes)}}</span>
          <button v-if="!b.preservation" :aria-describedby="'archive-date-'+index+' archive-name-'+index+(error&&!preview&&checkingFile===b.path?' archive-error-'+index:'')"
            :disabled="busy" @click="inspect('restore',b)">{{busy&&!preview&&checkingFile===b.path?'核对中…':'核对并恢复'}}</button>
          <small v-else title="仅用于保留原始记录，不能直接恢复">仅供保全</small>
        </div>
      </div>
      <small v-if="saved.length>count">保全归档留存了异常时的原始记录，无法直接恢复。</small>
    </section>
    <dialog ref="dialog" class="archive-window" :aria-label="active" @cancel.prevent="closePreview" @keydown.tab="cycleDialogFocus">
      <section v-if="preview" class="sheet">
        <header class="sheet-top">
          <h2><FileCheck2 aria-hidden="true"/>{{restoring?'确认恢复本地备份':'核对分拣包'}}</h2>
          <button class="compact" :disabled="busy" @click="closePreview" aria-label="关闭预览"><X aria-hidden="true"/></button>
        </header>
        <div class="sheet-body">
          <div v-if="preview.preservation" class="archive-warning" role="alert">
            <strong>已保全，尚未切换书库</strong>
            <p>{{preview.preservation.message}}</p>
            <p class="muted archive-identity">{{preview.preservation.name}}</p>
          </div>
          <div v-if="restoring&&!preview.preservation" class="archive-warning">
            <TriangleAlert aria-hidden="true"/><span>恢复会切换整份书库。备份后的阅读进度和编辑内容不会合并。</span>
          </div>
          <dl>
            <dt>{{restoring?'备份名称':'分拣包名称'}}</dt><dd class="archive-identity archive-name" :title="fileName(preview.path)"><span>{{fileName(preview.path).slice(0,-12)}}</span><span>{{fileName(preview.path).slice(-12)}}</span></dd>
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
            <p>先备份当前书库，保留原有数据目录。恢复后，小说和漫画网络来源都会暂停，平台登录状态不随备份迁移。</p>
          </template>
          <p v-else-if="preview.existing">这份分拣包已经导入，未重复写入。</p>
          <p v-else>只迁入上方列出的记录。迁入的网络订阅默认暂停。</p>
          <details class="archive-location">
            <summary>查看完整路径与校验值</summary>
            <p>文件　{{preview.path}}</p><p>当前书库　{{root}}</p><p>SHA-256　{{preview.fingerprint}}</p>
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
.data-panel{container-type:inline-size;display:grid;gap:var(--pref-space);grid-template-columns:minmax(0,1fr);font:400 var(--desk-size)/1.65 var(--font-ui)}
.data-panel :is(h2,p,dl,dd){margin:0}
.data-panel .archive-current h2,.data-panel .archive-tools h2,.archive-history h2{font:600 var(--desk-subtitle)/1.45 var(--ink-serif);letter-spacing:.02em}
.data-panel .archive-tools p,.archive-tools dd,.archive-current .archive-location,.data-panel small,.archive-empty p{color:var(--ui-muted);text-wrap:pretty}
.data-panel small,.archive-current .archive-location,.archive-empty p{font-size:var(--desk-small);line-height:1.7}
.archive-current{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:16px}
.archive-current .library-symbol{width:38px;height:38px;stroke-width:1.3;color:var(--ui-accent)}
.archive-current button,.archive-title button,.archive-row button{white-space:nowrap}
.archive-current .archive-location{margin-top:2px;user-select:all}
.archive-location,.archive-scope,.archive-identity,.archive-feedback{overflow-wrap:anywhere;user-select:text}
.archive-location summary{width:fit-content;min-height:32px;align-content:center;cursor:pointer;user-select:none}
.root-details summary{display:flex;align-items:center;gap:4px 6px;flex-wrap:wrap;list-style:none}
.root-details svg{width:15px;height:15px}
.root-details[open] svg{transform:rotate(180deg)}
.root-details summary span:last-child,.archive-location summary:hover{color:var(--ui-accent)}
.root-details p{margin-top:6px}
.archive-tools{
  display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:clamp(22px,4cqi,44px);
  padding-block:var(--pref-space);border-block:1px solid var(--ui-line)
}
.archive-tools>section{display:flex;flex-direction:column;align-items:stretch;gap:10px;min-width:0}
.archive-receive{border-left:1px solid var(--ui-line);padding-left:clamp(22px,4cqi,44px)}
.archive-tools dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:8px 18px}
.archive-tools dt,.archive-create .attach-choice{font-weight:600}
.data-panel .archive-create .attach-choice{display:flex;align-items:center;flex-direction:row;justify-content:space-between;gap:10px;min-height:36px;margin:0;cursor:pointer}
.attach-choice input{flex:none;margin:0}
.attach-choice+small{margin-top:-8px}
.tool-action{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding-top:6px;margin-top:auto}
.data-panel .tool-action button{min-height:40px;white-space:nowrap}
.archive-feedback{display:grid;gap:8px}
.archive-feedback:has([role=alert]){position:sticky;top:0;padding:12px 0;z-index:2;background:var(--ui-page)}
.archive-feedback .receipt{color:var(--ui-accent);display:flex;align-items:center;gap:8px}
.archive-feedback .receipt svg,.sheet-top h2 svg,.archive-warning svg{flex:none;width:18px;height:18px}
.archive-history{display:grid;gap:12px;min-width:0;grid-template-columns:minmax(0,1fr)}
.archive-title{display:flex;align-items:center;flex-wrap:wrap;gap:8px 14px}
.archive-title button{margin-left:auto}
.archive-table,.archive-file{min-width:0}
.archive-row{
  display:grid;grid-template-columns:12em minmax(0,1fr) 6.5em 7.8em;align-items:center;
  gap:16px;padding:14px 0;font-variant-numeric:tabular-nums;border-bottom:1px solid var(--ui-line)
}
.archive-row>:last-child{justify-self:end}
.archive-row.fresh .archive-scope{color:var(--ui-accent);font-weight:600}
.archive-row>span{white-space:nowrap}
.archive-labels{font-size:var(--desk-size);color:var(--ui-muted);padding-block:6px 10px}
.archive-file small{margin-top:3px}
.archive-file .error-text{margin-top:6px;overflow-wrap:anywhere}
.archive-name{display:flex;min-width:0;white-space:nowrap;user-select:all}
.archive-name>span{white-space:nowrap}
.archive-name span:first-child{min-width:0;overflow:hidden;text-overflow:ellipsis}
.archive-name span:last-child{flex:none}
.archive-empty{display:grid;justify-items:center;gap:6px;padding:22px 16px 26px;text-align:center;border-block:1px solid var(--ui-line)}
.data-panel .archive-empty svg{width:28px;height:28px;stroke-width:1.4;color:var(--ui-accent);margin-bottom:4px}
.archive-identity{font-weight:500}
.archive-window {margin:auto;padding:0;color:var(--ui-ink);background:transparent;width:min(560px,calc(100vw - 48px));max-height:none;overflow:visible;border:0;font:inherit}
.archive-window::backdrop {background:var(--folio-scrim)}
.archive-window .sheet {width:100%;max-height:calc(100dvh - 44px);border-radius:8px}
.archive-window .sheet>.sheet-top,.archive-window .sheet>.sheet-actions {padding:13px 22px}
.archive-window .sheet>.sheet-top h2 {display:flex;align-items:center;gap:10px;font:600 var(--desk-subtitle)/1.6 var(--ink-serif);padding:0}
.archive-window .sheet>.sheet-body {gap:14px;padding:18px 22px;overscroll-behavior:contain;font-size:var(--desk-size);line-height:1.7}
.archive-window p,.archive-window dd {margin:0}
.archive-window dl {display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 20px;border:1px solid var(--ui-line);border-radius:4px;padding:12px 15px;margin:0;font-variant-numeric:tabular-nums}
.archive-window dt,.archive-window .muted {color:var(--ui-muted);font-size:var(--desk-small)}
.archive-window .archive-location p {margin-top:5px;user-select:text}
.archive-window .archive-warning {padding:2px 0 2px 12px;border-left:2px solid var(--folio-rust);color:var(--folio-rust)}
.archive-window .sheet-body>* {flex:none;overflow-wrap:anywhere}
.archive-window .archive-result {flex:none;max-height:22vh;overflow:auto;overflow-wrap:anywhere;font-size:var(--desk-size);line-height:1.6;padding:10px 22px;background:var(--ui-surface);border-top:1px solid var(--ui-line)}
.archive-window .archive-result+.sheet-actions {border-top:0}
.archive-window .sheet-actions button[autofocus]:focus{outline:2px solid var(--ui-focus);outline-offset:2px}
.archive-window .archive-warning:has(svg){display:flex;gap:10px;align-items:flex-start;padding:10px 12px;background:color-mix(in srgb,var(--folio-rust) 6%,var(--ui-control))}
.archive-warning svg{margin-top:3px}
.archive-window dd{text-wrap:pretty}
@container(max-width:53em){
  .archive-tools{grid-template-columns:minmax(0,1fr);gap:var(--pref-space)}
  .archive-receive{border:0;border-top:1px solid var(--ui-line);padding:var(--pref-space) 0 0}
  .archive-tools>section{gap:7px}
  .archive-row{grid-template-columns:11em minmax(0,1fr) 6em 7.6em;gap:10px}
}
@container(max-width:44em){
  .archive-labels{display:none}
  .archive-table{border-top:1px solid var(--ui-line)}
  .archive-empty{border-top:0}
  .archive-row:not(.archive-labels){grid-template-columns:minmax(0,1fr) auto auto;gap:5px 16px;padding:12px 0}
  .archive-row .archive-file{grid-area:1/1/2/-1}
  .archive-row>span{color:var(--ui-muted)}
}
@container(max-width:30em){
  .archive-current{grid-template-columns:minmax(0,1fr)}
  .archive-current .library-symbol{display:none}
  .archive-current button{justify-self:start}
  .archive-row:not(.archive-labels){grid-template-columns:minmax(0,1fr) auto}
  .archive-row>:last-child{grid-column:2;grid-row:2/4}
}
@media(max-height:650px){
  .archive-window .sheet>.sheet-body {padding-block:12px;gap:10px;font-size:var(--desk-small)}
  .archive-window .sheet>.sheet-top,.archive-window .sheet>.sheet-actions {padding-block:10px}
  .archive-window dl{padding-block:10px;gap:4px 16px}
  .archive-window .archive-warning:has(svg){padding:6px 9px}
}
</style>
