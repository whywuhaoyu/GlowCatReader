<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {BookOpen, ChevronRight, Pencil, X} from 'lucide-vue-next'
import {api} from '../api'
import type {Book, BookDetail, BookGroup} from '../book_types'
import {categoryOptions, type Category, type MaterialItem} from '../material_types'
import {bookSummaries, formatBytes, groupNames, timeRead, type BookSummary} from '../book_extras'
import {date} from '../types'
import {recentTime} from '../book_shelf'

type Tab='info'|'sessions'|'bookmarks'|'notes'
type Session={id:string;started_at:string;updated_at:string;duration_seconds:number}
const props=defineProps<{book:Book;generation:string;groups:BookGroup[];categories:Category[];initialTab?:Tab}>()
const emit=defineEmits<{close:[];open:[id:string,page?:number,offset?:number,quote?:string];edit:[book:Book];'open-material':[id:string]}>()
const dialog=ref<HTMLDialogElement>(),tab=ref<Tab>(props.initialTab||'info')
const tabs={info:'书籍信息',sessions:'阅读记录',bookmarks:'书签',notes:'摘录与笔记'} as const
const detail=ref<BookDetail & {sessions:Session[]}>(),summary=ref<BookSummary>(),notes=ref<MaterialItem[]>([])
const loading=ref(false),coverMissing=ref(false),issues=ref<string[]>([]),retry=ref(0)
const category=computed(()=>categoryOptions(props.categories).find(item=>item.id===props.book.category_id)?.path||'未分类')
const sessions=computed(()=>detail.value?.sessions.filter(row=>row.duration_seconds>0)||[])
const readingStatus={want:'想读',reading:'在读',read:'已读'}
const lastRead=computed(()=>recentTime(props.book))
const location=computed(()=>props.book.format==='pdf'?'第 '+props.book.state.page+' 页':chapterLabel(props.book.state.chapter))
function chapterLabel(index:number){
  return props.book.format==='pdf'?'第 '+(index+1)+' 页':detail.value?.chapters.find(row=>row.index===index)?.title||'第 '+(index+1)+' 章'
}
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
watch([()=>props.book.id,()=>props.generation,retry],async ([id,generation],_,onCleanup)=>{
  const controller=new AbortController(),signal=controller.signal
  onCleanup(()=>controller.abort())
  const path=encodeURIComponent(id)
  loading.value=true
  issues.value=[]
  detail.value=undefined
  summary.value=undefined
  notes.value=[]
  coverMissing.value=false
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
  <dialog ref="dialog" class="shelf-detail" aria-label="书籍详情" @cancel.prevent="emit('close')" @click.self="emit('close')">
    <article>
      <header>
        <h2>书籍详情</h2>
        <button aria-label="关闭书籍详情" @click="emit('close')"><X/></button>
      </header>
      <div class="detail-top">
        <div class="detail-cover">
          <img v-if="book.cover_url&&!coverMissing" :src="book.cover_url" alt="书籍封面" @error="coverMissing=true">
          <template v-else><span>{{book.title}}</span><small>{{book.format.toUpperCase()}}</small></template>
        </div>
        <div>
          <h3 :title="book.title">{{book.title}}</h3>
          <p>{{book.author||'作者未知'}}</p>
          <div class="detail-progress"><span>{{readingStatus[book.status]}}</span><progress max="100" :value="book.progress" aria-label="阅读进度"/>{{book.progress.toFixed(1)}}%</div>
          <small>{{lastRead?location:'尚未打开'}}</small>
        </div>
      </div>
      <nav aria-label="详情栏目">
        <button v-for="(label,key) in tabs" :key="key" :aria-pressed="tab===key" @click="tab=key">{{label}}</button>
      </nav>
      <section :key="tab" :aria-label="tabs[tab]" tabindex="0">
        <p v-if="loading" role="status">正在读取书籍信息…</p>
        <div v-else-if="issues.length" role="alert">
          <p v-for="issue in new Set(issues)" :key="issue">{{issue}}</p>
          <button @click="retry++">重新读取</button>
        </div>
        <dl v-if="tab==='info'">
          <dt>分类</dt><dd>{{category}}</dd>
          <dt>分组</dt><dd>{{groupNames(book,groups)}}</dd>
          <dt>格式</dt><dd>{{book.format.toUpperCase()}} · {{summary?.chapter_count??book.chapter_count}} {{book.format==='pdf'?'页':'章'}}<template v-if="summary"> · {{formatBytes(summary.size_bytes)}}</template></dd>
          <dt>原文件名</dt><dd>{{summary?.filename||'—'}}</dd>
          <dt>导入时间</dt><dd>{{date(book.created_at,'compact')}}</dd>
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
        <template v-else-if="tab==='bookmarks'">
          <button v-for="item in detail?.bookmarks" :key="item.id" class="detail-link" @click="emit('open',book.id,item.chapter+1,item.offset)">
            <span>{{item.title||chapterLabel(item.chapter)}}<small v-if="book.format!=='pdf'">章内位置 {{item.offset+1}}</small><small>{{date(item.created_at,'compact')}}</small></span><ChevronRight/>
          </button>
          <p v-if="detail&&!detail.bookmarks.length">还没有书签。</p>
        </template>
        <template v-else>
          <template v-if="notes.length">
            <h4>关联笔记</h4>
            <button v-for="item in notes" :key="item.id" class="detail-link" @click="emit('open-material',item.id)">
              <span>{{item.title}}<small>{{date(item.updated_at,'compact')}}</small></span><ChevronRight/>
            </button>
          </template>
          <h4 v-if="detail?.annotations.length">书中摘录</h4>
          <button v-for="item in detail?.annotations" :key="item.id" class="detail-link" @click="emit('open',book.id,item.chapter+1,item.offset,item.quote)">
            <span><strong v-if="item.body">{{item.body}}</strong>{{item.quote}}<small>{{chapterLabel(item.chapter)}} · {{date(item.created_at,'compact')}}</small></span><ChevronRight/>
          </button>
          <p v-if="detail&&!issues.length&&!detail.annotations.length&&!notes.length">还没有摘录或关联笔记。</p>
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
  width:min(430px,100vw);max-width:100vw;height:100dvh;max-height:100dvh;
  margin:0 0 0 auto;box-shadow:-8px 0 28px #0002;overflow:hidden;
  font:inherit;overflow-wrap:anywhere
}
.shelf-detail::backdrop {background:rgb(0 0 0 / 18%)}
article {display:flex;flex-direction:column;height:100%;min-height:0;overflow:auto}
header,footer,nav,.detail-top,.detail-stats,.detail-session,.detail-progress,.detail-link {
  display:flex;align-items:center;justify-content:space-between;gap:12px;flex:none
}
header,footer {padding:12px 20px}
header button,nav button,.detail-link {border:0;background:transparent;color:var(--ui-muted)}
h2,h3,h4,p,dl,dd {margin:0}
h2,h3 {font-size:1.22em;line-height:1.5}
p,small,dt {color:var(--ui-muted);line-height:1.6}
small {display:block;font-size:.92em}
.detail-top {align-items:flex-start;padding:4px 20px 20px;gap:18px}
.detail-top>div:last-child {flex:1;display:grid;gap:6px;min-width:0}
.detail-top :is(h3,p,small) {max-height:4.5em;overflow:auto}
.detail-cover {
  width:88px;height:124px;background:var(--ui-surface);border:1px solid var(--ui-line);
  border-left:5px solid var(--ui-line);border-radius:4px;overflow:hidden;
  display:flex;flex-direction:column;justify-content:space-between;flex:none
}
.detail-cover img {width:100%;height:100%;object-fit:contain}
.detail-cover span,.detail-cover small {padding:8px;overflow:hidden}
.detail-progress {gap:8px;font-variant-numeric:tabular-nums}
progress {flex:1;min-width:0;height:7px;accent-color:var(--ui-accent)}
nav {gap:2px;border-block:1px solid var(--ui-line);padding:4px 10px}
nav button {flex:1;padding-inline:3px;white-space:nowrap}
nav button[aria-pressed=true] {background:var(--ui-surface);color:var(--ui-ink);font-weight:600}
section {flex:1;min-height:100px;overflow:auto;padding:18px 20px;overscroll-behavior:contain}
section>p,[role=alert],h4 {margin-block:0 12px}
dl {display:grid;grid-template-columns:max-content 1fr;gap:14px 22px;line-height:1.6}
.detail-stats {align-items:stretch;padding:14px 10px;background:var(--ui-surface);border-radius:var(--radius-control);margin-bottom:14px}
.detail-stats>div {flex:1;text-align:center}
.detail-stats strong {display:block;margin-top:5px}
.detail-session,.detail-link {padding:12px 0;border-bottom:1px solid var(--ui-line);border-radius:0}
.detail-link {width:100%;text-align:left;white-space:normal;line-height:1.65;color:var(--ui-ink)}
.detail-link span {min-width:0;overflow-wrap:anywhere;white-space:pre-line}
.detail-link small,.detail-link strong {display:block;margin-block:4px}
.detail-link:hover {background:var(--ui-surface)}
.detail-link+h4 {margin-top:20px}
footer {border-top:1px solid var(--ui-line)}
footer button {display:inline-flex;align-items:center;justify-content:center;gap:6px;flex:1}
</style>
