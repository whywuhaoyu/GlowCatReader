<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {X, ChevronUp,ChevronDown, Scissors, Combine, FileArchive, FolderOpen} from 'lucide-vue-next'
import {api,native} from '../api'
import AppSelect from './AppSelect.vue'
import {cycleDialogFocus} from '../shelf_layout'

type Chapter={key:string;title:string;pages:number;duplicate:boolean;trash_id?:string;trash_title?:string;increment_target?:string;old_pages?:number;added_pages?:number;conflict?:boolean;skip?:boolean}
type Item={cover_key?:string;expanded?:boolean;title:string;author:string;chapters:Chapter[];category:string;group:string;target_id:string;root:string;selected:boolean}
const props=defineProps<{items:any[];categories:string[];groups:string[]}>()
const emit=defineEmits<{close:[];finish:[message:string];trash:[id:string]}>()
const busy=ref(''),error=ref(''),token=ref(''),warnings=ref<string[]>([]),rows=ref<Item[]>([]),mode=ref('link')
const selected=computed(()=>rows.value.filter(x=>x.selected))
const conflict=(row:Item,ch:Chapter)=>ch.conflict&&row.target_id===ch.increment_target
const include=(row:Item,ch:Chapter)=>!conflict(row,ch)||!ch.skip
const blocked=computed(()=>selected.value.some(row=>row.chapters.some(ch=>conflict(row,ch)&&!ch.skip))
  ||!selected.value.some(row=>row.chapters.some(ch=>include(row,ch))))
function activeCover(row:Item){
  if(row.target_id)return ''
  return row.chapters.find(ch=>!ch.duplicate&&ch.key===row.cover_key)?.key||row.chapters.find(ch=>!ch.duplicate)?.key||''
}
const storedAs=computed(()=>new Map(props.items.map(item=>[item.id,item.source==='copy'?'复制到资料库':'原位置引用'])))
const trashed=computed(()=>new Map(rows.value.flatMap(row=>row.chapters.filter(c=>c.trash_id).map(c=>[c.trash_id!,c.trash_title] as const))))
const targets=computed(()=>[{value:'',label:'新建作品'},...props.items.filter(i=>!i.trashed&&i.source!=='network').map(i=>({value:i.id,label:'补充到《'+i.title+'》'}))])
const directory=ref(''),remember=ref(false),saved=ref<string[]>([])
const sheet=ref<HTMLDialogElement>(),progress=ref<HTMLElement>(),pick=ref<HTMLButtonElement>()
const folderPick=ref<HTMLButtonElement>()
let pickedFolder=false
onMounted(async()=>{
  sheet.value?.showModal()
  try{saved.value=await api('/comics/import/directories')}catch(e:any){error.value=e.message}
})
onBeforeUnmount(()=>sheet.value?.close())
watch(busy,async value=>{
  await nextTick()
  if(value)progress.value?.focus()
  else ((pickedFolder?folderPick:pick).value||sheet.value?.querySelector<HTMLElement>('.cm-preview input:enabled'))?.focus()
})
async function forget(path:string){
  try{await api('/comics/import/forget',{path});saved.value=saved.value.filter(p=>p!==path)}
  catch(e:any){error.value=e.message}
}
const category=ref(''),group=ref(''),manual=ref('')
async function scan(paths?:string[],folder=false,cat='',grp='',rescan=''){
  if(busy.value)return
  pickedFolder=folder&&!paths&&!rescan
  error.value='';category.value=cat;group.value=grp
  try{
    if(!paths&&!rescan){
      busy.value='请选择漫画文件或目录…'
      paths=await native<string[]>('pick_comics',{folder})
    }
    if(!paths?.length&&!rescan)return
    busy.value='正在核对目录、章节和重复文件…'
    const data=await api(rescan?'/comics/import/rescan':'/comics/import/preview',rescan?{id:rescan}:{paths})
    directory.value=data.directory;remember.value=saved.value.includes(data.directory)
    token.value=data.token;warnings.value=data.warnings
    rows.value=data.items.map((item:any)=>({...item,selected:true,category:cat,group:grp}))
  }catch(e:any){error.value=e.message}finally{busy.value=''}
}
function split(i:number,j:number){
  const row=rows.value[i],chapters=row.chapters.splice(j)
  const other={...row,title:chapters[0].title,chapters,target_id:''}
  for(const group of [row,other])if(!group.chapters.some(ch=>ch.key===group.cover_key&&!ch.duplicate))group.cover_key=''
  rows.value.splice(i+1,0,other)
}
function merge(){
  const [first,...rest]=selected.value
  for(const row of rest)first.chapters.push(...row.chapters)
  rows.value=rows.value.filter(x=>!rest.includes(x))
}
function move(row:Item,i:number,direction:number){
  row.chapters.splice(i+direction,0,row.chapters.splice(i,1)[0])
}
async function confirm(){
  if(blocked.value||busy.value)return
  busy.value='正在保存漫画，请保留原文件…';error.value=''
  try{
    const items=selected.value.map(row=>({
      title:row.title,author:row.author,category:row.category,group:row.group,target_id:row.target_id,cover_key:activeCover(row),
      chapters:row.chapters.filter(ch=>include(row,ch)).map(({key,title})=>({key,title}))
    })).filter(row=>row.chapters.length)
    const result=await api('/comics/import/confirm',{token:token.value,mode:mode.value,remember:remember.value,items})
    const methods=Object.values(result.storage||{})
    const summary=[['local','原位置引用'],['copy','复制到资料库']].map(([mode,name])=>{
      const count=methods.filter(value=>value===mode).length
      return count?name+' '+count+' 部':''
    }).filter(Boolean)
    emit('finish',['已添加或更新 '+result.ids.length+' 部漫画',...summary,'跳过 '+result.skipped+' 个重复章节',result.warning].filter(Boolean).join('，'))
  }catch(e:any){error.value=e.message}finally{busy.value=''}
}
defineExpose({scan,busy,preset:(cat:string,grp:string)=>{category.value=cat;group.value=grp}})
</script>
<template>
<dialog ref="sheet" class="cm-dialog cm-import" :class="{'cm-pick-stage':!rows.length}" aria-modal="true" aria-label="导入漫画"
  @cancel.prevent="!busy&&emit('close')" @keydown.tab="busy?$event.preventDefault():cycleDialogFocus($event)">
  <header><h2>{{rows.length?'导入预览':'导入漫画'}}</h2><button class="icon" aria-label="关闭" :disabled="!!busy" @click="emit('close')"><X/></button></header>
  <div class="cm-dialog-body">
    <div v-if="busy" ref="progress" class="cm-message" role="status" tabindex="-1">{{busy}}</div>
    <div v-if="error" class="cm-error" role="alert">{{error}}</div>
    <template v-if="!rows.length&&!busy">
      <div class="cm-pick" role="group" aria-label="导入方式">
        <button ref="pick" autofocus aria-label="选择文件" aria-describedby="cm-file-hint" @click="scan(undefined,false,category,group)">
          <FileArchive/><strong>选择文件</strong><small id="cm-file-hint">ZIP / CBZ、RAR / CBR、7Z / CB7 或 PDF</small>
        </button>
        <button ref="folderPick" aria-label="选择文件夹" aria-describedby="cm-folder-hint" @click="scan(undefined,true,category,group)">
          <FolderOpen/><strong>选择文件夹</strong><small id="cm-folder-hint">选择图片目录，或包含多话的漫画文件夹</small>
        </button>
      </div>
      <p class="cm-pick-hint">先预览识别出的作品和话数，确认后再导入。</p>
      <form class="cm-actions cm-path" @submit.prevent="manual.trim()&&scan([manual.trim()],false,category,group)">
        <input v-model="manual" placeholder="本地路径或已连接的 NAS 共享路径" aria-label="漫画路径"/>
        <button :disabled="!manual.trim()">扫描目录或文件</button>
      </form>
      <h3 v-if="saved.length">常用漫画目录</h3>
      <div v-for="path in saved" :key="path" class="cm-actions cm-saved"><span :title="path">{{path}}</span>
        <button @click="scan([path],true,category,group)">重新扫描</button><button title="仅取消记住目录，不改动文件" @click="forget(path)">取消记住</button></div>
    </template>
    <fieldset v-if="rows.length" :disabled="!!busy" :inert="!!busy" class="cm-import-options">
      <label v-if="directory"><input v-model="remember" type="checkbox"/>记住此目录，之后可扫描新增漫画</label>
      <div v-for="[id,title] in trashed" :key="id" class="cm-message">《{{title}}》已在回收站。重复章节将跳过。
        <button :disabled="!!busy" @click="emit('trash',id)">前往回收站恢复</button>
      </div>
      <div class="cm-actions"><div v-if="rows.some(r=>!r.target_id)" class="books-segments"><button v-for="option in [{v:'link',t:'原位置引用'},{v:'copy',t:'复制到资料库'}]" :key="option.v" :class="{active:mode===option.v}" :aria-pressed="mode===option.v" @click="mode=option.v">{{option.t}}</button></div>
        <span class="cm-muted" v-if="rows.some(r=>!r.target_id)">新建作品 · {{mode==='link'?'原件保留在原目录，移动后可重新定位':'复制并校验原件，随资料库备份'}}</span>
        <span v-if="rows.some(r=>r.target_id)" class="cm-muted">补充章节沿用原作品的保存方式</span>
        <button class="cm-end" :disabled="selected.length<2" @click="merge"><Combine/>合并所选</button>
      </div>
      <datalist id="comic-categories"><option v-for="n in categories" :key="n" :value="n"/></datalist>
      <datalist id="comic-groups"><option v-for="n in groups" :key="n" :value="n"/></datalist>
      <article v-for="(row,i) in rows" :key="row.chapters[0].key" class="cm-preview" :class="{'cm-excluded':!row.selected}">
        <small class="cm-root" :title="row.root">{{row.root}}</small>
        <div class="cm-actions"><input type="checkbox" v-model="row.selected" :aria-label="'导入'+row.title"/><input v-model="row.title" :disabled="!!row.target_id" aria-label="漫画名称" placeholder="漫画名称"/><input v-model="row.author" :disabled="!!row.target_id" aria-label="作者" placeholder="作者"/><AppSelect v-model="row.target_id" :disabled="!!busy" :options="targets" label="合并目标" searchable/></div>
        <small v-if="row.target_id">补充章节 · {{storedAs.get(row.target_id)}} · 保留原作品资料和封面</small>
        <div v-else class="cm-actions"><input v-model.trim="row.category" list="comic-categories" placeholder="未分类" aria-label="分类"/><input v-model.trim="row.group" list="comic-groups" placeholder="未分组" aria-label="分组"/></div>
        <template v-for="ch in row.chapters" :key="ch.key">
          <label v-if="conflict(row,ch)" class="cm-error"><input type="checkbox" v-model="ch.skip"/>跳过《{{ch.title}}》的冲突。原页已替换、重排或无法核对，保留原话。</label>
          <small v-else-if="ch.added_pages&&row.target_id===ch.increment_target" class="cm-message">《{{ch.title}}》由 {{ch.old_pages}} 页补至 {{ch.pages}} 页，新增 {{ch.added_pages}} 页，保留原书签和进度。</small>
        </template>
        <small v-if="!row.target_id&&row.chapters.some(c=>c.duplicate)">重复话会跳过，默认使用首个实际导入章节的封面。</small>
        <ol v-if="!row.expanded&&rows.length<=4" class="cm-sample" aria-label="话数预览">
          <li v-for="(ch,j) in row.chapters.slice(0,4)" :key="ch.key">
            <small>{{String(j+1).padStart(2,'0')}}</small><span :title="ch.title">{{ch.title}}</span>
            <small v-if="ch.trash_id||ch.duplicate">{{ch.trash_id?'在回收站':'已存在'}}</small><small>{{ch.pages}} 页</small>
          </li>
          <li v-if="row.chapters.length>4"><small>另有 {{row.chapters.length-4}} 话</small></li>
        </ol>
        <details @toggle="row.expanded=($event.currentTarget as HTMLDetailsElement).open"><summary>{{row.chapters.length}} 话 · {{row.chapters.reduce((sum,ch)=>sum+ch.pages,0)}} 页 · {{row.chapters.filter(c=>c.duplicate).length}} 话重复　编辑章节顺序与拆分</summary>
        <template v-if="row.expanded"><div v-for="(ch,j) in row.chapters" :key="ch.key" class="cm-actions"><span>{{j+1}}</span><input v-model="ch.title" aria-label="章节名称"/><small>{{ch.pages}} 页 {{ch.trash_id?'已在回收站':ch.duplicate?'已存在':''}}</small>
          <button :disabled="!j" class="icon" title="上移" @click="move(row,j,-1)"><ChevronUp/></button><button class="icon" :disabled="j===row.chapters.length-1" title="下移" @click="move(row,j,1)"><ChevronDown/></button><button :disabled="!j" @click="split(i,j)"><Scissors/>从此拆分</button>
          <button v-if="!row.target_id" :disabled="ch.duplicate" :aria-pressed="activeCover(row)===ch.key" @click="row.cover_key=ch.key">{{activeCover(row)===ch.key?'当前封面':'设为封面'}}</button>
        </div></template></details>
      </article>
    </fieldset>
    <div v-for="w in warnings" class="cm-error">{{w}}</div>
  </div>
  <footer><span v-if="rows.length">已选择 {{selected.length}} / {{rows.length}} 部</span><button class="cm-end" :disabled="!!busy" @click="emit('close')">取消</button><button v-if="rows.length" class="primary" :disabled="!!busy||blocked" @click="confirm">确认导入</button></footer>
</dialog>
</template>
<style scoped>
.cm-pick-stage{width:min(660px,92%)}
.cm-pick{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.cm-dialog .cm-pick button{
  display:grid;grid-template-columns:auto minmax(0,1fr);align-content:start;align-items:center;justify-items:start;
  white-space:normal;text-align:left;gap:8px 10px;padding:16px;border-radius:5px;border:1px solid var(--ui-line);
  background:transparent;min-width:0;line-height:1.55
}
.cm-dialog .cm-pick button:hover,.cm-dialog .cm-pick button:focus-visible{background:var(--folio-paper);border-color:var(--ui-accent)}
.cm-pick button svg{height:19px;width:19px;color:var(--ui-accent)}
.cm-pick strong{font:600 17px/1.5 var(--ink-serif)}
.cm-pick small{grid-column:1/-1;font-size:13px;line-height:1.75;color:var(--ui-muted)}
.cm-pick-hint{font-size:13px;color:var(--ui-muted)}
.cm-path{padding-top:16px;border-top:1px solid var(--ui-line)}
.cm-saved span{flex:1;min-width:110px;overflow-wrap:anywhere;user-select:text}
.cm-root{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;user-select:text}
.cm-excluded{background:var(--ui-surface)}
.cm-sample{list-style:none;margin:0;padding:0;font-size:14px;font-variant-numeric:tabular-nums}
.cm-sample li{display:flex;align-items:center;gap:13px;min-height:35px;border-bottom:1px solid var(--ui-line)}
.cm-sample li span{min-width:0;flex:1;text-overflow:ellipsis;white-space:nowrap;overflow:hidden}
.cm-preview summary{font-size:13px;color:var(--ui-accent)}
.cm-preview summary:hover{text-decoration:underline;text-underline-offset:4px}
@media(max-width:600px){.cm-pick{grid-template-columns:minmax(0,1fr);gap:9px}}
.cm-import-options{display:grid;gap:14px;grid-template-columns:minmax(0,1fr);min-width:0;border:0;margin:0;padding:0}
</style>
