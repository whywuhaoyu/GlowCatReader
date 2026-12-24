<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {BookOpen,ChevronDown,Copy,MapPin,Pencil,Trash2} from 'lucide-vue-next'
import Cover from './Cover.vue'
import type {Book,BookGroup} from '../book_types'
import {categoryOptions, type Category} from '../material_types'
import {bookSummaries, duplicateSets, formatBytes, groupNames, timeRead, type BookSummary} from '../book_extras'
import {date} from '../types'
import {bookProgressText,recentTime} from '../book_shelf'

const props=defineProps<{books:Book[];visibleIds:string[];located:string;generation:string;groups:BookGroup[];categories:Category[]}>()
const emit=defineEmits<{clear:[];open:[id:string];edit:[book:Book];remove:[books:Book[]];locate:[id:string]}>()
const allSets=computed(()=>duplicateSets(props.books))
const matches=computed(()=>new Map(props.visibleIds.map((id,index)=>[id,index])))
// 在每组里保留对照版本。组与组之间按用户在书架上的排序显示。
const sets=computed(()=>{
  const rank=(book:Book)=>matches.value.get(book.id)??Infinity
  return allSets.value.filter(group=>group.some(book=>matches.value.has(book.id)))
    .map(group=>[...group].sort((a,b)=>rank(a)-rank(b)))
    .sort((a,b)=>rank(a[0])-rank(b[0]))
})
function groupTitle(group:Book[]){
  return group.reduce((name,book)=>book.title.length<name.length?book.title:name,group[0].title)
}
const paths=computed(()=>new Map(categoryOptions(props.categories).map(row=>[row.id,row.path])))
const list=ref<HTMLElement>()
const stats=ref<Record<string,BookSummary>>({}),pending=ref(false),error=ref(''),retry=ref(0)
const ids=computed(()=>sets.value.flat().map(book=>book.id))
const companions=computed(()=>ids.value.length-props.visibleIds.length)
const expanded=ref(new Set<string>())
function toggle(id:string){
  if(expanded.value.has(id))expanded.value.delete(id)
  else expanded.value.add(id)
}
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
defineExpose({sourceFile:(id:string)=>stats.value[id]?.filename})
</script>

<template>
  <section ref="list" tabindex="-1" class="shelf-versions" aria-label="疑似重复书籍">
    <header v-if="sets.length" class="versions-heading">
      <h2>相似书名 · {{sets.length}} 组</h2>
      <span v-if="companions">匹配 {{visibleIds.length}} 本，另列 {{companions}} 本同组版本供对照</span>
      <span v-else>可按原文件、阅读进度和标记核对版本</span>
      <span v-if="pending" role="status">正在读取各版本的资料…</span>
    </header>
    <p v-if="error" class="versions-error" role="alert">{{error}} <button @click="list?.focus({preventScroll:true});retry++">重试</button></p>
    <div v-if="!sets.length" class="version-empty" role="status">
      <Copy/>
      <h2>{{allSets.length?'没有符合条件的重复书籍':'没有发现相似书名'}}</h2>
      <button v-if="allSets.length" @click="emit('clear')">清除搜索与筛选</button>
      <p v-else>书名相近的版本会在这里一起显示，方便核对。</p>
    </div>
    <section v-for="set in sets" :key="set[0].id" class="version-set">
      <h3><span :title="groupTitle(set)">{{groupTitle(set)}}</span><small>{{set.length}} 个版本</small></h3>
      <article v-for="book in set" :key="book.id" :data-book="book.id" :aria-label="book.title" :class="{located:book.id===located}">
        <Cover class="version-cover" :book="book"/>
        <div class="version-identity">
          <h4>
            <span v-if="companions" :class="['version-match',{matches:matches.has(book.id)}]">{{matches.has(book.id)?'匹配':'同组'}}</span>
            <span :title="book.title">{{book.title}}</span>
          </h4>
          <p class="version-author"><span :title="book.author">{{book.author||'作者未知'}}</span><span> · {{book.format.toUpperCase()}} · {{book.chapter_count}} {{book.format==='pdf'?'页':'章'}}<template v-if="stats[book.id]"> · {{formatBytes(stats[book.id].size_bytes)}}</template></span></p>
          <p :title="stats[book.id]?.filename">原文件　{{stats[book.id]?.filename||'—'}}</p>
        </div>
        <div class="version-reading">
          <p><strong>{{book.status==='read'?'已读':book.progress?bookProgressText(book):recentTime(book)?'刚开始':'未读'}}</strong><span v-if="book.duration_seconds"> · {{timeRead(book.duration_seconds)}}</span></p>
          <p v-if="stats[book.id]">{{stats[book.id].bookmark_count}} 个书签 · {{stats[book.id].annotation_count}} 条摘录</p>
          <p v-else>阅读标记　—</p>
          <p>{{recentTime(book)?'最近 '+date(recentTime(book),'compact'):'无阅读记录'}}</p>
        </div>
        <div class="version-actions">
          <button class="version-open" @click="emit('open',book.id)"><BookOpen/>阅读</button>
          <button title="在书架定位" aria-label="定位" @click="emit('locate',book.id)"><MapPin/></button>
          <button title="编辑书籍" aria-label="编辑" @click="emit('edit',book)"><Pencil/></button>
          <button title="移入回收站" aria-label="移入回收站" @click="emit('remove',[book])"><Trash2/></button>
        </div>
        <p v-if="stats[book.id]?.error" role="alert" class="versions-error">{{stats[book.id].error}}</p>
        <button class="version-toggle" :aria-expanded="expanded.has(book.id)" @click="toggle(book.id)">版本信息<ChevronDown/></button>
        <dl v-if="expanded.has(book.id)">
            <dt>完整书名</dt><dd>{{book.title}}</dd>
            <dt>作者</dt><dd>{{book.author||'作者未知'}}</dd>
            <dt>原文件</dt><dd>{{stats[book.id]?.filename||'—'}}</dd>
            <dt>导入时间</dt><dd>{{date(book.created_at,'compact')}}</dd>
            <dt>阅读进度</dt><dd>{{bookProgressText(book,true)}} · {{timeRead(book.duration_seconds)}}</dd>
            <dt>分类</dt><dd>{{paths.get(book.category_id||'')||'未分类'}}</dd>
            <dt>分组</dt><dd>{{groupNames(book,groups)}}</dd>
        </dl>
      </article>
    </section>
  </section>
</template>

<style scoped>
.shelf-versions{
  container-type:inline-size;flex:1;min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;
  padding:0 8px 18px 0;overflow-wrap:anywhere;font-size:14px;line-height:1.55
}
h2,h3,h4,p,dd,dl{margin:0}
.versions-heading,.version-set h3,.version-identity h4,.version-actions,.version-empty{
  display:flex;align-items:center;gap:6px 12px
}
.versions-heading{padding:0 0 14px;flex-wrap:wrap;font-size:13px;color:var(--ui-muted)}
.versions-heading h2{font-size:14px;color:var(--ui-ink);font-weight:600}
.versions-heading [role=status]{margin-left:auto}
.version-empty{flex-direction:column;justify-content:center;text-align:center;gap:12px;color:var(--ui-muted);min-height:min(310px,100%);padding:30px 10px}
.version-empty h2{font-size:17px;font-weight:600;color:var(--ui-ink)}
.version-empty>svg{width:28px;height:28px}
.version-set+.version-set{margin-top:20px}
.version-set h3{min-width:0;background:var(--nav-bg);border-radius:5px;padding:7px 12px;font-size:14px;font-weight:600}
.version-set h3>span,.version-identity h4>span:last-child,.version-identity p{
  min-width:0;white-space:nowrap;text-overflow:ellipsis;overflow:hidden
}
.version-set h3 small{flex:none;font-size:13px;color:var(--ui-muted);font-weight:400}
.version-set article{
  display:grid;grid-template-columns:51px minmax(0,1fr) 185px 172px;align-items:center;
  column-gap:16px;padding:14px 12px;font-variant-numeric:tabular-nums;min-width:0
}
.version-set article+article{border-top:1px solid var(--ui-line)}
.version-set article.located{background:var(--chosen);border-radius:5px}
.version-cover,.version-identity,.version-reading{grid-row:1/3;min-width:0}
.version-cover{width:100%;box-shadow:0 2px 5px #1520211a}
.version-identity,.version-reading{font-size:13px;color:var(--ui-muted);line-height:1.8}
.version-author{display:flex}
.version-author span:first-child{overflow:hidden;text-overflow:ellipsis}
.version-author span+span{flex:none;white-space:pre}
.version-identity h4{font-size:15px;font-weight:600;gap:8px}
.version-identity h4,.version-reading strong{color:var(--ui-ink)}
.version-match{flex:none;font-weight:400;font-size:12px;color:var(--ui-muted)}
.version-match.matches{color:var(--ui-accent);background:var(--chosen);border-radius:4px;padding:0 6px}
.version-actions{grid-area:1/4;gap:3px;justify-content:flex-end}
.shelf-versions .version-actions button,.shelf-versions button.version-toggle{
  border:0;background:none;display:inline-flex;align-items:center;justify-content:center;
  gap:5px;min-height:32px;min-width:32px;padding:5px;color:var(--ui-muted);border-radius:6px
}
.shelf-versions .version-actions button.version-open{color:var(--ui-accent);font-size:14px;padding-inline:7px}
.shelf-versions button.version-toggle{grid-area:2/4;justify-self:end;font-size:13px;min-height:28px}
.version-toggle svg{width:14px;height:14px}
.version-toggle[aria-expanded=true] svg{transform:rotate(180deg)}
.shelf-versions .version-actions button:hover,.shelf-versions button.version-toggle:hover{background:var(--ui-hover);color:var(--ui-ink)}
.shelf-versions button:focus-visible{outline:2px solid var(--ui-focus);outline-offset:1px}
.versions-error{grid-column:2/-1;padding-block:8px;color:var(--ui-ink)}
.version-set dl{grid-column:2/-1;display:grid;grid-template-columns:max-content minmax(0,1fr);gap:5px 20px;margin-top:12px;padding-top:12px;border-top:1px solid var(--ui-line);font-size:13px;user-select:text}
.version-set dt{color:var(--ui-muted)}
@container(max-width:700px){
  .version-set article{grid-template-columns:45px minmax(0,1fr) 172px;column-gap:12px;row-gap:5px;padding:10px 8px 7px}
  .version-cover,.version-identity,.version-reading{grid-row:1}
  .version-actions{grid-area:2/3;justify-self:end}
  .shelf-versions button.version-toggle{grid-area:2/2;justify-self:start}
  .version-set dl{margin:0 0 8px}
  .versions-heading{padding-bottom:9px}
}
@container(max-width:455px){
  .version-set article{grid-template-columns:42px minmax(0,1fr)}
  .version-reading{grid-area:2/1/3/-1;display:flex;gap:2px 12px;flex-wrap:wrap}
  .version-actions{grid-area:3/2}
  .shelf-versions button.version-toggle{grid-area:3/1/4/-1}
  .version-set dl{grid-column:1/-1}
}
</style>
