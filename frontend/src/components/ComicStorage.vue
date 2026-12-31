<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {canShow,inPrivate,privacyVersion,type Rating} from '../privacy'
import {Archive, FolderSearch, RefreshCw, Trash2} from 'lucide-vue-next'
import {api,native} from '../api'
type Missing={id:string;comic_id:string;path:string;source_id?:string;rating?:Rating}
type Usage={linked:number;linked_bytes:number|null;missing:Missing[];copies:number;downloads:number;cache:number;covers:number}
type Entry={id:string;titles:string[];path:string;size:number;count:number;reason:string;archive:boolean;pending_removal?:boolean}
type Series={id:string;source_id?:string;rating?:Rating;title:string;size:number;entries:Entry[]}
type Removal={token:string;phase:number;title:string;chapters:[string,string][];files:{path:string;size:number;purpose:string}[]}
const emit=defineEmits<{refresh:[]}>()
const host=ref<HTMLElement>(),summary=ref<Usage>(),allGroups=ref<Series[]>([]),preview=ref<Removal>()
const acknowledged=ref(false),linked=ref(false),busy=ref(false),message=ref(''),error=ref(''),downloadPath=ref('')
const groups=computed(()=>allGroups.value.filter(row=>canShow(row,'comic',inPrivate.value?'private':'library')))
const missing=computed(()=>(summary.value?.missing||[]).filter(row=>row.id&&canShow(row,'comic',inPrivate.value?'private':'library')))
let active=false,scope=0
watch([privacyVersion,inPrivate],()=>{
  scope++
  preview.value=undefined;acknowledged.value=false;message.value='';error.value=''
  summary.value=undefined;allGroups.value=[]
  if(active&&!busy.value)void run(load)
},{flush:'sync'})
let observer:IntersectionObserver|undefined
function size(n:number){
  const i=n>0?Math.min(4,Math.floor(Math.log(n)/Math.log(1024))):0
  return (n/1024**i).toFixed(i?1:0)+' '+['B','KB','MB','GB','TB'][i]
}
async function load(){
  const current=scope
  const [usage,details,dir]=await Promise.all([api('/comics/storage'+(inPrivate.value?'?private=true':'')),api('/comics/storage/offline'),api('/comics/downloads/location')])
  if(!active||current!==scope)return
  summary.value=usage;allGroups.value=details.items;downloadPath.value=dir.path
}
async function run(work:()=>Promise<void>){
  if(busy.value)return
  const current=scope
  busy.value=true;error.value='';message.value=''
  try{await work()}catch(e){preview.value=undefined;error.value=e instanceof Error?e.message:'操作未完成，请刷新重试'}
  finally{
    busy.value=false
    if(active&&current!==scope)void run(load)
  }
}
function relink(){
  void run(async()=>{
    const paths=await native<string[]>('pick_comics',{folder:true})
    if(!paths.length)return
    const result=await api('/comics/import/relink',{paths,id:''})
    message.value='已重新定位 '+result.updated+' 话，仍有 '+result.missing+' 话缺失'
    emit('refresh');await load()
  })
}
function backup(){
  void run(async()=>{
    const result=await api('/comics/export',{linked:linked.value})
    message.value=(result.label||'原件范围待核对')+'。备份已校验并保存到 '+result.path
  })
}
function clearCache(){
  void run(async()=>{
    await api('/comics/cache/clear',{})
    message.value='已释放阅读和封面缓存，漫画文件已保留'
    await load()
  })
}
function inspect(chapter?:string){
  void run(async()=>{
    acknowledged.value=false
    const current=scope
    const next=await api('/comics/storage/remove-preview',chapter?{chapter_id:chapter}:{token:preview.value?.token})
    if(!active||current!==scope)return
    preview.value=next
    host.value?.scrollIntoView({block:'nearest'})
  })
}
function remove(){
  if(preview.value?.phase!==2||!acknowledged.value)return
  void run(async()=>{
    const result=await api('/comics/storage/remove',{token:preview.value?.token})
    preview.value=undefined
    message.value='已移除 '+result.removed+' 个离线文件。'+(result.remaining?'仍有 '+result.remaining+' 个文件未移除。解除占用后，请重新核对剩余文件并完成两次确认。':'阅读记录和书签已保留。')
    emit('refresh');await load()
  })
}
onMounted(()=>{
  observer=new IntersectionObserver(entries=>{
    if(entries.some(e=>e.isIntersecting)){observer?.disconnect();active=true;void run(load)}
  })
  if(host.value)observer.observe(host.value)
})
onBeforeUnmount(()=>{active=false;observer?.disconnect()})
</script>

<template>
  <div ref="host" class="comic-storage" :aria-busy="busy">
    <template v-if="preview">
      <strong>{{preview.phase===1?'第一次确认 · 核对下载文件':'第二次确认 · 移除离线下载'}}</strong>
      <p>《{{preview.title}}》 · {{preview.chapters.map(c=>c[1]).join('、')}}</p>
      <p>将从磁盘移除以下 {{preview.files.length}} 个文件，合计 {{size(preview.files.reduce((n,file)=>n+file.size,0))}}。移除后需重新下载才能离线阅读。保留漫画资料、阅读记录和书签。</p>
      <div class="cs-scroll" tabindex="0">
        <div v-for="file in preview.files" :key="file.path" class="cs-entry">
          <strong>{{file.purpose}} · {{file.size.toLocaleString()}} 字节</strong><code>{{file.path}}</code>
        </div>
      </div>
      <label v-if="preview.phase===2"><input type="checkbox" v-model="acknowledged"/>已核对文件路径和用途，确认不再保留这些下载</label>
      <div class="cs-actions">
        <button :disabled="busy" @click="preview=undefined">取消，保留文件</button>
        <button v-if="preview.phase===1" key="review" :disabled="busy" @click="inspect()">确认范围，继续核对</button>
        <button v-else key="remove" class="cs-remove" :disabled="busy||!acknowledged" @click="remove">再次确认，移除这些文件</button>
      </div>
    </template>
    <template v-else>
      <div class="cs-actions">
        <strong>本机存储用量</strong>
        <button :disabled="busy" @click="run(load)"><RefreshCw/>刷新</button>
      </div>
      <template v-if="summary">
        <div class="cs-metrics">
          <span>原位置引用<strong>{{summary.linked}} 个</strong></span>
          <span>复制入库<strong>{{size(summary.copies)}}</strong></span>
          <span>网络下载<strong>{{size(summary.downloads)}}</strong></span>
          <span>阅读缓存<strong>{{size(summary.cache)}}</strong></span>
          <span>封面缓存<strong>{{size(summary.covers)}}</strong></span>
        </div>
        <details v-if="missing.length"><summary>有 {{missing.length}} 个原位置需要修复或重新确认</summary>
          <div class="cs-scroll"><code v-for="row in missing" :key="row.path">{{row.path}}</code></div>
        </details>
        <div class="cs-actions">
          <button :disabled="busy" @click="relink"><FolderSearch/>批量修复目录</button>
          <button :disabled="busy" @click="clearCache">清空内存缓存</button>
        </div>
        <strong class="cs-section">离线漫画 · {{groups.length}} 部</strong>
        <code>{{downloadPath}}</code>
        <div v-if="groups.length" class="cs-scroll">
          <details v-for="series in groups" :key="series.id">
            <summary>{{series.title}} · {{size(series.size)}}</summary>
            <div v-for="item in series.entries" :key="item.id" class="cs-entry">
              <strong>{{item.titles.join('、')}}</strong>
              <div>{{item.archive?'整包共用':item.count+' 页'}} · {{size(item.size)}}</div>
              <code>{{item.path}}</code>
              <small v-if="item.reason">{{item.reason}}</small>
              <button v-else :disabled="busy" @click="inspect(item.id)"><Trash2/>{{item.pending_removal?'重新核对剩余文件':item.archive?'移除整包下载':'移除此话下载'}}</button>
            </div>
          </details>
        </div>
        <strong class="cs-section">本地备份</strong>
        <p>保存书库、阅读记录、复制入库的文件和已下载的漫画。{{summary.linked&&!linked?'引用原位置的漫画只保存位置，原件请另存。':''}}</p>
        <label v-if="summary.linked"><input type="checkbox" v-model="linked" :disabled="busy"/>同时打包原位置引用的漫画原件（{{summary.linked_bytes===null?'部分原件待确认，大小未知':size(summary.linked_bytes)}}）</label>
        <button class="cs-export" :disabled="busy" @click="backup"><Archive/>创建备份</button>
      </template>
    </template>
    <div v-if="busy" role="status">正在处理，请稍候…</div>
    <div v-if="message" class="cs-message" role="status">{{message}}</div>
    <div v-if="error" role="alert">{{error}}</div>
  </div>
</template>

<style scoped>
.comic-storage{display:flex;flex-direction:column;gap:12px;font-size:calc(13px * var(--font-scale,1));line-height:1.6;min-width:0;max-width:100%;overflow-wrap:anywhere;color:var(--ui-ink)}
.comic-storage p,.comic-storage code,.comic-storage small{display:block;font:inherit;color:var(--ui-muted);margin:0;white-space:normal;overflow-wrap:anywhere;user-select:text}
.comic-storage code{font-size:12px}
.comic-storage label,.cs-actions{display:flex;flex-direction:row;gap:8px;align-items:center;flex-wrap:wrap}
.cs-actions>strong{margin-right:auto}
.cs-actions>strong,.cs-section{font:600 17px/1.5 var(--ink-serif)}
.cs-section{border-top:1px solid var(--ui-line);padding-top:16px;margin-top:6px}
.comic-storage label input[type=checkbox]{appearance:auto;width:15px;height:15px;accent-color:var(--ui-ink);margin:0;padding:0}
.comic-storage button{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:auto;width:fit-content;min-height:32px;padding:6px 10px;color:var(--ui-ink);background:var(--ui-control);border:1px solid var(--ui-line);border-radius:4px;font:inherit;cursor:pointer;white-space:normal}
.comic-storage button:hover:not(:disabled){background:var(--ui-hover)}
.comic-storage button:disabled{color:var(--ui-muted);cursor:not-allowed}
.comic-storage button svg{width:15px;height:15px}
.cs-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(115px,1fr));gap:13px 0;padding-block:4px}
.cs-metrics span{padding:2px 15px;border-left:1px solid var(--ui-line);color:var(--ui-muted);font-size:13px}
.cs-metrics span:first-child{padding-left:0;border:0}
.cs-metrics strong{display:block;color:var(--ui-ink);font-weight:600;font-size:16px;font-variant-numeric:tabular-nums}
.cs-scroll{max-height:min(36vh,310px);min-height:52px;overflow:auto;overscroll-behavior:contain;padding:0 8px;border:1px solid var(--ui-line);border-radius:6px}
.cs-entry{display:flex;flex-direction:column;gap:5px;padding:9px 6px;border-top:1px solid var(--ui-line)}
.comic-storage summary{cursor:pointer;padding:7px 2px}
.comic-storage button.cs-remove,.comic-storage [role=alert]{color:var(--danger)}
.comic-storage button.cs-export{background:var(--ui-accent);color:var(--ui-on-accent)}
.comic-storage button.cs-export:hover:not(:disabled){background:color-mix(in srgb,var(--ui-accent) 90%,var(--ui-ink));color:var(--ui-on-accent)}
.cs-message{user-select:text}
</style>
