<script setup lang="ts">
import {computed,defineAsyncComponent,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {BookOpen,Filter,NotebookPen,Search,X} from 'lucide-vue-next'
import type {Book,ChapterContent,ReadingTarget} from '../book_types'
import {bookProgressText,localEditionLabels,readShelfFlags,recentTime,sourceLabels} from '../book_shelf'
import {searchText} from '../search_text'
import {entryMap} from '../source_center'
import {comicSource,followsComic,pageLabel,type Comic} from '../comic_pages'
import type {useLibraryList} from '../library_list'
import {api} from '../api'
import {catalogue,familyOf,members,profile,workKey,type Work} from '../catalogue'
import {fetchNotes,caption,linkTo,notePairs,type NoteEntry,type Frame,type Hit,type LibraryPlace,type NotePlace} from '../notebook'
import {colors,useImpression} from '../impression'
import LibraryListStatus from './LibraryListStatus.vue'
import AppSelect from './AppSelect.vue'
import ReadingOrigin from './ReadingOrigin.vue'
import RecentCover from './RecentCover.vue'
import SearchIndex from './SearchIndex.vue'
const Notebook=defineAsyncComponent(()=>import('./NotebookView.vue'))

type Result={key:string;item:Work;kind:'work'|'body'|'bookmark'|'annotation';meta:string;line:string;quote:string;edition?:string;
 position?:ReadingTarget;frame?:Frame;missing?:boolean}
type Source=ReturnType<typeof useLibraryList>
const props=defineProps<{initial?:LibraryPlace;generation:string;range?:string[];notebook?:boolean;books:Book[];comics:Comic[];lists:Source[]}>()
const emit=defineEmits<{close:[];discover:[query:string,family:'novel'|'comic'];open:[kind:'shelf'|'comics',id:string,place:LibraryPlace,position?:ReadingTarget,frame?:Frame]}>()
const notesPane=ref<{close:()=>void;requestExit:(next:()=>void)=>void}>()
function requestExit(next:()=>void){
 if(notebook.value&&notesPane.value)notesPane.value.requestExit(next)
 else next()
}
function dismiss(){
 if(notebook.value&&notesPane.value)notesPane.value.close()
 else close()
}
defineExpose({requestExit})
const panel=ref<HTMLDialogElement>(),input=ref<HTMLInputElement>(),list=ref<HTMLElement>(),excerpt=ref<HTMLElement>()
const query=ref(props.initial?.query||''),active=ref(0),limit=ref(30),notebook=ref(!!(props.notebook||props.initial?.notes))
const filters={all:'全部',shelf:'图书',comics:'漫画',favorite:'收藏',later:'待读与想看',following:'追更'}
const categories={all:'全部',work:'书名',body:'正文',annotation:'笔记',bookmark:'书签'}
const scope=ref<keyof typeof filters>(props.initial?.scope??'all')
const kind=ref<keyof typeof categories>(props.initial?.kind??'all'),range=ref(props.initial?.range??'all')
const scopeOptions=Object.entries(filters).map(([value,label])=>({value:value as keyof typeof filters,label:value==='all'?'图书与漫画':label}))
const selectOptions=(items:string[])=>[{value:'',label:'不限'},...items.map(value=>({value,label:value}))]
const swatches=selectOptions(colors),lights=selectOptions(['深','浅'])
const flags=readShelfFlags(),filterPanel=ref(false)
const complete=computed(()=>props.lists.every(l=>l.state.value==='ready'))
const settled=computed(()=>props.lists.every(l=>l.state.value!=='loading'))
const all=computed<Work[]>(()=>[...props.books,...props.comics])
const collection=computed(()=>{
 const sources=sourceLabels(props.books),edition=localEditionLabels(props.books)
 const books=props.books.map(b=>({
  item:b,stamp:recentTime(b),edition:edition.get(b.id),
  meta:[b.author,sources.get(b.source_id||'')||b.source_name,b.format.toUpperCase()].filter(Boolean).join(' · '),
  progress:b.status==='read'?'已读':b.current_missing?'历史章节已移除':b.format==='pdf'&&b.state.page?'第 '+b.state.page+' 页':
   b.progress?bookProgressText(b):recentTime(b)?'已开始':'未读',
  favorite:!!flags[b.id]?.includes('favorite'),later:!!flags[b.id]?.includes('later'),following:!!b.follow,
  key:[b.title,b.author,sources.get(b.source_id||'')||b.source_name||'本地图书',b.format,edition.get(b.id),b.category,b.description]
 }))
 const comics=props.comics.map(c=>({
  item:c,stamp:c.last_read||'',edition:'',meta:[c.author,comicSource(c)].filter(Boolean).join(' · '),
  progress:[c.current_title,pageLabel(c)].filter(Boolean).join(' · ')||c.count+' 话',
  favorite:!!c.favorite,later:c.status==='want',following:followsComic(c),
  key:[c.title,c.author,comicSource(c),c.tags,c.category,c.group_name,entryMap.value.get('comic:'+c.source_id)?.name]
 }))
 return [...books,...comics].map(row=>{
  const p=profile(row.item)
  return {...row,exact:searchText(row.item.title),key:searchText([...row.key,p.original,p.series,p.tags,p.translator,
    p.intro,p.memo,p.publisher,p.impression,p.edition,p.group,p.isbn].join(' '))}
 }).sort((a,b)=>b.stamp.localeCompare(a.stamp)||b.item.created_at.localeCompare(a.item.created_at))
})
const byName=computed(()=>new Map(collection.value.map(row=>[workKey(row.item),row])))
const rangeOptions=computed(()=>[
 {value:'all',label:'全部书库'},
 ...(props.range?[{value:'here',label:'当前书架'}]:[]),
 ...catalogue.value.lists.map(c=>({value:'list-'+c.id,label:'清单 · '+c.name})),
 ...collection.value.map(r=>({value:workKey(r.item),label:[r.item.title,r.edition,r.meta].filter(Boolean).join(' · ')}))
])
const group=computed(()=>{
 const id=range.value,s=scope.value
 let rows=all.value
 if(id==='here'){
  const allowed=new Set(props.range)
  rows=rows.filter(w=>allowed.has(workKey(w)))
 }else if(id.startsWith('list-')){
  const c=catalogue.value.lists.find(c=>'list-'+c.id===id)
  rows=c?members(rows,c):[]
 }else if(id!=='all')rows=rows.filter(w=>workKey(w)===id)
 return rows.filter(w=>s==='all'||(s==='shelf'||s==='comics'?(s==='shelf')===('format' in w):byName.value.get(workKey(w))?.[s]))
})
const {filter,filtered,active:hasFilter,running,missed,reset}=useImpression(group)
if(props.initial)Object.assign(filter,props.initial.filter)
const selectedSet=computed(()=>new Set(filtered.value.map(workKey)))
const booksInScope=computed(()=>filtered.value.filter((w):w is Book=>'format' in w))
const indexIds=shallowRef<string[]>([]),stale=ref(0),indexState=ref<'loading'|'ready'|'failed'>('loading')
const indexed=computed(()=>new Set(indexIds.value))
const scopeIndexed=computed(()=>booksInScope.value.filter(b=>indexed.value.has(b.id)))
const returnHint=ref('')
const notes=shallowRef<NoteEntry[]>([]),body=shallowRef<Hit[]>([]),more=ref(false),waiting=ref(false),error=ref('')
const text=computed(()=>query.value.trim())
const searchKind=computed(()=>kind.value)
watch([text,filtered,indexIds,searchKind,notebook],(_,__,cleanup)=>{
 notes.value=[];body.value=[];error.value='';stale.value=0;more.value=false;waiting.value=false
 const q=text.value,selected=filtered.value,area=searchKind.value,notesKind=area==='bookmark'||area==='annotation'?area:undefined
 if(notebook.value||!selected.length||area==='work'||(!q&&!notesKind))return
 const book_ids=scopeIndexed.value.map(b=>b.id)
 if(area==='body'&&!book_ids.length)return
 const request=new AbortController(),signal=request.signal
 waiting.value=true
 const timer=window.setTimeout(async()=>{
  try{
   const tasks:Promise<unknown>[]=[]
   if(area!=='body')tasks.push(fetchNotes(props.generation,selected,q,0,signal,notesKind).then(result=>{
    if(signal.aborted)return
    notes.value=result.items;more.value=more.value||result.more
   }))
   if(q&&book_ids.length&&!notesKind)tasks.push(api<{items:Hit[];more:boolean;stale:number}>('/books/index/query',
    {generation:props.generation,book_ids,query:q},signal).then(result=>{
     if(signal.aborted)return
     body.value=result.items;stale.value=result.stale;more.value=more.value||result.more
    }))
   const results=await Promise.allSettled(tasks)
   if(!signal.aborted&&results.some(t=>t.status==='rejected'))error.value='部分正文或笔记未能读取，请核对索引。'
  }finally{if(!signal.aborted)waiting.value=false}
 },255)
 cleanup(()=>{clearTimeout(timer);request.abort()})
},{immediate:true})
const emptyReason=computed(()=>{
 if(!complete.value)return '部分书目还没有载入。'
 if(!all.value.length)return '本地书库还没有可检索的作品。'
 if(!filtered.value.length)return '当前范围没有符合条件的作品，请调整筛选。'
 if(kind.value==='body'){
  if(!text.value)return '输入要查找的正文。'
  if(!booksInScope.value.some(b=>!b.source_id&&b.format!=='web'))return '该范围没有可建立本机索引的图书。'
  if(indexState.value==='loading')return '正在核对本机索引…'
  if(indexState.value==='failed')return '索引状态未能读取，请在左下角刷新。'
  if(!scopeIndexed.value.length)return '当前范围尚未建立正文索引，请在左下角建立。'
 }
 return error.value||stale.value?'已读到的内容中没有匹配项。':'没有匹配的结果。'
})
const workMatches=computed<Result[]>(()=>{
 const q=searchText(query.value)
 const rows=collection.value.filter(r=>selectedSet.value.has(workKey(r.item))&&(!q||r.key.includes(q)))
 if(q)rows.sort((a,b)=>Number(b.exact===q)-Number(a.exact===q))
 return rows.map(row=>({key:workKey(row.item),item:row.item,kind:'work',meta:row.meta,line:row.progress,edition:row.edition,quote:''}))
})
const matches=computed<Result[]>(()=>{
 const k=kind.value
 const items:Result[]=k==='all'||k==='work'?workMatches.value.slice():[]
 const map=new Map(booksInScope.value.map(b=>[b.id,b]))
 if(k==='all'||k==='body')for(const h of body.value){
  const w=map.get(h.book_id)
  if(!w)continue
  const heading=h.title||'第 '+(h.chapter+1)+(w.format==='pdf'?' 页':' 章')
  items.push({key:'body-'+w.id+'-'+h.chapter+'-'+h.offset,item:w,kind:'body',meta:heading,line:'正文',quote:h.quote,
     position:{page:h.chapter+1,offset:w.format==='pdf'?0:h.offset}})
 }
 for(const {n,w} of notePairs(notes.value,filtered.value)){
  if(k!=='all'&&k!==n.kind)continue
  items.push({key:workKey(w)+'-'+n.id,item:w,kind:n.kind,meta:caption(n,w),line:categories[n.kind],
   quote:[n.quote,n.body,n.title].filter(Boolean).join('　')||'书签',missing:!!n.missing,...linkTo(n)})
 }
 return items
})
const shown=computed(()=>matches.value.slice(0,limit.value))
const current=computed(()=>matches.value[active.value])
const preview=ref(''),heading=ref(''),previewOffset=ref<number>()
watch(current,(hit,_,cleanup)=>{
 preview.value='';heading.value='';previewOffset.value=undefined;if(!hit)return
 if(excerpt.value)excerpt.value.scrollTop=0
 const w=hit.item,p=profile(w)
 preview.value=hit.quote||p.intro||('format' in w?w.description:'')||p.impression||p.memo||''
 if(hit.kind!=='body'||!('format' in w)||w.source_id||w.format==='pdf'||!hit.position)return
 const request=new AbortController(),position=hit.position
 const timer=window.setTimeout(async()=>{
  try{
   const ch=await api<ChapterContent>('/books/'+encodeURIComponent(w.id)+'/chapters/'+(position.page-1),undefined,request.signal)
   if(request.signal.aborted)return
   const n=position.offset||0
   heading.value=ch.title
   const prefix=n>180?'…':''
   preview.value=prefix+ch.text.slice(Math.max(0,n-180),n+760)+(n+760<ch.text.length?'…':'')
   previewOffset.value=prefix.length+Math.min(n,180)
  }catch{/* 已有索引上下文仍然可用。 */}
 },130)
 cleanup(()=>{clearTimeout(timer);request.abort()})
},{immediate:true})
function snippets(value:string,compact=false,offset?:number){
 const q=text.value.toLocaleLowerCase()
 const i=!q?-1:offset!==undefined&&value.slice(offset,offset+q.length).toLocaleLowerCase()===q?offset:value.toLocaleLowerCase().indexOf(q)
 if(i<0)return [compact?value.slice(0,130):value,'','']
 return [(compact&&i>22?'…':'')+value.slice(compact?Math.max(0,i-22):0,i),value.slice(i,i+q.length),value.slice(i+q.length,compact?i+q.length+80:undefined)]
}
let selected=props.initial?.key||''
watch([query,scope,range,kind,filter],()=>{selected='';returnHint.value='';active.value=0;limit.value=30;list.value?.scrollTo(0,0)},{flush:'sync',deep:true})
function select(i:number){
 const row=matches.value[i]
 if(!row)return
 selected=row.key;active.value=i
}
function reveal(i:number){
 if(i>=limit.value)limit.value=Math.ceil((i+1)/30)*30
 void nextTick(()=>list.value?.querySelector('[aria-selected=true]')?.scrollIntoView({block:'nearest'}))
}
// 先让同一轮的书目、索引和搜索侦听器更新等待状态。中途的空数组不能清掉原命中。
watch([matches,settled,waiting,running,indexState],([rows,done])=>{
 if(!selected){active.value=0;return}
 const i=rows.findIndex(r=>r.key===selected)
 if(i<0){
  active.value=-1
  if(!done||waiting.value||running.value||indexState.value==='loading')return
  const nearest=Math.min(props.initial?.index??0,rows.length-1)
  selected=''
  returnHint.value=nearest<0?'原结果不在当前范围内。':'原结果暂不可用，已定位到附近的结果。'
  if(nearest>=0){select(nearest);reveal(nearest)}
  return
 }
 active.value=i
 reveal(i)
},{immediate:true,flush:'post'})
function keys(event:KeyboardEvent){
 if(event.defaultPrevented||event.isComposing||event.keyCode===229)return
 if(event.key==='Enter'){event.preventDefault();choose(active.value);return}
 if(event.key==='ArrowUp'||event.key==='ArrowDown'){
  event.preventDefault()
  select(Math.max(0,Math.min(matches.value.length-1,active.value+(event.key==='ArrowUp'?-1:1))))
  reveal(active.value)
 }
}
function visit(w:Work,position?:ReadingTarget,frame?:Frame,notes?:NotePlace,resume=false){
 if(!byName.value.has(workKey(w)))return
 panel.value?.close()
 emit('open',familyOf(w)==='novel'?'shelf':'comics',w.id,{
  query:query.value,key:current.value?.key??'',index:active.value,scope:scope.value,kind:kind.value,range:range.value,
  here:range.value==='here'?props.range:undefined,filter:{...filter},notes
 },position&&!resume?{...position,mode:'review'}:position,frame&&!resume?{...frame,review:true}:frame)
}
function choose(i:number,resume=false){
 const hit=shown.value[i]
 if(hit&&!hit.missing){select(i);visit(hit.item,hit.position,hit.frame,undefined,resume)}
}
function close(){panel.value?.close();emit('close')}
function discover(family:'novel'|'comic'){panel.value?.close();emit('discover',text.value,family)}
function measure(){
 const nav=document.querySelector<HTMLElement>('.folio-masthead .desk-rail')?.getBoundingClientRect()
 const left=innerWidth>=930&&nav&&nav.right<innerWidth/3?nav.right:0
 panel.value?.style.setProperty('--left',left+'px')
}
onMounted(()=>{
 panel.value?.showModal();measure();window.addEventListener('resize',measure)
 input.value?.focus();input.value?.select()
 if(active.value>0)reveal(active.value)
})
watch(notebook,open=>{measure();if(!open)input.value?.focus()},{flush:'post'})
onBeforeUnmount(()=>window.removeEventListener('resize',measure))
</script>
<template>
 <dialog ref="panel" class="ui library-search" :aria-label="notebook?'笔记中心':'搜索藏书'" @cancel.prevent="dismiss" @click.self="dismiss">
  <Notebook v-if="notebook" ref="notesPane" :initial="initial?.notes" :works="all" :lists="lists" :generation="generation" @open="visit" @close="close" @search="notebook=false"/>
  <section v-else class="ls-section">
   <div class="ls-main">
    <header>
     <div><Search/><input ref="input" v-model="query" type="text" role="combobox" aria-label="搜索藏书" aria-autocomplete="list" maxlength="500"
      aria-controls="found-books" :aria-expanded="!!shown.length" :aria-activedescendant="current?'hit-'+active:undefined"
      placeholder="搜书名、正文、笔记或书签" autofocus autocomplete="off" @keydown="keys">
      <button v-if="query" aria-label="清空关键词" @click="query='';input?.focus()"><X/></button>
     </div>
     <button aria-label="凭印象找书" title="凭印象找书" :aria-pressed="filterPanel||hasFilter" @click="filterPanel=!filterPanel"><Filter/></button>
     <button aria-label="笔记中心" title="笔记中心" @click="notebook=true"><NotebookPen/></button>
    </header>
    <nav aria-label="结果类型">
     <button v-for="(label,k) in categories" :key="k" :aria-pressed="kind===k" @click="kind=k;input?.focus()">{{label}}</button>
     <AppSelect v-model="scope" :options="scopeOptions" label="本地检索范围"/>
    </nav>
    <div v-if="filterPanel" class="ls-impression">
     <label>封面主色<AppSelect label="封面主色" v-model="filter.color" :options="swatches"/></label>
     <label>明暗<AppSelect label="明暗" v-model="filter.light" :options="lights"/></label>
     <label>书名至少<input v-model="filter.from" inputmode="numeric" placeholder="字数"></label>
     <label>书名至多<input v-model="filter.to" inputmode="numeric" placeholder="字数"></label>
     <label>读过的年月<input v-model="filter.read" placeholder="如 2025 或 2025-10"></label>
     <label>入库年月<input v-model="filter.added" placeholder="如 2025"></label>
     <label>作者<input v-model="filter.author"></label><label>标签或印象<input v-model="filter.tag"></label>
     <label>进度从<input v-model="filter.min" placeholder="0%" inputmode="numeric"></label>
     <label>进度到<input v-model="filter.max" placeholder="100%" inputmode="numeric"></label>
     <label class="ls-check"><input v-model="filter.note" type="checkbox">本地书有笔记</label><button @click="reset">重置条件</button>
    </div>
    <LibraryListStatus :lists="lists"/>
    <p class="ls-notice" role="status" v-if="error||returnHint||stale||running||missed||hasFilter&&!filterPanel">{{error||returnHint||(running?'正在辨认本地封面…':stale?stale+' 部作品的原件已变化，请更新索引。':missed?missed+' 部没有可识别的本地封面。':'已按印象筛选')}} <button v-if="hasFilter" @click="reset">清除条件</button></p>
    <div id="found-books" ref="list" role="listbox" aria-label="藏书结果">
     <button v-for="(hit,i) in shown" :id="'hit-'+i" :key="hit.key" role="option" :aria-selected="active===i" tabindex="-1" @pointermove="select(i)" @focus="select(i)" @click="choose(i)">
      <RecentCover :item="hit.item" local-only/>
      <span class="hit-copy">
       <strong :title="hit.item.title">{{hit.item.title}}</strong>
       <span>{{hit.meta}} <em v-if="hit.edition">{{hit.edition}}</em></span>
       <span v-if="hit.quote" class="hit-quote"><template v-for="(part,p) in snippets(hit.quote,true)" :key="p"><mark v-if="p===1&&part">{{part}}</mark><template v-else>{{part}}</template></template></span>
       <small v-else>{{hit.line}}</small>
      </span>
      <small v-if="hit.quote">{{hit.line}}</small>
     </button>
     <div v-if="settled&&!shown.length&&!waiting&&!running" class="ls-blank"><BookOpen/><p>{{emptyReason}}</p></div>
     <button v-if="matches.length>limit" @click="limit+=30">显示更多</button>
     <p v-if="more" class="ls-notice">已显示前一批命中，请缩小范围或在笔记中心继续查看。</p>
    </div>
    <footer>
     <SearchIndex :generation="generation" :ready="complete" :source="booksInScope" :selected="current&&'format' in current.item?current.item:undefined" @indexed="indexIds=$event;indexState='ready'" @finished="input?.focus({preventScroll:true})" @unavailable="indexState='failed'"/>
     <span role="status">{{waiting?'检索中…':matches.length+' 项'}}</span>
     <AppSelect v-model="range" :options="rangeOptions" label="选择检索书架" searchable search-placeholder="输入书名、作者、版本或清单名"/>
    </footer>
   </div>
   <div class="ls-preview">
    <button aria-label="关闭搜索" class="ls-x" title="退出搜索 · Esc" @click="close"><X/></button>
    <section v-if="current" ref="excerpt">
     <h4 v-if="current.kind!=='work'">《{{current.item.title}}》　{{current.item.author}}</h4>
     <h4 v-else>{{current.item.author||'作者未记录'}}</h4>
     <h2>{{current.kind==='work'?current.item.title:heading||current.meta}}</h2>
     <RecentCover v-if="current.kind==='work'" :item="current.item" local-only/>
     <p><template v-for="(part,p) in snippets(preview||current.meta,false,previewOffset)" :key="p"><mark v-if="p===1&&part">{{part}}</mark><template v-else>{{part}}</template></template></p>
     <small v-if="current.missing">原章节不可用，已保留原位置。</small>
     <button v-if="range!==workKey(current.item)" @click="range=workKey(current.item);input?.focus();input?.select()">只在本书中查找</button>
    </section>
    <div v-else class="ls-blank"><BookOpen/><p>选择结果，在这里预览原文。</p></div>
    <ReadingOrigin v-if="current&&current.kind!=='work'" :disabled="current.missing" @open="choose(active,$event)">
     <button @click="close">退出搜索</button>
    </ReadingOrigin>
    <footer v-else><button class="ls-primary" :disabled="!current||current.missing" @click="choose(active)">打开作品</button><button @click="close">退出搜索</button></footer>
    <div class="ls-also"><button @click="discover('novel')">找小说</button><button @click="discover('comic')">找漫画</button></div>
   </div>
  </section>
 </dialog>
</template>
<style src="../library-search.css"></style>
