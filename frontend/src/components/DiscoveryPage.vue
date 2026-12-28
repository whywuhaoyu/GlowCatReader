<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {ArrowLeft,ArrowUpRight,BookOpen,ChevronDown,ChevronLeft,ChevronRight,Compass,Dices,FolderOpen,History,LayoutGrid,RefreshCw,Search,SlidersHorizontal,Square,X} from 'lucide-vue-next'
import {api} from '../api'
import {friendlyError,type NetworkDetail} from '../online'
import {readShelfFlags} from '../book_shelf'
import {activePlatform,openExternal} from '../platforms'
import {accessName,centerError,centerLoading,changeSources,defaultScope,entryMap,familyName,loadCenter,resolveScope,visibleEntries,
  type CenterEntry,type DiscoverEntry,type Entry,type Scope} from '../source_center'
import {quietReading,canShow,inPrivate,shield,permitted,privacy,privateSearch,privateWork,showRestricted,workRating,type Family,type Purpose} from '../privacy'
import {aggregate,clearHistory,emptyFilters,history,modes,protectHistory,sensitiveTitles,pageCount,pageSlice,saveDisplay,saveView,sessions,views,
  type Hit,type Mode} from '../discovery'
import {itemId,matchResult,newAt,rotateBatch,shelved,takeShelf,type Work} from '../discovery_results'
import ScopePicker from './ScopePicker.vue'
import ResultPager from './ResultPager.vue'
import PlatformDirectory from './PlatformDirectory.vue'
import ComicDiscover from './ComicDiscover.vue'
import {comicPosition} from '../comic_pages'
import StoreHighlights from './StoreHighlights.vue'
import DiscoveryItem from './DiscoveryItem.vue'
import DiscoveryAside from './DiscoveryAside.vue'
import InterestBar from './InterestBar.vue'
import {bookMatch,matchInterests,titleInfo,type Taste} from '../interests'
import {searchText} from '../search_text'
import '../discovery.css'

const props=defineProps<{family:Family;generation:string;catalog:Work[];from?:Work;initial?:DiscoverEntry;inactive?:boolean;markLater?:(book:NetworkDetail)=>boolean}>()
const emit=defineEmits<{sources:[target:CenterEntry];discover:[target:DiscoverEntry];updates:[];downloads:[];detail:[row:Hit,variants:Hit[]];
  open:[id:string];read:[id:string,chapter?:string,page?:number];trash:[id:string];changed:[];back:[];clear:[]}>()
const family=props.family,comic=family==='comic',session=sessions[family],d=session.data
const name=familyName[family],view=computed(()=>views.value[family])
const scroller=ref<HTMLElement>(),field=ref<HTMLInputElement>(),picker=ref<InstanceType<typeof ScopePicker>>()
const comparison=ref<HTMLDialogElement>(),comicPreview=ref<InstanceType<typeof ComicDiscover>>()
const switchedComic=computed(()=>comic&&props.from&&'favorite' in props.from?props.from:undefined)
const filtersOpen=ref(false),displayOpen=ref(false),failOpen=ref(false),historyOpen=ref(false),topicsOpen=ref(false)
const busy=ref(false),error=ref(''),notice=ref(''),initialized=ref(false)
const verb=computed<Purpose>(()=>d.purpose==='private'&&showRestricted.value?'private':
  d.sub==='random'?'random':d.sub==='browseShop'?'discovery':d.word.trim()?'search':'discovery')
const scope=computed(()=>resolveScope(family,d.scope,verb.value,props.from?.source_id))
const eligible=computed(()=>scope.value.sources)
const options=computed(()=>visibleEntries.value.filter(s=>s.family===family&&s.id!==props.from?.source_id&&s.builtin&&!s.platform&&!s.enabled&&s.rating!=='adult'))
const starters=computed(()=>{
  const preferred=comic?['bh3','weicomic','fgo']:['cn-originals','readao','scp-zh']
  const choices=options.value.filter(s=>s.access==='read')
  const score=(site:Entry)=>preferred.includes(site.id)?preferred.indexOf(site.id):preferred.length
  return (tuned.value?choices.sort((a,b)=>score(a)-score(b)):choices).slice(0,3)
})
const library=computed(()=>new Map(props.catalog.map(item=>[item.id,item])))
const privateSwitch=ref(false)
const forcedPrivate=computed(()=>privateSwitch.value||d.purpose==='private'||d.confidential&&d.word.trim()===d.submitted)
const sensitive=computed(()=>sensitiveTitles(family,props.catalog))
watch(sensitive,check=>{
  // 入架会刷新整个书架。后台清理历史不能覆盖当前操作的错误与重试入口。
  try{protectHistory(family,check)}catch(e){d.warning=friendlyError(e)}
},{immediate:true})
const shownHistory=computed(()=>quietReading.value||forcedPrivate.value||d.noTrace||!privacy.value.saveHistory?[]:history.value.filter(h=>h.family===family&&(!h.restricted||showRestricted.value&&privacy.value.history)))
const categories=computed(()=>eligible.value.flatMap(site=>(site.categories||[]).map(label=>({site,label}))))
const complete=computed(()=>d.scopeKeys.filter(k=>d.status[k]?.page&&!d.status[k]?.error))
const failures=computed(()=>d.scopeKeys.filter(k=>d.status[k]?.error&&entryMap.value.get(k)?.enabled&&
  permitted(entryMap.value.get(k)!.rating,d.purpose,scope.value.active.mode==='groups')))
const {queued,remote}=session
const hasNext=computed(()=>!!queued.value.length||!!remote.value.length)
const nextFailures=computed(()=>failures.value.filter(k=>d.status[k].attempt>1&&(!d.filter.source||k===d.filter.source)))
const nextSource=computed(()=>{
  if(queued.value.length)return '尚有 '+queued.value.length+' 个来源'
  const keys=remote.value
  return keys.length===1?entryMap.value.get(keys[0])?.name:'来自 '+keys.length+' 个来源'
})
const pool=computed(()=>d.sub==='browseShop'||d.sub==='random'?d.pool:'online')
const local=computed(()=>pool.value!=='online')
const laterList=computed(()=>d.sub==='browseShop'&&pool.value==='later')
const candidates=computed(()=>{
  if(local.value)return takeShelf(props.catalog,family,pool.value,readShelfFlags(),entryMap.value,laterList.value)
  const purpose=d.sub==='random'?'random':d.sub==='browseShop'?'discovery':d.purpose
  const active=resolveScope(family,d.scope,purpose)
  const allowed=new Set(active.sources.map(s=>s.key))
  return d.matches.filter(row=>{
    if(!allowed.has(row.ref)||!permitted(workRating(row,family),purpose,active.active.mode==='groups'))return false
    const known=library.value.get(itemId(row)||'')
    if(known&&purpose!=='private'&&!canShow(known,family,purpose==='random'?'random':purpose==='discovery'?'library':'search'))return false
    return true
  })
})
const labels=(keys:(string|undefined)[])=>[...new Set(keys.filter((v):v is string=>!!v))].sort((a,b)=>a.localeCompare(b,'zh-CN'))
const genres=computed(()=>labels(candidates.value.flatMap(r=>r.genres||[])))
const languages=computed(()=>labels(candidates.value.map(r=>r.language)))
const regions=computed(()=>labels(candidates.value.map(r=>r.region)))
const sites=computed(()=>[...new Map(candidates.value.map(r=>[r.ref,r.source_name]))])
const transientIgnored=ref(new Set<string>())
const ignored=computed(()=>new Set([...views.value.ignored,...transientIgnored.value]))
const allowSaving=computed(()=>!quietReading.value&&!privateSearch.value&&!d.noTrace&&!forcedPrivate.value)
const picking=computed(()=>d.sub==='random'||d.sub==='browseShop'&&!laterList.value)
const slots=computed(()=>pageCount(cards.value.length,view.value.size))
const orderOptions={arrival:'返回顺序',priority:'来源顺序',updated:'最近更新',title:'作品名称',author:'作者名称',sources:'版本数量'}
const workStates={fresh:'有新章节',shelf:'已入架',unseen:'未入架',offline:'可离线',done:'已完结',series:'连载中'}
const filterLabels={
  local:'作品',author:'作者',source:'来源',genre:'题材',language:'语言',region:'地区',
  status:'状态',kind:'方式',length:'篇幅',excludeRead:'排除读过的作品'
}
type Criterion=keyof typeof filterLabels
const conditions=computed(()=>{
  const f=d.filter
  const labels:Partial<Record<Criterion,string>>={
    status:workStates[f.status as keyof typeof workStates],kind:f.kind==='file'?'整卷下载':'直接阅读',
    length:f.length==='short'?'短篇':'长篇',source:sites.value.find(([key])=>key===f.source)?.[1]||'不可用'
  }
  return (Object.keys(filterLabels) as Criterion[]).filter(k=>f[k]).map(k=>({
    key:k,label:filterLabels[k]+(k==='excludeRead'?'':' · '+(labels[k]||f[k]))
  }))
})
const numberFilters=computed(()=>conditions.value.length)
function removeFilter(key:Criterion){
  if(key==='excludeRead')d.filter.excludeRead=false
  else d.filter[key]=''
}
const folders=computed(()=>local.value||d.sub==='random'?[]:candidates.value.filter(r=>r.mode==='folder'))
const visibleFolders=computed(()=>pageSlice(folders.value,d.folderPage,12))
const interestVisible=computed(()=>d.sub==='browse'&&!local.value&&!privacy.value.localOnly&&!props.from&&
  !d.folder.length&&!d.category&&!d.volumes&&allowSaving.value&&!shield.value&&!inPrivate.value)
const tuned=computed(()=>interestVisible.value&&!d.submitted&&view.value.personal&&d.topic!=='*')
const topicOnly=computed(()=>tuned.value&&!!d.topic)
const familyIgnored=(key:string)=>key.startsWith('["'+family+':')||key.startsWith('["'+family+'",')
const ignoredCount=computed(()=>[...ignored.value].filter(familyIgnored).length)
const already=computed(()=>{
  const titles=new Set<string>()
  for(const row of d.matches)titles.add(searchText(row.title))
  for(const key of ignored.value){
    if(!familyIgnored(key))continue
    try{
      const [,title]=JSON.parse(key)
      if(typeof title==='string')titles.add(searchText(title))
    }catch{/* 旧偏好中的非法记录不影响选书。 */}
  }
  return titles
})
// 在当前可见、已获准的结果内排序。显式书名搜索和“全部”不受兴趣屏蔽影响。
const scores=computed(()=>{
  const rank=new Map<string,number>()
  if(!interestVisible.value)return rank
  const q=searchText(d.submitted)
  if(q){
    for(const row of candidates.value)rank.set(row.key,bookMatch(q,row))
  }else if(tuned.value){
    const match=matchInterests(d.topic?[d.topic]:view.value.topics),skip=matchInterests(view.value.avoid)
    for(const row of candidates.value){
      const info=titleInfo(row,entryMap.value.get(row.ref))
      rank.set(row.key,skip(info)?-1:match(info)?1:0)
    }
  }
  return rank
})
function score(row:Hit){return scores.value.get(row.key)??0}
const matched=computed(()=>tuned.value?results.value.reduce((sum,c)=>sum+Number(score(c.main)>0),0):0)
const byRelevance=computed(()=>interestVisible.value&&(tuned.value||!!d.submitted))
const results=computed(()=>{
  const prefs=views.value
  const list=candidates.value.filter(row=>row.mode!=='folder'&&matchResult(row,d.filter,library.value,entryMap.value.get(row.ref))
    &&(!(picking.value||tuned.value)||!ignored.value.size||!ignored.value.has(ignoreId(row)))
    &&(!tuned.value||score(row)>=(topicOnly.value?1:0))
    &&(d.sub!=='random'||row.mode!=='file'))
  const groups=aggregate(list,view.value.aggregate,prefs.favorites)
  const priority=(r:Hit)=>entryMap.value.get(r.ref)?.priority??100000
  if(d.order==='arrival'&&byRelevance.value)groups.sort((a,b)=>score(b.main)-score(a.main))
  if(d.order==='priority')groups.sort((a,b)=>priority(a.main)-priority(b.main))
  if(d.order==='sources')groups.sort((a,b)=>b.variants.length-a.variants.length)
  if(d.order==='title'||d.order==='author'){
    const key=d.order,compare=new Intl.Collator('zh-CN',{numeric:true}).compare
    groups.sort((a,b)=>compare(a.main[key]||'',b.main[key]||''))
  }
  if(d.order==='updated')groups.sort((a,b)=>newAt(b.main.updated)-newAt(a.main.updated))
  return groups
})
const cards=computed(()=>{
  if(d.sub!=='random'||!d.randomKeys.length)return results.value
  const rank=new Map(d.randomKeys.map((k,i)=>[k,i]))
  return results.value.filter(c=>rank.has(c.key)).sort((a,b)=>rank.get(a.key)!-rank.get(b.key)!)
})
const recommendations=computed(()=>{
  if(d.sub!=='browseShop'||laterList.value||d.purpose==='private')return []
  return cards.value.filter(({main})=>!['folder','file'].includes(main.mode||'')&&canShow(main,family,'random')&&
    (main.local||permitted(workRating(main,family),'random',scope.value.active.mode==='groups')))
})
function hideSection(area:'topics'|'pick'){
  safely(()=>saveView(family,area==='pick'?{hidePick:true}:{hideTopics:true}))
}
const singlePick=computed(()=>d.sub==='random'&&d.randomKeys.length===1&&cards.value.length===1)
const batchPick=computed(()=>d.sub==='random'&&d.randomKeys.length>1&&!!cards.value.length)
const shownMode=computed(()=>singlePick.value?'list':batchPick.value?'large':view.value.mode)
const current=computed(()=>Math.min(d.page,pageCount(cards.value.length,view.value.size)))
const page=computed(()=>pageSlice(cards.value,current.value,view.value.size))
const showAside=computed(()=>shownMode.value==='folio')
const highlighted=computed(()=>page.value.find(card=>card.variants.some(v=>v.key===d.preview))||page.value[0])
function highlight(row:Hit){d.frozen=true;d.preview=row.key;remember(row)}
const canLoad=computed(()=>!local.value&&!singlePick.value&&!batchPick.value&&hasNext.value&&!d.running)
const loadingMore=ref(false),loadNote=ref(''),firstNew=ref(''),footerNote=ref(false)
const compared=computed(()=>cards.value.find(c=>c.key===d.expanded))
const failuresOnly=computed(()=>!candidates.value.length&&!complete.value.length&&failures.value.length&&!d.running)
const paused=computed(()=>!local.value&&!d.running&&!d.remaining.length&&d.searched&&!candidates.value.length&&!failuresOnly.value)
let disposed=false,epoch=0,switching=false
function closeTools(){
  filtersOpen.value=displayOpen.value=failOpen.value=historyOpen.value=topicsOpen.value=false
}
function remember(row?:Hit){
  if(props.inactive||!scroller.value)return
  const pane=scroller.value
  d.scroll=pane.scrollTop
  if(row)d.anchor=row.key
  else{
    const top=pane.getBoundingClientRect().top
    const nodes=pane.querySelectorAll<HTMLElement>('[data-work-index]')
    const at=Array.from(nodes).findIndex(n=>n.getBoundingClientRect().bottom>top+8)
    d.anchor=page.value[Math.max(0,at)]?.main.key||''
  }
  if(row||d.scroll>3)d.frozen=true
}
async function restore(focus=false,anchor=false){
  await nextTick()
  const pane=scroller.value
  if(!pane||props.inactive||disposed)return
  const pos=page.value.findIndex(c=>c.variants.some(v=>v.key===d.anchor))
  const node=pane.querySelectorAll<HTMLElement>('[data-work-index]')[pos]
  if(node&&anchor){
    const rect=node.getBoundingClientRect(),offset=pane.scrollTop-pane.getBoundingClientRect().top
    pane.scrollTop=firstNew.value&&offset+rect.bottom<=pane.clientHeight?0:offset+rect.top-10
  }else pane.scrollTop=d.scroll
  if(focus&&node&&document.activeElement===document.body)node.querySelector<HTMLButtonElement>('.find-title,.find-cover')?.focus({preventScroll:true})
}
let loadId=0
function clearLoad(){
  loadId++
  loadingMore.value=false;loadNote.value=firstNew.value=''
}
watch([()=>d.status,()=>d.sub,pool,()=>props.inactive],clearLoad,{flush:'sync'})
async function loadResults(retry?:string[]){
  if(d.running||loadingMore.value||local.value)return
  const id=++loadId
  const keyboard=document.activeElement?.matches(':focus-visible')
  footerNote.value=!!document.activeElement?.closest('.find-more,.result-pager')
  const before=new Map(cards.value.map(c=>[c.key,c.variants.length]))
  loadingMore.value=true;loadNote.value=firstNew.value=''
  if(retry)await session.retry(retry)
  else if(queued.value.length)await session.more()
  else await session.nextRemote()
  // 检索范围、筛选、页码或页面已经切换时，不让旧请求抢回浏览位置。
  if(id!==loadId||disposed||props.inactive)return
  loadingMore.value=false
  if(d.interrupted){loadNote.value='已停止，已取得的作品仍可查看。';return}
  // 主动续取按当前排序一次性合并，定位新作品。仅增加同书版本时定位到对应的原卡片。
  if(d.deferred.length)session.reveal()
  const list=cards.value
  const added=list.filter(c=>!before.has(c.key))
  const first=added[0]||list.find(c=>c.variants.length>(before.get(c.key)||0))
  if(!first){
    loadNote.value=nextFailures.value.length||retry?.some(key=>d.status[key]?.error)?'来源加载失败，已保留原有结果。':
      hasNext.value?'本次没有可显示的新作品，可继续查找。':
      numberFilters.value?'已查完当前范围，没有更多符合筛选的作品。':'没有更多新作品了。'
    return
  }
  const index=list.indexOf(first)
  d.frozen=true;d.page=Math.floor(index/view.value.size)+1;d.anchor=first.main.key
  footerNote.value=footerNote.value&&current.value===slots.value
  firstNew.value=first.key
  loadNote.value=added.length?'新增 '+added.length+' 项，已定位到第一项。':'已合入同书的新版本。'
  await restore(keyboard,true)
}
function top(){
  clearLoad()
  d.scroll=0;d.anchor=''
  if(scroller.value)scroller.value.scrollTop=0
}
function go(n:number){
  d.frozen=true;d.page=n;top()
}
function reflow(change:Parameters<typeof saveView>[1]){
  clearLoad()
  const key=d.anchor||page.value[0]?.main.key
  safely(()=>saveView(family,change))
  const at=cards.value.findIndex(c=>c.variants.some(v=>v.key===key))
  d.page=Math.floor(Math.max(0,at)/view.value.size)+1
  d.anchor=key||''
  displayOpen.value=false
  void restore(false,true)
}
function safely(task:()=>void){
  error.value=''
  try{task()}catch(e){error.value=friendlyError(e)}
}
watch([()=>d.filter,()=>d.order],()=>{
  if(switching)return
  d.page=1;d.randomKeys=[];top()
  if(d.searched&&d.order!=='arrival')d.frozen=true
},{deep:true,flush:'sync'})
watch(session.currentKeys,()=>{if(initialized.value&&!centerLoading.value)session.reconcile()})
watch(()=>props.inactive,inactive=>{
  if(inactive){
    d.frozen=true
    if(d.running)session.stop()
  }else void restore(true)
})
function clearTransient(){
  session.reset()
  d.word=d.submitted=d.category=''
  d.scope=defaultScope();d.folder=[];d.purpose='discovery'
  d.sub='browse';d.pool='online';d.volumes=false
  closeTools()
}
watch(()=>props.from?.id,id=>{
  if(privateSwitch.value)clearTransient()
  privateSwitch.value=false
  if(id)prepareSwitch()
})
function prepareSwitch(){
  privateSwitch.value=!!props.from&&(privateWork(props.from,family)||workRating(props.from,family)==='adult')
  session.reset()
  d.word=props.from?.title.slice(0,160)||'';d.sub='browse';d.category='';d.folder=[];d.volumes=false;d.pool='online'
  closeTools()
  void nextTick(()=>field.value?.focus())
}
function applyScope(next:Scope){
  session.reset()
  d.scope=next;d.category='';d.folder=[];d.volumes=false;d.pool='online'
  notice.value='范围已更改，点击搜索后才会访问所选来源。'
  field.value?.focus()
}
async function search(category='',folder=false,only?:Entry,automatic=false){
  if(category||only)d.folder=[]
  if(!folder)d.volumes=false
  if(category||folder&&!d.folder.length)d.word=''
  if(only)d.scope={mode:'picked',keys:[only.key]}
  d.category=category
  d.pool='online'
  closeTools();error.value=notice.value='';top()
  const parent=d.folder.at(-1)
  const list=eligible.value.filter(s=>(!parent||s.key===parent.ref)&&(!category||s.categories?.includes(category)))
  if(!list.length){
    session.reset()
    d.submitted=d.word.trim().slice(0,160)
    // 首次搜索也能在本地匹配选书入口。下方单独说明尚未启用的查询来源。
    if(interestVisible.value&&!eligible.value.length&&d.submitted)return
    error.value=privacy.value.localOnly?'仅本地阅读已开启，网络搜索已暂停。':'当前范围没有可查询的来源，请先选择或启用来源。'
    return
  }
  await session.start(list,verb.value,automatic,privateSwitch.value?'omit':sensitive.value(d.word))
}
async function visitVolume(url:string){
  error.value=''
  try{await openExternal(url)}catch{error.value='无法打开系统浏览器，请检查默认浏览器或仅本地阅读设置。'}
}
function pageKind(sub:typeof d.sub){
  closeTools()
  if(sub===d.sub)return
  remember()
  switching=true
  try{session.switchTab(sub)}finally{switching=false}
  if(sub!=='official')void restore()
}
function choosePool(id:string){
  d.pool=id;d.randomKeys=[];clearAll();d.page=1;top()
}
function surprise(n:number){
  d.frozen=true
  d.randomKeys=rotateBatch(results.value.map(r=>r.key),d.randomKeys,n)
  go(1)
}
function selectTopic(label:string){
  if(!interestVisible.value)return
  const reload=!!d.submitted||!d.searched
  d.word=''
  if(reload){
    if(eligible.value.length)void search()
    else session.reset()
  }
  d.topic=label
  closeTools();clearAll()
  if(d.deferred.length)session.reveal()
  d.page=1;d.frozen=false;top()
}
function saveTaste(patch:Taste){
  if(!interestVisible.value)return
  safely(()=>saveView(family,patch))
  if(!error.value){
    d.topic='';d.page=1
    if(!d.submitted){
      d.order='arrival'
      if(d.deferred.length)session.reveal()
      d.frozen=false
    }
    top()
  }
}
async function chooseSuggestion(site:Entry,title:string){
  if(busy.value||!interestVisible.value||sensitive.value(title))return
  const current=entryMap.value.get(site.key)
  if(!current?.builtin||current.family!==family||current.platform||current.rating==='adult')return
  d.word=title;d.order='arrival'
  if(!current.enabled)await enable(current,true)
  else await findSuggestion(current)
}
function ignoreId(r:Hit){
  const id=itemId(r)
  if(r.local&&id)return JSON.stringify([family,'shelf',id])
  return JSON.stringify([r.ref,r.title,r.author||'',r.volume||'',r.version||''])
}
function ignore(variants:Hit[]){
  const saved=new Set(views.value.ignored)
  for(const row of variants){
    if(!allowSaving.value||workRating(row,family)==='adult')transientIgnored.value.add(ignoreId(row))
    else saved.add(ignoreId(row))
  }
  if(saved.size>views.value.ignored.length)safely(()=>saveDisplay({ignored:[...saved].slice(-3000)}))
  if(d.randomKeys.length&&!cards.value.length)surprise(1)
}
function restoreIgnored(){
  transientIgnored.value.clear()
  if(views.value.ignored.length)safely(()=>saveDisplay({ignored:views.value.ignored.filter(key=>!familyIgnored(key))}))
}
function prefer(ref:string){
  const key=compared.value?.key
  if(!key||!allowSaving.value)return
  safely(()=>saveDisplay({favorites:{...views.value.favorites,[key]:ref}}))
}
function compare(key:string){
  d.frozen=true;d.expanded=key
  comparison.value?.showModal()
}
function viewWork(row:Hit){
  highlight(row);comparison.value?.close()
  const id=itemId(row)
  if(row.local&&id){emit('open',id);return}
  if(row.mode==='folder'){
    if(!entryMap.value.get(row.ref)?.enabled)return
    session.enterFolder(row)
    void search('',true);return
  }
  if(comic){
    if(id){if(shelved(row,library.value))emit('open',id);else emit('trash',id);return}
    comicPreview.value?.show(row)
  }else{
    const related=cards.value.find(card=>card.variants.some(v=>v.key===row.key))
    emit('detail',row,related?.variants||[row])
  }
}
const pendingLater=ref<NetworkDetail>()
function markLater(book:NetworkDetail){
  const saved=props.markLater?.(book)
  pendingLater.value=saved?undefined:book
  error.value=saved?'':'已入架，待读标记保存失败。请检查本机存储。'
  notice.value=saved?'已放入书架的待读清单。':''
}
watch(error,value=>{if(!value)pendingLater.value=undefined})
async function later(row:Hit){
  if(busy.value)return
  remember(row);busy.value=true;notice.value=error.value=''
  try{
    if(comic){
      const added=await api<{id:string}>('/comics/sources/add',{generation:props.generation,source:row.source,item:row})
      session.bindShelf(row,added.id)
      emit('changed');notice.value='已收藏到「我的漫画」，可在想看中找到。'
    }else{
      const book=await api<NetworkDetail>('/online-books/add',{generation:props.generation,source:row.source,item:row})
      if(book.removed)throw Error('这本书已放入回收站，请先恢复。')
      session.bindShelf(row,book.id)
      markLater(book);emit('changed')
    }
  }catch(e){error.value=friendlyError(e)}
  finally{busy.value=false}
}
async function findSuggestion(site:Entry){
  if(!interestVisible.value||!eligible.value.some(s=>s.key===site.key)||sensitive.value(d.word))return
  closeTools();error.value='';top()
  notice.value='正在「'+site.name+'」查找。再次搜索会使用原来的来源范围。'
  await session.start([site],verb.value)
}
async function enable(site:Entry,suggestion=false){
  if(busy.value)return
  const {word,scope:range,topic,sub,status}=d
  const noTrace=privateSearch.value
  busy.value=true;error.value=''
  try{
    await changeSources(props.generation,[site],{enabled:true})
    const selected=entryMap.value.get(site.key)
    if(disposed||props.inactive||!selected?.enabled||privacy.value.localOnly||privateSearch.value!==noTrace||
      d.word!==word||d.scope!==range||d.topic!==topic||d.sub!==sub||d.status!==status)return
    if(suggestion)await findSuggestion(selected)
    else await search('',false,selected)
  }catch(e){error.value=friendlyError(e)}
  finally{busy.value=false}
}
function upFolder(){
  closeTools();error.value=notice.value=''
  switching=true
  try{session.up()}finally{switching=false}
  void restore()
}
function keydown(e:KeyboardEvent){
  if(e.defaultPrevented||props.inactive||activePlatform.value||e.isComposing||document.querySelector('dialog[open]'))return
  if(e.altKey&&e.key==='ArrowLeft'&&!e.shiftKey&&!e.ctrlKey&&!e.metaKey&&d.folder.length&&
    !(e.target as HTMLElement)?.closest?.('input,textarea,select,[contenteditable=true]')){
    e.preventDefault();upFolder();return
  }
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){
    e.preventDefault();field.value?.focus();field.value?.select()
  }
  if(e.key==='Escape'&&(filtersOpen.value||displayOpen.value||historyOpen.value||failOpen.value||topicsOpen.value)){
    e.preventDefault();closeTools()
  }
}
function toggle(which:typeof historyOpen){
  const was=which.value;closeTools();which.value=!was
}
const toggleFilters=()=>toggle(filtersOpen),toggleTopics=()=>toggle(topicsOpen),toggleDisplay=()=>toggle(displayOpen)
const toggleFailures=()=>toggle(failOpen),toggleHistory=()=>toggle(historyOpen)
function clearAll(){d.filter=emptyFilters();d.order='arrival'}
async function launch(){
  const id=++epoch
  await loadCenter()
  if(disposed||epoch!==id)return
  initialized.value=true
  session.reconcile()
  const custom=session.consume(props.initial)
  if(props.from){prepareSwitch();return}
  if(custom?.scope||custom?.query!==undefined||custom?.purpose){
    applyScope(custom.scope||defaultScope())
    d.word=custom.query||'';d.sub='browse';d.purpose=custom.purpose||'discovery'
    notice.value=d.word&&!custom.submit?'点击搜索后才会将关键词发送到所选来源。':''
    if(custom.submit)await search()
    else if(!d.word)field.value?.focus()
  }else if(d.searched||d.word||d.sub!=='browse')await restore(true)
  else if(eligible.value.some(s=>s.builtin&&s.access==='read'))await search('',false,undefined,true)
}
onMounted(()=>{window.addEventListener('keydown',keydown,true);void launch()})
onBeforeUnmount(()=>{
  remember()
  epoch++;disposed=true
  session.stop()
  window.removeEventListener('keydown',keydown,true)
  if(!allowSaving.value||sensitive.value(d.word))clearTransient()
})
</script>
<template>
  <section class="ui harbor discovery-page" :class="{'discovery-comic':comic}" :aria-label="'发现'+name">
    <header class="find-top">
      <nav class="top-tabs" aria-label="内容发现">
        <button v-for="f in (['novel','comic'] as const)" :key="f"
          :aria-current="family===f&&d.sub==='browse'?'page':undefined"
          @click="family===f?pageKind('browse'):emit('discover',{family:f})">发现{{familyName[f]}}</button>
        <button v-if="!view.hideStore" :aria-current="d.sub==='browseShop'&&!laterList?'page':undefined" @click="pageKind('browseShop');if(laterList)choosePool('online')">逛书店</button>
        <button :aria-current="d.sub==='random'?'page':undefined" @click="pageKind('random')">书荒模式</button>
        <button :aria-current="laterList?'page':undefined" @click="pageKind('browseShop');if(!laterList)choosePool('later')">稍后读</button>
        <button :aria-current="d.sub==='official'?'page':undefined" @click="pageKind('official')">官方平台</button>
        <button @click="emit('updates')">我的追更</button>
        <button class="find-center" @click="emit('sources',{filter:family})">来源中心</button>
      </nav>
    </header>
    <PlatformDirectory v-if="d.sub==='official'" :comic="comic"/>
    <div v-else ref="scroller" class="find-scroll" :class="{'finding-picks':batchPick,'find-submitted':!from&&!local&&d.sub==='browse'&&d.searched&&cards.length}" @scroll.passive="remember()">
      <div v-if="from" class="find-banner">
        <span v-if="switchedComic">为《{{switchedComic.title}}》换源 · {{comicPosition(switchedComic)}}。请核对话名和页序，两个版本的进度分别保存。</span>
        <span v-else>为《{{from.title}}》换源 · {{from.current_title||'未开始阅读'}}。请核对版本与目录，原作的进度会保留。</span>
        <button class="link" @click="emit('open',from.id)">返回原作</button><button class="link" @click="emit('clear')">退出换源</button>
      </div>
      <div v-if="d.sub==='random'||d.sub==='browseShop'&&!laterList" class="find-pools" role="group" aria-label="选书范围">
        <button v-for="(label,key) in {online:'所选来源',shelf:'我的藏书',later:comic?'我的想看':'我的待读',new:'近两周入架',fresh:'有新章节',forgotten:'一个月没翻过'}" :key="key" :aria-pressed="pool===key" @click="choosePool(key)">{{label}}</button>
        <template v-if="d.sub==='random'">
          <button v-if="!singlePick" class="primary" :disabled="!results.length" @click="surprise(1)"><Dices/>随便来一{{comic?'部':'本'}}</button>
          <button :disabled="!results.length" @click="surprise(6)">换一批</button>
          <button v-if="d.randomKeys.length" class="link" @click="d.randomKeys=[]">全部候选 {{results.length}}</button>
        </template>
      </div>
      <div v-if="d.sub==='random'" class="find-pools find-random" role="group" aria-label="挑选偏好">
        <button v-for="(label,k) in {short:'短篇',long:'长篇'}" :key="k" :aria-pressed="d.filter.length===k" @click="d.filter.length=d.filter.length===k?'':k">{{label}}</button>
        <button v-for="(label,k) in {done:'已完结',series:'连载中'}" :key="k" :aria-pressed="d.filter.status===k" @click="d.filter.status=d.filter.status===k?'':k">{{label}}</button>
        <button :aria-pressed="d.order==='updated'" @click="d.order=d.order==='updated'?'arrival':'updated'">最近更新优先</button>
        <button :aria-pressed="d.filter.excludeRead" @click="d.filter.excludeRead=!d.filter.excludeRead">排除读过的</button>
      </div>
      <div v-if="!local" class="find-search" role="search">
        <div class="field-search"><Search/>
          <input ref="field" v-model="d.word" :aria-label="'搜索'+name" type="search" maxlength="160"
            :placeholder="comic?'漫画名、作者或关键词':'书名、作者或关键词'" @keydown.enter.prevent="!$event.isComposing&&search()">
          <button v-if="d.word" class="compact" aria-label="清空搜索词" @click="d.word='';field?.focus()"><X/></button>
          <button v-if="shownHistory.length&&!privateSearch" class="compact" aria-label="搜索历史" :aria-expanded="historyOpen" @click="toggleHistory"><History/></button>
        </div>
        <ScopePicker ref="picker" :exclude="from?.source_id" :generation="generation" :family="family" :scope="d.scope" :purpose="verb" @apply="applyScope" @manage="emit('sources',$event)"/>
        <button v-if="d.running" class="find-submit" @click="session.stop()"><Square/>停止</button>
        <button v-else class="primary find-submit" :disabled="!initialized||privacy.localOnly" @click="search()">搜索</button>
        <button class="find-private" :aria-pressed="quietReading||forcedPrivate||privateSearch" :disabled="quietReading||forcedPrivate" :title="forcedPrivate?'为保护隐私，本次不记录关键词与来源使用情况':'本次搜索不记录关键词和来源使用情况'" aria-label="无痕搜索" @click="privateSearch=!privateSearch"><i aria-hidden="true"/><span>无痕</span></button>
      </div>
      <InterestBar v-if="interestVisible&&initialized" :family="family" :view="view" :topic="d.topic" :term="d.submitted"
        :busy="busy" :ignored="ignoredCount" :matches="matched" :restrict="scope.active.mode!=='all'"
        :members="scope.members.map(site=>site.key)" :show-covers="!cards.length&&!d.running&&!numberFilters" :already="already" :sensitive="sensitive"
        @save="saveTaste" @select="selectTopic" @direct="chooseSuggestion" @restore="restoreIgnored" @error="error=$event"/>
      <div v-if="historyOpen&&shownHistory.length&&!privateSearch" class="find-pools">
        <button v-for="(h,i) in shownHistory" :key="i" @click="d.word=h.word;closeTools();field?.focus()">{{h.word}}</button>
        <button class="link" @click="safely(clearHistory);closeTools()">清空历史</button>
      </div>
      <div v-if="d.folder.length" class="find-banner">
        <button @click="upFolder"><ArrowLeft/>上一级</button><span>{{d.folder.map(s=>s.name).join(' / ')}}</span>
      </div>
      <div v-if="centerError||error||d.warning||notice" class="find-banner" :class="{'harbor-error':error||centerError}" role="status">
        <span>{{error||centerError||d.warning||notice}}</span>
        <button v-if="pendingLater&&error" :disabled="busy" @click="markLater(pendingLater)">重试保存待读</button>
        <button v-if="centerError" @click="loadCenter">重新加载</button>
        <button v-else aria-label="关闭提示" class="link" @click="error=notice=d.warning=''"><X/></button>
      </div>
      <div v-if="local||initialized&&(eligible.length||d.searched)" class="find-tools">
        <div class="find-status" aria-live="polite">
          <strong v-if="local||d.category||d.submitted">{{local?(laterList?'稍后读':'书架选书'):d.category||(d.submitted?'“'+d.submitted+'”':'')}}</strong>
          <span>{{topicOnly?'站内匹配':'已取得'}} {{cards.length}} 项</span>
          <span v-if="!local&&d.searched">{{complete.length}} 个来源已返回</span>
          <span v-if="!local&&d.running">{{d.pending.length}} 个查询中</span>
          <span v-if="loadNote&&!footerNote">{{loadNote}}</span>
          <button v-if="!local&&failures.length" class="find-warn" :aria-expanded="failOpen" @click="toggleFailures">{{failures.length}} 个异常<ChevronDown/></button>
        </div>
        <div class="find-tools-end">
          <button v-if="!local&&(categories.length||comic)" :aria-expanded="topicsOpen" @click="toggleTopics">专题<ChevronDown/></button>
          <button aria-label="筛选作品" :aria-expanded="filtersOpen" @click="toggleFilters"><SlidersHorizontal/>筛选{{numberFilters?' '+numberFilters:''}}</button>
          <select v-model="d.order" aria-label="作品排序"><option v-for="(title,key) in orderOptions" :key="key" :value="key">{{key==='arrival'&&byRelevance?(d.submitted?'相关度优先':'兴趣优先'):title}}</option></select>
          <button v-if="!singlePick&&!batchPick" :aria-expanded="displayOpen" aria-label="显示方式" @click="toggleDisplay"><LayoutGrid/>{{modes[view.mode]}}<ChevronDown/></button>
          <span v-if="slots>1" class="find-turn">
            <button aria-label="快速上一页" :disabled="current===1" @click="go(current-1)"><ChevronLeft/></button>
            <span :title="!local&&hasNext?'仅统计已取得的页面':undefined">{{!local&&hasNext?'第 '+current+' 页':current+' / '+slots}}</span>
            <button aria-label="快速下一页" :title="current>=slots&&canLoad?'继续查询所选来源':'下一页'" :disabled="current>=slots&&!canLoad" @click="current<slots?go(current+1):loadResults()"><ChevronRight/></button>
          </span>
        </div>
      </div>
      <section v-if="!local&&topicsOpen" class="find-drawer find-topics">
        <div v-if="categories.length">
          <h3>来源分类</h3>
          <button v-for="c in categories" :key="c.site.key+c.label" @click="search(c.label,false,c.site)">{{c.label}} <small>{{c.site.name}}</small></button>
        </div>
        <div v-if="comic">
          <h3>整卷获取</h3>
          <button v-for="s in eligible.filter(s=>s.access==='volume'||s.kind==='commons')" :key="s.key" @click="d.folder=[];d.volumes=true;search('',true,s)">{{s.name}}</button>
          <button class="link" @click="emit('sources',{filter:'open'})">更多整卷来源<ArrowUpRight aria-hidden="true"/></button>
        </div>
        <div v-if="comic&&!privacy.localOnly&&!d.noTrace">
          <h3>前往作者原站获取 <small>使用系统浏览器打开，文件可手动导入</small></h3>
          <button @click="visitVolume('https://littlegoodfrog.itch.io/matchmaker-vol-1')">Matchmaker · 第一卷 <small>itch.io</small><ArrowUpRight aria-hidden="true"/></button>
          <button @click="visitVolume('https://booth.pm/ja/items/1980836')">ワインドアップメイド <small>BOOTH · 访问受限</small><ArrowUpRight aria-hidden="true"/></button>
        </div>
      </section>
      <div v-if="displayOpen&&!singlePick&&!batchPick" class="find-drawer find-display">
        <div class="find-pools" aria-label="作品展示">
          <button v-for="(title,key) in modes" :key="key" :aria-pressed="view.mode===key" @click="reflow({mode:key as Mode})">{{title}}</button>
        </div>
        <label v-if="view.mode!=='list'&&view.mode!=='compact'">列数
          <select aria-label="封面列数" :value="view.columns" @change="reflow({columns:Number(($event.target as HTMLSelectElement).value)})">
            <option :value="0">自适应</option><option v-for="n in [4,5,6,7,8,9,10]" :key="n" :value="n">{{n}} 列</option>
          </select>
        </label>
        <label><input type="checkbox" :checked="view.aggregate" @change="reflow({aggregate:!view.aggregate})">聚合同书版本</label>
        <label><input type="checkbox" :checked="view.hideStore" @change="d.sub==='browseShop'&&!laterList&&pageKind('browse');reflow({hideStore:!view.hideStore})">隐藏逛书店</label>
        <template v-if="!view.hideStore">
          <label><input type="checkbox" :checked="!view.hideTopics" @change="safely(()=>saveView(family,{hideTopics:!view.hideTopics}))">书店专题</label>
          <label><input type="checkbox" :checked="!view.hidePick" @change="safely(()=>saveView(family,{hidePick:!view.hidePick}))">今日随便翻</label>
        </template>
      </div>
      <div v-if="filtersOpen" class="find-drawer find-filters">
        <label>结果内查找<input type="search" v-model="d.filter.local" placeholder="标题、别名、简介"></label>
        <label>作者<input type="search" v-model="d.filter.author" placeholder="作者名称"></label>
        <label>来源<select v-model="d.filter.source"><option value="">全部来源</option><option v-for="[id,title] in sites" :value="id" :key="id">{{title}}</option></select></label>
        <label>题材<select v-model="d.filter.genre"><option value="">全部题材</option><option v-for="s in genres" :key="s">{{s}}</option></select></label>
        <label>语言<select v-model="d.filter.language"><option value="">全部语言</option><option v-for="s in languages" :key="s">{{s}}</option></select></label>
        <label v-if="regions.length">地区<select v-model="d.filter.region"><option value="">全部地区</option><option v-for="s in regions" :key="s">{{s}}</option></select></label>
        <label>作品状态<select v-model="d.filter.status"><option value="">全部状态</option><option v-for="(v,k) in workStates" :value="k" :key="k">{{v}}</option></select></label>
        <label v-if="comic&&!local">阅读方式<select v-model="d.filter.kind"><option value="">全部方式</option><option value="read">直接阅读</option><option value="file">整卷下载</option></select></label>
        <label title="优先按已标篇幅，其次按十万字或四十章分界。未标明字数和章节数的作品不参与估算。">篇幅<select v-model="d.filter.length"><option value="">不限篇幅</option><option value="short">短篇</option><option value="long">长篇</option></select></label>
        <div class="filter-actions">
          <label class="find-check"><input type="checkbox" v-model="d.filter.excludeRead">排除读过的作品</label>
          <button @click="clearAll">清除筛选</button>
          <button v-if="picking&&ignoredCount" @click="restoreIgnored">恢复忽略的 {{ignoredCount}} 项</button>
        </div>
      </div>
      <div v-if="d.purpose==='private'||d.deferred.length||numberFilters&&!filtersOpen" class="find-banner">
        <span v-if="d.purpose==='private'">单独查看 · 离开后清除本次结果</span>
        <button v-if="d.deferred.length" class="link" @click="session.reveal()">{{d.deferred.length}} 项新结果 · 合入当前排序</button>
        <template v-if="numberFilters&&!filtersOpen">
          <button v-for="c in conditions" :key="c.key" :aria-label="'移除筛选 '+c.label" :title="c.label" class="filter-tag" @click="removeFilter(c.key)"><span>{{c.label}}</span><X/></button>
          <button class="link" @click="clearAll">清除 {{numberFilters}} 项筛选</button>
        </template>
      </div>
      <div v-if="!local&&failures.length&&(failOpen||failuresOnly)" class="find-drawer find-fail">
        <header><h3>{{failuresOnly?'所查来源暂时都没有返回结果':'暂时不可用的来源'}}</h3>
          <button :disabled="d.running" @click="loadResults(failures)"><RefreshCw/>仅重试失败来源</button></header>
        <div v-for="key in failures" :key="key">
          <strong>{{entryMap.get(key)?.name}}</strong><span>{{d.status[key].stage}} · {{d.status[key].error}}</span>
          <button class="link" :disabled="d.running" @click="loadResults([key])">重试</button>
          <button class="link" @click="emit('sources',{id:key})">查看或停用</button>
        </div>
      </div>
      <section v-if="folders.length" class="find-catalog" aria-label="子目录与翻页">
        <header><strong>目录与翻页</strong><small>按原站目录逐层浏览，搜索只匹配当前层。</small></header>
        <div class="find-folders">
          <button v-for="row in visibleFolders" :key="row.key" :title="row.source_name+' · '+row.title" @click="viewWork(row)">
            <ChevronRight v-if="row.next_page"/><FolderOpen v-else/>
            <span>{{row.title}}</span><small>{{row.source_name}}</small>
          </button>
        </div>
        <ResultPager v-if="folders.length>12" :page="d.folderPage" :total="folders.length" :size="12" fixed @page="d.folderPage=$event"/>
      </section>
      <template v-if="page.length">
        <div class="result-spread" :class="{'has-aside':showAside}">
        <h2 v-if="showAside&&highlighted&&d.submitted&&!local&&d.sub==='browse'" class="result-heading" :title="highlighted.main.title">{{highlighted.main.title}}</h2>
        <div class="find-results" :data-mode="shownMode" :class="{'fixed-columns':!!view.columns&&!batchPick,'find-single':singlePick,'find-picks':batchPick}" :style="{'--find-columns':view.columns}">
          <DiscoveryItem v-for="(card,i) in page" :key="card.key" :card="card" :family="family" :mode="showAside||shownMode==='dense'?'grid':shownMode" :inspect="showAside" :highlighted="showAside&&highlighted===card" @select="highlight" :single="singlePick" :picked="batchPick" :can-rotate="results.length>1"
            :library="library" :switching="!!switchedComic&&switchedComic.id!==itemId(card.main)" :busy="busy" :data-work-index="i" :class="{'find-first-new':firstNew===card.key}" :random="d.sub==='random'" :can-ignore="tuned"
            @detail="viewWork" @later="later" @read="id=>{remember(card.main);emit('read',id)}" @compare="compare(card.key)"
            @author="d.filter.author=$event;d.randomKeys=[];top()" @genre="d.filter.genre=$event;d.randomKeys=[];top()" @ignore="ignore(card.variants)" @another="surprise(1)"/>
        </div>
        <DiscoveryAside v-if="showAside&&highlighted" :key="highlighted.key" :card="highlighted" :library="library"
          :family="family" :busy="busy" :inactive="inactive" :switching="!!switchedComic&&switchedComic.id!==itemId(highlighted.main)"
          @read="(id,chapter,page)=>{highlight(highlighted.main);emit('read',id,chapter,page)}" @detail="viewWork" @later="later" @compare="compare(highlighted.key)"/>
        </div>
        <StoreHighlights v-if="recommendations.length>1&&current===1&&!view.hideStore" :items="recommendations"
          :library="library" :comic="comic" :filter="d.filter" :pick="!view.hidePick" :topics="!view.hideTopics"
          @open="viewWork" @apply="Object.assign(d.filter,$event)" @hide="hideSection"/>
      </template>
      <div v-else-if="!local&&(d.running||centerLoading||!initialized)" class="harbor-empty" role="status">
        <BookOpen/><h2>{{d.running?'正在取回作品':'正在读取来源'}}</h2><p v-if="d.pending.length">{{d.pending.length}} 个来源正在查询或等待。先返回的作品会先显示。</p>
      </div>
      <div v-else-if="interestVisible&&!eligible.length&&(d.submitted||topicOnly)&&!numberFilters" class="find-banner">
        <span>当前范围还没有可在光猫内搜索的来源。</span>
        <button class="link" @click="emit('sources',{filter:family})">选择{{name}}来源</button>
        <button class="link" @click="picker?.open()">调整搜索范围</button>
      </div>
      <div v-else-if="tuned&&(topicOnly||candidates.length)&&!numberFilters&&!failuresOnly" class="find-banner">
        <span>{{topicOnly?'当前已加载的目录里还没有匹配「'+d.topic+'」的作品。':'偏好已过滤当前目录中的作品。'}}</span>
        <button class="link" @click="selectTopic('*')">查看全部作品</button>
        <button class="link" @click="picker?.open()">调整搜索范围</button>
      </div>
      <div v-else-if="!local&&!eligible.length&&!numberFilters&&!failuresOnly" class="harbor-empty find-start">
        <Compass/><h2>{{privacy.localOnly?'仅本地阅读':options.length?'从一家书店开始':'当前范围没有可查询的来源'}}</h2>
        <p>{{privacy.localOnly?'可以逛逛自己的书架和待读，已下载的章节仍可阅读。':'搜索只会访问你选中的可用来源。可以在来源中心逐个启用、导入规则，或将常用来源放进一个组合。'}}</p>
        <div v-if="!privacy.localOnly&&d.scope.mode==='default'&&scope.active.mode==='all'" class="find-starters">
          <button v-for="s in starters" :key="s.key" :disabled="busy" @click="enable(s)">
            <strong>{{s.name}}</strong><small>{{s.language}} · {{accessName[s.access]}}</small><span>启用并浏览<ArrowUpRight/></span>
          </button>
        </div>
        <div class="harbor-actions">
          <button class="primary" @click="emit('sources',{filter:family})">选择{{name}}来源</button>
          <button v-if="!privacy.localOnly" @click="picker?.open()">调整搜索范围</button>
          <button @click="pageKind('random');choosePool('shelf')">从书架选一本</button>
        </div>
      </div>
      <p v-else-if="!local&&hasNext&&!numberFilters" class="find-continue">本页没有可显示的作品，可以继续查下一页。</p>
      <div v-else-if="(!failuresOnly||local)&&(!folders.length||numberFilters)" class="harbor-empty find-no-match">
        <svg class="find-empty-mark" viewBox="0 0 164 114" aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
          <g stroke-width="1" opacity=".5">
            <path d="M8 71q5-4 11 0t11 0m102-21q5-3 10 0t10 0M20 99h32m56 0h34M33 46h7m-3.5-3.5v7M126 24h8m-4-4v8"/>
            <circle cx="53" cy="21" r="1.7"/><circle cx="140" cy="73" r="1.3"/><circle cx="20" cy="59" r="1"/>
          </g>
          <g stroke-width="1.65">
            <path d="M62 49q-3-6 0-15l1-16q1-2 3 0l10 9q7-2 14 0l11-9q2-2 2 1v16q3 7 0 14M69 39q3-4 6 0m15 0q3-4 6 0M80 42l3 2 2-2m-2 2q-2 4-5 1m5-1q2 4 5 1M65 43l-10-2m11 5-9 1m44-4 9-2m-9 5 9 1"/>
            <path d="M78 52h10m12 0h16v47H49V52h17m-10 1v45m53-44v44"/>
            <path d="M67 56q-2-9 5-9t5 9q-6 3-10 0Zm21 0q-2-9 5-9t6 9q-6 3-11 0Z" fill="var(--ui-control)"/>
          </g>
          <path d="M70 52v4m4-4v4m18-4v4m4-4v4M59 95h47V60H59Zm13-21h21m-17 5h13" opacity=".65"/>
        </svg>
        <h2>{{local?'这里还没有匹配的藏书':d.interrupted?'搜索已停止':numberFilters?'没有符合筛选的作品':paused?'没有找到匹配的作品':'选择来源，开始浏览'}}</h2>
        <p v-if="numberFilters">可以放宽筛选。没有提供篇幅、语言或连载状态的作品不会被自动归类。</p>
        <p v-else-if="paused">已查过所选来源。可以试试较短的书名、作者名，或扩大搜索范围。</p>
        <p v-else-if="!local&&!d.searched">当前有 {{eligible.length}} 个可查询来源。输入关键词搜索，或留空浏览来源提供的目录。</p>
        <div class="harbor-actions">
          <button v-if="numberFilters" @click="clearAll">清除筛选</button>
          <button v-if="!local" @click="picker?.open()">调整搜索范围</button>
          <button v-if="!local&&!d.searched" class="primary" @click="search()">浏览所选来源</button>
          <button v-if="local" @click="pageKind('browse')">浏览网络来源</button>
        </div>
      </div>
      <div class="find-more" v-if="!local&&!singlePick&&!batchPick&&(loadingMore||current===slots&&!d.running&&(hasNext||nextFailures.length||loadNote&&footerNote))">
        <template v-if="loadingMore">
          <span role="status">正在加载 · {{d.pending.length}} 个来源待返回</span>
          <button @click="session.stop()">停止加载</button>
        </template>
        <template v-else>
          <span v-if="loadNote&&footerNote" role="status">{{loadNote}}</span>
          <button v-if="nextFailures.length" @click="loadResults(nextFailures)">重试 {{nextFailures.length}} 个失败来源</button>
          <template v-if="hasNext">
            <span>{{nextSource}}</span>
            <button @click="loadResults()">{{queued.length?(d.interrupted?'继续查询':'查询下一批'):'加载更多作品'}}<ChevronRight/></button>
          </template>
        </template>
      </div>
      <ResultPager v-if="!singlePick&&(slots>1||!local&&hasNext||cards.length>12)" :page="current" :size="view.size" :total="cards.length" :more="!local&&(d.running||hasNext)" :can-load="canLoad" @load="loadResults()" @page="go" @size="size=>reflow({size})"/>
    </div>
    <dialog class="ui find-compare" ref="comparison" aria-label="比较来源" @click.self="comparison?.close()" @close="d.expanded=''">
      <section class="sheet" v-if="compared">
        <header class="sheet-top"><h2>{{compared.main.title}} · {{compared.variants.length}} 个版本</h2><button class="compact" aria-label="关闭版本比较" @click="comparison?.close()"><X/></button></header>
        <div class="sheet-body">
          <p class="harbor-muted">各版本分别保留进度、书签和笔记。首选来源只影响同书展示。</p>
          <div class="edition-head" aria-hidden="true">
            <span>封面</span><span>题名与来源</span><span>版本信息</span><span>最近章节</span><span>检测与离线</span><span>操作</span>
          </div>
          <div class="find-versions" :class="{'edition-preferred':views.favorites[compared.key]===row.ref}" v-for="row in compared.variants" :key="row.key">
            <DiscoveryItem :card="{main:row,variants:[row],key:row.key}" :family="family" mode="list" :library="library"
              :busy="busy" :switching="!!switchedComic&&switchedComic.id!==itemId(row)" compare @detail="viewWork" @read="id=>{comparison?.close();emit('read',id)}" @later="later"/>
            <button v-if="allowSaving&&workRating(row,family)!=='adult'" :aria-pressed="views.favorites[compared.key]===row.ref" @click="prefer(row.ref)">
              {{views.favorites[compared.key]===row.ref?'首选来源':'设为首选'}}
            </button>
          </div>
        </div>
      </section>
    </dialog>
    <ComicDiscover v-if="comic" ref="comicPreview" :generation="generation" :from="switchedComic"
      @open="emit('open',$event)" @read="(id,chapter,page)=>emit('read',id,chapter,page)" @refresh="emit('changed')" @downloads="emit('downloads')" @manage="emit('sources',$event)"/>
  </section>
</template>
