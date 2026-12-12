<script setup lang="ts">
import {computed,onUnmounted,ref} from 'vue'
import {X} from 'lucide-vue-next'
import {api,native} from '../api'
import {droppedBookPaths} from '../book_drop'
import type {Book,BookGroup} from '../book_types'
import AppSelect from './AppSelect.vue'
const props=defineProps<{generation:string;groups:BookGroup[];categories:{value:string;label:string}[]}>()
const emit=defineEmits<{changed:[];locate:[id:string];imported:[ids:string[]];error:[message:string]}>()
interface Row {
  path:string;title:string;author:string;format:string;sha256:string
  status:'ready'|'duplicate'|'error'|'encoding'|'batch_duplicate'|'imported'
  duplicate_id:string|null;in_trash:boolean;encoding:string;preview:string;error:string;book?:Book
}
const depths=[{value:1,label:'仅当前文件夹'},{value:2,label:'向下一层'},{value:3,label:'向下两层'},{value:0,label:'全部子文件夹'}]
const encodings=[{value:'utf-8',label:'UTF-8'},{value:'utf-8-sig',label:'UTF-8（带标记）'},{value:'gb18030',label:'GB18030'}]
const dialog=ref(false),choosing=ref(false),scope=ref(false),depth=ref(1),category=ref(''),targetGroups=ref<string[]>([])
const rows=ref<Row[]>([]),checked=ref<string[]>([]),paths=ref<string[]>([]),error=ref(''),notice=ref(''),progress=ref('')
const scanId=ref(''),pending=ref(false),cancelled=ref(false),encodingPath=ref(''),working=computed(()=>choosing.value||pending.value||!!encodingPath.value)
const summary=computed(()=>{
  const counts=new Map<string,number>()
  for(const r of rows.value){
    const key=r.status==='duplicate'?(r.in_trash?'在回收站':'已存在'):r.status==='batch_duplicate'?'批内重复':r.status==='encoding'?'待选编码':r.status==='ready'?'待导入':r.status==='imported'?'已导入':'失败'
    counts.set(key,(counts.get(key)||0)+1)
  }
  return [...counts].map(([k,v])=>k+' '+v).join(' · ')
})
const subset=ref<'all'|'issues'|'duplicates'>('all')
const previewed=ref(new Set<string>())
const shown=computed(()=>rows.value.filter(r=>subset.value==='all'||(subset.value==='issues'&&previewed.value.has(r.path))||(subset.value==='issues'?['error','encoding']:['duplicate','batch_duplicate']).includes(r.status)))
const imported=computed(()=>rows.value.flatMap(row=>row.status==='imported'&&row.book?[row.book.id]:[]))
const fail=(e:unknown)=>e instanceof Error?e.message:'操作未完成，请重试。'
let alive=true
onUnmounted(()=>{alive=false})
function close(){if(!working.value){dialog.value=false;rows.value=[];paths.value=[]}}
async function start(kind:'file'|'folder'|DragEvent,cat:string,group:string,maxDepth=1){
  if(working.value||dialog.value)return
  const generation=props.generation
  choosing.value=true
  try{
    const dropped=typeof kind!=='string'
    const input=dropped?await droppedBookPaths(kind):kind==='file'?{paths:await native<string[]>('pick_book_files'),hasFolder:false}:{paths:[await native<string|null>('pick_book_folder')].filter((s):s is string=>!!s),hasFolder:true}
    if(!alive||generation!==props.generation||!input.paths.length)return
    if(cat&&!props.categories.some(c=>c.value===cat)||group&&!props.groups.some(g=>g.id===group))throw Error('导入目标已变化，请重新拖入。')
    paths.value=input.paths;previewed.value.clear();subset.value='all';category.value=cat;targetGroups.value=group?[group]:[];depth.value=maxDepth
    error.value='';notice.value='';rows.value=[];checked.value=[];dialog.value=true
    scope.value=dropped&&input.hasFolder
    if(!scope.value)await scan(dropped)
  }catch(e){emit('error',fail(e))}finally{choosing.value=false}
}
async function scan(auto:boolean,retry=false){
  if(pending.value)return
  const entries=retry?rows.value.filter(r=>r.status==='error').map(r=>r.path):paths.value
  pending.value=true;subset.value='all';scope.value=false;cancelled.value=false;error.value='';notice.value='';progress.value='正在整理文件列表…'
  try{
    const found:Row[]=[],attempted=new Set<string>()
    // 重试只提交失败项，仍遵循每次最多 100 个入口。
    for(let i=0;i<entries.length&&!cancelled.value;i+=100){
      const job=await api<{id:string}>('/books/scan/start',{generation:props.generation,paths:entries.slice(i,i+100),max_depth:depth.value})
      scanId.value=job.id
      while(alive){
        const r=await api<{status:string;items:Row[];total:number;completed:number;error:string}>('/books/scan/'+encodeURIComponent(job.id))
        if(r.total)progress.value='已检查 '+r.completed+' / '+r.total+' 项'
        if(['done','paused','failed'].includes(r.status)){
          found.push(...r.items)
          if(r.status==='done')entries.slice(i,i+100).forEach(path=>attempted.add(path))
          if(r.status!=='done'){cancelled.value=true;notice.value=r.error||'已停止扫描，可手动导入已识别的书籍。'}
          break
        }
        await new Promise(resolve=>setTimeout(resolve,350))
      }
      if(!alive)return
    }
    const selected=new Set([...checked.value,...found.filter(r=>r.status==='ready').map(r=>r.path)])
    const byPath=new Map<string,Row>()
    if(retry)for(const row of rows.value){
      if(row.status!=='error'||!attempted.has(row.path))byPath.set(row.path,row)
    }
    for(const row of found)if(!byPath.has(row.path)||byPath.get(row.path)?.status==='error')byPath.set(row.path,row)
    rows.value=[...byPath.values()]
    checked.value=rows.value.filter(row=>row.status==='ready'&&selected.has(row.path)).map(row=>row.path)
    if(!cancelled.value&&auto&&checked.value.length)await save()
  }catch(e){error.value=fail(e)}finally{pending.value=false;scanId.value='';progress.value=''}
}
async function cancel(){
  cancelled.value=true
  try{await api('/books/scan/'+encodeURIComponent(scanId.value)+'/cancel',{generation:props.generation})}
  catch(e){error.value=fail(e)+' 已停止自动导入。'}
}
async function preview(row:Row,encoding:string){
  encodingPath.value=row.path
  try{
    const result=await api<{encoding:string;preview:string}>('/books/preview',{path:row.path,sha256:row.sha256,encoding})
    if(row.status==='encoding'){checked.value.push(row.path);previewed.value.add(row.path)}
    Object.assign(row,result,{status:'ready',error:''})
  }catch(e){row.error=fail(e);checked.value=checked.value.filter(p=>p!==row.path)}
  finally{encodingPath.value=''}
}
async function save(){
  const selected=new Set(checked.value)
  const items=rows.value.filter(r=>r.status==='ready'&&selected.has(r.path)).map(r=>({path:r.path,sha256:r.sha256,category_id:category.value||null,encoding:r.encoding}))
  if(!items.length)return
  pending.value=true;subset.value='all';scanId.value='';error.value='';progress.value='正在导入 '+items.length+' 本书籍…'
  try{
    const result=await api<{items:Pick<Row,'path'|'status'|'book'|'in_trash'|'error'>[]}>('/books/import',{generation:props.generation,items,group_ids:targetGroups.value})
    const map=new Map(result.items.map(r=>[r.path,r]))
    for(const row of rows.value)if(selected.has(row.path)&&row.status==='ready'&&map.has(row.path))Object.assign(row,map.get(row.path))
    checked.value=[];previewed.value.clear();emit('changed')
  }catch(e){error.value=fail(e)}finally{pending.value=false;progress.value=''}
}
defineExpose({start,dialog,working,close,depths})
</script>
<template>
  <div v-if="dialog" class="books-modal-backdrop" @click.self="close" @keydown.esc.stop="close">
    <section class="books-modal shelf-import" role="dialog" aria-modal="true" aria-label="导入书籍预览">
      <header><div><h2>{{scope?'选择扫描范围':'导入书籍'}}</h2><p>{{scope?'文件夹及单独拖入的文件将一起扫描。':'仅导入副本，原文件保持不变。'}}</p></div><button aria-label="关闭" :disabled="working" @click="close"><X/></button></header>
      <p v-if="error||notice" :class="error?'books-error':'books-muted'" role="status">{{error||notice}}</p>
      <div v-if="pending" class="books-empty"><strong>{{progress}}</strong><button v-if="scanId" :disabled="cancelled" @click="cancel">取消扫描</button></div>
      <template v-else>
        <div v-if="scope||rows.some(r=>r.status==='ready'||r.status==='encoding')" class="shelf-dest">
          <label v-if="scope">扫描范围<AppSelect v-model="depth" label="扫描范围" :options="depths"/></label>
          <label>目标分类<AppSelect v-model="category" label="导入分类" :options="categories" searchable/></label>
          <div v-if="groups.length" class="shelf-options"><span>加入分组</span><label v-for="g in groups" :key="g.id"><input v-model="targetGroups" type="checkbox" :value="g.id">{{g.name}}</label></div>
        </div>
        <template v-if="!scope">
          <strong role="status">{{summary||'没有识别到支持的书籍。'}}</strong>
          <div v-if="rows.length>1" class="shelf-result-tabs">
            <button :aria-pressed="subset==='all'" @click="subset='all'">全部 {{rows.length}} 项</button>
            <button v-if="rows.some(r=>r.status==='error'||r.status==='encoding')||subset==='issues'" :aria-pressed="subset==='issues'" @click="subset='issues'">处理异常</button>
            <button v-if="rows.some(r=>r.status==='duplicate'||r.status==='batch_duplicate')" :aria-pressed="subset==='duplicates'" @click="subset='duplicates'">查看重复项</button>
          </div>
          <div class="books-import-list">
            <p v-if="rows.length&&!shown.length">已处理当前项目，请返回全部查看。</p>
            <div v-for="(r,i) in shown" :key="r.path+i" class="books-import-item">
              <input v-model="checked" type="checkbox" :value="r.path" :disabled="r.status!=='ready'||!!encodingPath" :aria-label="'选择书籍 '+r.title">
              <div class="books-import-copy"><strong>{{r.title||r.path.split(/[\\/]/).pop()}} · {{r.format?.toUpperCase()}}</strong><small>{{r.path}}</small>
                <span v-if="r.status==='imported'">已导入</span>
                <span v-else-if="r.status==='batch_duplicate'">与本批其他文件内容相同，已跳过</span>
                <span v-else-if="r.status==='duplicate'">{{r.in_trash?'已在回收站':'已在书架中'}} <button v-if="r.duplicate_id||r.book" @click="emit('locate',r.duplicate_id||r.book!.id);close()">{{r.in_trash?'去回收站恢复':'定位已有书籍'}}</button></span>
                <template v-else-if="r.format==='txt'&&['ready','encoding'].includes(r.status)">
                  <AppSelect :model-value="r.status==='encoding'?'':r.encoding" placeholder="选择编码并预览" :disabled="!!encodingPath" label="文本编码" :options="encodings" @update:model-value="v=>preview(r,v)"/>
                  <div class="books-preview-box"><small class="books-import-preview">{{r.preview}}</small></div>
                </template>
                <small v-if="r.error" class="books-error">{{r.error}}</small>
              </div>
            </div>
          </div>
        </template>
        <footer><button v-if="rows.some(r=>r.status==='error')" :disabled="working" @click="scan(false,true)">重试失败项</button><button v-if="imported.length" @click="emit('imported',imported);close()">查看新书</button><span class="books-grow"></span>
          <button :disabled="working" @click="close">{{imported.length?'完成':'取消'}}</button><button v-if="scope" class="primary" @click="scan(true)">扫描并导入</button>
          <button v-else-if="checked.length" class="primary" :disabled="working" @click="save">导入 {{checked.length}} 本</button>
        </footer>
      </template>
    </section>
  </div>
</template>
