<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {BookOpen, MapPin, Pencil, Trash2} from 'lucide-vue-next'
import type {Book,BookGroup} from '../book_types'
import {categoryOptions, type Category} from '../material_types'
import {bookSummaries, duplicateSets, formatBytes, groupNames, timeRead, type BookSummary} from '../book_extras'
import {date} from '../types'
import {recentTime} from '../book_shelf'

const props=defineProps<{books:Book[];visibleIds?:string[];generation:string;groups:BookGroup[];categories:Category[]}>()
const emit=defineEmits<{close:[];open:[id:string];edit:[book:Book];remove:[books:Book[]];locate:[id:string]}>()
const sets=computed(()=>{
  const matches=new Map((props.visibleIds||props.books.map(b=>b.id)).map((id,index)=>[id,index]))
  const rank=(group:Book[])=>Math.min(...group.map(book=>matches.get(book.id)??Infinity))
  return duplicateSets(props.books).filter(group=>group.some(book=>matches.has(book.id))).sort((a,b)=>rank(a)-rank(b))
})
const paths=computed(()=>new Map(categoryOptions(props.categories).map(row=>[row.id,row.path])))
const stats=ref<Record<string,BookSummary>>({}),pending=ref(false),error=ref(''),retry=ref(0)
const ids=computed(()=>sets.value.flat().map(book=>book.id))
watch([()=>JSON.stringify(ids.value),()=>props.generation,()=>props.books,retry],async ([,generation],_,onCleanup)=>{
  const controller=new AbortController()
  onCleanup(()=>controller.abort())
  stats.value={}
  error.value=''
  pending.value=true
  try{
    const rows=await bookSummaries(generation,ids.value,controller.signal)
    if(!controller.signal.aborted)stats.value=Object.fromEntries(rows.map(row=>[row.id,row]))
  }catch(e){
    if(!controller.signal.aborted)error.value=e instanceof Error?e.message:'无法读取各版本的资料。'
  }finally{if(!controller.signal.aborted)pending.value=false}
},{immediate:true})
</script>

<template>
  <section class="shelf-versions" aria-label="疑似重复书籍">
    <header>
      <div>
        <h2>疑似重复 · {{sets.length}} 组</h2>
        <p>按相近书名列出同组的所有版本。各自保留阅读记录与笔记，不会自动合并或移除。</p>
      </div>
      <button @click="emit('close')">保留全部并返回</button>
    </header>
    <p v-if="error" role="alert">{{error}} <button @click="retry++">重试</button></p>
    <p v-else-if="pending" role="status">正在读取各版本的资料…</p>
    <p v-else-if="!sets.length" class="version-empty">当前范围内没有疑似重复的书籍。</p>
    <div v-for="set in sets" :key="set[0].id" class="version-set">
      <h3>{{set[0].title}} <small>{{set.length}} 个版本</small></h3>
      <div class="version-list">
        <article v-for="book in set" :key="book.id" :aria-label="book.title">
          <h4>{{book.title}}</h4>
          <p>{{book.author||'作者未知'}} · {{book.format.toUpperCase()}} · {{book.chapter_count}} {{book.format==='pdf'?'页':'章'}}<template v-if="stats[book.id]"> · {{formatBytes(stats[book.id].size_bytes)}}</template></p>
          <dl>
            <dt>原文件</dt><dd>{{stats[book.id]?.filename||'—'}}</dd>
            <dt>导入</dt><dd>{{date(book.created_at,'compact')}}</dd>
            <dt>最近阅读</dt><dd>{{recentTime(book)?date(recentTime(book),'compact'):'未读'}}</dd>
            <dt>阅读进度</dt><dd>{{book.progress.toFixed(1)}}% · {{timeRead(book.duration_seconds)}}</dd>
            <dt>阅读标记</dt><dd>{{stats[book.id]?.bookmark_count??'—'}} 个书签 · {{stats[book.id]?.annotation_count??'—'}} 条摘录</dd>
            <dt>分类</dt><dd>{{paths.get(book.category_id||'')||'未分类'}}</dd>
            <dt>分组</dt><dd>{{groupNames(book,groups)}}</dd>
          </dl>
          <p v-if="stats[book.id]?.error" role="alert">{{stats[book.id].error}}</p>
          <footer>
            <button @click="emit('open',book.id)"><BookOpen/>阅读</button>
            <button @click="emit('locate',book.id)"><MapPin/>定位</button>
            <button @click="emit('edit',book)"><Pencil/>编辑</button>
            <button @click="emit('remove',[book])"><Trash2/>移入回收站</button>
          </footer>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.shelf-versions {flex:1;min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;padding:0 8px 18px 0;overflow-wrap:anywhere}
header,footer,footer button {display:flex;align-items:center;gap:6px}
header {justify-content:space-between;gap:18px;margin-block:2px 18px}
header button {flex:none}
h2,h3,h4,p,dd {margin:0}
h2 {font-size:1.25em}
h3 {font-size:1.08em;margin-bottom:10px}
h4 {font-size:1.12em}
small {margin-left:6px;font-weight:400}
p,dt,small {color:var(--ui-muted);line-height:1.65}
p {margin-top:5px}
.version-empty {padding:60px 0;text-align:center}
.version-set+.version-set {border-top:1px solid var(--ui-line);padding-top:22px;margin-top:22px}
.version-list {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(330px,100%),1fr));gap:12px;align-items:stretch}
article {display:flex;flex-direction:column;padding:16px;border:1px solid var(--ui-line);background:var(--ui-control);border-radius:var(--radius-control)}
dl {display:grid;grid-template-columns:max-content 1fr;gap:6px 16px;line-height:1.65;font-variant-numeric:tabular-nums}
footer {margin-top:auto;padding-top:12px;border-top:1px solid var(--ui-line);flex-wrap:wrap}
footer button {gap:4px;background:transparent;border:0;padding-inline:5px}
footer button:last-child {margin-inline-start:auto;color:var(--ui-muted)}
</style>
