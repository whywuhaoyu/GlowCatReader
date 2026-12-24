<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {BookOpen, ChevronRight, Pencil, Search, X} from 'lucide-vue-next'
import {api} from '../api'
import type {Book, BookAnnotation, BookDetail, BookGroup, BookMark} from '../book_types'
import {categoryOptions, type Category, type MaterialItem} from '../material_types'
import {bookSummaries, formatBytes, groupNames, timeRead, type BookSummary} from '../book_extras'
import {date} from '../types'
import {bookProgressText, normalize, recentTime} from '../book_shelf'
import Cover from './Cover.vue'

type Tab='info'|'sessions'|'bookmarks'|'notes'
type Session={id:string;started_at:string;updated_at:string;duration_seconds:number}
const props=defineProps<{book:Book;generation:string;groups:BookGroup[];categories:Category[];initialTab?:Tab}>()
const emit=defineEmits<{close:[];open:[id:string,page?:number,offset?:number,mark?:BookAnnotation|BookMark];edit:[book:Book];'open-material':[id:string]}>()
const dialog=ref<HTMLDialogElement>(),tab=ref<Tab>(props.initialTab||'info')
const tabs={info:'书籍信息',sessions:'阅读记录',bookmarks:'书签',notes:'摘录与笔记'} as const
const detail=ref<BookDetail & {sessions:Session[]}>(),summary=ref<BookSummary>(),notes=ref<MaterialItem[]>([])
const loading=ref(false),issues=ref<string[]>([]),retry=ref(0)
const category=computed(()=>categoryOptions(props.categories).find(item=>item.id===props.book.category_id)?.path||'未分类')
const sessions=computed(()=>detail.value?.sessions.filter(row=>row.duration_seconds>0)||[])
const readingStatus={want:'想读',reading:'在读',read:'已读'}
const lastRead=computed(()=>recentTime(props.book))
const location=computed(()=>props.book.format==='pdf'
  ?'第 '+Math.max(1,props.book.state.page)+' 页 / 共 '+props.book.chapter_count+' 页'
  :chapterLabel(props.book.state.chapter))
const progress=computed(()=>bookProgressText(props.book,true))
const section=ref<HTMLElement>(),filterField=ref<HTMLInputElement>()
const keywords=ref({bookmarks:'',notes:''})
const criterion=computed(()=>tab.value==='bookmarks'||tab.value==='notes'?tab.value:null)
const query=computed({
  get:()=>criterion.value?keywords.value[criterion.value]:'',
  set:(value:string)=>{if(criterion.value)keywords.value[criterion.value]=value}
})
const term=computed(()=>normalize(query.value))
const labels=computed(()=>new Map(detail.value?.chapters.map(row=>[row.index,row.title])))
const bookmarks=computed(()=>detail.value?.bookmarks.filter(item=>
  !term.value||normalize(item.title+' '+chapterLabel(item.chapter)).includes(term.value))||[])
const annotations=computed(()=>detail.value?.annotations.filter(item=>
  !term.value||normalize(item.body+' '+item.quote+' '+chapterLabel(item.chapter)).includes(term.value))||[])
const linkedNotes=computed(()=>notes.value.filter(item=>!term.value||normalize(item.title).includes(term.value)))
const total=computed(()=>tab.value==='bookmarks'?detail.value?.bookmarks.length??0:
  (detail.value?.annotations.length??0)+notes.value.length)
const hits=computed(()=>tab.value==='bookmarks'?bookmarks.value.length:annotations.value.length+linkedNotes.value.length)
const placeholder=computed(()=>tab.value==='bookmarks'?'搜索书签或章节':'搜索摘录、心得、章节或笔记名')
const chapterLabel=(index:number)=>props.book.format==='pdf'?'第 '+(index+1)+' 页':labels.value.get(index)||'第 '+(index+1)+' 章'

function clearQuery(){
  query.value=''
  filterField.value?.focus()
}
function shortcuts(event:KeyboardEvent){
  if(event.isComposing||event.defaultPrevented)return
  if(event.key==='Escape'&&query.value){
    event.preventDefault()
    event.stopPropagation()
    clearQuery()
  }else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='f'&&filterField.value){
    event.preventDefault()
    event.stopPropagation()
    filterField.value.select()
  }
}
watch(query,()=>{if(section.value)section.value.scrollTop=0})
const name=ref<HTMLElement>(),author=ref<HTMLElement>()
const longTitle=ref(false),longAuthor=ref(false)
function measureTitle(){
  if(name.value)longTitle.value=name.value.scrollHeight>name.value.clientHeight+1
  if(author.value)longAuthor.value=author.value.scrollWidth>author.value.clientWidth+1
}
const measure=new ResizeObserver(measureTitle)
watch([()=>props.book.title,()=>props.book.author],measureTitle,{flush:'post'})
onMounted(()=>{
  dialog.value?.showModal()
  if(name.value)measure.observe(name.value)
  if(author.value)measure.observe(author.value)
})
onBeforeUnmount(()=>{measure.disconnect();dialog.value?.close()})
watch([()=>props.book.id,()=>props.generation,retry],async ([id,generation],_,onCleanup)=>{
  const controller=new AbortController(),signal=controller.signal
  onCleanup(()=>controller.abort())
  const path=encodeURIComponent(id)
  loading.value=true
  issues.value=[]
  detail.value=undefined
  summary.value=undefined
  notes.value=[]
  const [info,stats,linked]=await Promise.allSettled([
    api<BookDetail & {sessions:Session[]}>('/books/'+path,undefined,signal),
    bookSummaries(generation,[id],signal),
    api<MaterialItem[]>('/workbench/books/'+path+'/notes',undefined,signal)
  ])
  if(signal.aborted)return
  if(info.status==='fulfilled')detail.value=info.value
  if(stats.status==='fulfilled'){
    summary.value=stats.value[0]
    if(summary.value?.error)issues.value.push(summary.value.error)
  }
  if(linked.status==='fulfilled')notes.value=linked.value
  for(const item of [info,stats,linked]){
    if(item.status==='rejected')issues.value.push(item.reason?.message||'部分书籍信息暂时不可用。')
  }
  loading.value=false
},{immediate:true})
</script>

<template>
  <dialog ref="dialog" class="shelf-detail" aria-label="书籍详情" @keydown="shortcuts" @cancel.prevent="emit('close')" @click.self="emit('close')">
    <article>
      <header>
        <h2>书籍详情</h2>
        <button aria-label="关闭书籍详情" @click="emit('close')"><X/></button>
      </header>
      <div class="detail-top">
        <Cover class="detail-cover" :book="book"/>
        <div>
          <h3 ref="name" :title="book.title">{{book.title}}</h3>
          <p ref="author" :title="book.author">{{book.author||'作者未知'}}</p>
          <div class="detail-progress">
            <span>{{readingStatus[book.status]}}</span>
            <progress max="100" :value="book.progress" aria-label="阅读进度" :aria-valuetext="progress"/>
            <span>{{progress}}</span>
          </div>
          <small :title="lastRead?location:''">{{lastRead?location:'尚未打开'}}</small>
        </div>
      </div>
      <nav aria-label="详情栏目">
        <button v-for="(label,key) in tabs" :key="key" :aria-pressed="tab===key" @click="tab=key">{{label}}</button>
      </nav>
      <div v-if="criterion&&total" class="detail-search">
        <div class="detail-field">
          <Search aria-hidden="true"/>
          <input ref="filterField" v-model="query" :aria-label="placeholder" :placeholder="placeholder"/>
          <button v-if="query" aria-label="清空查找" @click="clearQuery"><X/></button>
        </div>
        <span aria-live="polite">{{term?hits+' / '+total:'共 '+total+' 条'}}</span>
      </div>
      <section ref="section" :key="tab" :aria-label="tabs[tab]" tabindex="0">
        <p v-if="loading" role="status">正在读取书籍信息…</p>
        <div v-else-if="issues.length" role="alert">
          <p v-for="issue in new Set(issues)" :key="issue">{{issue}}</p>
          <button @click="section?.focus({preventScroll:true});retry++">重新读取</button>
        </div>
        <dl v-if="tab==='info'">
          <template v-if="longTitle"><dt>书名</dt><dd>{{book.title}}</dd></template>
          <template v-if="longAuthor"><dt>作者</dt><dd>{{book.author}}</dd></template>
          <dt>分类</dt><dd>{{category}}</dd>
          <dt>分组</dt><dd>{{groupNames(book,groups)}}</dd>
          <dt>格式</dt><dd>{{book.format.toUpperCase()}} · {{summary?.chapter_count??book.chapter_count}} {{book.format==='pdf'?'页':'章'}}<template v-if="summary"> · {{formatBytes(summary.size_bytes)}}</template></dd>
          <dt>原文件名</dt><dd>{{summary?.filename||'—'}}</dd>
          <dt class="detail-break">导入时间</dt><dd>{{date(book.created_at,'compact')}}</dd>
          <dt>最近阅读</dt><dd>{{lastRead?date(lastRead,'compact'):'尚未打开'}}</dd>
          <dt>累计阅读</dt><dd>{{timeRead(summary?.duration_seconds??book.duration_seconds)}}</dd>
          <dt>阅读标记</dt><dd>{{detail?.bookmarks.length??summary?.bookmark_count??'—'}} 个书签 · {{detail?.annotations.length??summary?.annotation_count??'—'}} 条摘录</dd>
        </dl>
        <template v-else-if="tab==='sessions'">
          <div class="detail-stats">
            <div><small>今天</small><strong>{{summary?timeRead(summary.today_seconds):'—'}}</strong></div>
            <div><small>近 7 天</small><strong>{{summary?timeRead(summary.week_seconds):'—'}}</strong></div>
            <div><small>累计</small><strong>{{timeRead(summary?.duration_seconds??book.duration_seconds)}}</strong></div>
          </div>
          <p v-if="summary">共 {{summary.session_count}} 次阅读<span v-if="summary.session_count>sessions.length">，以下显示最近 {{sessions.length}} 次</span></p>
          <div v-for="item in sessions" :key="item.id" class="detail-session"><time>{{date(item.started_at,'compact')}}</time><strong>{{timeRead(item.duration_seconds)}}</strong></div>
          <p v-if="detail&&!sessions.length">还没有阅读记录。</p>
        </template>
        <p v-else-if="!loading&&!issues.length&&term&&!hits" class="detail-empty">没有匹配的{{tab==='bookmarks'?'书签':'摘录或笔记'}}。
          <button @click="clearQuery">清空查找</button>
        </p>
        <template v-else-if="tab==='bookmarks'">
          <button v-for="item in bookmarks" :key="item.id" class="detail-link" @click="emit('open',book.id,item.chapter+1,item.offset,item)">
            <span>
              <strong :title="item.title">{{item.title||chapterLabel(item.chapter)}}</strong>
              <small>{{chapterLabel(item.chapter)}}<template v-if="book.format!=='pdf'&&item.offset"> · 章内位置 {{item.offset+1}}</template> · {{date(item.created_at,'compact')}}</small>
            </span><ChevronRight/>
          </button>
          <p v-if="detail&&!detail.bookmarks.length" class="detail-empty">还没有书签。阅读时可以把想重读的位置加入书签。</p>
        </template>
        <template v-else>
          <template v-if="linkedNotes.length">
            <h4>关联笔记</h4>
            <button v-for="item in linkedNotes" :key="item.id" class="detail-link" @click="emit('open-material',item.id)">
              <span><strong :title="item.title">{{item.title}}</strong><small>{{date(item.updated_at,'compact')}}</small></span><ChevronRight/>
            </button>
          </template>
          <h4 v-if="annotations.length">书中摘录</h4>
          <button v-for="item in annotations" :key="item.id" class="detail-link" @click="emit('open',book.id,item.chapter+1,item.offset,item)">
            <span>
              <strong v-if="item.body">{{item.body}}</strong>
              <span class="quote">{{item.quote}}</span>
              <small>{{chapterLabel(item.chapter)}} · {{date(item.created_at,'compact')}}</small>
            </span><ChevronRight/>
          </button>
          <p v-if="detail&&!issues.length&&!total" class="detail-empty">还没有摘录或关联笔记。阅读时选中一段文字，就可以摘录。</p>
        </template>
      </section>
      <footer>
        <button @click="emit('edit',book)"><Pencil/>编辑书籍</button>
        <button class="primary" @click="emit('open',book.id)"><BookOpen/>{{lastRead?'继续阅读':'开始阅读'}}</button>
      </footer>
    </article>
  </dialog>
</template>

<style scoped>
.shelf-detail {
  color:var(--ui-ink);background:var(--ui-control);padding:0;border:0;
  width:min(clamp(448px,34vw,524px),100vw);max-width:100vw;height:100dvh;max-height:100dvh;
  margin:0 0 0 auto;box-shadow:-8px 0 32px #111e181f;overflow:hidden;
  font:inherit;overflow-wrap:anywhere
}
.shelf-detail::backdrop {background:rgb(13 25 20 / 22%)}
article {
  display:flex;flex-direction:column;height:100%;min-height:0;overflow:hidden;
  font-size:calc(14px * var(--font-scale,1));--gutter:clamp(24px,2vw,32px)
}
header,footer,nav,.detail-top,.detail-stats,.detail-session,.detail-progress,.detail-link,.detail-search,.detail-search .detail-field {
  display:flex;align-items:center;justify-content:space-between;gap:12px;flex:none
}
header,footer {padding:14px var(--gutter)}
button:focus-visible,section:focus-visible {outline:2px solid var(--ui-focus);outline-offset:-2px}
header button,nav button,.detail-link,.detail-search button {border:0;background:transparent;color:var(--ui-muted)}
header button,.detail-search button{display:grid;place-items:center;width:30px;height:30px;flex:none;padding:0}
header button:hover,.detail-search button:hover {background:var(--ui-surface);color:var(--ui-ink)}
svg {width:16px;height:16px;flex:none}
h2,h3,h4,p,dl,dd {margin:0}
h2 {font-size:1em;line-height:1.5;color:var(--ui-muted);font-weight:500}
h3 {font:600 calc(21px * var(--font-scale,1))/1.4 var(--ink-serif);letter-spacing:.02em}
p,small,dt {color:var(--ui-muted);line-height:1.6}
small {display:block;font-size:.88em}
.detail-top {padding:8px var(--gutter) 24px;gap:22px;justify-content:flex-start}
.detail-top>div {flex:1;min-width:0}
.detail-top :is(p,small),.detail-link small {white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.detail-top p {font-size:.94em;margin-top:5px}
.detail-top h3,.detail-link strong,.quote {display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.detail-top :is(h3,p,small),dd {user-select:text}
.detail-top .detail-cover {width:96px;border-radius:4px}
.detail-progress {gap:10px;font-size:.9em;font-variant-numeric:tabular-nums;margin:16px 0 4px;color:var(--ui-accent)}
progress {flex:1;min-width:0;height:4px;border:0;appearance:none;border-radius:4px;overflow:hidden}
progress::-webkit-progress-bar {background:var(--ui-line)}
progress::-webkit-progress-value {background:var(--ui-accent)}
nav {gap:12px;border-bottom:1px solid var(--ui-line);padding-inline:var(--gutter);justify-content:space-between}
nav button {font-size:1em;white-space:nowrap;padding:0 2px;height:42px;border-radius:0;position:relative}
nav button:hover,nav button[aria-pressed=true] {background:none;color:var(--ui-accent)}
nav button[aria-pressed=true] {font-weight:600}
nav button[aria-pressed=true]::after {content:"";height:2px;background:currentColor;position:absolute;inset:auto 0 -1px}
.detail-search {padding:14px var(--gutter) 6px;font-size:12px;color:var(--ui-muted);font-variant-numeric:tabular-nums}
.detail-search .detail-field {flex:1;min-width:0;border-radius:7px;gap:8px;padding:1px 3px 1px 10px;background:var(--ui-surface);border:1px solid var(--ui-line)}
.detail-search .detail-field:focus-within {border-color:var(--ui-accent)}
.detail-search input {flex:1;min-width:0;height:30px;min-height:0;font:inherit;font-size:13px;background:transparent;color:var(--ui-ink);padding:0;border:0;box-shadow:none;outline:none}
section {flex:1;min-height:0;overflow:auto;padding:22px var(--gutter);overscroll-behavior:contain;scrollbar-width:thin}
.detail-search+section {padding-top:4px}
section>p,[role=alert] {margin-block:0 12px}
.detail-empty {font-size:13px;margin-top:16px}
.detail-empty button {color:var(--ui-accent);padding:2px 0;border:0;background:none}
dl {display:grid;grid-template-columns:max-content minmax(0,1fr);gap:14px 24px;line-height:1.65;align-items:baseline}
dt {font-size:.94em}
dd {font-variant-numeric:tabular-nums}
.detail-break,.detail-break+dd {padding-top:8px}
h4 {color:var(--ui-accent);font-size:.92em;margin-top:10px;font-weight:600}
.detail-stats {align-items:stretch;padding:14px 10px;background:var(--ui-surface);border-radius:var(--radius-control);margin-bottom:14px}
.detail-stats>div {flex:1;text-align:center}
.detail-stats strong {display:block;margin-top:5px}
.detail-session,.detail-link {padding:12px 0;border-bottom:1px solid var(--ui-line);border-radius:0}
.detail-link {width:100%;font-size:1em;text-align:left;white-space:normal;line-height:1.65;color:var(--ui-ink)}
.detail-link .quote {color:var(--ui-muted);padding-left:11px;border-left:2px solid var(--ui-line)}
.detail-link>span {min-width:0;overflow-wrap:anywhere;white-space:pre-line}
.detail-link svg {color:var(--ui-muted)}
.detail-link strong {font-weight:600}
.detail-link small,.detail-link strong+.quote {margin-top:4px}
.detail-link:is(:hover,:focus-visible) {background:var(--ui-surface)}
.detail-link:is(:hover,:focus-visible) svg {color:var(--ui-accent)}
.detail-link+h4 {margin-top:20px}
footer {border-top:1px solid var(--ui-line)}
footer button {display:inline-flex;align-items:center;justify-content:center;gap:7px;flex:1;min-height:38px}
@media (max-height:680px) {
  article {--gutter:20px}
  header,footer {padding-block:8px}
  .detail-top {padding-block:2px 8px;gap:16px}
  .detail-top .detail-cover {width:66px}
  .detail-top h3 {font-size:calc(17px * var(--font-scale,1));-webkit-line-clamp:1}
  .detail-top p {margin-top:2px}
  .detail-progress {margin-top:6px}
  nav button {height:36px}
  .detail-search {padding-top:10px}
  section {padding-block:12px}
  dl {row-gap:9px}
  .detail-link {padding-block:9px}
}
</style>
