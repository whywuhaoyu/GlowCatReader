<script setup lang="ts">
import Cover from "./Cover.vue"
import CoverWorkshop from "./CoverWorkshop.vue"
import DualDesk from './DualDesk.vue'
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {Smartphone,ListTree,FilePlus,Heart,Globe2,Download,Pause,Bookmark,Pin,BookOpen,Check,SlidersHorizontal,Settings2,ChevronDown,Clock,Copy,Ellipsis,Folder,FolderPlus,Layers,LocateFixed,Plus,Pencil,RotateCcw,Search,Trash2,Palette,X,ArrowDown,ArrowUp,ArrowLeft,Info,Tags,FolderInput,FolderMinus,BookMarked,Quote} from 'lucide-vue-next'
import {useLibraryList} from '../library_list'
import LibraryListStatus from './LibraryListStatus.vue'
import {api,ApiError} from '../api'
import type {Category} from '../material_types'
import type {Book,BookAnnotation,BookChapter,BookDetail,BookGroup,BookMark,ImageAnchor} from '../book_types'
import {useShelf,normalize,sorts,statusOptions,recentTime,bookProgressText,displayDate,duration,type Shelf} from '../book_shelf'
import BookShelfFolders from './BookShelfFolders.vue'
import FolderEditor from './FolderEditor.vue'
import ShelfCat from './ShelfCat.vue'
import ShelfShortcuts from './ShelfShortcuts.vue'
import ShelfViewPicker from './ShelfViewPicker.vue'
import ShelfRoom from './ShelfRoom.vue'
import ShelfWalk from './ShelfWalk.vue'
import {activeList,currentList,showStudio,arranged,catalogue,automaticSort} from '../catalogue'
import StudyBar from './StudyBar.vue'
import ShelfBatchBar from './ShelfBatchBar.vue'
import {updateStudy,startTrail,type Trail,useRoomWorkspace,studyImmersive} from '../study'
import ShelfFilter from './ShelfFilter.vue'
import {cycleDialogFocus,leadingItem,revealItem,useShelfSelection} from '../shelf_layout'
import {useBookShelfWindow} from '../book_shelf_window'
import BookShelfImport from './BookShelfImport.vue'
import BookGroupPicker from './BookGroupPicker.vue'
import BookVersions from './BookVersions.vue'
import BookDetails from './BookDetails.vue'
import BookNotePreview from './BookNotePreview.vue'
import BookMetadata from './BookMetadata.vue'
import {novelPath,type NovelResult,type NetworkBook} from '../online'
import {sessions,fromReadingSection,type Hit} from '../discovery'
import DiscoveryPage from './DiscoveryPage.vue'
import WorkPrivacy from './WorkPrivacy.vue'
import {Shield} from 'lucide-vue-next'
import {entryMap,type CenterEntry,type DiscoverEntry} from '../source_center'
import {canShow,inPrivate,shield,privacyVersion,quietReading} from '../privacy'
import NovelNetwork from './NovelNetwork.vue'
import NetworkHeader from './NetworkHeader.vue'
import NovelDetail from './NovelDetail.vue'
import PlatformDirectory from './PlatformDirectory.vue'
import {activePlatform} from '../platforms'
import BookReader from './BookReader.vue'
import AppSelect from './AppSelect.vue'
import '../books.css'
import '../book-shelf.css'

const sections={discover:'发现小说',updates:'我的追更',downloads:'下载管理',platforms:'官方平台',sources:'来源中心'}
type Section='shelf'|keyof typeof sections
const props=defineProps<{
  generation:string
  initialSection?:Section
  initialQuery?:string
  initialShelfState?:unknown
  initialDiscovery?:DiscoverEntry
  initialTrash?:boolean
  initialBookId?:string
  recentReturn?:string
  resultsReturn?:string
  initialDetailId?:string
  fromCatalogue?:boolean
  initialLocateId?:string
  initialImportedIds?:string[]
  initialSourcePage?:number
  initialSourceOffset?:number
  initialMark?:BookAnnotation|BookMark
  initialChapterId?:string
  initialMode?:'review'|'reread'
  initialAssistantIntent?:'question'|'outline'|'draft'
  assistantBeforeClose?:()=>Promise<void>
}>()
const emit=defineEmits<{'study-settings':[family:'novel'|'comic'];phone:[];comics:[ids:string[]];changed:[];'close-preview':[];'view-change':[reading:boolean];'section-change':[section:Section];sources:[entry:CenterEntry];discover:[entry:DiscoverEntry];downloads:[comic:boolean];updates:[comic:boolean];back:[]}>()
const section=ref<Section>(props.initialSection||'shelf')
watch(section,next=>emit('section-change',next))
watch(()=>props.initialSection,next=>{
  if(next&&next!==section.value&&!bookId.value)requestSourceLeave(()=>changeSection(next))
})
const notePreview=ref<{id:string;book?:BookDetail}>()
function previewNote(id:string,book?:BookDetail){notePreview.value={id,book}}
async function openNoteSource(page:number,offset:number,mark?:BookAnnotation){
  const book=notePreview.value?.book
  if(!book||book.id!==(bookId.value||detail.value?.id))return
  notePreview.value=undefined
  await nextTick()
  if(reader.value)await reader.value.jump(page,offset,mark)
  else await open(book.id,page,offset,mark,mark?.chapter_id,undefined,'review')
}
const network=ref<NetworkBook[]>([]),onlineTarget=ref<string|NovelResult>(),switchFrom=ref<NetworkBook>()
const novelPage=ref<InstanceType<typeof NovelNetwork>>()
const onlineVariants=ref<Hit[]>([])
const openedFromRecent=ref(false)
const returnLabel=computed(()=>props.resultsReturn||(detail.value?'返回书籍详情':undefined)||(openedFromRecent.value&&props.recentReturn)||(section.value==='updates'?'返回追更':section.value==='discover'?'返回找书':
  section.value==='downloads'?'返回下载管理':physical.value?'返回书房':'返回书架'))
let networkOrigin:HTMLElement|undefined
function rememberNetworkOrigin(){
  const button=document.activeElement
  if(button instanceof HTMLElement&&button.closest('.novels,.discovery-page'))networkOrigin=button
}
const privacyTarget=ref<Book>()
function requestSourceLeave(next:()=>void){next()}
const allowed=(book:Book)=>canShow(book,'novel',inPrivate.value?'private':'library')
const onShelf=computed(()=>[...books.value,...network.value.filter(b=>!b.removed)].filter(allowed))
const inTrash=computed(()=>[...trashBooks.value,...network.value.filter(b=>b.removed)].filter(allowed))
function togglePrivate(){
  if(shield.value)return
  inPrivate.value=!inPrivate.value
  switchShelf('all')
}
function savedPrivacy(){
  privacyTarget.value=undefined
  clearSelection()
  emit('changed')
}
function markLater(book:NetworkBook){
  return marked(book,'later')||toggleFlag(book,'later')
}
async function switchFromReader(){
  const id=bookId.value
  if(!id)return
  try{
    const item=await api<NetworkBook>(novelPath(id))
    if(id!==bookId.value)return
    bookId.value=''
    switchSource(item)
  }catch(e){error.value=fail(e)}
}
function changeSection(next:Section){
  if(next==='sources'){emit('sources',{filter:'novel'});return}
  inPrivate.value=false
  openRevision++;detail.value=null;panel.value=false
  error.value='';networkOrigin=undefined
  section.value=next;menu.value=false;context.value=null;onlineTarget.value=undefined;switchFrom.value=undefined
  clearSelection()
  if(next==='shelf')void load()
}
function switchSource(b:NetworkBook){
  changeSection('discover');switchFrom.value=b
}
function showOnline(id:string|NovelResult,variants:Hit[]=[]){
  rememberNetworkOrigin()
  onlineVariants.value=variants
  context.value=null;onlineTarget.value=id
}
async function readOnline(id:string,page?:number,offset?:number,chapterId?:string){
  onlineTarget.value=undefined
  await open(id,page,offset,undefined,chapterId)
}
async function networkChanged(addedId?:string){
  // 恢复已成功，列表回读前立即续读也应使用在架状态。
  const restored=addedId&&network.value.find(b=>b.id===addedId&&b.removed)
  if(restored){
    restored.removed=false
    restored.removed_at=null
    restored.follow=false
  }
  if(addedId&&typeof onlineTarget.value==='object'){
    const item=onlineTarget.value
    sessions.novel.bindShelf(item,addedId)
    onlineTarget.value={...item,book_id:addedId,removed:false}
    onlineVariants.value=onlineVariants.value.map(row=>row.source===item.source&&row.url===item.url?
      {...row,book_id:addedId,removed:false}:row)
  }
  await load()
  if(section.value==='updates')await novelPage.value?.refresh()
  emit('changed')
}
const books=ref<Book[]>([]),trashBooks=ref<Book[]>([]),categories=ref<Category[]>([]),bookId=ref('')
const batchSize=2000,restoring=ref(false),trashDone=ref(0)
const multiTrash=computed(()=>trashDone.value+removeTargets.value.length>batchSize)
const trashBusy=ref(false),removeTargets=ref<Book[]>([]),removeError=ref('')
const versions=ref<InstanceType<typeof BookVersions>>()
const removeFile=computed(()=>removeTargets.value.length===1?versions.value?.sourceFile(removeTargets.value[0].id):'')
let openRevision=0
const reader=ref<InstanceType<typeof BookReader>>()
const groupDialog=ref(false),editingGroup=ref<BookGroup|null>(null),groupName=ref(''),groupError=ref('')
const ungroupedCount=computed(()=>onShelf.value.filter(book=>!book.group_ids.length).length)
const editTitleInput=ref<HTMLInputElement>()
const coverBusy=ref(false),editError=ref(''),coverNotice=ref('')
const coverWorkshop=ref<InstanceType<typeof CoverWorkshop>>()
const coverTargets=ref<Book[]>([])
const editing=ref<Book|null>(null),editTitle=ref(''),editAuthor=ref(''),editCategory=ref(''),editStatus=ref<Book['status']>('want')
const fail=(e:unknown)=>e instanceof Error?e.message:'操作未完成，请重试。'
const idPath=(id:string)=>encodeURIComponent(id)
function cleanFilters(keys:string[]){
  for(const key of keys){
    const allowed=new Set(fields.value[key].options.map(o=>o.value))
    if(filters.value[key])filters.value[key]=filters.value[key].filter(id=>allowed.has(id))
  }
}
const localList=useLibraryList('本地书',signal=>Promise.all([
  api<{items:Book[]}>('/books',undefined,signal),api<{items:Book[]}>('/books/trash',undefined,signal),
  api<Category[]>('/books/categories',undefined,signal),api<{items:BookGroup[]}>('/books/groups',undefined,signal)
]),([list,trash,cats,bookGroups])=>{
  if(![list.items,trash.items,cats,bookGroups.items].every(Array.isArray))throw Error()
  books.value=list.items;trashBooks.value=trash.items;categories.value=cats;groups.value=bookGroups.items
  cleanFilters(['category','group'])
  if(!['all','unclassified'].includes(selectedCategory.value)&&!cats.some(c=>c.id===selectedCategory.value))selectedCategory.value='all'
  if(!['all','ungrouped'].includes(selectedGroup.value)&&!activeGroup.value)selectedGroup.value='all'
})
const onlineList=useLibraryList('网络书',signal=>api<{items:NetworkBook[]}>('/online-books',undefined,signal),remote=>{
  if(!Array.isArray(remote.items))throw Error()
  network.value=remote.items
  cleanFilters(['source'])
})
const lists=[localList,onlineList]
const localReady=computed(()=>localList.state.value==='ready')
watch(localList.state,state=>{
  if(state!=='failed')return
  books.value=[];trashBooks.value=[];groups.value=[];categories.value=[]
  menu.value=false;context.value=null;undoToken.value='';clearSelection()
})
watch(onlineList.state,state=>{
  if(state==='failed'){network.value=[];context.value=null}
})
const loading=computed(()=>lists.some(list=>list.state.value==='loading'))
const incomplete=computed(()=>lists.some(list=>list.state.value==='failed'))
async function load(initialId?:string,action:'read'|'details'|'locate'='read'){
  error.value=''
  const revision=openRevision
  const local=localList.reload(),online=onlineList.reload()
  if(initialId){
    // 从首页打开图书、详情或定位新书只依赖对应来源，不等待另一份列表。
    await (initialId.startsWith('web-')?online:local)
    if(!unmounted&&!bookId.value&&revision===openRevision){
      if(action==='read')await open(initialId,props.initialSourcePage,props.initialSourceOffset,props.initialMark,props.initialChapterId,undefined,props.initialMode,!!props.recentReturn)
      else if(action==='details'){
        // 从藏书卡返回原书架，最近阅读沿用首页自己的显示范围。
        const catalog=initialId.startsWith('web-')?network.value:books.value
        const item=catalog.find(b=>b.id===initialId&&!b.removed&&canShow(b,'novel',props.fromCatalogue?'library':'recent'))
        if(item){details(item);previewFromHome=!props.fromCatalogue}
        else error.value=props.fromCatalogue?'这本书已不在当前书架中。':'这本书已不在最近阅读中，请刷新后重试。'
      }else if(onShelf.value.some(b=>b.id===initialId)||inTrash.value.some(b=>b.id===initialId))await locate(initialId)
      else error.value='没有找到这本书，请刷新书架后重试。'
    }
  }
  await Promise.all([local,online])
}
function showImported(ids:string[]){
  imported.value=ids
  switchShelf('imported')
}
let unmounted=false
function startGroup(group:BookGroup|null=null){editingGroup.value=group;groupName.value=group?.name||'';groupError.value='';groupDialog.value=true}
function closeGroup(){if(!groupBusy.value)groupDialog.value=false}
const groupEdited=computed(()=>editingGroup.value?.name!==groupName.value.trim())
const groupRemoval=computed(()=>{
  const group=editingGroup.value
  if(!group)return ''
  const trashed=trashBooks.value.filter(b=>b.group_ids.includes(group.id)).length
  return '将解除 '+group.count+' 本在架书籍及 '+trashed+' 本回收站书籍的分组关联。书籍、文件和阅读记录都会保留。'
})
async function saveGroup(){
  if(groupBusy.value||!groupName.value.trim())return
  groupBusy.value=true;groupError.value=''
  try{
    const path=editingGroup.value?'/'+idPath(editingGroup.value.id)+'/update':''
    const saved=await api<BookGroup>('/books/groups'+path,{generation:props.generation,name:groupName.value.trim()})
    await load()
    groupDialog.value=false
    if(assignment.value?.action==='add'){
      groupQuery.value=''
      picked.value.push(saved.id)
      void nextTick(()=>assignDialog.value?.querySelector<HTMLInputElement>('input[value="'+CSS.escape(saved.id)+'"]')?.focus())
    }else if(assignment.value?.action==='move'){
      target.value=saved.id
      void nextTick(()=>assignDialog.value?.querySelector<HTMLElement>('.app-select-trigger')?.focus())
    }
    else{
      folders.value?.revealGroup()
      notice.value='分组已保存。'
    }
  }catch(e){groupError.value=fail(e)}finally{groupBusy.value=false}
}
async function deleteGroup(){
  if(!editingGroup.value||groupBusy.value)return
  groupBusy.value=true;groupError.value=''
  try{const id=editingGroup.value.id;await api('/books/groups/'+idPath(id)+'/delete',{generation:props.generation});if(selectedGroup.value===id)selectedGroup.value='all';await load();groupDialog.value=false;notice.value='分组已删除，书籍仍保留在书架中。'}catch(e){groupError.value=fail(e)}finally{groupBusy.value=false}
}
const titleLength=computed(()=>Array.from(editTitle.value.trim()).length)
const authorLength=computed(()=>Array.from(editAuthor.value.trim()).length)
const titleProblem=computed(()=>!titleLength.value?'请输入书名':titleLength.value>200?'书名超出 '+(titleLength.value-200)+' 个字':'')
const authorProblem=computed(()=>authorLength.value>200?'作者超出 '+(authorLength.value-200)+' 个字':'')
function edit(book:Book){
  if(book.source_id){showOnline(book.id);return}
  if(showTrash.value||book.removed||trashBusy.value)return
  editError.value=''
  coverNotice.value=''
  editing.value=book
  editTitle.value=book.title
  editAuthor.value=book.author
  editCategory.value=book.category_id||''
  editStatus.value=book.status
  editGroups.value=[...book.group_ids]
  void nextTick(()=>editTitleInput.value?.focus())
}
const editPicker=ref<InstanceType<typeof BookGroupPicker>>()
const discardDraft=ref<{changes:string;exit?:()=>void}>()
function changedFields(){
  const book=editing.value
  if(!book)return ''
  const fields:string[]=[]
  if(editTitle.value.trim()!==book.title)fields.push('书名')
  if(editAuthor.value.trim()!==book.author)fields.push('作者')
  if(editCategory.value!==(book.category_id||''))fields.push('分类')
  if(editStatus.value!==book.status)fields.push('阅读状态')
  if(editGroups.value.length!==book.group_ids.length||editGroups.value.some(id=>!book.group_ids.includes(id))||
      editPicker.value?.hasDraft())fields.push('分组')
  return fields.join('、')
}
function closeEdit(){
  if(busy.value||coverBusy.value||trashBusy.value||discardDraft.value)return
  const changes=changedFields()
  if(changes)discardDraft.value={changes}
  else editing.value=null
}
// 桌面关闭请求也要检查尚未交给书架的输入，包含正在核对的批量修改。
function requestExit(exit:()=>void){
  if(reader.value?.guardNoteExit(exit))return
  if(compare.value&&dual.value?.saving)return
  if(discardDraft.value||removeTargets.value.length||busy.value||coverBusy.value||trashBusy.value||metadataDialog.value?.saving)return
  if(privacyTarget.value){privacyTarget.value=undefined;return}
  if(coverTargets.value.length){coverWorkshop.value?.requestExit(()=>requestExit(exit));return}
  const count=metadataDialog.value?.manualChanges
  const changes=count?count+' 本书的手动修改':changedFields()
  if(changes)discardDraft.value={changes,exit}
  else exit()
}
function discardEdits(){
  const current=discardDraft.value
  if(!current)return
  discardDraft.value=undefined
  if(current.exit)current.exit()
  else editing.value=null
}
function coverApplied(message:string,updated?:Book){
  coverTargets.value=[]
  if(updated){
    books.value=books.value.map(item=>item.id===updated.id?updated:item)
    if(editing.value?.id===updated.id)editing.value=updated
    if(detail.value?.id===updated.id)detail.value=updated
    emit('changed')
  }
  if(editing.value)coverNotice.value=message
  else notice.value=message
}
async function saveBook(){
  if(!editing.value||busy.value||coverBusy.value||trashBusy.value||titleProblem.value||authorProblem.value)return
  busy.value=true
  editError.value=''
  try{
    const saved=await api<Book>('/books/'+idPath(editing.value.id)+'/update',{
      generation:props.generation,title:editTitle.value.trim(),author:editAuthor.value.trim(),
      category_id:editCategory.value||null,status:editStatus.value,group_ids:editGroups.value
    })
    books.value=books.value.map(book=>book.id===saved.id?saved:book)
    editing.value=null
    await load()
    emit('changed')
  }catch(e){editError.value=fail(e)}
  finally{busy.value=false}
}
function removedDate(book:Book){return book.removed_at?new Date(book.removed_at).toLocaleDateString('zh-CN',{month:'2-digit',day:'2-digit'})+' 移入':'已移入回收站'}
function removedTime(book:Book){return book.removed_at?new Date(book.removed_at).toLocaleString('zh-CN'):'移入时间未记录'}
function requestRemove(items:Book[]){
  if(showTrash.value||busy.value||coverBusy.value||groupBusy.value||trashBusy.value)return
  restoring.value=false;trashDone.value=0
  removeTargets.value=items.filter(book=>!book.removed&&(!book.source_id||items.length===1));removeError.value=''
}
function cancelRemove(){
  if(trashBusy.value)return
  removeTargets.value=[]
  removeError.value=''
}
function applyTrashResult(items:Book[],removed:boolean){
  const ids=new Set(items.map(book=>book.id))
  books.value=[...books.value.filter(book=>!ids.has(book.id)),...(removed?[]:items)]
  trashBooks.value=[...trashBooks.value.filter(book=>!ids.has(book.id)),...(removed?items:[])]
  groups.value=groups.value.map(group=>({...group,count:books.value.filter(book=>book.group_ids.includes(group.id)).length}))
}
async function removeBooks(){
  if(trashBusy.value||!removeTargets.value.length)return
  const ids=removeTargets.value.slice(0,batchSize).map(book=>book.id)
  trashBusy.value=true;removeError.value=''
  try{
    if(ids.length===1&&ids[0].startsWith('web-')){
      await api(novelPath(ids[0])+'/visibility',{generation:props.generation,enabled:false})
      removeTargets.value=[];await load();emit('changed');return
    }
    const result=await api<{items:Book[]}>(restoring.value?'/books/restore':'/books/remove',{generation:props.generation,book_ids:ids})
    applyTrashResult(result.items,!restoring.value)
    trashDone.value+=result.items.length
    removeTargets.value=removeTargets.value.slice(ids.length)
    selectedBooks.value=removeTargets.value.map(b=>b.id)
    if(editing.value&&ids.includes(editing.value.id))editing.value=null
    notice.value=trashDone.value+(restoring.value?' 本书籍已恢复到原书架，分类和阅读记录已保留。':' 本书籍已移入回收站，可随时恢复。')
    await load();emit('changed')
  }catch(e){removeError.value=organizeProblem(e,ids.length)}finally{trashBusy.value=false}
}
async function restoreBooks(ids:string[]){
  if(trashBusy.value||!ids.length)return
  if(ids.length>batchSize){
    const selected=new Set(ids)
    restoring.value=true;trashDone.value=0;removeError.value=''
    removeTargets.value=trashBooks.value.filter(b=>selected.has(b.id))
    return
  }
  trashBusy.value=true;error.value=''
  try{
    if(ids.length===1&&ids[0].startsWith('web-')){
      await api(novelPath(ids[0])+'/visibility',{generation:props.generation,enabled:true})
      await load();emit('changed');return
    }
    const result=await api<{items:Book[]}>('/books/restore',{generation:props.generation,book_ids:ids})
    applyTrashResult(result.items,false);selectedBooks.value=[];notice.value=result.items.length+' 本书籍已恢复到原书架，分类和阅读记录已保留。'
    await load();emit('changed')
  }catch(e){error.value=fail(e)}finally{trashBusy.value=false}
}
const readingMode=ref<'review'|'reread'>()
const shelfArea=ref<HTMLElement>(),lastOpened=ref(''),located=ref(''),sourceAnnotation=ref<BookAnnotation>(),sourceImage=ref<ImageAnchor>()
const locateTrigger=ref<HTMLButtonElement>()
let previousScroll=0,previousSide=0,lastFlash=0,fromLibrarySearch=false
let previousAnchor:{id:string;offset:number}|undefined
function bookRow(id:string){
  return shelfArea.value?.querySelector<HTMLElement>('[data-book="'+CSS.escape(id)+'"]')
}
function rememberShelf(id:string){
  rememberFocus()
  previousScroll=listArea()?.scrollTop||0
  previousSide=sideArea()?.scrollTop||0
  const list=gallery.value
  const neighbor=list&&leadingItem(list,id)
  const row=neighbor&&bookRow(neighbor)
  previousAnchor=list&&neighbor&&row?{id:neighbor,offset:row.getBoundingClientRect().top-list.getBoundingClientRect().top}:undefined
}
function sideArea(){return shelfArea.value?.querySelector<HTMLElement>('.books-categories')}
function listArea(){return shelfArea.value?.querySelector<HTMLElement>('.books-grid,.shelf-list,.shelf-versions')}
async function highlightBook(id:string,scrollTo=true){
  if(!id)return
  if(physical.value){chooseBook(id);await roomPane.value?.focusBook();return}
  if(scrollTo)await mountBook(id)
  const row=bookRow(id)
  if(!row)return
  if(scrollTo)row.scrollIntoView({block:'center'})
  // 定位只提示书籍位置，不修改勾选和键盘焦点。
  located.value=id
  window.clearTimeout(lastFlash)
  lastFlash=window.setTimeout(()=>{located.value=''},3500)
}
async function restoreShelf(list:HTMLElement,id:string){
  list.scrollTop=previousScroll;syncScroll()
  // 默认按最近阅读排序，刚读的书可能已排到首位。用同屏邻书恢复原浏览区，不追着新排序回到顶部。
  const anchor=previousAnchor
  if(anchor&&visible.value.some(b=>b.id===anchor.id)){
    await mountBook(anchor.id)
    await nextTick()
    const neighbor=bookRow(anchor.id)
    if(neighbor){
      const bounds=list.getBoundingClientRect()
      const box=neighbor.getBoundingClientRect()
      const offset=Math.min(Math.max(32-box.height,anchor.offset),bounds.height-32)
      list.scrollTop+=box.top-bounds.top-offset
      syncScroll()
      await nextTick()
      const current=bookRow(id),rect=current?.getBoundingClientRect()
      const top=list.querySelector('thead th')?.getBoundingClientRect().bottom??bounds.top
      return rect&&rect.bottom>top+12&&rect.top<bounds.bottom-12?current:undefined
    }
  }
  // 查阅范围外的藏书后留在原浏览区。用户可用“定位上本书”主动跳到书的位置。
  if(fromLibrarySearch)return
  // 书架打开及重复版本列表仍然定位到刚读过的书。
  await mountBook(id)
  return revealItem(list,id,'nearest')
}
async function back(){
  lastOpened.value=bookId.value;bookId.value=''
  if(openedFromRecent.value){emit('back');return}
  await load();emit('changed');await nextTick()
  if(section.value!=='shelf'){
    if(document.activeElement===document.body){
      const target=networkOrigin?.isConnected?networkOrigin:document.querySelector<HTMLElement>('.novel-nav [aria-current=page]')
      target?.focus({preventScroll:true})
    }
    networkOrigin=undefined
    return
  }
  if(detail.value)return
  if(physical.value){chooseBook(lastOpened.value);void roomPane.value?.focusBook();fromLibrarySearch=false;return}
  const list=listArea(),side=sideArea()
  if(side)side.scrollTop=previousSide
  const row=list&&await restoreShelf(list,lastOpened.value)
  const fallback=locateTrigger.value||studyBar.value?.moreTrigger||searchInput.value
  if(shelf.value==='duplicates'&&document.activeElement===document.body)row?.querySelector<HTMLButtonElement>('.version-open')?.focus({preventScroll:true})
  else restoreFocus(row,fallback)
  if(fromLibrarySearch&&document.activeElement===document.body)
    fallback?.focus({preventScroll:true})
  fromLibrarySearch=false
  if(row)void highlightBook(lastOpened.value,false)
}
async function openSearchResult(id:string,target?:import('../book_types').ReadingTarget){
  await open(id,target?.page,target?.offset,target?.mark,target?.chapterId,undefined,target?.mode)
  fromLibrarySearch=bookId.value===id
}
function manageFlag(book:Book,key:'pin'|'favorite'|'later'|'paused'){
  if(!toggleFlag(book,key))error.value='无法保存书架偏好，请检查本机存储。'
  context.value=null
}
async function flush(){if(importer.value?.working)throw new Error('请先结束文件选择、扫描或导入。');if(locked.value||metadataDialog.value?.saving)throw new Error('正在导入或保存书籍，请稍候。');await reader.value?.flush()}
async function open(id:string,page?:number,offset?:number,mark?:BookAnnotation|BookMark,chapterId?:string,fragment?:string,mode?:'review'|'reread',fromRecent=false){
  if(busy.value||coverBusy.value||groupBusy.value||trashBusy.value)return
  const revision=++openRevision
  error.value=''
  if(section.value!=='shelf')rememberNetworkOrigin()
  try{
    // 刚完成导入时，本地列表可能还在刷新。按书籍来源查详情，避免把本地 ID 发给网书接口。
    const book=onShelf.value.find(item=>item.id===id)||inTrash.value.find(item=>item.id===id)
      ||await api<Book>(id.startsWith('web-')?novelPath(id):'/books/'+idPath(id))
    if(revision!==openRevision)return
    if(!allowed(book)&&!fromReadingSection(book,'novel',section.value)&&!(switchFrom.value?.id===id&&canShow(book,'novel','private'))&&!canShow(book,'novel','search')&&!canShow(book,'novel','recent')){
      error.value='这本书在当前显示范围外。'
      return
    }
    if(!bookId.value){rememberShelf(id);chooseBook(id)}
    openedFromRecent.value=fromRecent
    readingMode.value=mode
    sourceChapter.value=chapterId
    sourceFragment.value=fragment
    sourceAnnotation.value=mark&&'body' in mark?mark:undefined
    sourceImage.value=mark&&'image_anchor' in mark?mark.image_anchor:undefined
    if(mode==='review'&&detail.value?.id===id)detailPlace.value=detailPane.value?.place()
    else detail.value=null
    context.value=null;sourcePage.value=page;sourceOffset.value=offset
    if(book.removed){section.value='shelf';switchShelf('trash');notice.value='这本书已在回收站，请先恢复后再阅读。';return}
    if(!organizing.value&&selectedBooks.value.length===1&&selectedBooks.value[0]===id)clearSelection()
    bookId.value=id
  }catch(e){if(revision===openRevision){bookId.value='';error.value=fail(e)}}
}
watch(()=>props.initialBookId,id=>{if(id)void open(id,props.initialSourcePage,props.initialSourceOffset,props.initialMark,props.initialChapterId,undefined,props.initialMode)})
watch(bookId,id=>emit('view-change',!!id),{immediate:true})
const groups=ref<BookGroup[]>([]),organizing=ref(false),selectedBooks=ref<string[]>([]),groupBusy=ref(false)
const busy=ref(false),error=ref(''),notice=ref(''),menu=ref(false),editGroups=ref<string[]>([])
const {sourceNames,editions,sortKey,marked,toggleFlag,shelf,showTrash,imported,selectedCategory,selectedGroup,direct,search,filters,sort,direction,ancestors,categoryName,categoryOptions,groupNames,categoryCounts,fields,chips,recent,added,duplicates,activeGroup,visible:baseVisible,setSort,resetFilters}=useShelf(onShelf,inTrash,categories,groups)
const pickedList=computed(()=>activeList('novel'))
const visible=computed(()=>arranged(baseVisible.value,'novel',inPrivate.value||showTrash.value||shelf.value==='duplicates'))
const canArrange=computed(()=>!inPrivate.value&&!showTrash.value&&shelf.value!=='duplicates')
const listOrder=computed(()=>canArrange.value&&!!pickedList.value&&!pickedList.value.rules.length)
const manualOrder=computed(()=>canArrange.value&&!listOrder.value&&catalogue.value.novel.manual)
function selectSort(key:string){
  if(listOrder.value)return
  if(!canArrange.value||automaticSort('novel'))setSort(key)
}
const catalogueOrder=()=>!pickedList.value&&shelf.value==='all'&&!chips.value.length&&!search.value&&!inFolder.value?baseVisible.value.map(w=>w.id):undefined
function openCatalogue(page:import('../catalogue').PageName){
  const items=visible.value
  const current=items.some(w=>w.id===roomChoice.value)?roomChoice.value:items[0]?.id
  showStudio('novel',current,page,catalogueOrder())
}
async function applyList(id:string,target?:string){
  walk.value=undefined
  studyImmersive.value=false
  switchShelf('all')
  currentList.novel=id
  if(!target)return
  updateStudy('novel',{physical:true,poses:true})
  await nextTick()
  chooseBook(target)
  await nextTick()
  roomPane.value?.focusBook()
}
const folders=ref<InstanceType<typeof BookShelfFolders>>(),importer=ref<InstanceType<typeof BookShelfImport>>()
type DetailTab='info'|'toc'|'sessions'|'bookmarks'|'notes'
const detail=ref<Book|null>(null),detailTab=ref<DetailTab>('info'),metadata=ref<Book[]>([])
const sourceFragment=ref<string>()
const foldersPinned=ref(false),dragFolders=ref(false)
const foldersVisible=computed(()=>foldersPinned.value||dragFolders.value)
function toggleFolders(){
  const closing=foldersVisible.value
  foldersPinned.value=!closing
  if(closing)void nextTick(()=>studyBar.value?.folderButton?.focus({preventScroll:true}))
}
const sourceChapter=ref<string>(),sourcePage=ref<number>(),sourceOffset=ref<number>(),searchInput=ref<HTMLInputElement>(),panel=ref(false),depth=ref(1)
const {view,density,gallery,columns:coverColumns,gridStyle,moveByKey,rememberFocus,restoreFocus,drawn,windowStyle,syncScroll,mountBook}=useBookShelfWindow(visible)
const columns=computed(()=>['title','author','category','group','format','progress','duration',shelf.value==='added'?'created':'recent','source'])
const sortOptions=computed(()=>shelf.value==='added'?sorts.filter(o=>o.value!=='recent'):
  showTrash.value?sorts.map(o=>o.value==='recent'?{...o,label:'最近移入'}:o):sorts)
const filterFields=computed(()=>shelf.value==='reading'
  ?Object.fromEntries(Object.entries(fields.value).filter(([key])=>key!=='status')):fields.value)
const selectable=computed(()=>visible.value.filter(b=>!b.source_id))
const sourceFilter=computed({
  get:()=>filters.value.source?.length>1?null:filters.value.source?.[0]||'',
  set:(value:string|null)=>{filters.value.source=value?[value]:[]}
})
const sourceExpanded=ref(true)
const shelfSources=computed(()=>{
  const counts=new Map<string,number>()
  for(const b of onShelf.value)for(const id of fields.value.source.get(b))counts.set(id,(counts.get(id)||0)+1)
  return fields.value.source.options.map(o=>({...o,count:counts.get(o.value)||0}))
    .filter(o=>o.count||['local','web','fresh','offline'].includes(o.value))
})
function pickSource(value:string){
  const selected=sourceFilter.value===value
  if(shelf.value!=='all'||inFolder.value)browseShelf('all')
  sourceFilter.value=selected?'':value
}
const tabs=computed(()=>[
  {id:'all',label:'全部书籍',icon:BookOpen,n:onShelf.value.length},
  {id:'reading',label:'最近在读',icon:Clock,n:recent.value.length},
  {id:'favorite',label:'我的收藏',icon:Heart,n:onShelf.value.filter(b=>marked(b,'favorite')).length},
  {id:'added',label:'最近导入',icon:FolderPlus,n:added.value.length},
  {id:'later',label:'待读清单',icon:Bookmark,n:onShelf.value.filter(b=>marked(b,'later')).length},
  {id:'paused',label:'暂时搁置',icon:Pause,n:onShelf.value.filter(b=>marked(b,'paused')).length},
  {id:'duplicates',label:'重复书籍',icon:Copy,n:duplicates.value.length},
  {id:'trash',label:'回收站',icon:Trash2,n:inTrash.value.length}
] as const)
const importTrigger=ref<HTMLButtonElement>()
watch(()=>importer.value?.dialog,(open,previous)=>{
  if(previous&&!open)void nextTick(()=>(importTrigger.value||studyBar.value?.importButton)?.focus({preventScroll:true}))
})
const locked=computed(()=>busy.value||trashBusy.value||coverBusy.value||groupBusy.value||!!importer.value?.working||!!folders.value?.busy)
const compare=ref(false),dual=ref<InstanceType<typeof DualDesk>>()
const matchingBooks=computed(()=>compare.value?books.value.filter(b=>!b.removed&&canShow(b,'novel','library')):[])
const modal=computed(()=>!!(compare.value||privacyTarget.value||editing.value||detail.value||coverTargets.value.length||metadata.value.length||groupDialog.value||removeTargets.value.length||folders.value?.dialog||importer.value?.dialog||assignment.value))
const context=ref<{book:Book;x:number;y:number;batch:boolean;scrollTop:number;scrollLeft:number}|null>(null),selectedSet=computed(()=>new Set(selectedBooks.value))
const selection=computed(()=>visible.value.filter(b=>selectedSet.value.has(b.id)))
const selecting=computed(()=>organizing.value||selectedBooks.value.length>0)
// 依据整份结果判断来源与同名书，不能随虚拟窗口滚动而改变标识。
const onlineCount=computed(()=>visible.value.length-selectable.value.length)
const allLabel=computed(()=>onlineCount.value?'全选本地 '+selectable.value.length+' 本':'全选结果')
const sharedTitles=computed(()=>{
  const seen=new Set<string>(),shared=new Set<string>()
  for(const b of visible.value){
    const name=normalize(b.title)
    if(seen.has(name))shared.add(name)
    seen.add(name)
  }
  return shared
})
function sourceName(b:Book){
  return b.source_id?sourceNames.value.get(b.source_id)||b.source_name||'网络书源':'本地图书'
}
function sourceMark(b:Book){
  if(b.source_id)return sourceName(b)
  const prefix=onlineCount.value&&sharedTitles.value.has(normalize(b.title))?'本地':''
  return [editions.value.get(b.id),prefix].filter(Boolean).join(' · ')
}
function coverMark(b:Book){
  if(!sharedTitles.value.has(normalize(b.title)))return sourceMark(b)
  return coverCredit(b)
}
function coverCredit(b:Book){
  return [sourceMark(b),!b.source_id&&b.format.toUpperCase(),b.author].filter(Boolean).join(' · ')
}
function bookInfo(b:Book){
  return [sourceName(b),editions.value.get(b.id),b.author,!b.source_id&&b.format.toUpperCase(),categoryName(b.category_id),groupNames(b)].filter(Boolean).join(' · ')
}
function shortInfo(b:Book){
  return [sourceMark(b),!b.source_id&&b.format.toUpperCase(),b.category_id&&categoryName(b.category_id),b.group_ids.length?groupNames(b):''].filter(Boolean).join(' · ')
}
function subtitle(b:Book){
  if(showTrash.value)return [sourceMark(b),removedDate(b)].filter(Boolean).join(' · ')
  const rows=view.value==='rows'
  const shared=sharedTitles.value.has(normalize(b.title))
  // 宫格留给作者和版本，真实章节位置在悬停说明与图文列表中保留。
  if(!rows&&!shared&&!sourceMark(b)&&!b.author&&recentTime(b))return positionLabel(b)
  const format=!b.source_id&&b.format.toUpperCase()
  return [sourceMark(b),shared&&format,b.author,!shared&&(rows||!b.author)&&format,
    rows&&b.category_id&&categoryName(b.category_id),b.fresh?b.fresh+' 章新内容':''].filter(Boolean).join(' · ')
}
function positionLabel(b:Book){
  if(!recentTime(b))return !b.chapter_count?'尚未开始':b.format==='pdf'?'尚未开始 · 共 '+b.chapter_count+' 页':'尚未开始 · 共 '+b.chapter_count+' 章'
  if(b.current_missing)return '历史章节 · '+(b.current_title||'原站已移除')
  if(b.format==='pdf')return '第 '+Math.max(1,b.state.page||1)+' 页 / 共 '+b.chapter_count+' 页'
  return b.current_title?.trim()||(b.chapter_count?'第 '+(b.state.chapter+1)+' / '+b.chapter_count+' 章':'暂无目录')
}
function roomInfo(b:Book){
  return {
    line:[b.author,sourceMark(b),sharedTitles.value.has(normalize(b.title))&&!b.source_id&&b.format.toUpperCase(),positionLabel(b)].filter(Boolean).join(' · '),
    amount:bookProgressText(b),progress:b.progress,action:recentTime(b)?'继续阅读':'开始阅读'
  }
}
function readLabel(b:Book){
  if(b.status==='read')return '已读'
  if(b.progress)return bookProgressText(b)
  return b.status==='reading'?'在读':'想读'
}
const scopes=[
  {id:'all',label:'全部'},{id:'reading',label:'在读'},{id:'want',label:'想读'},
  {id:'read',label:'已读'},{id:'favorite',label:'收藏'}
] as const
const primaryShelf=computed(()=>shelf.value==='all'||shelf.value==='favorite')
const quickScopes=computed(()=>shelf.value==='reading'?[]:primaryShelf.value?scopes:scopes.filter(item=>item.id!=='favorite'))
const activeScope=computed(()=>{
  if(shelf.value==='favorite')return 'favorite'
  const states=filters.value.status
  return !states?.length?'all':states.length===1?states[0]:null
})
// 快捷筛选保留搜索词、分类和组合条件。多选的阅读状态仍逐项显示，方便单独移除。
const extraChips=computed(()=>chips.value.filter(item=>item.key!=='status'||item.value!==activeScope.value||showTrash.value))
function chooseScope(id:typeof scopes[number]['id']){
  if(locked.value)return
  if(primaryShelf.value)shelf.value=id==='favorite'?'favorite':'all'
  filters.value.status=id==='all'||id==='favorite'?[]:[id]
  context.value=null
}
const title=computed(()=>selectedCategory.value!=='all'?categoryName(selectedCategory.value):selectedGroup.value!=='all'?activeGroup.value?.name||'未分组':shelf.value==='imported'?'本次导入':tabs.value.find(t=>t.id===shelf.value)?.label)
const inFolder=computed(()=>selectedCategory.value!=='all'||selectedGroup.value!=='all')
const scoped=computed(()=>!primaryShelf.value||inFolder.value)
const heading=computed(()=>{
  if(!scoped.value)return '我的书架'
  if(selectedCategory.value!=='all')return categories.value.find(c=>c.id===selectedCategory.value)?.name||'未分类'
  return title.value
})
// 勾选、连选和显式整理都不重挂顶栏或展开侧栏，避免下一次点击落在另一册。
const unified=computed(()=>section.value==='shelf'&&!inPrivate.value&&!showTrash.value&&shelf.value!=='duplicates')
const walk=ref<Trail>()
const walkPane=ref<{keys:(e:KeyboardEvent)=>void}>()
const {physical,selected:roomChoice,choose:chooseBook,roomPane,studyBar,organizeButton,batchTab,reveal:revealBook}=useRoomWorkspace('novel',unified,selecting,
  computed(()=>!!(pickedList.value||search.value||chips.value.length||scoped.value||shelf.value!=='all')),visible,gallery,mountBook,walk)
watch(physical,enabled=>{if(enabled&&selectedBooks.value.length)organizing.value=true})
const hasChildren=computed(()=>selectedCategory.value!=='all'&&categories.value.some(c=>c.parent_id===selectedCategory.value))
// 仅推荐当前书架有藏书的顶级分类。换分类时保留读过的状态、排序和搜索词。
const quickCategories=computed(()=>!primaryShelf.value||!localReady.value?[]:categories.value
  .filter(item=>!item.parent_id&&categoryCounts.value.has(item.id)).slice(0,4))
function pickCategory(id:string){
  if(locked.value)return
  selectedCategory.value=id
  selectedGroup.value='all'
  direct.value=false
  context.value=null
  listArea()?.scrollTo(0,0)
  syncScroll()
}
const noLibrary=computed(()=>showTrash.value?!inTrash.value.length:!onShelf.value.length)
const hasConstraints=computed(()=>!!search.value.trim()||chips.value.length>0||direct.value)
function clearFilters(){filters.value={};direct.value=false}
function clearSearch(){
  search.value=''
  if(studyBar.value)studyBar.value.focus()
  else searchInput.value?.focus()
}
function searchEverywhere(){
  const term=search.value
  browseShelf('all')
  search.value=term
}
const undoDetail=ref(''),undoPrivate=ref(false)
const canUndo=computed(()=>!!undoToken.value&&undoPrivate.value===inPrivate.value&&!showTrash.value)
watch(inPrivate,()=>{notice.value='';error.value=''})
const last=ref(''),undoToken=ref(''),undoRange=ref(''),metadataDialog=ref<InstanceType<typeof BookMetadata>>()
function leave(event:DragEvent){
  if(event.relatedTarget instanceof Node&&(event.currentTarget as HTMLElement).contains(event.relatedTarget))return
  highlight.value='';hint.value='';clearTimeout(expandTimer)
}
let undoTimer=0,noticeTimer=0
watch(notice,value=>{clearTimeout(noticeTimer);if(value)noticeTimer=window.setTimeout(()=>notice.value='',10000)})
function browseShelf(id:Shelf,category='all',group='all'){
  if(!locked.value&&!dragFolders.value)studyBar.value?.finishBrowse()
  switchShelf(id,category,group,organizing.value&&!showTrash.value&&id!=='trash'&&id!=='duplicates')
}
function switchShelf(id:Shelf,category='all',group='all',keepOrganizing=false){
  if(locked.value)return
  currentList.novel=''
  openRevision++;bookId.value='';context.value=null;menu.value=false;panel.value=false
  // 整理时浏览分组仍是勾选操作，visible 的监听只保留新范围内的书。
  if(!keepOrganizing)clearSelection()
  selectedCategory.value=category;selectedGroup.value=group;shelf.value=id
  resetFilters();error.value='';notice.value=''
  listArea()?.scrollTo(0,0);syncScroll()
}
function clearSelection(){
  selectedBooks.value=[];last.value='';organizing.value=false;located.value=''
}
const selectFromSpace=useShelfSelection(()=>selectable.value,()=>selectedBooks.value,()=>locked.value||!!modal.value,ids=>{
  selectedBooks.value=ids
  last.value=ids.at(-1)||''
  located.value=''
})
function toggleOrganizing(){
  if(organizing.value){clearSelection();return}
  located.value=''
  organizing.value=true
}
function selectAll(toggle=false){
  last.value='';located.value=''
  selectedBooks.value=toggle&&selection.value.length===selectable.value.length?[]:selectable.value.map(b=>b.id)
}
watch([search,filters,direct,sort,direction],()=>{listArea()?.scrollTo(0,0);syncScroll()},{deep:true})
watch(visible,list=>{
  const ids=new Set(list.map(b=>b.id))
  selectedBooks.value=selectedBooks.value.filter(id=>ids.has(id))
  if(!ids.has(last.value))last.value=''
})
function clickRow(event:MouseEvent,book:Book){
  if(view.value!=='rows'||(event.target as Element).closest('button,input,label'))return
  clickBook(event,book)
}
function clickBook(event:MouseEvent|KeyboardEvent,b:Book,checkbox=false){
  if(locked.value||event instanceof MouseEvent&&event.detail>0&&performance.now()<suppress)return
  located.value=''
  if(b.source_id){
    // 组合选择和整理不能误开网书。独立的「详情」按钮仍可管理该书。
    if(!showTrash.value&&(organizing.value||selectedBooks.value.length>1||checkbox||event.ctrlKey||event.metaKey||event.shiftKey||view.value!=='table'&&selecting.value)){
      notice.value=selecting.value?'网络书籍需单独管理，请点击「详情」查看。':'网络书籍需单独管理，可从「更多操作」查看。'
      if(event.currentTarget instanceof HTMLElement)event.currentTarget.focus({preventScroll:true})
      return
    }
    if(view.value==='table'&&!showTrash.value){
      clearSelection()
      if(event.currentTarget instanceof HTMLElement)event.currentTarget.focus({preventScroll:true})
      return
    }
    if(showTrash.value)showOnline(b.id)
    else void open(b.id)
    return
  }
  const i=visible.value.findIndex(row=>row.id===last.value),j=visible.value.indexOf(b)
  if(event.shiftKey&&i>=0){
    const ids=visible.value.slice(Math.min(i,j),Math.max(i,j)+1).filter(b=>!b.source_id).map(b=>b.id)
    selectedBooks.value=event.ctrlKey?[...new Set([...selectedBooks.value,...ids])]:ids
    return
  }
  last.value=b.id
  if(checkbox||event.ctrlKey||event.metaKey||event.shiftKey||organizing.value||(view.value!=='table'&&selecting.value)){
    selectedBooks.value=selectedSet.value.has(b.id)?selectedBooks.value.filter(id=>id!==b.id):[...selectedBooks.value,b.id]
    if(!selectedBooks.value.length)last.value=''
  }else if(view.value==='table'||showTrash.value)selectedBooks.value=[b.id]
  else void open(b.id)
}
const contextMenu=ref<HTMLElement>()
const menuBooks=computed(()=>{
  const menu=context.value
  if(!menu)return []
  return menu.batch&&selectedSet.value.has(menu.book.id)?selection.value:[menu.book]
})
const batchMenu=computed(()=>menuBooks.value.length>1)
const flags=[
  {id:'pin',icon:Pin,title:'置顶',off:'取消置顶'},
  {id:'favorite',icon:Heart,title:'收藏',off:'取消收藏'},
  {id:'later',icon:Bookmark,title:'待读',on:'加入待读',off:'移出待读'},
  {id:'paused',icon:Pause,title:'搁置',on:'暂时搁置',off:'恢复在读'}
] as const
function flagLabel(book:Book,flag:typeof flags[number]){
  return marked(book,flag.id)?flag.off:'on' in flag?flag.on:flag.title
}
let menuTrigger:HTMLElement|null=null
function closeMenu(){
  context.value=null
}
function focusMenuTrigger(){
  if(menuTrigger?.isConnected)menuTrigger.focus({preventScroll:true})
}
function returnFromMenu(){
  closeMenu()
  focusMenuTrigger()
}
function beforeMenuAction(event:MouseEvent){
  // 原生对话框会记住 showModal 时的焦点。先回到书封，避免关窗后焦点落在已移除的菜单里。
  if((event.target as Element).closest('button'))focusMenuTrigger()
}
function moveInMenu(event:KeyboardEvent){
  if(!contextMenu.value||event.altKey||event.metaKey||event.ctrlKey)return
  const buttons=Array.from(contextMenu.value.querySelectorAll<HTMLButtonElement>('button:enabled'))
  const index=buttons.indexOf(document.activeElement as HTMLButtonElement)
  if(index<0)return
  let next=index
  switch(event.key){
    case 'Home':next=0;break
    case 'End':next=buttons.length-1;break
    case 'ArrowUp':case 'ArrowLeft':next--;break
    case 'ArrowDown':case 'ArrowRight':next++;break
    case 'Tab':
      if(event.shiftKey?index===0:index===buttons.length-1){
        event.preventDefault()
        returnFromMenu()
      }
      return
    default:return
  }
  event.preventDefault()
  buttons[(next+buttons.length)%buttons.length].focus()
}
function onShelfScroll(){
  syncScroll()
  const menu=context.value,el=gallery.value
  // 聚焦书封时产生的滚动通知可能晚于菜单到达。只有位置再次变化才收起。
  if(menu&&el&&(el.scrollTop!==menu.scrollTop||el.scrollLeft!==menu.scrollLeft))closeMenu()
}
function menuButton(book:Book){
  return {
    disabled:locked.value,title:'更多操作','aria-label':'更多操作：'+book.title,
    'aria-description':coverCredit(book),'aria-expanded':!batchMenu.value&&context.value?.book.id===book.id
  }
}
function more(event:MouseEvent|KeyboardEvent,book:Book){
  if(locked.value)return
  const trigger=event.currentTarget as HTMLElement,keyboard=event instanceof KeyboardEvent
  const fromButton=event.type==='click'
  if(fromButton&&!batchMenu.value&&context.value?.book.id===book.id){closeMenu();return}
  // 右键遵循多选范围。行内的「更多」始终只管理这一本。
  const batch=!fromButton&&selection.value.length>1&&selectedSet.value.has(book.id)
  menuTrigger=keyboard?event.target as HTMLElement:fromButton||trigger.matches('tr,.room-book')?trigger:trigger.querySelector('.books-cover')
  const rect=(menuTrigger||trigger).getBoundingClientRect()
  const x=keyboard?rect.left+12:fromButton?rect.right+6:event.clientX
  const y=keyboard?rect.top+12:fromButton?rect.top:event.clientY
  const top=Math.max(8,(trigger.closest('.books-space')?.getBoundingClientRect().top||0)+4)
  context.value={book,x,y,batch,scrollTop:gallery.value?.scrollTop||0,scrollLeft:gallery.value?.scrollLeft||0}
  void nextTick(()=>{
    const popup=contextMenu.value
    if(!popup||context.value?.book.id!==book.id)return
    popup.style.maxHeight=Math.max(90,innerHeight-top-10)+'px'
    const rightLimit=innerWidth-popup.offsetWidth-10
    const left=x>rightLimit?(fromButton?rect.left:x)-popup.offsetWidth-6:x
    context.value.x=Math.max(8,Math.min(left,rightLimit))
    context.value.y=Math.max(top,Math.min(y,innerHeight-popup.offsetHeight-10))
    popup.scrollTop=0
    popup.querySelector('button')?.focus({preventScroll:true})
  })
}
// 首页预览只追踪最初打开的详情。阅读、编辑、换源后继续走各自原来的返回路径。
const detailPane=ref<InstanceType<typeof BookDetails>>()
const detailPlace=ref<ReturnType<InstanceType<typeof BookDetails>['place']>>()
function openFromDetail(id:string,page?:number,offset?:number,mark?:BookAnnotation|BookMark){
  return open(id,page,offset,mark,mark&&'chapter_id' in mark?mark.chapter_id:undefined,undefined,mark?'review':undefined)
}
let previewFromHome=false
watch([detail,onlineTarget],([book,online])=>{
  if(!online)onlineVariants.value=[]
  if(!book)detailPlace.value=undefined
  if(!book&&!online)previewFromHome=false
},{flush:'sync'})
function closeDetail(){
  const home=previewFromHome
  detail.value=null
  onlineTarget.value=undefined
  if(home)emit('close-preview')
}
function details(b:Book,tab:DetailTab='info'){
  if(b.source_id){showOnline(b.id);return}
  detailTab.value=tab;detail.value=b
}
function openChapter(id:string,chapter:BookChapter){
  void open(id,chapter.index+1,0,undefined,undefined,chapter.fragment)
}
function clickTitle(event:MouseEvent,b:Book){
  if(locked.value||event.detail>0&&performance.now()<suppress)return
  if(selecting.value||showTrash.value||event.ctrlKey||event.metaKey||event.shiftKey)clickBook(event,b)
  else details(b)
}
async function refresh(deleted?:string,created?:string){
  if(selectedCategory.value===deleted)selectedCategory.value='all'
  await load()
  if(created&&assignment.value?.action==='category'){
    target.value=created
    void nextTick(()=>assignDialog.value?.querySelector<HTMLElement>('.app-select-trigger')?.focus())
  }
  if(detail.value)detail.value=books.value.find(b=>b.id===detail.value?.id)||null
  emit('changed')
}
async function locate(id:string){
  detail.value=null
  if(![...onShelf.value,...inTrash.value].some(b=>b.id===id))await load()
  switchShelf(inTrash.value.some(b=>b.id===id)?'trash':'all')
  await nextTick()
  highlightBook(id)
}
type Action='category'|'add'|'remove'|'move'|'clear'|'status'
type Change={action:Action;category_id?:string|null;group_ids?:string[];source_group_id?:string;status?:Book['status']}
type Batch={generation:string;data:Change;items:Book[];folders:string;done:number;results:{count:number;changed:number;token:string}[]}
const assignment=ref<{action:Action;items:Book[];error:string;groups?:string[];batch?:Batch}|null>(null)
const batch=computed(()=>assignment.value?.batch)
const batchCount=computed(()=>Math.ceil((batch.value?.items.length??changeCount.value)/batchSize))
const undoBatch=computed(()=>batch.value?.results.at(-1)?.token===undoToken.value&&!!undoToken.value)
function folderSnapshot(cats:Category[],list:BookGroup[]){
  return JSON.stringify([cats.map(c=>[c.id,c.name,c.parent_id]),list.map(g=>[g.id,g.name])])
}
function organizeProblem(e:unknown,count:number){
  if(e instanceof ApiError&&e.status===422){
    const field=Array.isArray(e.detail)&&e.detail.find(d=>d.loc?.includes('book_ids')&&d.type==='too_long')
    const limit=Number(field?.ctx?.max_length)
    if(limit>0)return '单次最多 '+limit+' 本，本批选择了 '+count+' 本。请缩小选书范围。'
    return '本批 '+count+' 本未能提交，请核对选择范围和整理目标。'
  }
  const message=fail(e)
  return message.length>180||!(message.match(/[\u4e00-\u9fff]/))?'未收到可确认的结果，请核对书架后重试。':message
}
const target=ref<string|null>(null),picked=ref<string[]>([])
const assignDialog=ref<HTMLDialogElement>()
const groupQuery=ref('')
const groupChoices=computed(()=>{
  const q=normalize(groupQuery.value)
  return q?groups.value.filter(g=>normalize(g.name).includes(q)):groups.value
})
const labels={category:'移动到分类',add:'加入分组',remove:'移出当前分组',move:'移至其他分组',clear:'移出所有分组',status:'修改阅读状态'}
const vShelfModal={
  mounted(el:HTMLDialogElement){
    el.showModal()
    el.querySelector<HTMLElement>('.group-search,.app-select-trigger:enabled,.shelf-group-picks input:enabled,.shelf-create')?.focus()
  },
  beforeUnmount(el:HTMLDialogElement){el.close()}
}
function assign(action:Action,items:Book[],preset?:Change){
  items=items.filter(b=>!b.source_id&&!b.removed)
  if(!items.length||locked.value)return
  const current=(b:Book)=>action==='status'?b.status:action==='category'?b.category_id||'':null
  const start=current(items[0])
  // 混合选区没有共同值。空字符串只表示明确的「未分类」。
  target.value=items.every(b=>current(b)===start)?start:null
  if(preset?.action==='category')target.value=preset.category_id||''
  if(preset?.action==='move')target.value=preset.group_ids?.[0]||null
  picked.value=preset?.group_ids?.slice()||[]
  groupQuery.value=''
  assignment.value={action,items,error:'',groups:preset?.group_ids}
}
const memberships=computed(()=>{
  const counts=new Map<string,number>()
  if(assignment.value?.action==='add'){
    for(const b of assignment.value.items)for(const id of b.group_ids)counts.set(id,(counts.get(id)??0)+1)
  }
  return counts
})
const otherGroups=computed(()=>groups.value.filter(g=>g.id!==selectedGroup.value).map(g=>({value:g.id,label:g.name})))
const pendingChange=computed<Change|null>(()=>{
  const a=assignment.value
  if(!a)return null
  if(a.batch)return a.batch.data
  const action=a.action,id=target.value
  if(action==='remove')return {action,group_ids:a.groups}
  if(action==='category')return id===null?null:{action,category_id:id||null}
  if(action==='status')return id?{action,status:id as Book['status']}:null
  if(action==='add')return picked.value.length?{action,group_ids:picked.value}:null
  if(action==='move')return id?{action,source_group_id:selectedGroup.value,group_ids:[id]}:null
  return {action}
})
function changesBook(b:Book,data:Change){
  switch(data.action){
    case 'category':return b.category_id!==data.category_id
    case 'add':return data.group_ids?.some(id=>!b.group_ids.includes(id))
    case 'remove':return data.group_ids?.some(id=>b.group_ids.includes(id))
    case 'clear':return b.group_ids.length>0
    case 'status':return b.status!==data.status
    case 'move':return !!data.source_group_id&&b.group_ids.includes(data.source_group_id)&&data.source_group_id!==data.group_ids?.[0]
  }
}
const changeCount=computed(()=>{
  const data=pendingChange.value
  return data?assignment.value?.items.filter(b=>changesBook(b,data)).length??0:0
})
function closeAssignment(){
  if(locked.value)return
  const step=batch.value
  if(step&&step.done<step.items.length){
    notice.value='已处理 '+step.done+' 本，剩余 '+(step.items.length-step.done)+' 本未确认。'
    selectedBooks.value=step.items.slice(step.done).map(b=>b.id).filter(id=>availableLocal.value.has(id))
  }
  assignment.value=null
}
const availableLocal=computed(()=>new Set(selectable.value.map(b=>b.id)))
async function submitAssignment(){
  const a=assignment.value,data=pendingChange.value
  if(!a||locked.value||!data||!changeCount.value)return
  if(!a.batch&&changeCount.value>batchSize){
    a.batch={generation:props.generation,data,items:a.items.filter(b=>changesBook(b,data)),
      folders:folderSnapshot(categories.value,groups.value),done:0,results:[]}
  }
  const step=a.batch
  const items=step?step.items.slice(step.done,step.done+batchSize):a.items
  if(await organize(items,data)&&(!step||step.done===step.items.length))assignment.value=null
}
async function verifyBatch(step:Batch,items:Book[]){
  const [list,cats,groupList]=await Promise.all([
    api<{items:Book[]}>('/books'),api<Category[]>('/books/categories'),api<{items:BookGroup[]}>('/books/groups')
  ])
  const current=new Map(list.items.map(b=>[b.id,b]))
  if(props.generation!==step.generation||step.folders!==folderSnapshot(cats,groupList.items)||items.some(b=>{
    const now=current.get(b.id)
    return !now||now.removed||now.source_id||now.status!==b.status||now.category_id!==b.category_id||
      JSON.stringify(now.group_ids)!==JSON.stringify(b.group_ids)
  })){
    await load()
    throw Error('书架、分类或分组已变化，请关闭窗口并重新核对剩余书籍。')
  }
}
function resultAction(data:Change,status?:string){
  if(status)return '设为「'+status+'」'
  if(data.action==='category')return '移至分类「'+categoryName(data.category_id||null)+'」'
  const names=(data.group_ids||[]).map(id=>groups.value.find(g=>g.id===id)?.name).filter(Boolean)
  if(!names.length)return labels[data.action]
  const where=names.length===1?'「'+names[0]+'」':'「'+names[0]+'」等 '+names.length+' 个分组'
  return (data.action==='add'?'加入':data.action==='remove'?'移出':'移至')+where
}
async function organize(items:Book[],data?:Change){
  if(!localReady.value||locked.value||showTrash.value||(!data&&!canUndo.value))return
  const scope=inPrivate.value,step=batch.value
  if(data){
    if(items.length>batchSize&&!assignment.value){assign(data.action,items,data);return}
    items=items.filter(b=>!b.source_id&&!b.removed&&changesBook(b,data))
    if(!items.length){notice.value='所选书籍已在目标位置，无需更改。';return}
  }
  if(assignment.value)assignment.value.error=''
  groupBusy.value=true;error.value=''
  try{
    if(step&&data)await verifyBatch(step,items)
    const result=await api<{items:Book[];groups:BookGroup[];changed:number;undo_token:string|null}>('/books/organize'+(data?'':'/undo'),
      {generation:step?.generation||props.generation,...(data?{book_ids:items.map(b=>b.id),...data}:{token:undoToken.value})})
    const updated=new Map(result.items.map(b=>[b.id,b]))
    books.value=books.value.map(b=>updated.get(b.id)||b);groups.value=result.groups
    const status=data?.action==='status'?statusOptions.find(item=>item.value===data.status)?.label:undefined
    if(step&&data){
      step.done+=items.length
      step.results.push({count:items.length,changed:result.changed,token:result.undo_token||''})
      notice.value='已分 '+step.results.length+' 批处理 '+step.done+' 本，共更改 '+step.results.reduce((sum,r)=>sum+r.changed,0)+' 本'+(status?'，已设为「'+status+'」。':'。')
    }else{
      if(step&&undoBatch.value)step.done-=step.results.pop()!.count
      notice.value=data?result.changed+' 本书已'+resultAction(data,status)+(data.action==='remove'&&result.items.some(b=>b.group_ids.length)?'，其他分组仍保留。':'。')
        :undoRange.value?'已撤销'+undoRange.value+'。':'已撤销上次整理。'
    }
    clearTimeout(undoTimer);undoToken.value=result.undo_token||''
    undoRange.value=step&&data?'第 '+step.results.length+' 批 '+result.changed+' 本':''
    undoPrivate.value=scope
    undoDetail.value=undoToken.value?notice.value:''
    if(scope!==inPrivate.value)notice.value=''
    if(undoToken.value)undoTimer=window.setTimeout(()=>{undoToken.value='';undoDetail.value=''},10000)
    emit('changed')
    return true
  }catch(e){
    const message=organizeProblem(e,items.length)
    if(!data)undoToken.value=''
    if(assignment.value)assignment.value.error=message
    else{error.value=message;await loadAfterError()}
    return false
  }finally{groupBusy.value=false}
}
async function loadAfterError(){const message=error.value;await load();error.value=message||error.value}
function startImport(kind:'file'|'folder'|DragEvent,drop=''){
  if(!localReady.value||locked.value||showTrash.value||modal.value||bookId.value||document.querySelector('[aria-modal=true]'))return
  menu.value=false;panel.value=false
  const [type,id]=drop.split(':')
  const cat=type==='cat'?id:type==='group'?'':selectedCategory.value
  const group=type==='group'?id:type==='cat'?'':selectedGroup.value
  void importer.value?.start(kind,['all','unclassified'].includes(cat)?'':cat,['all','ungrouped'].includes(group)?'':group,typeof kind==='string'?depth.value:1).then(()=>{
    if(typeof kind==='string'&&!importer.value?.dialog)void nextTick(()=>(importTrigger.value||studyBar.value?.importButton)?.focus({preventScroll:true}))
  })
}
let suppress=0,expandTimer=0,origin:{x:number;y:number}|null=null
function rememberOrigin(e:MouseEvent){
  // 放下书时浏览器可能补发 click。下一次按下鼠标已经是新操作。
  if(e.button===0)suppress=0
  origin=(e.target as HTMLElement).closest('[data-book]')?{x:e.clientX,y:e.clientY}:null
}
const dragging=ref<Book[]>([]),highlight=ref(''),hint=ref(''),ghost=ref<HTMLElement>()
function dragStart(event:DragEvent,b:Book){
  const dt=event.dataTransfer
  if(!dt||locked.value||showTrash.value){event.preventDefault();return}
  dragging.value=selectedSet.value.has(b.id)?selection.value:[b]
  dt.setData('application/x-inkdesk-books',String(dragging.value.length));dt.effectAllowed='copyMove'
  if(ghost.value){
    ghost.value.querySelector('span')!.innerText=(dragging.value.length>1?dragging.value.length+' 本 · ':'')+b.title
    dt.setDragImage(ghost.value,16,16)
  }
  context.value=null
}
function resetDrag(){
  if(dragging.value.length)suppress=performance.now()+180
  dragging.value=[];dragFolders.value=false;origin=null;highlight.value='';hint.value='';clearTimeout(expandTimer)
}
function dragTarget(e:DragEvent){
  const dt=e.dataTransfer
  if(!dt||locked.value||modal.value||showTrash.value||loading.value||document.querySelector('[aria-modal=true]'))return
  const el=(e.target as HTMLElement).closest<HTMLElement>('[data-drop]')
  if(!el||el.closest('.books-modal-backdrop,.shelf-context,.filter-sheet'))return
  const key=el.dataset.drop!,[kind,id]=key.split(':'),files=dt.types.includes('Files')
  const source=dt.types.includes('application/x-inkdesk-category')?'category':dt.types.includes('application/x-inkdesk-group')?'group':''
  const name=kind==='cat'?categoryName(id):kind==='group'?groups.value.find(g=>g.id===id)?.name||'未分组':''
  let where='inside',text=''
  if(source){
    if(source==='category'&&kind!=='cat'&&key!=='root'||source==='group'&&kind!=='group'||id==='unclassified'||id==='ungrouped')return
    const rect=el.getBoundingClientRect(),ratio=(e.clientY-rect.top)/rect.height
    if(kind!=='root')where=source==='group'?(ratio<.5?'before':'after'):ratio<.24?'before':ratio>.76?'after':'inside'
    text=where==='inside'?(key==='root'?'移至顶级分类':'成为「'+name+'」的子分类'):'移至「'+name+'」'+(where==='before'?'上方':'下方')
  }else if(files){
    if(!['cat','group','shelf'].includes(kind))return
    text='松开导入到「'+(name||(selectedCategory.value==='all'&&selectedGroup.value==='all'?'全部书籍':title.value))+'」 · 支持 TXT、EPUB、PDF 和文件夹'
  }else if(dragging.value.length&&dt.types.includes('application/x-inkdesk-books')){
    if(origin&&Math.hypot(e.clientX-origin.x,e.clientY-origin.y)<=6)return
    if(!['cat','group','trash'].includes(kind))return
    const op=kind==='trash'?'移入回收站，松开后确认':kind==='cat'?'归入「'+name+'」':id==='ungrouped'?(activeGroup.value?'移出当前分组':'移出所有分组，松开后确认'):(activeGroup.value?'移动到':'加入')+'「'+name+'」'
    text=dragging.value.length+' 本 · '+op
  }else return
  return {key,kind,id,source,where,text,files,el}
}
function over(e:DragEvent){
  // 拖动时浮出分类，保持封面位置不变。整理模式则在固定侧栏中连续操作。
  if(dragging.value.length&&!foldersVisible.value)dragFolders.value=true
  const side=(e.target as HTMLElement).closest('.books-categories')
  if(side&&!modal.value){
    const rect=side.getBoundingClientRect()
    side.scrollTop+=e.clientY<rect.top+32?-16:e.clientY>rect.bottom-32?16:0
  }
  const target=dragTarget(e)
  if(!target){
    highlight.value='';hint.value='';clearTimeout(expandTimer)
    if(e.dataTransfer?.types.includes('Files')){e.preventDefault();e.dataTransfer.dropEffect='none'}
    return
  }
  e.preventDefault()
  e.dataTransfer!.dropEffect=target.files?'copy':'move'
  const mark=target.key+' '+target.where
  if(mark!==highlight.value){
    clearTimeout(expandTimer)
    if(target.kind==='cat')expandTimer=window.setTimeout(()=>folders.value?.expand(target.id),600)
    highlight.value=mark
  }
  hint.value=target.text
}
watch(highlight,mark=>{
  document.querySelectorAll('[data-hover-drop]').forEach(el=>el.removeAttribute('data-hover-drop'))
  if(mark){const [key,where]=mark.split(' ');document.querySelector('[data-drop="'+CSS.escape(key)+'"]')?.setAttribute('data-hover-drop',where)}
})
function drop(e:DragEvent){
  const target=dragTarget(e),items=dragging.value
  resetDrag()
  if(!target)return
  e.preventDefault()
  const {kind,id,source,where,key,files}=target
  if(files){startImport(e,key);return}
  if(source){void folders.value?.reorder(source,e.dataTransfer!.getData('application/x-inkdesk-'+source),id||'root',where);return}
  if(kind==='trash'){requestRemove(items);return}
  if(kind==='cat'){void organize(items,{action:'category',category_id:id==='unclassified'?null:id});return}
  if(id==='ungrouped'){
    if(activeGroup.value)void organize(items,{action:'remove',group_ids:[activeGroup.value.id]})
    else if(items.some(b=>b.group_ids.length))assign('clear',items)
    return
  }
  void organize(items,activeGroup.value?{action:'move',group_ids:[id],source_group_id:activeGroup.value.id}:{action:'add',group_ids:[id]})
}
function keypress(e:KeyboardEvent){
  if(section.value!=='shelf'||activePlatform.value||bookId.value||e.defaultPrevented||e.isComposing||locked.value)return
  const el=e.target as HTMLElement
  // 勾选项被移除、按钮变为禁用时，焦点可能暂时回到 body。交给最上层原生窗口处理 Esc。
  if(document.querySelector('dialog[open]')||el.closest('.filter-sheet'))return
  if(document.querySelector(':popover-open'))return
  if(organizing.value&&batchTab(e))return
  if(walkPane.value&&!modal.value&&!context.value){walkPane.value.keys(e);return}
  if(!modal.value&&!context.value&&studyBar.value&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){
    e.preventDefault();studyImmersive.value=false;void nextTick(()=>studyBar.value?.focus());return
  }
  if(el===searchInput.value){
    if(e.key==='Escape'&&search.value){e.preventDefault();search.value=''}
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){e.preventDefault();searchInput.value?.select()}
    return
  }
  if(e.key==='Escape'){
    resetDrag()
    if(groupDialog.value)closeGroup()
    else if(!modal.value){
      if(context.value||panel.value||menu.value){
        if(context.value)returnFromMenu()
        if(menu.value)importTrigger.value?.focus()
        panel.value=false;menu.value=false
      }
      else if(physical.value&&foldersVisible.value)toggleFolders()
      else if(selecting.value)clearSelection()
      else if(foldersVisible.value)toggleFolders()
    }
    return
  }
  if(context.value||modal.value||el.closest('input:not([type=checkbox]),textarea,select,[contenteditable=true],[role=dialog],.app-select,.filter-sheet')||document.querySelector('[aria-modal=true]'))return
  if(e.ctrlKey||e.metaKey){
    if(e.key.toLowerCase()==='f'){e.preventDefault();searchInput.value?.focus();searchInput.value?.select()}
    if(e.key.toLowerCase()==='a'&&shelf.value!=='duplicates'&&localReady.value&&selectable.value.length){
      e.preventDefault()
      if(physical.value&&!organizing.value)toggleOrganizing()
      selectAll()
    }
    if(e.key.toLowerCase()==='z'&&localReady.value&&canUndo.value){e.preventDefault();void organize([])}
  }
  if(selection.value.length===1&&!showTrash.value){
    if(e.key==='F2'){e.preventDefault();edit(selection.value[0])}
    if(e.key==='Enter'&&!organizing.value&&!el.closest('button,[data-book]')){e.preventDefault();void open(selection.value[0].id)}
  }
}
function outside(event:MouseEvent){
  const target=event.target as HTMLElement
  if(!target.closest('.books-import-wrap,.app-select-menu'))menu.value=false
  if(!target.closest('.shelf-context,[data-book] button[aria-expanded=true]'))context.value=null
}
function shelfState(){
  if(section.value!=='shelf'||bookId.value||inPrivate.value||shield.value||quietReading.value)return
  return {
    family:'novel' as const,generation:props.generation,privacy:privacyVersion.value,
    scope:shelf.value,category:selectedCategory.value,group:selectedGroup.value,direct:direct.value,
    list:currentList.novel,query:search.value,filters:JSON.parse(JSON.stringify(filters.value)) as Record<string,string[]>,
    imported:shelf.value==='imported'?[...imported.value]:[],folders:foldersPinned.value,
    top:listArea()?.scrollTop??0,side:sideArea()?.scrollTop??0,selected:roomChoice.value,last:lastOpened.value
  }
}
async function resumeShelf(state:NonNullable<ReturnType<typeof shelfState>>){
  imported.value=state.imported
  shelf.value=state.scope
  selectedCategory.value=state.category
  selectedGroup.value=state.group
  direct.value=state.direct
  currentList.novel=catalogue.value.lists.some(c=>c.id===state.list)?state.list:''
  search.value=state.query
  filters.value=state.filters
  foldersPinned.value=state.folders
  const revision=openRevision
  await load()
  await nextTick()
  if(unmounted||openRevision!==revision||props.initialShelfState!==state||privacyVersion.value!==state.privacy||inPrivate.value||shield.value||quietReading.value)return
  if(visible.value.some(w=>w.id===state.selected))roomChoice.value=state.selected
  if(onShelf.value.some(w=>w.id===state.last))lastOpened.value=state.last
  const list=listArea(),side=sideArea()
  if(list&&!physical.value){list.scrollTop=state.top;syncScroll()}
  if(side)side.scrollTop=state.side
}
onMounted(()=>{
  window.addEventListener('resize',closeMenu);window.addEventListener('blur',closeMenu)
  window.addEventListener('keydown',keypress);window.addEventListener('pointerdown',outside);window.addEventListener('blur',resetDrag);window.addEventListener('dragend',resetDrag)
  const resume=props.initialShelfState as ReturnType<typeof shelfState>
  if(resume?.family==='novel'&&resume.generation===props.generation&&resume.privacy===privacyVersion.value&&section.value==='shelf'&&
    !props.initialBookId&&!props.initialDetailId&&!props.initialLocateId&&!props.initialTrash&&!props.initialImportedIds?.length&&!inPrivate.value&&!shield.value&&!quietReading.value){
    void resumeShelf(resume)
    return
  }
  if(props.initialTrash)switchShelf('trash')
  else if(props.initialImportedIds?.length)showImported(props.initialImportedIds)
  if(props.initialBookId)void load(props.initialBookId)
  else if(props.initialDetailId)void load(props.initialDetailId,'details')
  else if(props.initialLocateId)void load(props.initialLocateId,'locate')
  else void load()
})
onUnmounted(()=>{
  unmounted=true;openRevision++
  window.removeEventListener('resize',closeMenu);window.removeEventListener('blur',closeMenu)
  window.removeEventListener('keydown',keypress);window.removeEventListener('pointerdown',outside);window.removeEventListener('blur',resetDrag);window.removeEventListener('dragend',resetDrag)
  clearTimeout(lastFlash);clearTimeout(noticeTimer);clearTimeout(undoTimer);clearTimeout(expandTimer);emit('view-change',false)
})
const acceptFiles=computed(()=>localReady.value&&!locked.value&&!showTrash.value&&!modal.value&&!bookId.value&&!loading.value&&!inPrivate.value)
defineExpose({shelfState,applyList,importFromShelf:()=>startImport('file'),searchRange:()=>visible.value.filter(b=>!b.removed).map(b=>'book-'+b.id),acceptFiles,startImport,open:openSearchResult,refresh:load,flush,requestExit,requestSourceLeave})
</script>

<template>
  <DualDesk v-if="compare" ref="dual" :generation="generation" :books="matchingBooks" :initial="roomChoice||visible[0]?.id" @close="compare=false"/>
  <NetworkHeader v-if="!bookId&&(section==='updates'||section==='downloads')" :section="section" family="novel"
    :disabled="locked" @peer="section==='updates'?emit('updates',true):emit('downloads',true)" @switch="changeSection"/>
  <nav v-else-if="!bookId&&section==='platforms'" class="ui novel-nav" aria-label="官方平台功能">
    <button @click="changeSection('discover')">返回发现小说</button>
    <button @click="changeSection('sources')"><Settings2/>来源中心</button>
  </nav>
  <div v-if="!bookId&&section!=='shelf'&&error" class="books-alert" role="alert">{{error}} <button @click="error=''">关闭</button></div>
  <BookReader v-if="bookId" :initial-mode="readingMode" :back-label="returnLabel" :key="bookId" ref="reader" :book-id="bookId" :generation="generation" :groups="groups" :initial-source-page="sourcePage" :initial-source-chapter="sourceChapter" :initial-source-fragment="sourceFragment" :initial-source-offset="sourceOffset" :initial-annotation="sourceAnnotation" :initial-image="sourceImage" :initial-assistant-intent="initialAssistantIntent" :assistant-before-close="assistantBeforeClose" @back="back" @switch-source="switchFromReader" @changed="emit('changed')" @open-material="previewNote">
    <template #assistant="slotProps"><slot name="assistant" v-bind="slotProps"/></template>
    <template #window-controls><slot name="window-controls"/></template>
  </BookReader>
  <PlatformDirectory v-if="section==='platforms'"/>
  <DiscoveryPage v-else-if="section==='discover'" v-show="!bookId" family="novel" :generation="generation" :catalog="[...books,...network]"
    :from="switchFrom" :inactive="!!bookId||!!onlineTarget" :initial="initialDiscovery"
    @sources="emit('sources',$event)" @discover="emit('discover',$event)" @updates="changeSection('updates')" @downloads="changeSection('downloads')"
    @back="emit('back')" @changed="networkChanged" @clear="switchFrom=undefined" :mark-later="markLater" @detail="showOnline" @open="open" @read="(id,chapter,page)=>open(id,page,page===undefined?undefined:0,undefined,chapter)"/>
  <NovelNetwork v-else-if="section==='updates'||section==='downloads'" v-show="!bookId" :inactive="!!bookId" ref="novelPage" :section="section" :generation="generation" :catalog="network"
    @discover="changeSection('discover')"
    @sources="changeSection('sources')" @detail="showOnline" @open="open" @changed="networkChanged"/>
  <section v-else-if="!bookId" ref="shelfArea" class="books-space shelf-space" :class="{'study-browser':unified,'room-browser':physical,'immersion':studyImmersive}" @mousedown.capture="rememberOrigin" @dragover="over" @drop="drop" @dragleave="leave">
    <header v-if="!unified" class="books-heading">
      <div class="shelf-heading-main" :class="{'has-location':scoped||inPrivate}">
        <button v-if="scoped&&!showTrash" class="shelf-back" aria-label="返回全部书籍" title="返回全部书籍" @click="browseShelf('all')"><ArrowLeft/></button>
        <h1 :title="scoped?title:undefined">{{inPrivate&&!scoped?'私密书架':heading}}</h1>
        <small v-if="shelf==='added'" class="shelf-period">近 7 天</small>
        <div v-if="quickScopes.length&&!showTrash" class="shelf-scopes" role="group" aria-label="书架筛选">
          <button v-for="item in quickScopes" :key="item.id" :disabled="locked"
            :aria-pressed="activeScope===item.id" @click="chooseScope(item.id)">{{item.id==='all'&&!scoped&&!inPrivate?'全部书籍':item.label}}</button>
        </div>
        <small v-if="!loading&&!incomplete" class="shelf-total" aria-live="polite">{{shelf==='duplicates'&&visible.length!==duplicates.length?'匹配 ':''}}{{visible.length}} 本</small>
      </div>
      <div class="books-heading-actions">
        <button class="books-action private-toggle" :disabled="locked||shield" :aria-pressed="inPrivate"
          :title="inPrivate?'返回普通书架':'私密书架'" :aria-label="inPrivate?'返回普通书架':'私密书架'" @click="togglePrivate"><Shield/></button>
        <button v-if="lastOpened&&shelf!=='duplicates'&&visible.some(b=>b.id===lastOpened)" ref="locateTrigger" class="shelf-locate" @click="highlightBook(lastOpened)" title="定位上本书" aria-label="定位上本书"><LocateFixed/></button>
        <button ref="organizeButton" v-if="shelf!=='duplicates'" class="books-action" :class="{'is-organizing':organizing}" :aria-pressed="organizing"
          :disabled="locked||!localReady||(!organizing&&!selectable.length)"
          :aria-label="showTrash?(organizing?'完成选择':'批量选择'):(organizing?'完成整理':'整理书架')"
          :title="!organizing&&!selectable.length?'当前没有可批量整理的本地图书':undefined" @click="toggleOrganizing">
          <Check v-if="organizing"/><SlidersHorizontal v-else/>{{showTrash?(organizing?'完成选择':'批量选择'):(organizing?'完成整理':'整理书架')}}
        </button>
      </div>
      <div v-if="!showTrash" class="books-import-wrap">
        <button v-if="!inPrivate" class="books-action shelf-phone" aria-label="手机传书" title="手机传书" :disabled="locked||!localReady" @click="menu=false;emit('phone')"><Smartphone/><span>手机传书</span></button>
        <button ref="importTrigger" class="primary books-action" :aria-expanded="menu" :aria-busy="locked" :title="!localReady?'本地图书尚未载入':locked?'正在处理书架操作':undefined" :disabled="locked||!localReady" @click="menu=!menu"><Plus/>导入书籍</button>
        <div v-if="menu" class="books-menu">
          <button @click="startImport('file')"><FilePlus/>选择文件</button>
          <label class="books-scan-scope">文件夹扫描范围<AppSelect v-model="depth" label="文件夹扫描范围" :options="importer?.depths||[]"/></label>
          <button @click="startImport('folder')"><Folder/>选择文件夹</button>
        </div>
      </div>
      <button v-else class="books-action shelf-return" @click="switchShelf('all')"><BookOpen/>返回书架</button>
    </header>
    <div v-if="inPrivate" class="private-shelf-note">仅在光猫阅读中隐藏，原文件未加密。<button type="button" @click="togglePrivate">退出私密书架</button></div>
    <LibraryListStatus v-if="incomplete||loading&&onShelf.length" class="ui" :lists="lists"/>
    <div v-if="error" class="books-alert" role="alert">{{error}} <button @click="error=''">关闭</button></div>
    <div class="books-content shelf-browser">
      <ShelfWalk v-if="walk&&unified" v-model="walk" ref="walkPane" family="novel" :items="visible" :busy="locked" :describe="roomInfo"
        :paused="modal||!!onlineTarget||!!notePreview||!!context" @close="walk=undefined"
        @jump="(item,t)=>open(item.id,t.page,t.offset,t.mark,t.chapterId,undefined,t.mode)" @detail="details($event)" @read="open($event.id)"/>
      <StudyBar @settings="emit('study-settings','novel')" v-else-if="unified" ref="studyBar" :heading="pickedList?.name||(scoped||shelf!=='all'?title:'全部藏书')||'全部藏书'" :columns="coverColumns"
        :organizing="organizing" :selection="organizing?selection.slice(0,3).map(b=>b.title).join('、')+(selection.length>3?' 等'+selection.length+'本':''):undefined"
        :busy="locked" :can-import="localReady" :can-organize="localReady&&!!selectable.length" :folders="foldersVisible" :count="visible.length"
        v-model:query="search" v-model:view="view" v-model:density="density" @import="startImport('file')" @organize="toggleOrganizing"
        @folders="toggleFolders" @preview="physical?roomPane?.preview():visible[0]&&details(visible[0])">
        <template #back v-if="organizing&&scoped&&!physical">
          <button class="study-tool" aria-label="返回全部书籍" title="返回全部书籍" :disabled="locked" @click="browseShelf('all')"><ArrowLeft/></button>
        </template>
        <template #imports>
          <button @click="startImport('file')"><FilePlus/>选择文件</button>
          <label>扫描层数<AppSelect v-model="depth" label="文件夹扫描范围" :options="importer?.depths||[]"/></label>
          <button @click="startImport('folder')"><Folder/>选择文件夹</button>
          <button @click="emit('phone')"><Smartphone/>手机传书</button>
        </template>
        <template #quick>
          <small>书架筛选</small>
          <button v-for="item in quickScopes" :key="item.id" :disabled="locked" :aria-pressed="activeScope===item.id"
            @click="chooseScope(item.id)">{{item.label}}<Check v-if="activeScope===item.id"/></button>
          <hr v-if="quickScopes.length">
          <button v-if="lastOpened&&visible.some(b=>b.id===lastOpened)" @click="highlightBook(lastOpened)"><LocateFixed/>定位上本书</button>
          <button :disabled="locked||shield" @click="togglePrivate"><Shield/>私密书架</button>
        </template>
        <template #filter><ShelfFilter v-model="filters" v-model:open="panel" :fields="filterFields" :results="visible.length" :direct="direct" @clear="clearFilters"/></template>
        <template #sort>
          <small>{{listOrder?'按清单顺序展示，返回全部后可排序':'排列方式'}}</small>
          <button @click="openCatalogue('手动摆放')" :aria-pressed="manualOrder">手动摆放<Check v-if="manualOrder"/></button>
          <button v-for="o in sortOptions" :key="o.value" :disabled="listOrder" :aria-pressed="!listOrder&&!manualOrder&&sortKey===o.value"
            @click="automaticSort('novel')&&setSort(o.value)">{{o.label}}<Check v-if="!listOrder&&!manualOrder&&sortKey===o.value"/></button>
          <button v-if="!listOrder&&!manualOrder" @click="direction=direction==='asc'?'desc':'asc'">切换为{{direction==='asc'?'降序':'升序'}}<ArrowDown v-if="direction==='asc'"/><ArrowUp v-else/></button>
          <template v-if="catalogue.lists.length">
           <hr><small>清单与智能书架</small>
           <button v-if="pickedList" @click="switchShelf('all')">返回全部藏书</button>
           <button v-for="list in catalogue.lists" :key="list.id" :aria-pressed="list.id===pickedList?.id" :title="list.name" @click="applyList(list.id)"><span>{{list.name}}</span><Check v-if="list.id===pickedList?.id"/></button>
          </template>
        </template>
        <template #more>
          <button :disabled="!visible.length" @click="walk=startTrail('随机漫游',gallery?.scrollTop)">逛逛我的书架</button>
          <button :disabled="!visible.length" @click="walk=startTrail('套书陈列',gallery?.scrollTop)">套书陈列</button>
          <button @click="compare=true" :disabled="!localReady">双书对照</button>
          <hr><small>私人藏书 · 管理可见作品</small>
          <button @click="openCatalogue('藏书卡')">藏书卡与套书</button>
          <button @click="openCatalogue('收藏与清单')">收藏与智能书架</button>
          <button @click="openCatalogue('手动摆放')">手动摆放</button>
          <button @click="openCatalogue('藏书检查')">藏书检查</button>
          <button v-if="pickedList" @click="switchShelf('all')">返回全部书架</button>
          <hr>
          <button @click="startImport('folder')" :disabled="!localReady"><Folder/>导入文件夹</button>
          <label>扫描层数<AppSelect v-model="depth" label="文件夹扫描范围" :options="importer?.depths||[]"/></label>
          <button :disabled="!localReady" @click="emit('phone')"><Smartphone/>手机传书</button>
          <button v-if="lastOpened&&visible.some(b=>b.id===lastOpened)" @click="highlightBook(lastOpened)"><LocateFixed/>定位上本书</button>
          <hr><button :disabled="locked||shield" @click="togglePrivate"><Shield/>私密书架</button>
          <button @click="switchShelf('duplicates')"><Copy/>多版本</button>
          <button @click="switchShelf('trash')"><Trash2/>回收站</button>
        </template>
      </StudyBar>
      <div v-else class="books-toolbar">
        <div class="shelf-folders">
          <button class="shelf-folders-toggle" aria-controls="book-folders" :aria-expanded="foldersVisible"
            :disabled="locked" @click="toggleFolders"><Folder/><span>分类与分组</span><ChevronDown/></button>
          <div v-if="quickCategories.length" class="shelf-categories-strip" role="group" aria-label="常用分类">
            <button :aria-pressed="!inFolder" :disabled="locked" @click="pickCategory('all')">全部馆藏</button>
            <button v-for="item in quickCategories" :key="item.id" :title="item.name" :aria-label="'只看分类 '+item.name"
              :disabled="locked" :aria-pressed="selectedCategory===item.id" @click="pickCategory(item.id)">{{item.name}}</button>
          </div>
        </div>
        <div class="books-filters">
          <label class="books-search shelf-quick-search">
            <Search/><input ref="searchInput" v-model="search" placeholder="书名 作者 来源" title="可搜索书名、作者、来源、版本、格式、分类或分组" aria-label="搜索书架" aria-keyshortcuts="Control+f">
            <button v-if="search" aria-label="清空搜索" @click="clearSearch"><X/></button>
            <kbd v-else aria-hidden="true">Ctrl F</kbd>
          </label>
          <AppSelect v-if="network.length&&showTrash" v-model="sourceFilter" label="书籍来源" class="shelf-source-select"
            :trigger-label="sourceFilter===null?'已选 '+filters.source.length+' 项':undefined"
            :menu-hint="sourceFilter===null?'在筛选中可同时选择多个来源':undefined"
            :options="[{value:'',label:'全部来源'},...fields.source.options]"/>
          <ShelfFilter v-model="filters" v-model:open="panel" :fields="filterFields" :results="visible.length" :direct="direct" @clear="clearFilters"/>
          <template v-if="shelf!=='duplicates'">
            <div class="shelf-sort">
              <AppSelect :model-value="sortKey" label="书籍排序" :options="sortOptions" :disabled="listOrder" :trigger-label="listOrder?'清单顺序':manualOrder?'手动摆放':undefined" @update:model-value="selectSort"/>
              <button class="shelf-icon" :title="direction==='asc'?'当前升序，切换为降序':'当前降序，切换为升序'" aria-label="反转排序" :disabled="listOrder||manualOrder" @click="direction=direction==='asc'?'desc':'asc'"><ArrowUp v-if="direction==='asc'"/><ArrowDown v-else/></button>
            </div>
            <ShelfViewPicker ordinary v-model:view="view" v-model:density="density" :columns="coverColumns"/>
          </template>
        </div>
      </div>
      <div v-if="!walk&&!studyImmersive&&((unified?chips:extraChips).length||hasChildren||direct)" class="shelf-chips library-refinements">
        <label v-if="hasChildren||direct"><input v-model="direct" type="checkbox">仅当前分类</label>
        <button v-for="o in (unified?chips:extraChips)" :key="o.key+o.value" @click="filters[o.key]=filters[o.key].filter(v=>v!==o.value)"><span :title="fields[o.key].label+' · '+o.label">{{fields[o.key].label}} · {{o.label}}</span><X/></button>
        <button v-if="(unified?chips:extraChips).length||direct" @click="clearFilters">清空筛选</button>
      </div>
      <div v-if="!walk||!unified" class="books-layout">
        <aside v-show="foldersVisible&&!studyImmersive" id="book-folders" class="books-categories library-nav" :class="{'drag-folders':dragFolders}"
          aria-label="分类与分组">
          <ShelfShortcuts :items="tabs" :current="selectedCategory==='all'&&selectedGroup==='all'&&!filters.source?.length?shelf:''"
            :disabled="locked" :hide-counts="loading||incomplete" book-drop @select="browseShelf" @close="toggleFolders">
            <BookShelfFolders v-if="!showTrash&&localReady" ref="folders" :generation="generation" :groups="groups" :categories="categories" :selected-category="selectedCategory" :selected-group="selectedGroup" :counts="categoryCounts" :ungrouped="ungroupedCount" :ancestors="ancestors" :path="categoryName" :disabled="locked"
              @category="id=>browseShelf('all',id)" @group="id=>browseShelf('all','all',id)" @manage="startGroup" @changed="refresh" @error="msg=>error=msg"/>
            <section v-if="!showTrash&&network.some(b=>!b.removed)" class="folder-section shelf-sources">
              <div class="folder-heading">
                <button class="folder-toggle" :aria-expanded="sourceExpanded" @click="sourceExpanded=!sourceExpanded"><ChevronDown/>来源</button>
              </div>
              <div class="folder-items" v-show="sourceExpanded">
                <button v-for="src in shelfSources" :key="src.value" class="books-category" :title="src.label"
                  :aria-pressed="!!filters.source?.includes(src.value)" :disabled="locked" @click="pickSource(src.value)">
                  <component :is="src.value==='local'?BookOpen:src.value==='offline'?Download:src.value==='fresh'?BookMarked:Globe2"/>
                  <span>{{src.label}}</span><small v-if="!loading&&!incomplete">{{src.count}}</small>
                </button>
              </div>
            </section>
          </ShelfShortcuts>
        </aside>
        <div class="books-content shelf-results" data-drop="shelf">
        <div v-if="loading&&!onShelf.length&&!inTrash.length" class="books-empty">正在读取书籍…</div>
        <div v-else-if="incomplete&&(!visible.length||shelf==='duplicates'&&localList.state.value==='failed')" class="books-empty">部分列表未能读取，请重试后核对书籍。</div>
        <BookVersions ref="versions" v-else-if="shelf==='duplicates'" :books="duplicates" :visible-ids="visible.map(b=>b.id)" :categories="categories" :generation="generation" :groups="groups" :located="located" @clear="resetFilters" @open="open" @locate="locate" @edit="edit" @remove="requestRemove"/>
        <ShelfRoom v-else-if="physical" ref="roomPane" :catalogue-order="catalogueOrder" family="novel" :items="visible" :initial="roomChoice" :describe="roomInfo"
          :picked="organizing?selectedSet:undefined" :unavailable="item=>!!item.source_id" @check="(event,item)=>{if(!organizing)toggleOrganizing();clickBook(event,item,true)}"
          :busy="locked" :paused="modal||!!onlineTarget||!!notePreview||!!context" :filtered="!noLibrary"
          :cover="item=>item" @jump="(item,t)=>open(item.id,t.page,t.offset,t.mark,t.chapterId,undefined,t.mode)" @choose="chooseBook" @detail="details($event)" @read="open($event.id)" @more="more"
          @clear="switchShelf('all')" @import="startImport('file')" @workshop="coverTargets=[$event]"/>
        <div v-else-if="!visible.length" class="books-empty shelf-no-results" role="status">
          <template v-if="noLibrary">
            <Trash2 v-if="showTrash"/><ShelfCat v-else class="shelf-empty-cat" aria-hidden="true"/>
            <strong>{{showTrash?'回收站是空的':'还没有书籍'}}</strong>
            <span>{{showTrash?'移入回收站的书籍可随时恢复。':'拖入 TXT、EPUB、PDF 或文件夹，开始阅读第一本书。'}}</span>
            <div v-if="!showTrash" class="books-empty-actions"><button class="primary" @click="startImport('file')">选择文件</button><button @click="startImport('folder')">选择文件夹</button></div>
          </template>
          <template v-else-if="hasConstraints">
            <Search/>
            <strong>{{search.trim()?'没找到相关书籍':'没有符合筛选条件的书籍'}}</strong>
            <span v-if="search.trim()" class="shelf-search-summary">{{chips.length||direct?'当前筛选范围内没有与「'+search.trim()+'」匹配的书。':'试试缩短关键词「'+search.trim()+'」，或用作者名查找。'}}</span>
            <span v-else>可移除上方的单个条件，或清空筛选后重新查找。</span>
            <div class="books-empty-actions">
              <button v-if="scoped&&search.trim()" class="primary" @click="searchEverywhere">在全部书籍中搜索</button>
              <button v-if="chips.length||direct" :class="{primary:!scoped||!search.trim()}" @click="clearFilters">{{search.trim()?'保留搜索，清空筛选':'清空筛选'}}</button>
              <button v-if="search.trim()" :class="{primary:!scoped&&!chips.length&&!direct}" @click="clearSearch">清空搜索</button>
            </div>
          </template>
          <template v-else>
            <Folder v-if="inFolder"/><BookOpen v-else/>
            <strong>{{inFolder?'这里还没有书':'暂无书籍'}}</strong>
            <span v-if="selectedCategory==='unclassified'">已在书架上的书都有分类。未指定分类的新书会显示在这里。</span>
            <span v-else-if="selectedGroup==='ungrouped'">已在书架上的书都加入了分组。移出所有分组的书会显示在这里。</span>
            <span v-else-if="inFolder">返回全部书籍，点击「整理书架」并勾选图书，再选择「{{selectedCategory!=='all'?'移动到分类':'加入分组'}}」。</span>
            <span v-else-if="shelf==='favorite'">在书籍的更多菜单里收藏喜欢的书。</span>
            <span v-else-if="shelf==='reading'">有阅读记录、未搁置的在读书籍会显示在这里。</span>
            <span v-else-if="shelf==='later'">从书籍的更多菜单选择「待读」，下次就能在这里找到它。</span>
            <span v-else-if="shelf==='paused'">从书籍的更多菜单选择「搁置」，阅读位置会为你保留。</span>
            <span v-else-if="shelf==='added'">近 7 天导入的书籍会显示在这里。</span>
            <div class="books-empty-actions">
              <button v-if="inFolder&&selectedCategory!=='unclassified'&&selectedGroup!=='ungrouped'&&onShelf.some(b=>!b.source_id)" class="primary" :disabled="locked" @click="switchShelf('all');toggleOrganizing()">从书架选书</button>
              <button @click="browseShelf('all')">查看全部书籍</button>
            </div>
          </template>
        </div>
        <div v-else-if="view!=='table'" ref="gallery" class="books-grid" @pointerdown="selectFromSpace" @keydown="moveByKey" :data-view="view" :data-density="density" :style="[gridStyle,windowStyle]" @scroll="onShelfScroll">
          <article v-for="book in drawn" :key="book.id" :data-book="book.id" :data-study-focus="roomChoice===book.id?'':undefined" @focusin="chooseBook(book.id)" class="books-item" @click="clickRow($event,book)"
            :class="{'is-selected':selectedSet.has(book.id),'shelf-just-read':!selecting&&located===book.id,'books-trash-card':showTrash}"
            :draggable="!showTrash&&!book.source_id" @dragstart="dragStart($event,book)" @contextmenu.prevent="more($event,book)" @keydown.shift.f10.stop.prevent="more($event,book)">
            <div class="books-jacket">
              <label v-if="selecting&&!book.source_id" class="books-card-select">
                <input type="checkbox" :checked="selectedSet.has(book.id)" :disabled="locked" :aria-label="'选择书籍：'+book.title" @click="clickBook($event,book,true)">
              </label>
              <button class="books-cover" :title="book.title" :disabled="locked" :aria-description="coverCredit(book)"
                :aria-label="(selecting&&book.source_id&&!showTrash?'网络书籍，单独管理 ':selecting||showTrash?book.source_id?'查看详情 ':'选择 ':'阅读 ')+book.title"
                :aria-pressed="!book.source_id&&(selecting||showTrash)?selectedSet.has(book.id):undefined" @click="clickBook($event,book)">
                <Cover :book="book"/>
                <template v-if="view==='cover'">
                  <span v-if="coverMark(book)" class="shelf-source-chip" aria-hidden="true">{{coverCredit(book)}}</span>
                  <span class="shelf-cover-caption" aria-hidden="true"><span>{{book.title}}</span></span>
                  <span class="shelf-cover-credit" aria-hidden="true">{{coverCredit(book)}}</span>
                </template>
                <span v-if="!selecting&&located===book.id" class="shelf-ribbon" aria-hidden="true"></span>
                <span v-else-if="!selecting&&!showTrash&&(marked(book,'pin')||marked(book,'favorite'))" class="shelf-pin">
                  <Pin v-if="marked(book,'pin')" aria-label="已置顶"/>
                  <Heart v-if="marked(book,'favorite')" class="shelf-favorite" aria-label="已收藏"/>
                </span>
              </button>
              <button v-if="selecting&&book.source_id&&!showTrash" class="shelf-web-details" :disabled="locked"
                :aria-label="'查看网书详情 '+book.title" title="单独管理这本网络书籍" @click="showOnline(book.id)">详情</button>
              <div class="shelf-book-tools">
                <button v-if="view==='cover'&&!selecting&&!showTrash" class="shelf-cover-detail" :disabled="locked"
                  :aria-label="'查看详情 '+book.title" title="查看书籍详情" @click="details(book)"><Info/></button>
                <template v-if="!showTrash&&!selecting&&!book.source_id">
                  <button v-if="view!=='rows'" class="books-toc" :disabled="locked" :aria-label="(book.format==='pdf'?'查看页码 ':'查看目录 ')+book.title"
                    :title="book.format==='pdf'?'查看页码':'查看目录'" @click="details(book,'toc')"><ListTree/></button>
                  <button class="books-quick-edit" :disabled="locked" :aria-label="'编辑书籍：'+book.title" title="编辑书籍" @click="edit(book)"><Pencil/></button>
                </template>
                <button v-if="view!=='rows'" class="books-edit" v-bind="menuButton(book)" @click="more($event,book)"><Ellipsis/></button>
              </div>
            </div>
            <div v-if="view!=='cover'" class="books-item-title">
              <button class="shelf-detail-trigger" :title="book.title" :aria-description="bookInfo(book)" :disabled="locked"
                :aria-label="(selecting&&book.source_id&&!showTrash?'网络书籍，单独管理 ':!book.source_id&&(selecting||showTrash)?'选择 ':'查看详情 ')+book.title"
                @click="clickTitle($event,book)">{{book.title}}</button>
              <button v-if="view==='rows'" class="books-edit" v-bind="menuButton(book)" @click="more($event,book)"><Ellipsis/></button>
            </div>
            <div v-if="view!=='cover'" class="books-item-meta">
              <span :title="showTrash?removedTime(book):bookInfo(book)+' · '+positionLabel(book)">{{subtitle(book)}}</span>
              <progress v-if="view==='grid'&&!showTrash&&book.status!=='read'" class="shelf-grid-progress" max="100" :value="book.progress" aria-hidden="true"/>
              <span :title="positionLabel(book)+' · 阅读进度 '+bookProgressText(book,true)">{{readLabel(book)}}</span>
            </div>
            <div v-if="view==='rows'&&!showTrash" class="shelf-row-position">
              <button v-if="!selecting&&!book.source_id" class="shelf-chapter-link" :disabled="locked"
                :aria-label="(book.format==='pdf'?'查看页码 ':'查看目录 ')+book.title"
                :title="positionLabel(book)+(book.format==='pdf'?' · 查看页码':' · 查看目录')" @click="details(book,'toc')">
                <ListTree aria-hidden="true"/><span>{{positionLabel(book)}}</span>
              </button>
              <span v-else :title="positionLabel(book)">{{positionLabel(book)}}</span>
            </div>
            <template v-if="view==='rows'&&!showTrash">
              <time class="shelf-row-time" :datetime="recentTime(book)||undefined" :title="recentTime(book)?'最近阅读 '+displayDate(recentTime(book)):'尚未阅读'">{{displayDate(recentTime(book))}}</time>
              <div v-if="!selecting" class="shelf-row-actions">
                <button class="shelf-row-read" :aria-label="(recentTime(book)?'继续阅读 ':'开始阅读 ')+book.title" :disabled="locked" @click="clickBook($event,book)">{{recentTime(book)?'继续':'阅读'}}</button>
                <button class="shelf-row-detail" :aria-label="'书籍详情 '+book.title" :disabled="locked" @click="details(book)">详情</button>
              </div>
            </template>
            <template v-if="showTrash"><small class="shelf-origin">{{categoryName(book.category_id)}} · {{groupNames(book)}}</small><button class="books-action books-restore" :disabled="locked" :aria-label="'恢复书籍：'+book.title" @click="restoreBooks([book.id])"><RotateCcw/>恢复</button></template>
            <div v-else-if="view==='rows'&&book.status!=='read'" class="books-progress" aria-hidden="true"><span :style="{width:Math.max(0,Math.min(100,book.progress))+'%'}"></span></div>
          </article>
        </div>
        <div v-else ref="gallery" class="shelf-list" @pointerdown="selectFromSpace" :style="windowStyle" @keydown="moveByKey" @scroll="onShelfScroll">
          <table><thead><tr><th><input type="checkbox" :aria-label="allLabel" :title="onlineCount?allLabel+'，网络书籍单独管理':'批量整理本地图书'" :disabled="locked||!selectable.length" :checked="!!selectable.length&&selection.length===selectable.length" :indeterminate="selection.length>0&&selection.length<selectable.length" @click="selectAll(true)"></th>
            <th v-for="key in columns" :key="key" :aria-sort="listOrder||manualOrder||sortKey!==key?'none':direction==='asc'?'ascending':'descending'"><button @click="selectSort(key)" :disabled="listOrder">{{key==='recent'&&showTrash?'移入时间':sorts.find(o=>o.value===key)?.label}}{{!listOrder&&!manualOrder&&sortKey===key?(direction==='asc'?' ↑':' ↓'):''}}</button></th><th>操作</th>
          </tr></thead>
          <tbody><tr v-for="b in drawn" :key="b.id" :data-book="b.id" :data-study-focus="roomChoice===b.id?'':undefined" @focusin="chooseBook(b.id)" :draggable="!showTrash&&!b.source_id" :class="{'is-selected':selectedSet.has(b.id),'is-online':!!b.source_id,'shelf-just-read':!selecting&&located===b.id}" tabindex="0" @dragstart="dragStart($event,b)" @click="clickBook($event,b)" @dblclick="!modal&&!showTrash&&!organizing&&open(b.id)" @contextmenu.prevent="more($event,b)" @keydown.shift.f10.stop.prevent="more($event,b)" @keydown.enter.self.stop.prevent="!modal&&(organizing||showTrash?clickBook($event,b,true):open(b.id))" @keydown.space.self.stop.prevent="!modal&&clickBook($event,b,true)">
            <td @dblclick.stop><input v-if="!b.source_id" type="checkbox" :disabled="locked" :aria-label="'选择书籍：'+b.title" :checked="selectedSet.has(b.id)" @click.stop="clickBook($event,b,true)"></td>
            <td :title="b.title">
              <div class="shelf-list-title">
                <Pin v-if="!showTrash&&marked(b,'pin')" aria-label="置顶"/>
                <button v-if="selecting&&b.source_id&&!showTrash" class="shelf-web-details" :disabled="locked"
                  :aria-label="'查看网书详情 '+b.title" title="单独管理这本网络书籍" @click.stop="showOnline(b.id)" @dblclick.stop>详情</button>
                <button v-else-if="!showTrash&&!organizing" class="shelf-table-detail" :disabled="locked"
                  :aria-label="'查看详情 '+b.title" title="查看书籍详情" @click.stop="details(b)" @dblclick.stop>
                  <Cover class="shelf-thumb" :book="b"/>
                </button>
                <Cover v-else class="shelf-thumb" :book="b"/>
                <div class="shelf-book-copy" :class="{'has-edition':editions.has(b.id)}">
                  <span>{{b.title}}</span>
                  <small :title="bookInfo(b)"><span v-if="b.author&&!editions.has(b.id)" class="shelf-inline-author">{{b.author}} · </span>{{shortInfo(b)}}</small>
                </div>
              </div>
            </td>
            <td :title="b.author||'未填写作者'" :class="{'books-muted':!b.author}">{{b.author||'—'}}</td>
            <td :title="categoryName(b.category_id)" :class="{'books-muted':!b.category_id}">{{categoryName(b.category_id)}}</td>
            <td :title="groupNames(b)" :class="{'books-muted':!b.group_ids.length}">{{groupNames(b)}}</td>
            <td>{{b.source_id?'网络':b.format.toUpperCase()}}</td>
            <td>
              <span class="shelf-table-progress" :title="'阅读进度 '+bookProgressText(b,true)">
                {{readLabel(b)}}<progress v-if="b.status!=='read'" :value="b.progress" max="100" aria-label="阅读进度" :aria-valuetext="bookProgressText(b,true)"/>
              </span>
            </td>
            <td :title="duration(b.duration_seconds)" :class="{'books-muted':!b.duration_seconds}">{{duration(b.duration_seconds)}}</td>
            <td v-if="shelf==='added'">{{displayDate(b.created_at)}}<small class="shelf-inline-time">{{duration(b.duration_seconds)}}</small></td>
            <td v-else :class="{'books-muted':!showTrash&&!recentTime(b)}">{{showTrash?removedDate(b):displayDate(recentTime(b))}}<small class="shelf-inline-time">{{duration(b.duration_seconds)}}</small></td>
            <td :title="sourceName(b)" :class="{'books-muted':!b.source_id}">{{sourceName(b)}}</td>
            <td @dblclick.stop><button v-if="showTrash" :disabled="locked" :aria-label="'恢复书籍：'+b.title" @click.stop="restoreBooks([b.id])">恢复</button><button v-else :disabled="locked" :aria-label="'更多操作：'+b.title" title="更多操作" :aria-expanded="!batchMenu&&context?.book.id===b.id" @click.stop="more($event,b)"><Ellipsis/></button></td>
          </tr></tbody></table>
        </div>
        </div>
      </div>
    </div>
    <Teleport v-if="selecting" :disabled="!physical||!roomPane?.batchBar" :to="roomPane?.batchBar||'body'">
    <ShelfBatchBar :count="selection.length" :total="selectable.length" :online="onlineCount"
      :busy="locked" :trash="showTrash" :in-group="!!activeGroup" :organizing="organizing"
      @all="selectAll(true)" @restore="restoreBooks([...selectedBooks])" @category="assign('category',selection)"
      @group="assign('add',selection)" @status="assign('status',selection)" @cover="coverTargets=selection"
      @remove="requestRemove(selection)" @close="clearSelection">
      <template #group v-if="activeGroup">
        <button :disabled="locked||!selection.length" @click="assign('move',selection)">移动分组</button>
        <button :disabled="locked||!selection.length" @click="organize(selection,{action:'remove',group_ids:[activeGroup.id]})">移出当前分组</button>
      </template>
      <template #title><button :disabled="locked||!selection.length" @click="metadata=selection">整理书名</button></template>
    </ShelfBatchBar>
    </Teleport>
    <footer v-else-if="visible.length&&!physical&&(shelf==='duplicates'||showTrash||view==='table')" class="books-footer">
      <span v-if="shelf==='duplicates'">各版本的进度和笔记分别保留，不会自动合并或移除。</span>
      <span v-else-if="showTrash">{{selectable.length?'恢复后保留分类、分组和阅读记录':'恢复到书架后可继续阅读'}}</span>
      <span v-else>单击选中，双击或按 Enter 阅读。点击封面查看详情。</span>
    </footer>
    <div ref="ghost" class="shelf-ghost"><BookOpen/><span></span></div>
    <div v-if="!modal&&(hint||notice||canUndo)" class="shelf-notice" :class="{'is-dragging':hint}" role="status">
      <span v-if="hint">{{hint}}</span>
      <template v-else>
        <span v-if="notice&&(!canUndo||notice!==undoDetail)">{{notice}}</span>
        <div v-if="canUndo" class="shelf-receipt">
          <span :title="undoDetail">{{undoDetail}}</span>
          <button :disabled="locked" :title="'撤销 · '+undoDetail" @click="organize([])">撤销{{undoRange}}</button>
        </div>
      </template>
    </div>
    <div v-if="context" ref="contextMenu" class="shelf-context" role="group"
      :aria-label="batchMenu?'整理已选书籍':'书籍操作'" :style="{left:context.x+'px',top:context.y+'px'}"
      @click.capture="beforeMenuAction" @click="($event.target as Element).closest('button')&&closeMenu()" @keydown="moveInMenu">
      <strong class="shelf-menu-title" :title="batchMenu?'':context.book.title">
        {{batchMenu?'已选 '+menuBooks.length+' 本':context.book.title}}
      </strong>
      <small v-if="!batchMenu&&(context.book.author||coverMark(context.book))" class="shelf-menu-credit" :title="bookInfo(context.book)">{{coverCredit(context.book)}}</small>
      <button v-if="showTrash" @click="restoreBooks(menuBooks.map(b=>b.id))"><RotateCcw/>{{batchMenu?'恢复所选':'恢复到书架'}}</button>
      <template v-else>
        <template v-if="!batchMenu">
          <button @click="open(context.book.id)"><BookOpen/>{{recentTime(context.book)?'继续阅读':'开始阅读'}}</button>
          <button @click="details(context.book)"><Info/>书籍详情</button>
          <button @click="privacyTarget=context.book"><Shield/>作品隐私</button>
          <button v-if="!context.book.source_id" @click="details(context.book,'toc')"><ListTree/>{{context.book.format==='pdf'?'查看页码':'查看目录'}}</button>
          <div class="shelf-flags">
            <button v-for="flag in flags" :key="flag.id" :aria-pressed="marked(context.book,flag.id)"
              :title="flagLabel(context.book,flag)" :aria-label="flagLabel(context.book,flag)" @click="manageFlag(context.book,flag.id)">
              <component :is="flag.icon"/>{{flag.title}}
            </button>
          </div>
          <button v-if="context.book.source_id" @click="showOnline(context.book.id)"><BookMarked/>追更、换源与离线下载</button>
          <button v-else @click="edit(context.book)"><Pencil/>编辑书籍与封面</button>
        </template>
        <template v-if="!context.book.source_id">
        <button @click="coverTargets=menuBooks"><Palette/>封面工坊</button>
        <button @click="metadata=menuBooks"><Tags/>整理书名与作者</button>
        <hr>
        <button @click="assign('category',menuBooks)"><Folder/>移动到分类</button>
        <button @click="assign('add',menuBooks)"><Layers/>加入分组</button>
        <button v-if="activeGroup" @click="assign('move',menuBooks)"><FolderInput/>移动分组</button>
        <button v-if="activeGroup" @click="organize(menuBooks,{action:'remove',group_ids:[activeGroup.id]})"><FolderMinus/>移出当前分组</button>
        <button @click="assign('status',menuBooks)"><BookMarked/>修改阅读状态</button>
        <template v-if="!batchMenu">
          <button @click="details(context.book,'sessions')"><Clock/>阅读记录</button>
          <button @click="details(context.book,'notes')"><Quote/>摘录与笔记</button>
        </template>
        </template>
        <hr>
        <button class="shelf-remove" @click="requestRemove(menuBooks)"><Trash2/>移入回收站</button>
      </template>
    </div>
    <BookShelfImport ref="importer" @comics="emit('comics',$event)" :generation="generation" :categories="categoryOptions" :groups="groups" @changed="refresh" @locate="locate" @read="open" @error="msg=>error=msg" @imported="showImported"/>
    <CoverWorkshop ref="coverWorkshop" v-if="coverTargets.length" :books="coverTargets" :neighbours="visible" :generation="generation"
      :draft="editing?{title:editTitle.trim()||editing.title,author:editAuthor.trim()}:undefined"
      @close="coverTargets=[]" @busy="coverBusy=$event" @saved="coverApplied"/>
    <BookDetails v-if="detail" ref="detailPane" :restore="detailPlace" :book="detail" :initial-tab="detailTab" :groups="groups" :categories="categories" :generation="generation" @close="closeDetail" @cover="book=>coverTargets=[book]" @edit="b=>{detail=null;edit(b)}" @open="openFromDetail" @chapter="openChapter" @open-material="previewNote"/>
    <BookMetadata ref="metadataDialog" v-if="metadata.length" :books="metadata" :groups="groups" :categories="categories" :generation="generation" @close="metadata=[]" @changed="message=>{notice=message;refresh()}"/>
    <dialog v-if="assignment" ref="assignDialog" v-shelf-modal class="folder-editor shelf-assign"
      :aria-label="labels[assignment.action]" aria-modal="true" @cancel.prevent="closeAssignment" @keydown.tab="cycleDialogFocus">
      <header>
        <h2>{{labels[assignment.action]}}</h2>
        <button type="button" class="icon" aria-label="关闭整理窗口" :disabled="locked" @click="closeAssignment"><X/></button>
      </header>
      <div class="assignment-body">
        <div class="folder-fields">
          <p class="folder-hint assignment-books" :title="assignment.items[0].title">
            {{assignment.items.length===1?assignment.items[0].title:'已选择 '+assignment.items.length+' 本书'}}
          </p>
          <p v-if="assignment.items.length>1" class="folder-hint">
            每批最多 {{batchSize}} 本，{{changeCount?'本次分 '+batchCount+' 批处理':'请先选择要更改的内容'}}。
            <template v-if="batchCount>1">每批单独确认，10 秒内只能撤销最近完成的一批。继续后将无法撤销上一批。</template>
          </p>
          <section v-if="batch" aria-live="polite" class="shelf-batch-summary">
            <p>已处理 {{batch.done}} 本，剩余 {{batch.items.length-batch.done}} 本待确认。</p>
            <p v-for="(part,i) in batch.results" :key="i">第 {{i+1}} 批已处理 {{part.count}} 本，更改 {{part.changed}} 本。</p>
            <button v-if="undoBatch" type="button" :disabled="locked" @click="organize([])">撤销{{undoRange}}</button>
          </section>
          <label v-else-if="assignment.action==='category'">
            目标分类
            <AppSelect v-model="target" label="目标分类" :disabled="locked" :options="categoryOptions" searchable placeholder="原分类不同，请选择目标分类"/>
          </label>
          <label v-else-if="assignment.action==='status'">
            阅读状态
            <AppSelect v-model="target" label="阅读状态" :disabled="locked" :options="statusOptions" placeholder="原状态不同，请选择阅读状态"/>
          </label>
          <template v-else-if="assignment.action==='move'">
            <label v-if="otherGroups.length">目标分组
              <AppSelect v-model="target" label="目标分组" :disabled="locked" :options="otherGroups" searchable placeholder="选择要移入的分组"/>
            </label>
            <p v-else class="folder-hint">新建一个目标分组，就能从「{{activeGroup?.name}}」移入书籍。</p>
          </template>
          <template v-else-if="assignment.action==='add'">
            <input v-if="groups.length>6" v-model="groupQuery" class="group-search" type="search"
              placeholder="查找分组" aria-label="查找分组" :disabled="locked">
            <div v-if="groups.length" class="shelf-group-picks" role="group" aria-label="可加入的分组">
              <p v-if="!groupChoices.length" class="folder-hint">没有匹配的分组</p>
              <label v-for="g in groupChoices" :key="g.id">
                <input v-if="memberships.get(g.id)===assignment.items.length" type="checkbox" checked disabled>
                <input v-else v-model="picked" type="checkbox" :value="g.id" :disabled="locked"
                  :indeterminate="!!memberships.get(g.id)&&!picked.includes(g.id)">
                <span>{{g.name}}</span>
                <small v-if="memberships.get(g.id)===assignment.items.length">已加入</small>
                <small v-else-if="memberships.has(g.id)">已加入 {{memberships.get(g.id)}} / {{assignment.items.length}}</small>
              </label>
            </div>
            <p v-else class="folder-hint">新建的分组会自动勾选，确认后才会加入书籍。</p>
          </template>
          <p v-else-if="assignment.action==='remove'">将从「{{activeGroup?.name}}」移出，保留其他分组及阅读记录。</p>
          <div v-else>
            <p>将解除以下分组关联，保留原有分类和阅读记录。</p>
            <ul class="books-trash-names"><li v-for="b in assignment.items.filter(b=>b.group_ids.length)" :key="b.id">{{b.title}} · {{groupNames(b)}}</li></ul>
          </div>
          <button v-if="!batch&&assignment.action==='category'" type="button" class="shelf-create" :disabled="locked" @click="folders?.open()"><Plus/>新建分类</button>
          <button v-if="!batch&&(assignment.action==='add'||assignment.action==='move')" type="button" class="shelf-create" :disabled="locked" @click="startGroup()"><Plus/>新建分组</button>
        </div>
        <p v-if="assignment.error" class="folder-error" role="alert">{{assignment.error}}</p>
        <footer>
          <small v-if="changeCount&&!batch" aria-live="polite">
            <template v-if="assignment.items.length>1">将更改 {{changeCount}} 本</template>
            <template v-if="assignment.action==='add'&&groups.length>6"> 已选 {{picked.length}} 组</template>
          </small>
          <button type="button" :disabled="locked" @click="closeAssignment">{{batch?'停止整理':'取消'}}</button>
          <button class="primary" type="button" :disabled="locked||!changeCount" :aria-busy="groupBusy && !groupDialog"
            aria-live="polite" @click="submitAssignment">{{
            groupBusy && !groupDialog?'处理中…':batchCount>1?(assignment.error?'重新核对并重试本批':'确认第 '+((batch?.results.length||0)+1)+' 批'):assignment.action==='add'?'确认加入':'确认'
          }}</button>
        </footer>
      </div>
    </dialog>
    <FolderEditor v-if="groupDialog" v-model="groupName" kind="分组" :original="editingGroup?.name"
      hint="一本书可以放进多个分组，原来的分类会保留。" :removal="groupRemoval" :busy="groupBusy"
      :error="groupError" save-label="保存分组" @save="saveGroup" @remove="deleteGroup" @close="closeGroup">
      <div v-if="editingGroup" class="folder-order">
        <button v-for="n in [-1,1]" :key="n" type="button"
          :disabled="groupBusy||groupEdited||!folders?.sibling('group',editingGroup.id,n)"
          @click="folders?.shift('group',editingGroup.id,n);closeGroup()">{{n<0?'上移':'下移'}}</button>
        <span v-if="groupEdited">请先保存更改</span>
      </div>
    </FolderEditor>
    <dialog v-if="editing" v-shelf-modal class="books-modal books-edit-dialog books-cover-dialog"
      aria-modal="true" aria-label="编辑书籍" @cancel.prevent="closeEdit" @keydown.tab="cycleDialogFocus">
      <header>
        <h2>编辑书籍</h2>
        <span>{{editing.format.toUpperCase()}} · 本机书籍</span>
        <button aria-label="关闭编辑书籍" :disabled="busy||coverBusy" @click="closeEdit"><X/></button>
      </header>
      <div class="books-edit-body">
        <aside class="books-cover-editor">
          <Cover class="books-cover-preview" :book="{...editing,title:editTitle.trim()||editing.title,author:editAuthor.trim()}"/>
          <button :disabled="coverBusy||busy" @click="coverTargets=[editing]"><Palette/>{{coverBusy?'正在处理…':'封面工坊'}}</button>
          <p role="status">{{coverNotice||'封面更改会单独保存'}}</p>
        </aside>
        <div class="books-edit-fields">
          <label>
            <span>书名<small :class="{'field-error':titleProblem}" aria-live="polite">{{titleProblem||(titleLength>=160?titleLength+' / 200':'')}}</small></span>
            <input ref="editTitleInput" v-model="editTitle" aria-label="书名" :aria-invalid="!!titleProblem" :disabled="busy||coverBusy" @keydown.enter="!$event.isComposing&&$event.keyCode!==229&&saveBook()">
          </label>
          <label>
            <span>作者<small :class="{'field-error':authorProblem}" aria-live="polite">{{authorProblem||(authorLength>=160?authorLength+' / 200':'')}}</small></span>
            <input v-model="editAuthor" aria-label="作者" :aria-invalid="!!authorProblem" :disabled="busy||coverBusy" placeholder="选填" @keydown.enter="!$event.isComposing&&$event.keyCode!==229&&saveBook()">
          </label>
          <div class="book-edit-pair">
            <div>分类
              <AppSelect v-model="editCategory" label="书籍分类" :disabled="busy||coverBusy" :options="categoryOptions" searchable/>
            </div>
            <div>阅读状态
              <AppSelect v-model="editStatus" label="阅读状态" :disabled="busy||coverBusy"
                :options="[{value:'want',label:'想读'},{value:'reading',label:'在读'},{value:'read',label:'已读'}]"/>
            </div>
          </div>
          <div v-if="groups.length" class="book-edit-groups">分组
            <BookGroupPicker ref="editPicker" v-model="editGroups" purpose="书籍" :groups="groups" :disabled="busy||coverBusy"/>
          </div>
        </div>
      </div>
      <p v-if="editError" class="books-edit-feedback field-error" role="alert">{{editError}}</p>
      <footer>
        <button class="books-action" :disabled="busy||coverBusy||trashBusy" @click="requestRemove([editing])"><Trash2/>移入回收站</button>
        <span class="books-grow"></span>
        <button :disabled="busy||coverBusy||trashBusy" @click="closeEdit">{{coverNotice?'放弃资料修改':'取消'}}</button>
        <button class="primary" :disabled="busy||coverBusy||trashBusy||!!titleProblem||!!authorProblem" @click="saveBook">{{busy?'正在保存…':'保存书籍'}}</button>
      </footer>
    </dialog>
    <dialog v-if="discardDraft" v-shelf-modal class="books-modal books-group-dialog books-discard-dialog"
      aria-modal="true" aria-labelledby="books-discard-heading" @cancel.prevent="discardDraft=undefined" @keydown.tab="cycleDialogFocus">
      <header><h2 id="books-discard-heading">{{discardDraft.exit?'退出光猫阅读？':'放弃本次修改？'}}</h2></header>
      <div class="discard-summary">
        <p>{{discardDraft.changes}}尚未保存。</p>
        <p v-if="editing&&coverNotice">{{coverNotice}}放弃修改不会撤销封面操作。</p>
      </div>
      <footer>
        <span class="books-grow"></span>
        <button class="primary" autofocus @click="discardDraft=undefined">继续编辑</button>
        <button @click="discardEdits">{{discardDraft.exit?'放弃修改并退出':'放弃修改'}}</button>
      </footer>
    </dialog>
    <dialog v-if="removeTargets.length" v-shelf-modal class="books-modal books-group-dialog books-trash-dialog"
      aria-modal="true" aria-labelledby="books-remove-heading" @cancel.prevent="cancelRemove" @keydown.tab="cycleDialogFocus" @click.self="cancelRemove">
      <header>
        <h2 id="books-remove-heading">{{restoring?'恢复书籍':'移入回收站'}}</h2>
        <button :aria-label="restoring?'关闭恢复确认':'关闭移入回收站确认'" :disabled="trashBusy" @click="cancelRemove"><X/></button>
      </header>
      <p v-if="multiTrash" class="books-group-confirm">
        共 {{trashDone+removeTargets.length}} 本，每批最多 {{batchSize}} 本，分 {{Math.ceil((trashDone+removeTargets.length)/batchSize)}} 批确认。
        已处理 {{trashDone}} 本，剩余 {{removeTargets.length}} 本。
      </p>
      <p class="books-group-confirm">确定将 {{Math.min(removeTargets.length,batchSize)}} 本书籍{{restoring?'恢复到原书架':'移入回收站'}}？</p>
      <ul class="books-trash-names">
        <li v-for="book in removeTargets.slice(0,batchSize)" :key="book.id">
          <Cover v-if="removeTargets.length===1" :book="book"/>
          <div>
            <strong :title="book.title">{{book.title}}</strong>
            <span :title="book.author">{{book.format.toUpperCase()}} · {{book.chapter_count}} {{book.format==='pdf'?'页':'章'}} · {{readLabel(book)}} · {{book.author||'作者未知'}}</span>
            <span v-if="removeFile">原文件　{{removeFile}}</span>
          </div>
        </li>
      </ul>
      <p v-if="editing" class="books-group-confirm">这里列出的是已保存的版本，尚未保存的修改不会保留。</p>
      <p class="books-group-confirm">{{restoring?'恢复后保留原有分类、分组和阅读记录。':'可从回收站恢复，原始文件、分类、分组和阅读记录会保留。'}}</p>
      <p v-if="removeError" class="books-group-confirm books-error" role="alert">{{removeError}}</p>
      <footer>
        <span class="books-grow"></span>
        <button autofocus :disabled="trashBusy" @click="cancelRemove">取消</button>
        <button class="primary" :disabled="trashBusy" @click="removeBooks">{{trashBusy?'正在处理…':restoring?'确认恢复':'确认移入回收站'}}</button>
      </footer>
    </dialog>
  </section>

  <WorkPrivacy v-if="privacyTarget" :book="privacyTarget" family="novel" @close="privacyTarget=undefined" @saved="savedPrivacy"/>
  <NovelDetail v-if="onlineTarget" :key="typeof onlineTarget==='string'?onlineTarget:onlineTarget.source+'|'+onlineTarget.url"
    :variants="onlineVariants" @choose="showOnline($event,onlineVariants)" :mark-later="markLater" :source-names="novelPage?.sourceNames??sourceNames"
    :preview-source="typeof onlineTarget==='object'?entryMap.get('novel:'+onlineTarget.source):undefined" :target="onlineTarget" :generation="generation" :from="switchFrom?.id"
    @close="closeDetail" @changed="networkChanged" @read="readOnline" @switch="switchSource" @downloads="changeSection('downloads')"/>
  <BookNotePreview v-if="notePreview" :id="notePreview.id" :book="notePreview.book" @open="openNoteSource" @close="notePreview=undefined"/>
</template>
