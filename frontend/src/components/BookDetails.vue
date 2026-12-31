<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {BookOpen, ChevronRight, Pencil, Search, X} from 'lucide-vue-next'
import {api} from '../api'
import type {Book, BookAnnotation, BookChapter, BookDetail, BookGroup, BookMark} from '../book_types'
import {categoryOptions, type Category, type MaterialItem} from '../material_types'
import {bookSummaries, formatBytes, groupNames, timeRead, type BookSummary} from '../book_extras'
import {date} from '../types'
import {bookProgressText, normalize, recentTime} from '../book_shelf'
import Cover from './Cover.vue'
import BookShelfContents from './BookShelfContents.vue'

type Tab='info'|'toc'|'sessions'|'bookmarks'|'notes'
type Session={id:string;started_at:string;updated_at:string;duration_seconds:number}
type DetailPlace={tab:Tab;keywords:{toc:string;bookmarks:string;notes:string};top:number;key?:string}
const props=defineProps<{restore?:DetailPlace;book:Book;generation:string;groups:BookGroup[];categories:Category[];initialTab?:Tab}>()
const emit=defineEmits<{close:[];open:[id:string,page?:number,offset?:number,mark?:BookAnnotation|BookMark];chapter:[id:string,entry:BookChapter];edit:[book:Book];cover:[book:Book];'open-material':[id:string,book?:BookDetail]}>()
const dialog=ref<HTMLDialogElement>(),tab=ref<Tab>(props.restore?.tab||props.initialTab||'info')
const pdf=computed(()=>props.book.format==='pdf')
const tabs=computed(()=>({info:'本书概览',toc:pdf.value?'页码':'目录',bookmarks:'书签',notes:'摘录与笔记',sessions:'阅读记录'} as const))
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
const contents=ref<InstanceType<typeof BookShelfContents>>()
const keywords=ref({toc:'',bookmarks:'',notes:'',...props.restore?.keywords})
function place():DetailPlace{
  const row=section.value?.querySelector<HTMLElement>('[data-origin]:focus')
  return {tab:tab.value,keywords:{...keywords.value},top:section.value?.scrollTop??0,key:row?.dataset.origin}
}
defineExpose({place})
let restore=props.restore
const criterion=computed(()=>tab.value==='toc'||tab.value==='bookmarks'||tab.value==='notes'?tab.value:null)
const query=computed({
  get:()=>criterion.value?keywords.value[criterion.value]:'',
  set:(value:string)=>{if(criterion.value)keywords.value[criterion.value]=value}
})
const term=computed(()=>normalize(query.value))
const labels=computed(()=>new Map(detail.value?.chapters.map(row=>[row.index,row.title])))
const entries=computed(()=>detail.value?.navigation?.length?detail.value.navigation:detail.value?.chapters||[])
const current=computed(()=>{
  if(!lastRead.value)return
  const index=pdf.value?props.book.state.page-1:props.book.state.chapter
  const matches=entries.value.filter(entry=>entry.index===index)
  // EPUB 的同一正文可能挂多个小节。只有实际章节能确认，不能把第一小节误标为当前位置。
  return matches.length===1?matches[0]:matches.find(entry=>!entry.fragment)
})
const located=computed(()=>detail.value?.chapters[pdf.value?Math.max(0,props.book.state.page-1):props.book.state.chapter])
const neighbors=computed(()=>{
  const at=located.value?.index
  if(at===undefined||!detail.value)return []
  return (['prev','next'] as const).flatMap(side=>{
    const entry=detail.value?.chapters[at+(side==='prev'?-1:1)]
    return entry?[{side,entry}]:[]
  })
})
const recentNotes=computed(()=>detail.value?.annotations.slice().sort((a,b)=>b.created_at.localeCompare(a.created_at)).slice(0,2)||[])
const recentMarks=computed(()=>detail.value?.bookmarks.slice().sort((a,b)=>b.created_at.localeCompare(a.created_at)).slice(0,2)||[])
const chapters=computed(()=>{
  const q=term.value
  if(!q)return entries.value
  // 纯数字按物理页或章节序号检索。输入「第七章」或「第7章」时匹配原书标题，避免把序言算进去。
  if(/^\d+$/.test(q))return entries.value.filter(entry=>entry.index+1===Number(q))
  return entries.value.filter(entry=>normalize(entry.title).includes(q))
})
function browseContents(){
  keywords.value.toc=''
  tab.value='toc'
}
const bookmarks=computed(()=>detail.value?.bookmarks.filter(item=>
  !term.value||normalize([item.title,item.quote,chapterLabel(item.chapter)].join(' ')).includes(term.value))||[])
const annotations=computed(()=>detail.value?.annotations.filter(item=>
  !term.value||normalize(item.body+' '+item.quote+' '+chapterLabel(item.chapter)).includes(term.value))||[])
const linkedNotes=computed(()=>notes.value.filter(item=>!term.value||normalize(item.title).includes(term.value)))
const total=computed(()=>tab.value==='toc'?entries.value.length:tab.value==='bookmarks'?detail.value?.bookmarks.length??0:
  (detail.value?.annotations.length??0)+notes.value.length)
const hits=computed(()=>tab.value==='toc'?chapters.value.length:tab.value==='bookmarks'?bookmarks.value.length:annotations.value.length+linkedNotes.value.length)
const placeholder=computed(()=>tab.value==='toc'?(pdf.value?'输入页码':'搜索章节名或章号'):tab.value==='bookmarks'?'搜索书签、原文或章节':'搜索摘录、心得、章节或笔记名')
const countLabel=computed(()=>{
  if(term.value)return hits.value+' / '+total.value
  const unit=tab.value!=='toc'||detail.value?.navigation?.length?' 条':pdf.value?' 页':' 章'
  return '共 '+total.value+unit
})
const chapterLabel=(index:number)=>props.book.format==='pdf'?'第 '+(index+1)+' 页':labels.value.get(index)||'第 '+(index+1)+' 章'

function clearQuery(){
  query.value=''
  filterField.value?.focus()
}
function shortcuts(event:KeyboardEvent){
  if(event.isComposing||event.defaultPrevented)return
  if(event.target===filterField.value&&tab.value==='toc'&&contents.value&&['ArrowDown','Enter'].includes(event.key)){
    event.preventDefault()
    void contents.value.focusFirst()
  }else if(event.key==='Escape'&&query.value){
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
  if(restore&&tab.value===restore.tab){
    const prior=restore
    restore=undefined
    await nextTick()
    if(signal.aborted||!section.value||!dialog.value?.open||tab.value!==prior.tab)return
    section.value.scrollTop=prior.top
    const row=prior.key&&section.value.querySelector<HTMLElement>('[data-origin="'+CSS.escape(prior.key)+'"]')
    if(row&&!filterField.value?.matches(':focus')){
      row.focus({preventScroll:true})
      row.scrollIntoView({block:'nearest'})
    }
  }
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
        <button class="detail-cover" aria-label="打开封面工坊" title="封面工坊" @click="emit('cover',book)">
          <Cover :book="book"/><span class="cover-action">封面工坊</span>
        </button>
        <div>
          <h3 ref="name" :title="book.title">{{book.title}}</h3>
          <p ref="author" :title="book.author">{{book.author||'作者未知'}} · {{book.format.toUpperCase()}}</p>
          <button class="detail-location" :title="lastRead?location:undefined" @click="browseContents">
            <span>{{lastRead?location:pdf?'查看全部页码':'浏览全书目录'}}</span><ChevronRight/>
          </button>
          <div class="detail-progress">
            <span>{{readingStatus[book.status]}} · 阅读进度</span>
            <progress max="100" :value="book.progress" aria-label="阅读进度" :aria-valuetext="progress"/>
            <span>{{progress}}</span>
          </div>
          <div class="detail-actions">
            <button class="primary" @click="emit('open',book.id)"><BookOpen/>{{lastRead?'继续阅读':'开始阅读'}}</button>
            <button @click="emit('edit',book)"><Pencil/>编辑书籍</button>
          </div>
        </div>
      </div>
      <nav aria-label="详情栏目">
        <button v-for="(label,key) in tabs" :key="key" :aria-pressed="tab===key" @click="tab=key">{{label}}</button>
      </nav>
      <div v-if="criterion&&total" class="detail-search">
        <div class="detail-field">
          <Search aria-hidden="true"/>
          <input ref="filterField" v-model="query" type="search" :aria-label="placeholder" :placeholder="placeholder"/>
          <button v-if="query" aria-label="清空查找" @click="clearQuery"><X/></button>
        </div>
        <span aria-live="polite">{{countLabel}}</span>
      </div>
      <section ref="section" :key="tab" :aria-label="tabs[tab]" :class="{'detail-toc':tab==='toc'}" :tabindex="tab==='toc'?-1:0">
        <p v-if="loading" role="status">正在读取书籍信息…</p>
        <div v-else-if="issues.length" role="alert">
          <p v-for="issue in new Set(issues)" :key="issue">{{issue}}</p>
          <button @click="section?.focus({preventScroll:true});retry++">重新读取</button>
        </div>
        <template v-if="tab==='info'">
          <p v-if="book.description" class="detail-intro">{{book.description}}</p>
          <div v-if="detail&&detail.chapters.length" class="detail-overview">
            <div class="overview-heading">
              <h4>{{lastRead?'阅读位置':pdf?'文档页码':'从这里开始'}}</h4>
              <button @click="browseContents">{{pdf?'查看全部页码':'查看完整目录'}}<ChevronRight/></button>
            </div>
            <div class="overview-place">
              <button class="overview-current" :title="located?.title||location" @click="emit('open',book.id)">
                <span class="clip">{{located?.title||location}}</span>
                <small v-if="lastRead">{{date(lastRead,'compact')}}</small>
                <small v-else>尚未开始</small>
              </button>
              <div v-if="neighbors.length" class="overview-neighbors">
                <button v-for="{entry,side} in neighbors" :key="side" :class="side"
                  :title="entry.title" :disabled="!!entry.error" @click="emit('chapter',book.id,entry)">
                  <span>{{side==='prev'?'上一':'下一'}}{{pdf?'页':'章'}}</span>
                  <span class="clip">{{entry.error||entry.title}}</span>
                </button>
              </div>
            </div>
          </div>
          <div v-if="recentNotes.length" class="overview-quotes">
            <div class="overview-heading">
              <h4>近期摘录</h4>
              <button @click="tab='notes'">全部摘录与笔记<ChevronRight/></button>
            </div>
            <button v-for="item in recentNotes" :key="item.id" :data-origin="'recentNotes-'+item.id" class="overview-quote"
              :title="'回到原文，不改进度 · '+item.quote" @click="emit('open',book.id,item.chapter+1,item.offset,item)">
              <small>{{chapterLabel(item.chapter)}} · {{date(item.created_at,'compact')}}</small>
              <span>{{item.quote}}</span>
            </button>
          </div>
          <div v-else-if="recentMarks.length" class="overview-quotes">
            <div class="overview-heading">
              <h4>最近的书签</h4>
              <button @click="tab='bookmarks'">全部书签<ChevronRight/></button>
            </div>
            <button v-for="item in recentMarks" :key="item.id" :data-origin="'recentMarks-'+item.id" class="overview-quote" title="回看书签，不改进度" @click="emit('open',book.id,item.chapter+1,item.offset,item)">
              <small>{{date(item.created_at,'compact')}}</small>
              <span>{{item.quote||item.title||chapterLabel(item.chapter)}}</span>
            </button>
          </div>
          <h4 class="metadata-heading">书籍资料</h4>
          <dl>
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
        </template>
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
        <p v-else-if="!loading&&term&&!hits" class="detail-empty">没有匹配的{{tab==='toc'?(pdf?'页码':'章节'):tab==='bookmarks'?'书签':'摘录或笔记'}}。
          <button @click="clearQuery">清空查找</button>
        </p>
        <template v-else-if="tab==='toc'">
          <BookShelfContents v-if="detail&&chapters.length" ref="contents" :entries="chapters" :chapters="detail.chapters" :pdf="pdf"
            :current="current" @open="entry=>emit('chapter',book.id,entry)"/>
          <p v-else-if="detail" class="detail-empty">{{pdf?'没有可用页码。':'没有可用章节。'}}</p>
        </template>
        <template v-else-if="tab==='bookmarks'">
          <button v-for="item in bookmarks" :key="item.id" :data-origin="'bookmarks-'+item.id" class="detail-link" title="回到原文，不改进度" @click="emit('open',book.id,item.chapter+1,item.offset,item)">
            <span>
              <strong :title="item.title">{{item.title||chapterLabel(item.chapter)}}</strong>
              <span v-if="item.quote&&item.quote!==item.title" class="quote">{{item.quote}}</span>
              <small>{{chapterLabel(item.chapter)}}<template v-if="book.format!=='pdf'&&item.offset"> · 章内位置 {{item.offset+1}}</template> · {{date(item.created_at,'compact')}}</small>
            </span><ChevronRight/>
          </button>
          <p v-if="detail&&!detail.bookmarks.length" class="detail-empty">还没有书签。阅读时可以把想重读的位置加入书签。</p>
        </template>
        <template v-else>
          <template v-if="linkedNotes.length">
            <h4>关联笔记</h4>
            <button v-for="item in linkedNotes" :key="item.id" :data-origin="'linkedNotes-'+item.id" class="detail-link" @click="emit('open-material',item.id,detail)">
              <span><strong :title="item.title">{{item.title}}</strong><small>{{date(item.updated_at,'compact')}}</small></span><ChevronRight/>
            </button>
          </template>
          <h4 v-if="annotations.length">书中摘录</h4>
          <button v-for="item in annotations" :key="item.id" :data-origin="'annotations-'+item.id" class="detail-link" title="回到原文，不改进度" @click="emit('open',book.id,item.chapter+1,item.offset,item)">
            <span>
              <strong v-if="item.body">{{item.body}}</strong>
              <span class="quote">{{item.quote}}</span>
              <small>{{chapterLabel(item.chapter)}} · {{date(item.created_at,'compact')}}</small>
            </span><ChevronRight/>
          </button>
          <p v-if="detail&&!issues.length&&!total" class="detail-empty">还没有摘录或关联笔记。阅读时选中一段文字，就可以摘录。</p>
        </template>
      </section>
    </article>
  </dialog>
</template>

<style scoped>
.shelf-detail {
  color:var(--ui-ink);background:var(--ui-page);padding:0;border:0;
  width:min(clamp(620px,67vw,980px),100vw);max-width:100vw;height:100dvh;max-height:100dvh;
  margin:0 0 0 auto;box-shadow:-1px 0 var(--ui-line);overflow:hidden;
  font:inherit;overflow-wrap:anywhere
}
.shelf-detail::backdrop{background:color-mix(in srgb,var(--ui-page) 76%,transparent);backdrop-filter:blur(1.5px)}
article{
  display:flex;flex-direction:column;height:100%;min-height:0;overflow:hidden;
  font-size:calc(14px * var(--font-scale,1));--gutter:clamp(24px,2.7vw,44px)
}
header,nav,.detail-top,.detail-stats,.detail-session,.detail-progress,.detail-link,.detail-search,.detail-field,.overview-heading {
  display:flex;align-items:center;justify-content:space-between;gap:12px;flex:none
}
header{padding:0 var(--gutter);height:var(--folio-bar,58px);border-bottom:1px solid var(--ui-line);color:var(--ui-muted)}
button:focus-visible,section:focus-visible {outline:2px solid var(--ui-focus);outline-offset:-2px}
header button,nav button,.detail-link,.detail-search button,.overview-heading button,.overview-place button,.overview-quote {border:0;background:transparent;color:inherit}
header button,.detail-search button{display:grid;place-items:center;width:32px;height:32px;flex:none;padding:0}
header button:hover,.detail-search button:hover {background:var(--ui-surface);color:var(--ui-ink)}
svg {width:16px;height:16px;flex:none}
h2,h3,h4,p,dl,dd {margin:0}
h2{font-size:1em;line-height:1.5;color:var(--ui-ink);font-weight:600;letter-spacing:.03em}
h3 {font:700 clamp(25px,2.2vw,36px)/1.36 var(--ink-serif);letter-spacing:.025em;text-wrap:balance}
p,small,dt {color:var(--ui-muted);line-height:1.6}
small {display:block;font-size:.9em}
.detail-top{padding:clamp(18px,3.1vh,38px) var(--gutter) 15px;gap:clamp(21px,2.5vw,46px);justify-content:flex-start}
.detail-top>div{flex:1;min-width:0}
.detail-top :is(p,small),.detail-link small {white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.detail-top p{font-size:1em;margin-top:6px}
.detail-top h3,.detail-link strong,.quote,.overview-quote span {display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.detail-top :is(h3,p,small),dd {user-select:text}
.detail-top .detail-cover{width:clamp(106px,18.4vh,195px);border-radius:2px;flex:none;box-shadow:0 1px 4px #0a231c1c,1px 6px 12px #0a231c14}
.detail-top button.detail-cover{display:block;position:relative;min-height:0;border:0;padding:0;background:none}
.detail-cover .cover-action{
  position:absolute;inset:auto 0 0;background:#152723dc;color:white;font:500 12px/2.5 var(--font-ui);
  opacity:0;transition:opacity .15s
}
.detail-cover:is(:hover,:focus-visible) .cover-action{opacity:1}
@media (prefers-reduced-motion:reduce){.detail-cover .cover-action{transition:none}}
.detail-top .detail-location{
  display:flex;align-items:center;justify-content:flex-start;gap:6px;max-width:100%;min-width:0;padding:4px 0;
  border:0;background:transparent;color:var(--ui-ink);font:inherit;margin-top:5px;
}
.detail-location span{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;min-width:0}
.detail-location svg{width:14px;height:14px}
.detail-top .detail-location:is(:hover,:focus-visible){color:var(--ui-accent)}
.detail-intro{font-family:var(--ink-serif);line-height:1.9;color:var(--ui-ink);user-select:text;white-space:pre-line}
.detail-progress{display:grid;grid-template-columns:1fr auto;gap:7px;font-size:.93em;font-variant-numeric:tabular-nums;margin:12px 0 18px;color:var(--ui-accent)}
.detail-progress>span:first-child{color:var(--ui-muted)}
progress{grid-area:2/1/3/-1;width:100%;height:3px;border:0;appearance:none;overflow:hidden}
progress::-webkit-progress-bar {background:var(--ui-line)}
progress::-webkit-progress-value {background:var(--ui-accent)}
.detail-actions{display:flex;align-items:center;gap:18px}
.detail-actions button{padding:7px 18px;min-height:37px;display:inline-flex;align-items:center;gap:7px;border-radius:4px}
.detail-actions button:not(.primary){padding-inline:4px;background:none;border:0;color:var(--ui-muted)}
.detail-actions button:not(.primary):hover{color:var(--ui-accent)}
nav{overflow:auto hidden;scrollbar-width:thin;border-bottom:1px solid var(--ui-line);margin-inline:var(--gutter);justify-content:flex-start;gap:clamp(19px,2.5vw,48px)}
nav button {flex:none;font-size:1em;white-space:nowrap;padding:0 1px;height:46px;border-radius:0;position:relative}
nav button:hover,nav button[aria-pressed=true] {background:none;color:var(--ui-accent)}
nav button[aria-pressed=true] {font-weight:600}
nav button[aria-pressed=true]::after {content:"";height:2px;background:currentColor;position:absolute;inset:auto 0 0}
.detail-search {padding:14px var(--gutter) 6px;font-size:12px;color:var(--ui-muted);font-variant-numeric:tabular-nums}
.detail-search .detail-field {flex:1;min-width:0;border-radius:4px;gap:8px;padding:1px 3px 1px 10px;background:var(--ui-surface);border:1px solid var(--ui-line)}
.detail-search .detail-field:focus-within {border-color:var(--ui-accent)}
.detail-search input {flex:1;min-width:0;height:30px;min-height:0;font:inherit;font-size:13px;background:transparent;color:var(--ui-ink);padding:0;border:0;box-shadow:none;outline:none}
section {flex:1;min-height:0;overflow:auto;padding:22px var(--gutter);overscroll-behavior:contain;scrollbar-width:thin}
.detail-search+section {padding-top:4px}
section.detail-toc{display:flex;flex-direction:column;padding-bottom:4px}
.detail-toc [role=alert]{max-height:35%;overflow:auto;flex:none}
.detail-field input::-webkit-search-cancel-button{appearance:none}
section>p,[role=alert] {margin-block:0 12px}
.detail-empty {font-size:13px;margin-top:16px}
.detail-empty button {color:var(--ui-accent);padding:2px 0;border:0;background:none}
dl {display:grid;grid-template-columns:max-content minmax(0,1fr);gap:14px 24px;line-height:1.65;align-items:baseline}
dt {font-size:.94em}
dd {font-variant-numeric:tabular-nums}
.detail-break,.detail-break+dd {padding-top:14px}
.detail-break{position:relative}
.detail-break::before{content:"";position:absolute;top:0;left:0;width:calc(100% + 24px);border-top:1px solid var(--ui-line)}
.detail-break+dd{border-top:1px solid var(--ui-line)}
h4 {color:var(--ui-accent);font-size:.92em;margin-top:10px;font-weight:600}
.detail-stats {align-items:stretch;padding:4px 0 18px;border-bottom:1px solid var(--ui-line);margin-bottom:14px}
.detail-stats div+div{border-left:1px solid var(--ui-line)}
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
.overview-heading{margin-bottom:10px}
.overview-heading h4,.metadata-heading{font-size:1em;line-height:1.6;font-weight:600;margin:0;color:var(--ui-muted)}
.overview-heading button{gap:4px;padding:4px 0;font-size:.94em;color:var(--ui-accent)}
.overview-heading button:hover{text-decoration:underline;text-underline-offset:4px}
.overview-place{background:var(--ui-surface);border-block:1px solid var(--ui-line);padding:0 16px}
.overview-place button,.overview-quote{border-radius:0;min-width:0;width:100%;padding:12px 0;gap:12px;text-align:left}
.overview-place button{display:flex;align-items:center;justify-content:space-between}
.overview-place button:enabled:hover,.overview-quote:enabled:hover{color:var(--ui-accent)}
.overview-current small,.overview-neighbors button span:first-child{flex:none;color:var(--ui-muted);font-size:13px}
.overview-current .clip{padding-left:13px;position:relative;font:600 1.18em/1.6 var(--ink-serif)}
.overview-current .clip::before{content:"";width:5px;height:.66em;position:absolute;top:50%;left:0;translate:0 -50%;background:var(--folio-rust)}
.overview-neighbors{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;border-top:1px solid var(--ui-line)}
.overview-neighbors button{justify-content:start;gap:10px;font-size:1em}
.overview-neighbors button.next{grid-column:2;justify-content:end}
.overview-place span.clip{min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.overview-quotes,.metadata-heading{padding-top:24px}
.overview-quote{display:block;white-space:normal;border-bottom:1px solid var(--ui-line)}
.overview-quote span{font:400 1.13em/1.8 var(--ink-serif);margin-top:5px}
.overview-quote small{color:var(--folio-rust)}
.metadata-heading{margin:0 0 10px}
dl{padding-top:17px;border-top:1px solid var(--ui-line)}
@media(prefers-reduced-motion:no-preference){
  dialog[open]{animation:open-detail .18s cubic-bezier(.18,.75,.22,1)}
  @keyframes open-detail{from{translate:18px 0;opacity:.2}}
}
@media(max-height:700px){
  article{--gutter:24px}
  header{height:42px}
  .detail-top{padding-block:10px 8px;gap:20px}
  .detail-top .detail-cover{width:98px}
  .detail-top h3{font-size:calc(21px * var(--font-scale,1));-webkit-line-clamp:1}
  .detail-top p,.detail-top .detail-location{margin-top:1px}
  .detail-progress{margin:6px 0 10px;gap:3px}
  .detail-actions button{min-height:32px;padding-block:4px}
  nav button{height:37px}
  .detail-search{padding-top:10px}
  section{padding-block:12px}
  dl{row-gap:9px}
  .detail-link{padding-block:9px}
  .overview-quotes,.metadata-heading{padding-top:15px}
}
@media(max-width:620px){
  article{--gutter:15px}
  .detail-top .detail-cover{width:82px}
  nav{gap:17px}
  .detail-actions{gap:9px}
  .detail-actions button{padding-inline:8px}
}
</style>
