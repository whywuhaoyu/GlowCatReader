<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {Archive,ArrowLeft,BookOpen,Check,CheckSquare,Clock3,Download,Folder,GalleryVerticalEnd,HardDrive,Heart,Layers,PenLine,Plus,RefreshCw,Search,Sparkles,Trash2,X} from 'lucide-vue-next'
import {useLibraryList} from '../library_list'
import LibraryListStatus from './LibraryListStatus.vue'
import {api,native} from '../api'
import {pageLabel,type Comic} from '../comic_pages'
import {normalize} from '../book_shelf'
import {droppedBookPaths} from '../book_drop'
import AppSelect from './AppSelect.vue'
import ShelfShortcuts from './ShelfShortcuts.vue'
import ShelfViewPicker from './ShelfViewPicker.vue'
import ShelfFilter from './ShelfFilter.vue'
import ShelfFolders from './ShelfFolders.vue'
import FolderEditor from './FolderEditor.vue'
import {cycleDialogFocus,revealItem,useShelfLayout} from '../shelf_layout'
import ComicReader from './ComicReader.vue'
import ComicImport from './ComicImport.vue'
import ComicStorage from './ComicStorage.vue'
import {activePlatform} from '../platforms'
import ComicNetwork from './ComicNetwork.vue'
import ComicDetail from './ComicDetail.vue'
import ComicBatchDialog from './ComicBatchDialog.vue'
import '../books.css'
import '../comics.css'

const props=defineProps<{generation:string;useRail?:boolean;initialComicId?:string;initialUpdates?:boolean}>()
const generation=props.generation
const emit=defineEmits<{viewChange:[value:boolean]}>()
const tabs={shelf:'我的漫画',discover:'发现漫画',updates:'我的追更',downloads:'下载管理',sources:'漫画源管理'}
const statusLabels={all:'全部',want:'想看',reading:'在看',done:'已看完'}
const sorts=[{value:'last_read',label:'最近阅读'},{value:'updated_at',label:'最近更新'},{value:'created_at',label:'导入时间'},{value:'title',label:'漫画名称'},{value:'progress',label:'阅读进度'}]
const types=[{key:'category',slot:'categories',label:'分类',icon:Folder},{key:'group_name',slot:'groups',label:'分组',icon:Layers}] as const
type FolderType=typeof types[number]['key']
const tab=ref<keyof typeof tabs>('shelf'),shelf=ref('all'),q=ref(''),sort=ref('last_read')
const findInput=ref<HTMLInputElement>(),filtersOpen=ref(false)
const filters=ref<Record<string,string[]>>({})
type RemovedFolder={name:string;position:number}
const lastMove=ref<{field:FolderType;target:string;previous:Record<string,string>;removed?:RemovedFolder|null}>()
function rememberMove(move:NonNullable<typeof lastMove.value>){
  clearTimeout(undoTimer)
  lastMove.value=move
  undoTimer=window.setTimeout(()=>{lastMove.value=undefined},10000)
}
let undoTimer=0
const {view,density,gallery,columns,gridStyle,moveByKey,rememberFocus,restoreFocus}=useShelfLayout('comics')
const folderQuery=ref('')
function matchingFolders(t:typeof types[number]){
  const query=folderQuery.value.trim().toLocaleLowerCase()
  return [...lists.value[t.key],''].filter(name=>(name||'未'+t.label).toLocaleLowerCase().includes(query))
}
const data=ref<Comic[]>([]),folders=ref<Record<FolderType,string[]>>({category:[],group_name:[]})
const detailPane=ref<InstanceType<typeof ComicDetail>>()
const detail=ref<any>(),reading=ref<any>(),reader=ref<InstanceType<typeof ComicReader>>()
const main=ref<HTMLElement>(),importer=ref<InstanceType<typeof ComicImport>>(),modal=ref(''),form=ref<any>({})
const selected=ref<string[]>([]),organizing=ref(false),anchor=ref(''),over=ref(''),dragging=ref<string[]>([])
const busy=ref(false),error=ref(''),message=ref(''),failed=ref(new Set<string>())
let timer=0,epoch=0,scrollTop=0
const live=computed(()=>data.value.filter(x=>!x.trashed))
const recent=computed(()=>live.value.filter(x=>x.last_read&&x.status!=='done').slice(0,3))
const shelves=[
  {key:'all',title:'全部漫画',icon:GalleryVerticalEnd,match:(c:Comic)=>!c.trashed},
  {key:'favorites',title:'我的收藏',icon:Heart,match:(c:Comic)=>!c.trashed&&c.favorite},
  {key:'recent',title:'最近阅读',icon:Clock3,match:(c:Comic)=>!c.trashed&&c.last_read},
  {key:'new',title:'有新章节',icon:Sparkles,match:(c:Comic)=>!c.trashed&&c.new_count},
  {key:'offline',title:'已下载',icon:Download,match:(c:Comic)=>!c.trashed&&c.downloads},
  {key:'trash',title:'回收站',icon:Trash2,match:(c:Comic)=>!!c.trashed}
]
const links=computed(()=>shelves.map(({key,title,icon,match})=>({
  id:key,label:title,icon,n:data.value.filter(match).length
})))
function names(key:FolderType){return [...new Set([...folders.value[key],...live.value.map(c=>c[key])].filter(Boolean))]}
const lists=computed(()=>({category:names('category'),group_name:names('group_name')}))
const ratio=(c:Comic)=>Math.round(c.read_count*100/Math.max(1,c.count))
const sourceLabel=(c:Comic)=>c.mixed_source?'混合来源':({local:'原位置引用',copy:'已入库',network:'网络漫画'}[c.source]||c.source)
function coverLabel(c:Comic){
  if(c.new_count)return '更新 '+c.new_count+' 话'
  if(c.status==='done')return c.completed===0||c.completed==null&&c.source==='network'?'已追平':'已看完'
  return offlineLabel(c)
}
function offlineLabel(c:Comic){
  if(!c.downloads)return ''
  return c.downloads===c.count?'全部离线':'离线 '+c.downloads+' 话'
}
function byline(c:Comic){
  return [c.author,c.category,c.group_name].filter(Boolean).join(' · ')||'作者未知'
}
function extraInfo(c:Comic){
  const status=c.status==='done'||c.new_count?coverLabel(c):''
  const serial=c.completed==null?'':c.completed?'已完结':'连载中'
  return [status||serial,offlineLabel(c)||sourceLabel(c)].filter(Boolean).join(' · ')
}
const tags=(c:Comic)=>c.tags.split(/[，,、\s]+/).filter(Boolean)
type ComicFilter={label:string;options:{value:string;label:string}[];get:(comic:Comic)=>string[];matchAll?:boolean}
const filterFields=computed<Record<string,ComicFilter>>(()=>{
  const source=data.value.filter(c=>!!c.trashed===(shelf.value==='trash'))
  const options=(values:string[],missing='')=>Array.from(new Set(values)).sort((a,b)=>a.localeCompare(b,'zh-CN',{numeric:true}))
    .map(value=>({value,label:value||missing}))
  return {
    status:{label:'阅读状态',options:Object.entries(statusLabels).filter(([key])=>key!=='all').map(([value,label])=>({value,label})),get:c=>[c.status]},
    category:{label:'漫画分类',options:options(source.map(c=>c.category),'未分类'),get:c=>[c.category]},
    group_name:{label:'漫画分组',options:options(source.map(c=>c.group_name),'未分组'),get:c=>[c.group_name]},
    author:{label:'作者',options:options(source.map(c=>c.author),'作者未知'),get:c=>[c.author]},
    tag:{label:'标签',options:options(source.flatMap(tags)),matchAll:true,get:tags},
    source:{label:'漫画来源',options:options(['原位置引用','已入库','网络漫画','混合来源']),get:c=>[sourceLabel(c)]},
    serial:{label:'连载状态',options:[{value:'0',label:'连载中'},{value:'1',label:'已完结'}],get:c=>[String(c.completed)]}
  }
})
const chips=computed(()=>Object.entries(filters.value).flatMap(([key,values])=>{
  const field=filterFields.value[key]
  return values.map(value=>({key,value,label:field.label+' · '+(field.options.find(o=>o.value===value)?.label||value)}))
}))
function clearFilters(){filters.value={}}
function resetFilters(){clearFilters();q.value=''}
const currentShelf=computed(()=>shelves.find(x=>x.key===shelf.value)?.title||
  shelf.value.slice(shelf.value.indexOf(':')+1)||(shelf.value.startsWith('category:')?'未分类':'未分组'))
function searchAll(){
  const term=q.value
  selectShelf('all')
  q.value=term
}
const visible=computed(()=>{
  const filter=shelves.find(x=>x.key===shelf.value)
  const needle=normalize(q.value)
  const checks=Object.entries(filters.value).filter(([,values])=>values.length)
  return data.value.filter(c=>{
    if(filter?!filter.match(c):c.trashed||!types.some(t=>shelf.value===t.key+':'+c[t.key]))return false
    if(needle&&![c.title,c.author,c.tags,c.category,c.group_name,sourceLabel(c),c.source].some(x=>normalize(x||'').includes(needle)))return false
    return checks.every(([key,values])=>{
      const field=filterFields.value[key],list=field.get(c)
      return field.matchAll?values.every(v=>list.includes(v)):values.some(v=>list.includes(v))
    })
  })
    .sort((a,b)=>sort.value==='title'?a.title.localeCompare(b.title,'zh-CN',{numeric:true}):sort.value==='progress'?ratio(b)-ratio(a)
      :String(b[sort.value as 'last_read']||'').localeCompare(String(a[sort.value as 'last_read']||'')))
})
const cover=(c:Comic)=>'/api/comics/cover/'+c.id+'?v='+encodeURIComponent(c.updated_at)
function notify(text:string){message.value=text;clearTimeout(timer);timer=window.setTimeout(()=>message.value='',4200)}
function report(e:any){error.value=e?.message||String(e)}
async function run(task:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await task()}catch(e){report(e)}finally{busy.value=false}
}
const comicList=useLibraryList('漫画',signal=>api('/comics',undefined,signal),result=>{
  if(!Array.isArray(result.items)||!Array.isArray(result.folders?.category)||!Array.isArray(result.folders?.group_name))throw Error()
  data.value=result.items;folders.value=result.folders
})
const libraryReady=computed(()=>comicList.state.value==='ready')
watch(comicList.state,state=>{
  if(state!=='failed')return
  data.value=[];folders.value={category:[],group_name:[]}
  reset();lastMove.value=undefined
})
async function reload(){
  const token=++epoch
  if(!await comicList.reload()||token!==epoch)return
  if(detail.value){const id=detail.value.id;const item=await api('/comics/detail/'+id);if(detail.value?.id===id&&token===epoch)detail.value=item}
}
function refresh(){return reload().catch(report)}
function reset(){selected.value=[];anchor.value='';organizing.value=false}
function selectAll(){
  anchor.value=''
  selected.value=selected.value.length===visible.value.length?[]:visible.value.map(c=>c.id)
}
function selectShelf(key:string){shelf.value=key;resetFilters();filtersOpen.value=false;reset();main.value?.scrollTo(0,0)}
const comicNetwork=ref<InstanceType<typeof ComicNetwork>>()
function requestSourceLeave(next:()=>void){
  if(comicNetwork.value)comicNetwork.value.requestSourceLeave(next)
  else next()
}
function switchTab(key:keyof typeof tabs){
  const next=()=>{tab.value=key;detail.value=undefined;error.value=message.value='';reset();void refresh()}
  if(key===tab.value)next()
  else requestSourceLeave(next)
}
function open(id:string){
  return run(async()=>{
    rememberFocus()
    scrollTop=main.value?.scrollTop||0
    detail.value=await api('/comics/detail/'+id)
  })
}
async function back(){
  const id=detail.value?.id
  detail.value=undefined
  await nextTick()
  if(main.value)main.value.scrollTop=scrollTop
  if(id&&gallery.value&&tab.value==='shelf')restoreFocus(revealItem(gallery.value,id,'nearest'))
}
function read(id:string,chapter?:string,page?:number,offset?:number){
  return run(async()=>{
    if(!detail.value)rememberFocus()
    const comic=await api('/comics/detail/'+id)
    if(!comic.chapters.length)throw Error('还没有可阅读的章节')
    message.value='';reading.value={comic,chapter,page,offset};emit('viewChange',true)
  })
}
async function closeReader(){
  const id=reading.value?.comic.id
  reading.value=undefined
  emit('viewChange',false)
  await refresh()
  await nextTick()
  if(id&&!detail.value&&gallery.value)restoreFocus(revealItem(gallery.value,id,'nearest'))
}
function clickRow(c:Comic,e:MouseEvent){
  if(view.value==='rows'&&!(e.target as Element).closest('button,input,label'))toggle(c,e)
}
function toggle(c:Comic,e:MouseEvent,info=false){
  if(!c.trashed&&!organizing.value&&!e.ctrlKey&&!e.shiftKey){void (info?open(c.id):read(c.id));return}
  organizing.value=true
  const choice=new Set(selected.value),ids=visible.value.map(i=>i.id)
  const a=ids.indexOf(anchor.value),b=ids.indexOf(c.id)
  if(e.shiftKey&&a!==-1)ids.slice(Math.min(a,b),Math.max(a,b)+1).forEach(id=>choice.add(id))
  else if(choice.has(c.id))choice.delete(c.id)
  else choice.add(c.id)
  selected.value=[...choice];anchor.value=c.id
}
const picked=computed(()=>{
  const ids=new Set(selected.value)
  return visible.value.filter(c=>ids.has(c.id))
})
type BatchField=FolderType|'status'|'trashed'
const batch=ref<{field:BatchField;items:Comic[]}>()
const batchDialog=ref<InstanceType<typeof ComicBatchDialog>>()
const batchFolder=computed(()=>types.find(t=>t.key===batch.value?.field)?.key)
function organize(field:BatchField){
  if(busy.value||!picked.value.length)return
  error.value=''
  batch.value={field,items:picked.value}
}
function submitBatch(ids:string[],value:boolean|string){
  if(batch.value)void change(ids,{[batch.value.field]:value})
}
function closeBatch(){
  if(busy.value)return
  batch.value=undefined
  error.value=''
}
function undoOrganization(){
  const move=lastMove.value
  if(!move)return
  return run(async()=>{
    await api('/comics/undo-organization',move)
    lastMove.value=undefined;clearTimeout(undoTimer)
    await reload();notify('已撤销上一次整理')
  })
}
function change(ids:string[],props:Record<string,unknown>){
  return run(async()=>{
    const field=Object.keys(props).length===1?types.find(t=>t.key in props)?.key:undefined
    const target=field?String(props[field]).trim():''
    const chosen=new Set(ids)
    const previous=field?Object.fromEntries(live.value.filter(c=>chosen.has(c.id)&&c[field]!==target).map(c=>[c.id,c[field]])):{}
    await api('/comics/edit',{generation,ids,...props})
    if(field&&Object.keys(previous).length)rememberMove({field,target,previous})
    if(props.trashed)detail.value=undefined
    if(modal.value)modal.value=''
    batch.value=undefined
    ids.forEach(id=>failed.value.delete(id));reset();await reload()
    if(field)notify(ids.length+' 部漫画已移至「'+(target||(field==='category'?'未分类':'未分组'))+'」')
    else if('trashed' in props)notify(ids.length+(props.trashed?' 部漫画已移入回收站':' 部漫画已恢复'))
    else notify('已更新 '+ids.length+' 部漫画')
  })
}
const dialog=ref<HTMLDialogElement>()
const discardDialog=ref<HTMLDialogElement>(),coverBusy=ref(false),editError=ref<HTMLElement>()
let editBaseline='',exitAfterDiscard:(()=>void)|undefined
const editFields={title:'漫画名称',author:'作者',tags:'标签',category:'分类',group_name:'分组'}
const fieldLength=(value:string)=>Array.from((value||'').trim()).length
function editSnapshot(){
  const fields=[...Object.keys(editFields),'description'].map(key=>(form.value[key]||'').trim())
  return JSON.stringify([...fields,form.value.completed??null])
}
const overLimit=computed(()=>modal.value==='edit'&&types.some(({key})=>
  fieldLength(form.value[key])>200&&form.value[key]!==detail.value?.[key]))
watch(error,value=>{if(value&&modal.value==='edit')void nextTick(()=>editError.value?.focus())})
const folderBrowser=ref<InstanceType<typeof ShelfFolders>>()
const folderLabel=computed(()=>form.value.kind==='category'?'分类':'分组')
watch(modal,async name=>{
  dialog.value?.close()
  if(name!=='edit'){editBaseline='';exitAfterDiscard=undefined}
  if(!name||name==='import'||name==='folder')return
  await nextTick()
  if(name!==modal.value)return
  dialog.value?.showModal()
})
function newFolder(kind:FolderType,previous=''){
  error.value=''
  form.value={kind,previous,name:previous}
  modal.value='folder'
}
async function saveFolder(){
  const name=form.value.name.trim()
  if(!name||busy.value)return
  await run(async()=>{
    await api('/comics/folders',form.value)
    if(form.value.previous&&shelf.value===form.value.kind+':'+form.value.previous)shelf.value=form.value.kind+':'+form.value.name
    folderBrowser.value?.reveal(form.value.kind==='category'?'categories':'groups')
    modal.value='';lastMove.value=undefined;await reload()
  })
  if(batch.value&&!modal.value&&!error.value)await batchDialog.value?.reveal(name)
}
function deleteFolder(kind:FolderType,name:string){
  const label=kind==='category'?'分类':'分组'
  return run(async()=>{
    const res=await api<{affected:number;previous:Record<string,string>;removed:RemovedFolder|null}>('/comics/delete-organization',{field:kind,name})
    modal.value=''
    if(shelf.value===kind+':'+name)selectShelf('all')
    rememberMove({field:kind,target:'',previous:res.previous,removed:res.removed})
    await reload()
    notify(`已删除${label}「${name}」`+(res.affected?`，${res.affected} 部漫画已移入未${label}`:''))
  })
}
async function chooseCover(event:Event){
  const file=(event.target as HTMLInputElement).files?.[0]
  if(!file||busy.value||coverBusy.value)return
  coverBusy.value=true
  const current=form.value
  try{
    const img=await createImageBitmap(file)
    const scale=Math.min(1,720/img.width,960/img.height)
    const canvas=document.createElement('canvas')
    canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale))
    canvas.getContext('2d')!.drawImage(img,0,0,canvas.width,canvas.height)
    img.close()
    current.custom_cover=canvas.toDataURL('image/jpeg',.9).split(',')[1]
    error.value=''
  }catch{error.value='无法打开封面图片，请重新选择'}
  finally{coverBusy.value=false}
}
function edit(){
  const {id,title,author,tags,description,category,group_name,completed}=detail.value
  form.value={id,title,author,tags,description,category,group_name,completed}
  error.value='';editBaseline=editSnapshot();modal.value='edit'
}
function drag(event:DragEvent,c:Comic){
  if(c.trashed||!event.dataTransfer){event.preventDefault();return}
  dragging.value=selected.value.includes(c.id)?selected.value:[c.id]
  event.dataTransfer.setData('application/x-inkdesk-comic',c.id)
  event.dataTransfer.effectAllowed='move'
}
function dragLeave(e:DragEvent){if(!(e.relatedTarget instanceof Node)||(e.currentTarget instanceof HTMLElement&&!e.currentTarget.contains(e.relatedTarget)))over.value=''}
function dragOver(e:DragEvent,target=''){
  if(modal.value||batch.value||tab.value!=='shelf'||detail.value||reading.value)return
  const files=e.dataTransfer?.types.includes('Files')
  if(files||target&&dragging.value.length){e.preventDefault();e.stopPropagation();over.value=target||'files';if(e.dataTransfer)e.dataTransfer.dropEffect=files?'copy':'move'}
}
async function drop(e:DragEvent,kind?:FolderType,name=''){
  e.preventDefault();e.stopPropagation();over.value=''
  if(!libraryReady.value||modal.value||batch.value||detail.value||reading.value||tab.value!=='shelf')return
  if(e.dataTransfer?.types.includes('Files')){
    try{
      const {paths}=await droppedBookPaths(e)
      await showImport(paths,kind,name)
    }catch(e:any){report(Error(e.message.replaceAll('书籍','漫画')))}
  }else if(kind&&dragging.value.length)await change(dragging.value,{[kind]:name})
  dragging.value=[]
}
async function showImport(paths?:string[],kind?:FolderType,name='',rescan=''){
  if(!libraryReady.value&&!rescan){report(Error('请先在漫画书架重试读取漫画列表。'));return}
  const cat=kind==='category'?name:shelf.value.startsWith('category:')?shelf.value.slice(9):''
  const grp=kind==='group_name'?name:shelf.value.startsWith('group_name:')?shelf.value.slice(11):''
  modal.value='import';await nextTick()
  if(paths||rescan)await importer.value?.scan(paths,false,cat,grp,rescan)
  else importer.value?.preset(cat,grp)
}
async function imported(text:string){
  modal.value='';failed.value.clear();if(!detail.value){tab.value='shelf';selectShelf('all')}
  await refresh();notify(text)
}
function relink(id=''){
  return run(async()=>{
    const paths=await native<string[]>('pick_comics',{folder:true})
    if(!paths.length)return
    const res=await api('/comics/import/relink',{paths,id})
    failed.value.clear();await reload();notify('已重新定位 '+res.updated+' 话，仍缺少 '+res.missing+' 话')

  })
}
function dismiss(exit?:()=>void){
  if(busy.value||coverBusy.value||importer.value?.busy||discardDialog.value?.open)return
  if(modal.value==='edit'&&(form.value.custom_cover||editSnapshot()!==editBaseline)){
    exitAfterDiscard=exit
    discardDialog.value?.showModal()
    return
  }
  if(exit)exit()
  else{modal.value='';error.value=''}
}
function closeModal(){dismiss()}
function resolveEdit(discard:boolean){
  const exit=exitAfterDiscard
  exitAfterDiscard=undefined
  discardDialog.value?.close()
  if(!discard)return
  modal.value='';error.value='';form.value={}
  exit?.()
}
async function locateTrash(id:string){
  closeModal();tab.value='shelf';detail.value=undefined;selectShelf('trash')
  await refresh();await nextTick()
  const row=main.value?.querySelector<HTMLElement>('[data-comic="'+CSS.escape(id)+'"]')
  row?.scrollIntoView({block:'center'});row?.querySelector<HTMLButtonElement>('.cm-restore')?.focus({preventScroll:true})
}
function shortcuts(e:KeyboardEvent){
  if(activePlatform.value||e.defaultPrevented||e.isComposing||reading.value||modal.value||batch.value||document.querySelector('.settings-open,[aria-modal="true"],dialog[open]'))return
  detailPane.value?.shortcuts(e)
  if(e.defaultPrevented)return
  if(e.target===findInput.value&&e.key==='Escape'&&q.value){e.preventDefault();q.value='';return}
  if(tab.value==='shelf'&&!detail.value&&!busy.value&&(e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&
    !(e.target as Element)?.closest('input,textarea,select,[contenteditable],.app-select,.app-select-menu')){
    if(e.key.toLowerCase()==='a'&&visible.value.length){
      e.preventDefault()
      organizing.value=true
      anchor.value=''
      selected.value=visible.value.map(c=>c.id)
      return
    }
    if(e.key.toLowerCase()==='z'&&lastMove.value){
      e.preventDefault()
      void undoOrganization()
      return
    }
  }
  if(e.ctrlKey&&e.key.toLowerCase()==='f'){
    const target=detail.value?document.querySelector<HTMLInputElement>('.cd-search input'):tab.value==='shelf'?findInput.value:document.querySelector<HTMLInputElement>('.cn-search input')
    if(target){e.preventDefault();target.focus();target.select()}
  }else if(e.key==='Escape'&&!(e.target instanceof HTMLInputElement)){
    if(detail.value)void back()
    else if(filtersOpen.value)filtersOpen.value=false
    else if(organizing.value)reset()
  }
}
onMounted(()=>{
  window.addEventListener('keydown',shortcuts)
  if(props.initialUpdates)selectShelf('new')
  void refresh()
  if(props.initialComicId)void read(props.initialComicId)
})
watch(sort,()=>main.value?.scrollTo(0,0))
watch([q,filters],()=>{
  selected.value=[]
  anchor.value=''
  main.value?.scrollTo(0,0)
}, {deep:true})
onBeforeUnmount(()=>{window.removeEventListener('keydown',shortcuts);clearTimeout(undoTimer);clearTimeout(timer);emit('viewChange',false)})
defineExpose({requestSourceLeave,requestExit:(exit:()=>void)=>dismiss(exit),flush:async()=>{
  if(importer.value?.busy||coverBusy.value||modal.value==='edit'&&busy.value)throw Error('正在保存漫画，请稍后再离开')
  await reader.value?.flush()
}})
</script>

<template>
<ComicReader v-if="reading" ref="reader" :generation="generation" :comic="reading.comic" :start-chapter="reading.chapter" :start-page="reading.page" :start-offset="reading.offset" @close="closeReader"/>
<section v-show="!reading" class="books-space cm-space" @dragover="dragOver($event)" @drop="drop($event)" @dragleave="dragLeave" @dragend="over='';dragging=[]">
  <header v-if="!detail" class="cm-top">
    <nav aria-label="漫画空间功能"><button v-for="(label,key) in tabs" :key="key" :aria-current="tab===key?'page':undefined" @click="switchTab(key)">{{label}}</button></nav>
    <div class="cm-actions">
      <button aria-label="漫画存储" title="漫画存储和完整备份" @click="modal='storage'"><HardDrive/>存储管理</button>
      <template v-if="tab==='shelf'"><button :disabled="!libraryReady" :aria-pressed="organizing" @click="organizing?reset():organizing=true"><CheckSquare/>{{organizing?'完成整理':'整理漫画'}}</button>
        <button class="primary" :disabled="!libraryReady" @click="showImport()"><Plus/>导入漫画</button></template>
    </div>
  </header>
  <div v-if="error&&!modal&&!batch" class="cm-error" role="alert">{{error}}<button class="icon" @click="error=''"><X/></button></div>
  <div v-if="(message||lastMove&&tab==='shelf'&&!detail)&&!modal&&!batch" class="cm-toast cm-actions" role="status">
    <span v-if="message">{{message}}</span>
    <button v-if="lastMove&&tab==='shelf'&&!detail" :disabled="busy" @click="undoOrganization">撤销上次整理</button>
  </div>
  <ComicDetail v-if="detail" ref="detailPane" :generation="generation" :comic="detail" @back="back" @read="(ch?:string,p?:number,o?:number)=>read(detail.id,ch,p,o)" @edit="edit" @rescan="showImport(undefined,undefined,'',detail.id)" @relink="relink(detail.id)" @refresh="refresh" @notice="notify"/>
  <ComicNetwork v-if="tab!=='shelf'" ref="comicNetwork" v-show="!detail" :inactive="!!detail" @manage="switchTab('sources')" @updates="switchTab('updates')" @downloads="switchTab('downloads')" @import="showImport()" :tab="tab" :library="data" @refresh="refresh" @open="open" @read="read" @trash="locateTrash"/>
  <div v-else v-show="!detail" class="cm-layout">
    <Teleport to="#shelf-navigation" :disabled="!useRail">
    <aside v-show="!detail&&!reading" class="cm-aside library-nav" :class="{'shelf-dock':useRail}" aria-label="漫画空间"
      @dragleave="dragLeave">
      <h1 v-if="!useRail">漫画空间</h1>
      <ShelfShortcuts :items="links" :hide-counts="!libraryReady" :current="shelf" @select="selectShelf">
        <ShelfFolders v-if="libraryReady" ref="folderBrowser" v-model="folderQuery" comic>
          <template #categoriesActions><button aria-label="新建漫画分类" title="新建漫画分类" @click="newFolder('category')"><Plus/></button></template>
          <template #groupsActions><button aria-label="新建漫画分组" title="新建漫画分组" @click="newFolder('group_name')"><Plus/></button></template>
          <template v-for="t in types" :key="t.key" #[t.slot]>
            <div v-for="name in matchingFolders(t)" :key="name" class="cm-node shelf-node" :class="{target:over===t.key+':'+name}" @dragleave="dragLeave" @dragover="dragOver($event,t.key+':'+name)" @drop="drop($event,t.key,name)">
              <button class="books-category" :aria-pressed="shelf===t.key+':'+name" :title="name||'未'+t.label" @click="selectShelf(t.key+':'+name)">
                <component :is="t.icon"/><span>{{name||'未'+t.label}}</span><small>{{live.filter(c=>c[t.key]===name).length}}</small>
              </button>
              <button v-if="name" class="books-group-edit" :aria-label="'重命名'+name"
                :title="'管理'+t.label" @click="newFolder(t.key,name)"><PenLine/></button>
            </div>
          </template>
        </ShelfFolders>
      </ShelfShortcuts>
      <p v-if="!useRail" class="cm-muted cm-drag-help">拖动封面到分类或分组<br/>按 Ctrl 或 Shift 多选</p>
    </aside>
    </Teleport>
    <div class="cm-library">
    <div class="cm-main" ref="main">
      <div v-if="recent.length&&live.length>=4&&shelf==='all'&&!q&&!chips.length" class="cm-continue" :inert="organizing">
        <div class="cm-actions"><h2>继续阅读</h2><button class="cm-end cm-link" @click="selectShelf('recent')">全部记录 ›</button></div>
        <div class="cm-recent"><button v-for="c in recent" :key="c.id" @click="read(c.id)">
          <img v-if="!failed.has(c.id)" :src="cover(c)" alt="" @error="failed.add(c.id)"/><BookOpen v-else/>
          <span class="cm-resume-info">
            <b :title="c.title">{{c.title}}</b>
            <span class="cm-current" :title="c.current_title||undefined"><span>{{c.current_title||'继续阅读'}}</span><small v-if="pageLabel(c)">{{pageLabel(c)}}</small></span>
            <progress :value="c.read_count" :max="Math.max(1,c.count)" :aria-label="c.title+' 的阅读进度'"/>
            <small>已读 {{c.read_count}} / {{c.count}} 话</small>
          </span>
        </button></div>
      </div>
      <div v-if="shelf!=='all'" class="cm-scope">
        <button class="shelf-back" title="返回全部漫画" aria-label="返回全部漫画" @click="selectShelf('all')"><ArrowLeft/></button>
        <h2 :title="currentShelf">{{currentShelf}}</h2>
        <small>{{visible.length}} 部</small>
      </div>
      <div class="cm-library-head">
      <div class="cm-actions cm-tools cm-library-tools">
        <div class="books-segments" role="group" aria-label="漫画阅读状态"><button v-for="(label,key) in statusLabels" :key="key" :aria-pressed="key==='all'?!filters.status?.length:!!filters.status?.includes(key)" @click="filters.status=key==='all'?[]:[key]">{{label}}</button></div>
        <div class="cm-find cm-end">
          <Search/><input ref="findInput" type="search" v-model="q" placeholder="搜索漫画、作者或标签" aria-label="搜索漫画">
          <button v-if="q" aria-label="清空搜索" @click="q='';findInput?.focus()"><X/></button>
        </div>
        <ShelfFilter v-model="filters" v-model:open="filtersOpen" :fields="filterFields" :results="visible.length" comic @clear="clearFilters"/>
        <div class="shelf-sort"><AppSelect v-model="sort" :options="sorts" label="漫画排序"/></div>
        <ShelfViewPicker v-model:view="view" v-model:density="density" :columns="columns" comic/>
      </div>
      <div v-if="chips.length" class="library-refinements">
        <button v-for="o in chips" :key="o.key+o.value" @click="filters[o.key]=filters[o.key].filter(v=>v!==o.value)">
          <span :title="o.label">{{o.label}}</span><X/>
        </button>
        <button @click="clearFilters">清空筛选</button>
      </div>
      </div>
      <div v-if="!visible.length" class="cm-empty cm-no-results" role="status">
        <template v-if="!libraryReady"><GalleryVerticalEnd/><LibraryListStatus class="ui" :lists="[comicList]"/></template>
        <template v-else-if="q.trim()||chips.length">
          <Search/><h2>{{q.trim()?'没找到相关漫画':'没有符合筛选条件的漫画'}}</h2>
          <p>{{q.trim()?'试试其他书名、作者或标签。':'试试减少筛选条件。'}}</p>
          <div class="cm-actions">
            <button v-if="shelf!=='all'&&q.trim()" class="primary" @click="searchAll">在全部漫画中搜索</button>
            <button :class="{primary:shelf==='all'||!q.trim()}" @click="resetFilters">{{q.trim()?chips.length?'清空搜索和筛选':'清空搜索':'清空筛选'}}</button>
          </div>
        </template>
        <template v-else-if="shelf==='all'">
          <GalleryVerticalEnd/><h2>把第一部漫画放进来</h2>
          <div class="cm-actions"><button class="primary" :disabled="!libraryReady" @click="showImport()">导入本地漫画</button><button @click="switchTab('discover')">发现漫画</button></div>
        </template>
        <template v-else-if="shelf==='new'"><Sparkles/><h2>目前没有新增章节</h2><button @click="switchTab('updates')">前往我的追更</button></template>
        <template v-else>
          <Trash2 v-if="shelf==='trash'"/><Folder v-else/>
          <h2>{{shelf==='trash'?'回收站是空的':'这里还没有漫画'}}</h2>
          <p v-if="shelf==='trash'">移入回收站的漫画可在这里恢复。</p>
          <p v-else-if="shelf.includes(':')">从全部漫画中拖动封面到左侧{{shelf.startsWith('category:')?'分类':'分组'}}，也可以批量整理。</p>
          <p v-else-if="shelf==='favorites'">点封面旁的爱心，收藏喜欢的漫画。</p>
          <button @click="selectShelf('all')">查看全部漫画</button>
        </template>
      </div>
      <div v-else ref="gallery" class="cm-grid" @keydown="moveByKey" :class="{list:view==='rows'}" :data-view="view" :style="gridStyle">
        <article v-for="c in visible" :key="c.id" :data-comic="c.id" :class="{selected:selected.includes(c.id)}"
          @click="clickRow(c,$event)" :draggable="!c.trashed" @dragstart="drag($event,c)">
          <button class="cm-cover" :aria-pressed="organizing||c.trashed?selected.includes(c.id):undefined" :title="c.title"
            :aria-label="(organizing||c.trashed?'选择 ':'阅读 ')+c.title" @click="toggle(c,$event)">
            <img v-if="!failed.has(c.id)" loading="lazy" decoding="async" :draggable="false" :src="cover(c)" @error="failed.add(c.id)" alt=""/>
            <span v-else class="cm-placeholder" aria-hidden="true">
              <GalleryVerticalEnd/><b v-if="view==='cover'">{{c.title}}</b><small>封面暂不可用</small>
            </span>
            <em v-if="organizing" class="cm-choice"><Check v-if="selected.includes(c.id)"/></em>
            <em v-else-if="!c.trashed&&coverLabel(c)" :title="coverLabel(c)">{{coverLabel(c)}}</em>
          </button>
          <div class="cm-card-info">
            <div class="cm-identity">
              <button class="cm-link cm-name" :aria-label="(organizing||c.trashed?'选择 ':'查看详情 ')+c.title"
                :title="c.title+(organizing||c.trashed?'':' · 查看详情')" @click="toggle(c,$event,true)">{{c.title}}</button>
              <small class="cm-byline" :title="byline(c)">{{byline(c)}}</small>
            </div>
            <div v-if="view==='rows'" class="cm-location">
              <span class="cm-current" :title="c.current_title||sourceLabel(c)">
                <span>{{c.current_title||(c.status==='done'?'全部看完':c.read_count?'已开始阅读':'尚未开始')}}</span>
                <small v-if="pageLabel(c)">{{pageLabel(c)}}</small>
              </span>
              <small class="cm-extra" :title="extraInfo(c)">{{extraInfo(c)}}</small>
            </div>
            <div v-if="view!=='cover'" class="cm-read-meter">
              <div class="cm-meter-label" :title="[c.current_title,pageLabel(c)].filter(Boolean).join(' · ')">
                <small><span>已读 </span>{{c.read_count}} / {{c.count}} 话</small>
                <small v-if="view==='grid'&&pageLabel(c)" class="cm-page">{{pageLabel(c)}}</small>
              </div>
              <progress :value="c.read_count" :max="Math.max(1,c.count)" :aria-label="c.title+' 的阅读进度'"/>
            </div>
          </div>
          <button v-if="c.trashed&&!organizing" class="cm-restore" :aria-label="'恢复漫画 '+c.title" @click="change([c.id],{trashed:false})">恢复</button>
          <button v-else-if="!organizing" class="icon cm-heart" :aria-label="(c.favorite?'取消收藏 ':'收藏 ')+c.title"
            :aria-pressed="!!c.favorite" @click="change([c.id],{favorite:!c.favorite})"><Heart :fill="c.favorite?'currentColor':'none'"/></button>
        </article>
      </div>
    </div>
    <div v-if="organizing" class="cm-batch cm-actions" role="group" aria-label="批量整理漫画">
      <strong aria-live="polite">已选 {{selected.length}} 部</strong>
      <button :disabled="!visible.length||busy" @click="selectAll">{{visible.length&&selected.length===visible.length?'取消全选':'全选'}}</button>
      <template v-if="selected.length">
        <button v-if="shelf==='trash'" :disabled="busy" @click="change(selected,{trashed:false})">恢复漫画</button>
        <template v-else>
          <button v-for="t in types" :key="t.key" :disabled="busy" @click="organize(t.key)">移至{{t.label}}</button>
          <button :disabled="busy" @click="organize('status')">阅读状态</button>
          <button v-if="picked.some(c=>!c.favorite)" :disabled="busy" @click="change(selected,{favorite:true})">收藏</button>
          <button v-if="picked.some(c=>c.favorite)" :disabled="busy" @click="change(selected,{favorite:false})">取消收藏</button>
          <button class="cm-remove" aria-label="移入回收站" title="移入回收站" :disabled="busy" @click="organize('trashed')"><Trash2/><span>移入回收站</span></button>
        </template>
      </template>
      <button class="icon cm-end" aria-label="退出漫画整理" title="退出整理" :disabled="busy" @click="reset"><X/></button>
    </div>
    </div>
    <div v-if="over==='files'" class="cm-drop">松开即可预览漫画</div>
  </div>
  <ComicBatchDialog v-if="batch" ref="batchDialog" :field="batch.field" :items="batch.items" :busy="busy"
    :folders="batchFolder?lists[batchFolder]:[]" :error="modal?'':error" @create="batchFolder&&newFolder(batchFolder)"
    @close="closeBatch" @save="submitBatch"/>
  <ComicImport v-if="modal==='import'" ref="importer" :items="data" :categories="lists.category" :groups="lists.group_name" @close="closeModal" @finish="imported" @trash="locateTrash"/>
  <FolderEditor v-else-if="modal==='folder'" v-model="form.name" comic :kind="folderLabel"
    :original="form.previous" :hint="'每部漫画只能属于一个'+folderLabel+'。可从全部漫画拖动封面来整理。'"
    :removal="'该'+folderLabel+'下的漫画将移入未'+folderLabel+'，漫画和阅读记录都会保留。'"
    :busy="busy" :error="error" save-label="保存" @close="closeModal" @save="saveFolder"
    @remove="deleteFolder(form.kind,form.previous)"/>
  <dialog v-else-if="modal" ref="dialog" class="cm-dialog" :class="{'cm-import':modal==='storage'}" aria-labelledby="cm-dialog-title" aria-modal="true" @cancel.prevent="closeModal">
      <header><h2 id="cm-dialog-title">{{modal==='edit'?'编辑漫画':'漫画存储'}}</h2><button class="icon" aria-label="关闭窗口" :disabled="busy||coverBusy" @click="closeModal"><X/></button></header>
      <div class="cm-dialog-body">
        <div v-if="error" ref="editError" role="alert" tabindex="-1" class="cm-error">{{error}}</div>
        <template v-if="modal==='edit'">
          <label v-for="(label,key) in editFields" :key="key"><span>{{label}}
            <small v-if="key==='category'||key==='group_name'">{{fieldLength(form[key])}} / 200
              {{fieldLength(form[key])>200?(form[key]===detail[key]?'保留原名，整理前请先缩短':'已超出上限'):''}}</small></span>
            <input v-model.trim="form[key]" :aria-label="label" :disabled="busy" :list="'cm-'+key"/></label>
          <datalist v-for="t in types" :id="'cm-'+t.key"><option v-for="n in lists[t.key]" :value="n"/></datalist>
          <label>连载状态<select v-model="form.completed" :disabled="busy"><option :value="null">未标注</option><option :value="0">连载中</option><option :value="1">已完结</option></select></label>
          <label>自定义封面<input type="file" accept="image/png,image/jpeg,image/webp" :disabled="busy||coverBusy" @change="chooseCover"/></label>
          <img v-if="form.custom_cover" style="width:80px;max-height:108px;object-fit:contain" :src="'data:image/jpeg;base64,'+form.custom_cover" alt="封面预览"/>
          <label>简介<textarea rows="4" v-model="form.description" :disabled="busy"/></label>
        </template>
        <ComicStorage v-else @refresh="failed.clear();refresh()"/>
      </div>
      <footer><button class="cm-end" :disabled="busy||coverBusy" @click="closeModal">{{modal==='storage'?'关闭':'取消'}}</button><button v-if="modal==='edit'" class="primary" :disabled="busy||coverBusy||overLimit" @click="change([form.id],form)">保存</button></footer>
  </dialog>
  <dialog ref="discardDialog" class="cm-dialog" aria-labelledby="cm-discard-title" @cancel.prevent="resolveEdit(false)" @keydown.tab="cycleDialogFocus">
    <header><h2 id="cm-discard-title">放弃未保存的漫画资料？</h2></header>
    <div class="cm-dialog-body">本次对漫画资料{{form.custom_cover?'和封面':''}}的修改尚未保存。</div>
    <footer><button autofocus class="primary" @click="resolveEdit(false)">继续编辑</button><button @click="resolveEdit(true)">放弃修改</button></footer>
  </dialog>
</section>
</template>
