<script setup lang="ts">
import {computed,nextTick,onUnmounted,ref,watch} from 'vue'
import {normalize} from '../book_shelf'
import {cycleDialogFocus} from '../shelf_layout'
import {BookOpen,ChevronDown,Search,X} from 'lucide-vue-next'
import {api,native} from '../api'
import {droppedBookPaths} from '../book_drop'
import type {Book,BookGroup} from '../book_types'
import AppSelect from './AppSelect.vue'
import Cover from './Cover.vue'
import {bindingFor,type CoverBook} from '../cover_design'
import BookGroupPicker from './BookGroupPicker.vue'
const props=defineProps<{generation:string;groups:BookGroup[];categories:{value:string;label:string}[]}>()
const emit=defineEmits<{comics:[ids:string[]];comicChange:[];changed:[];locate:[id:string];read:[id:string];imported:[ids:string[]];error:[message:string]}>()
interface Row {
  path:string;title:string;author:string;format:string;sha256:string;duplicate_path?:string;chapter_count:number
  status:'ready'|'missing_source'|'duplicate'|'error'|'encoding'|'batch_duplicate'|'imported'
  duplicate_id:string|null;in_trash:boolean;encoding:string;preview:string;error:string;book?:Book
}
const depths=[{value:1,label:'仅当前文件夹'},{value:2,label:'向下一层'},{value:3,label:'向下两层'},{value:0,label:'全部子文件夹'}]
const encodings=[{value:'utf-8',label:'UTF-8'},{value:'utf-8-sig',label:'UTF-8（带标记）'},{value:'gb18030',label:'GB18030'}]
const dialog=ref(false),choosing=ref(false),scope=ref(false),depth=ref(1),category=ref(''),targetGroups=ref<string[]>([])
const rows=ref<Row[]>([]),checked=ref(new Set<string>()),paths=ref<string[]>([]),error=ref(''),notice=ref(''),progress=ref('')
const scanId=ref(''),pending=ref(false),cancelled=ref(false),encodingPath=ref(''),working=computed(()=>choosing.value||pending.value||!!encodingPath.value)
const sheet=ref<HTMLDialogElement>(),list=ref<HTMLElement>(),heading=ref<HTMLHeadingElement>()
// 扫描与保存会替换整段预览。只修复因此丢失的焦点，不抢走当前操作，也不默认确认一批书。
watch(working,async active=>{
  if(active)return
  await nextTick()
  const panel=sheet.value,focus=document.activeElement
  if(!panel?.open||working.value)return
  if(focus?.isConnected&&focus!==document.body&&focus!==panel&&focus!==heading.value)return
  const primary=rows.value.length===1?panel.querySelector<HTMLButtonElement>('.import-read:enabled,.import-confirm:enabled'):null
  const target=primary||heading.value
  target?.focus({preventScroll:true})
},{flush:'post'})
const query=ref(''),expanded=ref('')

type Subset='all'|'issues'|'duplicates'|'ready'|'imported'
const subset=ref<Subset>('all')
function kind(row:Row):Exclude<Subset,'all'>{
  if(row.status==='duplicate'||row.status==='batch_duplicate')return 'duplicates'
  if(row.status==='encoding'||row.status==='error'||row.status==='missing_source')return 'issues'
  return row.status
}
const tabs=computed(()=>{
  const counts={all:rows.value.length+archiveResults.value.length,ready:0,issues:0,duplicates:0,imported:0}
  for(const item of archiveResults.value)counts[item.status]++
  for(const row of rows.value)counts[kind(row)]++
  const labels:Record<Subset,string>={all:'全部',ready:'可导入',issues:'处理异常',duplicates:'重复项',imported:'已导入'}
  return (Object.keys(labels) as Subset[]).filter(k=>counts[k]||k===subset.value)
    .map(key=>({key,label:labels[key],count:counts[key]}))
})
const filename=(path:string)=>path.split(/[\\/]/).pop()||path
// 同名的不同文件在预览中同时显示所在目录，避免靠逐一展开来决定选哪份。
const repeatedNames=computed(()=>{
  const names=new Set<string>(),repeated=new Set<string>()
  for(const row of rows.value){
    const name=filename(row.path).toLowerCase()
    if(names.has(name))repeated.add(name)
    names.add(name)
  }
  return repeated
})
function fileLabel(path:string){
  const name=filename(path)
  return repeatedNames.value.has(name.toLowerCase())?path.split(/[\\/]/).slice(-2).join(' / '):name
}
const stateName:Record<Row['status'],string>={
  ready:'新书',missing_source:'缺少原件',duplicate:'重复',batch_duplicate:'本批重复',error:'无法识别',encoding:'待选编码',imported:'已导入'
}
function jacket(r:Row):CoverBook{
  return r.book||{title:r.title||filename(r.path),author:r.author,format:r.format as Book['format'],
    cover_url:null,sha256:r.sha256}
}
// 大文件夹只画书脊和题签，避免为尚未入架的整批文件同时装载数千幅矢量图。
function spine(r:Row){
  const [paper,ink,edge]=bindingFor(jacket(r)).palette
  return {backgroundColor:paper,color:ink,borderColor:edge}
}
const shown=computed(()=>{
  const q=normalize(query.value)
  return rows.value.filter(r=>(subset.value==='all'||kind(r)===subset.value)
    &&(!q||[r.title,r.author,filename(r.path)].some(t=>normalize(t).includes(q))))
})
const eligible=computed(()=>shown.value.filter(r=>r.status==='ready'))
const visibleCount=computed(()=>eligible.value.filter(r=>checked.value.has(r.path)).length)
function selectShown(){
  const select=visibleCount.value!==eligible.value.length
  for(const r of eligible.value){
    if(select)checked.value.add(r.path)
    else checked.value.delete(r.path)
  }
}
function show(key:Subset){
  subset.value=key
  expanded.value=''
  list.value?.scrollTo(0,0)
}
function summary(r:Row){
  if(r.status==='missing_source')return '托管副本缺失，可补回原件'
  if(r.status==='duplicate')return r.in_trash?'已在回收站':'已在书架中'
  if(r.status==='batch_duplicate')return r.duplicate_path?'与「'+fileLabel(r.duplicate_path)+'」内容相同':'与本批其他文件内容相同'
  if(r.status==='error'||r.status==='encoding')return r.error
  return [r.status==='imported'?'已导入':'',r.author,r.chapter_count?r.chapter_count+(r.format==='pdf'?' 页':' 章'):'',(r.encoding==='utf-8-sig'?'UTF-8':r.encoding.toUpperCase()),!r.author&&!r.chapter_count&&!r.encoding?filename(r.path):''].filter(Boolean).join(' · ')
}
const imported=computed(()=>rows.value.flatMap(row=>row.status==='imported'&&row.book?[row.book.id]:[]))
const fail=(e:unknown)=>e instanceof Error?e.message:'操作未完成，请重试。'
let alive=true
onUnmounted(()=>{alive=false})
function close(){if(!working.value){sheet.value?.close();dialog.value=false;rows.value=[];paths.value=[];checked.value.clear();archives.value=[];archiveResults.value=[]}}
const archives=ref<string[]>([])
const archiveResults=ref<{name:string;message:string;ids?:string[];status:'imported'|'duplicates'|'issues'}[]>([])
const importedComics=computed(()=>archiveResults.value.flatMap(r=>r.ids||[]))
const total=computed(()=>rows.value.length+archiveResults.value.length)
const shownArchives=computed(()=>archiveResults.value.filter(r=>(subset.value==='all'||r.status===subset.value)
  &&normalize(r.name).includes(normalize(query.value))))
const resultLabel=computed(()=>{
  if(!archiveResults.value.length)return checked.value.size?'已选 '+checked.value.size+' 本':imported.value.length?'已导入 '+imported.value.length+' 本':rows.value.length?'共 '+rows.value.length+' 项':''
  const comics=importedComics.value.length
  const duplicates=tabs.value.find(tab=>tab.key==='duplicates')?.count
  const issues=tabs.value.find(tab=>tab.key==='issues')?.count
  return [checked.value.size?'已选 '+checked.value.size+' 本':'',imported.value.length?'新书 '+imported.value.length+' 本':'',
    comics?'漫画 '+comics+' 部':'',duplicates?'重复 '+duplicates+' 项':'',issues?'待处理 '+issues+' 项':''].filter(Boolean).join(' · ')
})
// 文件拖入与漫画架共用预览、校验和去重，始终托管副本，避免依赖下载目录中的临时文件。
async function receiveComics(files:string[]){
  pending.value=true
  try{
    for(const path of files){
      const name=path.split(/[\\/]/).at(-1)||'漫画'
      progress.value='正在核对漫画 · '+name
      try{
        type Candidate={title:string;author:string;chapters:{key:string;title:string;duplicate:boolean;trash_id?:string}[]}
        const preview=await api<{items:Candidate[];warnings:string[];token:string}>('/comics/import/preview',{paths:[path]})
        if(!alive)return
        if(!preview.items.length||preview.warnings.length)throw Error('请从漫画架导入并核对文件')
        const items=preview.items.map(r=>({title:r.title,author:r.author,chapters:r.chapters.filter(c=>!c.duplicate).map(({key,title})=>({key,title}))})).filter(r=>r.chapters.length)
        if(!items.length){
          const trash=preview.items.some(r=>r.chapters.some(c=>c.trash_id))
          archiveResults.value.push({name,status:'duplicates',message:trash?'已在漫画回收站，请先恢复':'已在漫画架，未重复导入'})
          continue
        }
        const result=await api<{ids:string[]}>('/comics/import/confirm',{token:preview.token,items,mode:'copy',remember:false})
        const added=!!result.ids.length
        archiveResults.value.push({name,ids:result.ids,status:added?'imported':'duplicates',message:added?'已加入漫画架':'已在漫画架'})
      }catch(e){archiveResults.value.push({name,status:'issues',message:fail(e)})}
    }
    if(importedComics.value.length)emit('comicChange')
  }finally{pending.value=false;progress.value=''}
}
async function start(kind:'file'|'folder'|DragEvent,cat:string,group:string,maxDepth=1){
  if(working.value||dialog.value)return
  const generation=props.generation
  choosing.value=true
  try{
    const dropped=typeof kind!=='string'
    const input=dropped?await droppedBookPaths(kind):kind==='file'?{paths:await native<string[]>('pick_book_files'),hasFolder:false}:{paths:[await native<string|null>('pick_book_folder')].filter((s):s is string=>!!s),hasFolder:true}
    if(!alive||generation!==props.generation||!input.paths.length)return
    if(cat&&!props.categories.some(c=>c.value===cat)||group&&!props.groups.some(g=>g.id===group))throw Error('导入目标已变化，请重新拖入。')
    archiveResults.value=[]
    archives.value='archivePaths' in input?input.archivePaths:[]
    paths.value=input.paths.filter(p=>!archives.value.includes(p));query.value='';show('all');category.value=cat;targetGroups.value=group?[group]:[];depth.value=maxDepth
    error.value='';notice.value='';rows.value=[];checked.value.clear();dialog.value=true
    scope.value=dropped&&input.hasFolder
    await nextTick()
    sheet.value?.showModal()
    if(!scope.value)await scan(dropped)
  }catch(e){emit('error',fail(e))}finally{choosing.value=false}
}
async function scan(auto:boolean,retry=false){
  if(pending.value)return
  if(!retry&&archives.value.length){
    await receiveComics(archives.value)
    archives.value=[]
    if(!alive||!paths.value.length)return
  }
  const entries=retry?rows.value.filter(r=>r.status==='error').map(r=>r.path):paths.value
  pending.value=true;query.value='';show('all');scope.value=false;cancelled.value=false;error.value='';notice.value='';progress.value='正在整理文件列表…'
  try{
    const found:Row[]=[],attempted=new Set<string>()
    // 重试只提交失败项，仍遵循每次最多 100 个入口。
    for(let i=0;i<entries.length&&!cancelled.value;i+=100){
      const job=await api<{id:string}>('/books/scan/start',{generation:props.generation,paths:entries.slice(i,i+100),max_depth:depth.value})
      scanId.value=job.id
      while(alive){
        const r=await api<{status:string;items:Row[];total:number;completed:number;error:string}>('/books/scan/'+encodeURIComponent(job.id))
        if(r.total)progress.value='已检查 '+(found.length+r.completed)+' 项'+(entries.length<=100?'，共 '+r.total+' 项':'')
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
    const byPath=new Map<string,Row>()
    if(retry)for(const row of rows.value){
      if(row.status!=='error'||!attempted.has(row.path))byPath.set(row.path,row)
    }
    // 扫描按 100 个入口分批，整份清单只保留同一内容的第一份可选副本。
    const seen=new Map<string,string>()
    for(const row of byPath.values())if(row.status!=='batch_duplicate'&&row.sha256&&!seen.has(row.sha256))seen.set(row.sha256,row.path)
    for(const row of found){
      if(byPath.has(row.path)&&byPath.get(row.path)?.status!=='error')continue
      const original=seen.get(row.sha256)
      if(original&&row.status!=='duplicate'){
        row.status='batch_duplicate'
        row.duplicate_path=original
      }else if(row.sha256)seen.set(row.sha256,row.path)
      byPath.set(row.path,row)
      if(row.status==='ready')checked.value.add(row.path)
    }
    rows.value=[...byPath.values()]
    if(!cancelled.value&&auto&&checked.value.size)await save()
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
    if(row.status==='encoding'){
      checked.value.add(row.path)
      // 纠正后保留当前行，便于核对预览再决定是否导入。
      if(subset.value==='issues')subset.value='all'
      expanded.value=row.path
    }
    Object.assign(row,result,{status:'ready',error:''})
    await nextTick()
    list.value?.querySelector('.is-expanded')?.scrollIntoView({block:'nearest'})
  }catch(e){
    Object.assign(row,{error:fail(e),status:'encoding',encoding:'',preview:''})
    checked.value.delete(row.path)
    if(subset.value==='ready')subset.value='issues'
    await nextTick()
    list.value?.querySelector('.is-expanded')?.scrollIntoView({block:'nearest'})
  }finally{encodingPath.value=''}
}
async function repair(row:Row){
  if(working.value||row.status!=='missing_source'||!row.duplicate_id)return
  error.value='';notice.value='';pending.value=true;progress.value='正在核对并补回托管副本…'
  try{
    const result=await api<{items:{status:string;book?:Book;error:string;in_trash:boolean}[]}>('/books/import',{
      generation:props.generation,items:[{path:row.path,sha256:row.sha256,repair_id:row.duplicate_id}]
    })
    const item=result.items[0]
    if(!item?.book||!['repaired','duplicate'].includes(item.status))throw Error(item?.error||'未能补回原件，请重新扫描。')
    Object.assign(row,item,{status:'duplicate'})
    if(subset.value==='issues')show('duplicates')
    notice.value=(item.status==='repaired'?'已补回托管副本，原进度和标记已保留。':'原件已存在，无需补回。')+(item.in_trash?'书籍仍在回收站。':'')
    emit('changed')
  }catch(e){error.value=fail(e)}
  finally{pending.value=false;progress.value=''}
}
async function save(){
  const items=rows.value.filter(r=>r.status==='ready'&&checked.value.has(r.path))
    .map(r=>({path:r.path,sha256:r.sha256,category_id:category.value||null,encoding:r.encoding}))
  if(!items.length)return
  pending.value=true;query.value='';show('all');scanId.value='';error.value=''
  let changed=false
  try{
    for(let i=0;i<items.length;i+=2000){
      progress.value='正在导入 '+items.length+' 本书籍…'
      const result=await api<{items:Pick<Row,'path'|'status'|'book'|'in_trash'|'error'>[]}>('/books/import',{
        generation:props.generation,items:items.slice(i,i+2000),group_ids:targetGroups.value
      })
      const map=new Map(result.items.map(r=>[r.path,r]))
      for(const row of rows.value){
        const next=map.get(row.path)
        if(!next)continue
        Object.assign(row,next)
        checked.value.delete(row.path)
      }
      changed=true
    }
  }catch(e){error.value=fail(e)}
  finally{
    if(changed)emit('changed')
    pending.value=false;progress.value=''
  }
}
defineExpose({start,dialog,working,close,depths})
</script>
<template>
  <dialog v-if="dialog" ref="sheet" class="shelf-import" :class="{bulk:total>6}" aria-label="导入书籍预览" aria-modal="true"
    @cancel.prevent="close" @keydown.tab="cycleDialogFocus">
    <header>
      <h2 ref="heading" tabindex="-1">{{scope?'选择扫描范围':archiveResults.length?(rows.length?'图书与漫画':'导入漫画'):'导入书籍'}}</h2>
      <span>{{scope?'将一起扫描文件夹和拖入的文件':'只导入副本，保留原文件。扫描预览仅本次有效，不随书库备份。'}}</span>
      <button class="quiet" aria-label="关闭导入" :disabled="working" @click="close"><X/></button>
    </header>
    <p v-if="error||notice" :class="error?'import-error':'books-muted'" role="status">{{error||notice}}</p>
    <div v-if="pending" class="import-state" role="status">
      {{progress}}
      <button v-if="scanId" :disabled="cancelled" @click="cancel">取消扫描</button>
    </div>
    <template v-else>
      <div v-if="scope||rows.some(r=>r.status==='ready'||r.status==='encoding')" class="import-target">
        <div v-if="scope">扫描范围<AppSelect v-model="depth" label="扫描范围" :options="depths"/></div>
        <div>目标分类<AppSelect v-model="category" label="导入分类" :options="categories" searchable/></div>
        <div v-if="groups.length">加入分组
          <BookGroupPicker v-model="targetGroups" purpose="导入" :groups="groups" :disabled="working"/>
        </div>
      </div>
      <template v-if="!scope">
        <div v-if="total>1" class="import-tabs">
          <button v-for="tab in tabs" :key="tab.key" class="quiet" :aria-pressed="subset===tab.key" @click="show(tab.key)">
            {{tab.label}} <span>{{tab.count}}</span>
          </button>
          <label v-if="total>6" class="import-find"><Search/><input v-model="query" type="search" aria-label="搜索待导入书籍" placeholder="书名、作者或文件名" @input="list?.scrollTo(0,0)"></label>
        </div>
        <div v-if="rows.length>1&&eligible.length" class="import-selection">
          <label><input type="checkbox" :checked="eligible.length===visibleCount" :indeterminate="!!visibleCount&&visibleCount<eligible.length"
            :disabled="working" @change="selectShown">全选当前可导入项</label>
          <span>{{visibleCount}} / {{eligible.length}}</span>
        </div>
        <div ref="list" class="books-import-list">
          <div v-for="(item,i) in shownArchives" :key="'archive-'+i" class="archive-row"><strong>{{item.name}}</strong><small>{{item.message}}</small></div>
          <div v-if="!shown.length&&!shownArchives.length" class="import-state">
            {{!total?'没有识别到支持的书籍':query?'没有匹配的书籍':'已处理当前项目'}}
            <button v-if="query" @click="query=''">清空搜索</button>
            <button v-else-if="total" @click="show('all')">查看全部</button>
          </div>
          <div v-for="r in shown" :key="r.path" class="books-import-item" :class="{'is-expanded':expanded===r.path}">
            <label class="item-line">
              <input v-model="checked" type="checkbox" :value="r.path" :disabled="r.status!=='ready'||working" :aria-label="'选择书籍 '+r.title+(repeatedNames.has(filename(r.path).toLowerCase())?' · '+fileLabel(r.path):'')">
              <span class="import-spine" aria-hidden="true">
                <Cover v-if="shown.length<=100" :book="jacket(r)"/>
                <span v-else class="import-cloth" :style="spine(r)">{{(r.title||filename(r.path)).slice(0,2)}}</span>
              </span>
              <span class="import-title">
                <strong :title="r.title">{{r.title||filename(r.path)}}</strong>
                <small :class="{'import-error':kind(r)==='issues'}" :title="summary(r)"><template v-if="kind(r)==='ready'&&fileLabel(r.path)!==summary(r)">{{fileLabel(r.path)}} · </template>{{expanded===r.path&&kind(r)==='issues'&&r.status!=='missing_source'?(r.status==='encoding'?'待确认编码':'文件读取失败'):summary(r)}}</small>
              </span>
            </label>
            <span class="file-format">{{r.format?.toUpperCase()}}</span>
            <span class="import-state-label" :class="'state-'+kind(r)">{{stateName[r.status]}}</span>
            <button v-if="r.status==='imported'&&r.book?.id" class="quiet action import-read" :disabled="working"
              :aria-label="'开始阅读 '+r.title" @click="emit('read',r.book.id);close()"><BookOpen/>开始阅读</button>
            <button v-if="r.status==='missing_source'" class="quiet action" :disabled="working" @click="expanded=r.path">补回原件</button>
            <button v-if="r.status==='duplicate'&&(r.duplicate_id||r.book)" class="quiet action" :disabled="working"
              @click="emit('locate',r.duplicate_id||r.book!.id);close()">{{r.in_trash?'去回收站恢复':'定位已有书籍'}}</button>
            <button class="quiet" :class="{action:r.status==='encoding'}" :aria-expanded="expanded===r.path"
              :disabled="working" @click="expanded=expanded===r.path?'':r.path">
              {{expanded===r.path?'收起':r.status==='encoding'?'选择编码':r.format==='txt'&&r.status==='ready'?'预览':'详情'}}
              <ChevronDown/>
            </button>
            <section v-if="expanded===r.path" class="import-details">
              <div v-if="r.format==='txt'&&(r.status==='ready'||r.status==='encoding')">
                <AppSelect :model-value="r.status==='encoding'?'':r.encoding" placeholder="选择编码并预览" :disabled="working" label="文本编码" :options="encodings" @update:model-value="v=>preview(r,v)"/>
                <span v-if="encodingPath===r.path">正在读取…</span>
                <span v-else-if="r.preview">{{r.preview}}</span>
              </div>
              <div v-if="r.status==='missing_source'">
                <span>仅补回这本书缺少的托管副本，保留阅读记录和原文件。{{r.in_trash?'书籍仍在回收站。':''}}</span>
                <button type="button" class="primary" :disabled="working" @click="repair(r)">确认补回</button>
                <button type="button" :disabled="working" @click="expanded=''">取消</button>
              </div>
              <span v-else-if="r.error&&kind(r)==='issues'" class="import-error">{{r.error}}</span>
              <span v-if="r.duplicate_path">与此文件重复　{{r.duplicate_path}}</span>
              <span>{{r.path}}</span>
            </section>
          </div>
        </div>
      </template>
      <footer>
        <span v-if="!scope" role="status">{{resultLabel}}</span>
        <button v-if="rows.some(r=>r.status==='error')" :disabled="working" @click="scan(false,true)">重试失败项</button>
        <button v-if="importedComics.length" :disabled="working" @click="emit('comics',importedComics);close()">查看漫画</button>
        <button v-if="imported.length" :disabled="working" @click="emit('imported',imported);close()">查看新书</button>
        <span class="books-grow"></span>
        <button :disabled="working" @click="close">{{imported.length||archiveResults.length?'完成':'取消'}}</button>
        <button v-if="scope" class="primary" :disabled="working" @click="scan(true)">扫描并导入</button>
        <button v-else-if="checked.size>visibleCount" class="primary" :disabled="working" @click="query='';show('ready')">核对已选 {{checked.size}} 本</button>
        <button v-else-if="checked.size" class="primary import-confirm" :disabled="working" @click="save">导入 {{checked.size}} 本</button>
      </footer>
    </template>
  </dialog>
</template>
<style scoped>
.shelf-import{
  color:var(--ui-ink);background:var(--ui-control);padding:0;margin:auto;
  width:min(776px,calc(100vw - 36px));max-width:none;max-height:min(740px,calc(100dvh - 36px));
  overflow:hidden;border:1px solid var(--ui-line);border-radius:8px;box-shadow:0 12px 44px #14281d24;
  font:inherit;font-size:calc(14px * var(--font-scale,1));line-height:1.5
}
.shelf-import.bulk{height:min(740px,calc(100dvh - 36px))}
.shelf-import button{
  font:inherit;cursor:pointer;color:var(--ui-ink);padding:5px 12px;border-radius:7px;white-space:nowrap;
  background:var(--ui-control);border:1px solid var(--ui-line)
}
.shelf-import button:enabled:hover{background:var(--ui-hover)}
.shelf-import button:disabled{color:var(--ui-muted);cursor:not-allowed}
.shelf-import button.primary{background:var(--ui-accent);border-color:var(--ui-accent);color:var(--ui-on-accent,#fff)}
.shelf-import button.primary:enabled:hover{background:color-mix(in srgb,var(--ui-accent) 91%,black)}
.shelf-import button:focus-visible{outline:2px solid var(--ui-focus,var(--ui-accent));outline-offset:1px}
.shelf-import svg{width:16px;height:16px;flex:none}
.shelf-import .books-grow{flex:1}
.shelf-import label{flex-direction:row;letter-spacing:normal;font-size:inherit;margin:0}
.shelf-import[open]{display:flex;flex-direction:column}
.shelf-import::backdrop{background:#141d1861;backdrop-filter:blur(3px)}
.shelf-import>:is(header,footer){display:flex;gap:10px;align-items:center;flex:none;padding:15px 22px}
.shelf-import header h2{font:600 1.4em/1.4 var(--ink-serif);margin:0;flex:none}
.shelf-import header>span,.shelf-import footer>span,.shelf-import>p,.import-state{color:var(--ui-muted);font-size:13px}
.shelf-import>p{margin:0 22px 8px;max-height:50px;overflow:auto;overflow-wrap:anywhere}
.shelf-import footer{flex-wrap:wrap;border-top:1px solid var(--ui-line)}
.shelf-import footer button{height:34px;font-size:14px;min-width:66px}
.shelf-import button.quiet{border:0;background:transparent;box-shadow:none;display:inline-flex;align-items:center;gap:6px;min-height:30px;font-size:13px;padding:4px 8px}
.shelf-import button.quiet:hover{background:var(--ui-hover)}
.shelf-import header button{margin-left:auto}
.shelf-import button.action{color:var(--ui-accent)}
.shelf-import button.import-read{font-weight:600;background:color-mix(in srgb,var(--ui-accent) 8%,transparent)}
.import-state{display:flex;min-height:114px;justify-content:center;align-items:center;gap:12px}
.import-target{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);padding:0 22px 14px;gap:20px}
.import-target>div{display:flex;gap:12px;align-items:center;white-space:nowrap;font-size:13px;color:var(--ui-muted)}
.import-target>div>.app-select{flex:1;min-width:0}
.import-target :deep(.app-select-trigger),.import-details :deep(.app-select-trigger){
  display:flex;align-items:center;justify-content:space-between;gap:8px;background:var(--ui-control);color:var(--ui-ink);
  min-height:34px;height:34px;font-size:13px;border:1px solid var(--ui-line);border-radius:6px;padding:0 10px
}
.item-line :is(strong,small){overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.import-tabs,.import-selection,.import-selection label,.import-find{display:flex;align-items:center;gap:9px}
.import-tabs{padding:4px 22px 11px;gap:4px;border-bottom:1px solid var(--ui-line)}
.shelf-import .import-tabs button{color:var(--ui-muted);border-radius:6px}
.shelf-import .import-tabs button[aria-pressed=true]{background:color-mix(in srgb,var(--ui-accent) 10%,transparent);color:var(--ui-accent);font-weight:600}
.import-tabs button span,.import-selection span{font-size:12px;font-variant-numeric:tabular-nums}
.import-find{border:1px solid var(--ui-line);border-radius:6px;color:var(--ui-muted);height:32px;padding:0 9px;min-width:0}
.import-tabs .import-find{margin-left:auto;width:192px}
.import-find:focus-within{border-color:var(--ui-accent)}
.shelf-import .import-find input[type=search]{background:transparent;padding:0;border:0;outline:0;flex:1;width:100%;height:28px;min-height:0;min-width:0;box-shadow:none;font-size:13px}
.shelf-import input[type=checkbox]{width:15px;height:15px;padding:0;min-width:15px;min-height:15px;margin:0;accent-color:var(--ui-accent)}
.shelf-import :is(label:has(input:enabled),input[type=checkbox]:enabled){cursor:pointer}
.import-selection{padding:9px 24px;background:var(--ui-surface);font-size:12px;color:var(--ui-muted)}
.books-import-list{flex:auto;overflow:auto;min-height:0;overscroll-behavior:contain;scroll-padding:6px}
.books-import-item{
  display:flex;align-items:center;flex-wrap:wrap;column-gap:10px;padding:0 16px 0 24px;
  content-visibility:auto;contain-intrinsic-height:auto 71px
}
.books-import-item+.books-import-item{border-top:1px solid var(--ui-line)}
.books-import-item:hover,.books-import-item:focus-within{background:color-mix(in srgb,var(--ui-hover) 42%,transparent)}
.item-line{display:flex;align-items:center;gap:12px;flex:1;min-width:0;padding:9px 0;line-height:20px}
.item-line .import-title{display:grid;gap:2px;min-width:0}
.item-line .import-spine{
  display:block;position:relative;isolation:isolate;flex:none;width:34px;height:49px;overflow:hidden;
  border-radius:1px 2px 2px 1px;box-shadow:0 1px 4px #161f1821;pointer-events:none
}
.item-line .import-spine :deep(.ink-book-cover){display:block;height:100%;width:100%;margin:0}
.import-cloth{display:grid;place-items:center;width:100%;height:100%;font:600 11px/1.2 var(--ink-serif);writing-mode:vertical-rl;border-inline-start:3px solid;letter-spacing:.16em}
.import-state-label{font-size:13px;width:4.3em;text-align:right;color:var(--ui-muted);white-space:nowrap}
.import-state-label:is(.state-ready,.state-imported){color:var(--ui-accent);font-weight:600}
.import-state-label.state-issues{color:light-dark(#aa352b,#f69783)}
.item-line strong{font:600 calc(15px * var(--font-scale,1))/1.45 var(--ink-serif)}
.item-line small,.file-format,.import-details{color:var(--ui-muted);font-size:12px}
.file-format{letter-spacing:.04em;background:color-mix(in srgb,var(--ui-ink) 5%,transparent);padding:2px 6px;border-radius:3px;font-size:11px;line-height:1.4}
@media(min-height:700px){
  .shelf-import>:is(header,footer){padding:19px 28px}
  .shelf-import header{display:grid;grid-template-columns:1fr auto;gap:3px 12px;align-items:center}
  .shelf-import header>span{grid-column:1}
  .shelf-import header>button{grid-column:2;grid-row:1/3;align-self:start}
  .shelf-import .import-tabs,.shelf-import .import-target,.shelf-import .import-selection,.books-import-item{padding-inline:28px}
  .item-line{padding-block:12px}
}
@media(max-width:700px){
  .books-import-item{column-gap:6px;padding-inline:14px 6px}
  .item-line{gap:8px}
  .books-import-item .file-format{display:none}
}
.archive-row{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;overflow-wrap:anywhere;gap:8px;padding:14px 24px;border-bottom:1px solid var(--ui-line)}
.archive-row small{color:var(--ui-muted);font-size:13px}
.shelf-import .import-error{color:light-dark(#aa352b,#f69783)}
.books-import-item button[aria-expanded=true] svg{transform:rotate(180deg)}
.import-details{flex-basis:100%;min-width:0;padding:0 8px 12px 27px;line-height:1.6;overflow-wrap:anywhere;display:grid;gap:6px;user-select:text}
.import-details>div{display:flex;align-items:flex-start;gap:16px;background:var(--ui-surface);padding:12px;border-radius:6px}
.import-details .app-select{width:152px;flex:none}
.import-details>div>span{white-space:pre-wrap;color:var(--ui-ink);max-height:110px;overflow:auto;font-size:13px;flex:1}
@media(max-height:600px){
  .shelf-import>:is(header,footer){padding-block:10px}
  .import-target{padding-bottom:8px}
}
@media(max-width:750px){
  .import-tabs{flex-wrap:wrap}.import-tabs .import-find{width:160px}
  .import-target>div{display:grid;gap:5px;grid-template-columns:minmax(0,1fr)}
}
</style>
