<script setup lang="ts">
import {computed,nextTick,onMounted,ref,watch} from 'vue'
import {ArrowUpRight,BookOpen,Search,X} from 'lucide-vue-next'
import type {Book} from '../book_types'
import {bookProgressText,localEditionLabels,normalize,recentTime,sourceLabels} from '../book_shelf'
import {comicSource,pageLabel,type Comic} from '../comic_pages'
import type {useLibraryList} from '../library_list'
import LibraryListStatus from './LibraryListStatus.vue'
import RecentCover from './RecentCover.vue'

type SearchTarget={target:'shelf'|'comics';id:string}
const props=defineProps<{initial?:SearchTarget&{query:string};books:Book[];comics:Comic[];lists:ReturnType<typeof useLibraryList>[]}>()
const emit=defineEmits<{close:[];discover:[query:string];open:[kind:'shelf'|'comics',id:string,query:string]}>()
const panel=ref<HTMLDialogElement>(),input=ref<HTMLInputElement>(),list=ref<HTMLElement>()
const query=ref(props.initial?.query||''),active=ref(0),limit=ref(30)
const collection=computed(()=>{
  const sources=sourceLabels(props.books),edition=localEditionLabels(props.books)
  const books=props.books.map(b=>({
    target:'shelf' as const,item:b,stamp:recentTime(b),
    meta:[b.author,sources.get(b.source_id||'')||b.source_name||b.format.toUpperCase(),edition.get(b.id)].filter(Boolean).join(' · '),
    progress:b.status==='read'?'已读完':b.current_missing?'历史章节已移除':b.format==='pdf'&&b.state.page?'第 '+b.state.page+' 页':
      b.progress?bookProgressText(b):recentTime(b)?'已开始':'未读',
    key:normalize([b.title,b.author,sources.get(b.source_id||'')||b.source_name||'本地图书',b.format,edition.get(b.id)].join(' '))
  }))
  const comics=props.comics.map(c=>({
    target:'comics' as const,item:c,stamp:c.last_read||'',
    meta:[c.author,comicSource(c)].filter(Boolean).join(' · '),
    progress:[c.current_title,pageLabel(c)].filter(Boolean).join(' · ')||c.count+' 话',
    key:normalize([c.title,c.author,comicSource(c),c.tags].join(' '))
  }))
  return [...books,...comics].sort((a,b)=>b.stamp.localeCompare(a.stamp)||b.item.created_at.localeCompare(a.item.created_at))
})
const matches=computed(()=>{
  const q=normalize(query.value)
  if(!q)return collection.value
  const found=collection.value.filter(entry=>entry.key.includes(q))
  return found.sort((a,b)=>Number(normalize(b.item.title)===q)-Number(normalize(a.item.title)===q))
})
const shown=computed(()=>matches.value.slice(0,limit.value))
const complete=computed(()=>props.lists.every(l=>l.state.value==='ready'))
// 三份列表并行返回。用户主动选择后按来源和 ID 跟随同一本书，避免迟到的结果改变回车目标。
let selected:SearchTarget|undefined=props.initial
watch(query,()=>{selected=undefined;active.value=0;limit.value=30;list.value?.scrollTo(0,0)},{flush:'sync'})
function select(index:number){
  const row=matches.value[index]
  if(!row)return
  selected={target:row.target,id:row.item.id}
  active.value=index
}
function reveal(index:number){
  if(index>=limit.value)limit.value=Math.ceil((index+1)/30)*30
  void nextTick(()=>list.value?.children[active.value]?.scrollIntoView({block:'nearest'}))
}
const settled=computed(()=>props.lists.every(l=>l.state.value!=='loading'))
watch([matches,settled],([rows,done])=>{
  const choice=selected
  if(!choice)return
  const next=rows.findIndex(row=>row.target===choice.target&&row.item.id===choice.id)
  if(next<0){
    if(done)selected=undefined
    active.value=done?0:-1
    return
  }
  active.value=next
  reveal(next)
},{immediate:true})
function onSearchKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||event.defaultPrevented)return
  if(event.key==='Enter'){event.preventDefault();choose(active.value);return}
  if(event.key==='ArrowUp'||event.key==='ArrowDown'){
    event.preventDefault()
    move(event.key==='ArrowUp'?-1:1)
  }
}
function move(delta:number){
  if(!matches.value.length)return
  select(Math.max(0,Math.min(matches.value.length-1,active.value+delta)))
  reveal(active.value)
}
function choose(index:number){
  const hit=shown.value[index]
  if(!hit)return
  panel.value?.close()
  emit('open',hit.target,hit.item.id,query.value)
}
function close(){panel.value?.close();emit('close')}
function discover(){panel.value?.close();emit('discover',query.value.trim())}
function clear(){query.value='';input.value?.focus()}
onMounted(()=>{
  panel.value?.showModal()
  input.value?.focus()
  input.value?.select()
  if(active.value>0)reveal(active.value)
})
</script>
<template>
  <dialog ref="panel" class="ui library-search" aria-label="搜索藏书" @cancel.prevent="close" @click.self="close">
    <section>
      <header>
        <Search/>
        <input ref="input" v-model="query" type="text" role="combobox" aria-label="搜索藏书" aria-autocomplete="list"
          aria-controls="found-books" :aria-expanded="!!shown.length" :aria-activedescendant="active>=0&&shown.length?'hit-'+active:undefined"
          placeholder="搜书名、作者、来源或漫画" autofocus autocomplete="off"
          @keydown="onSearchKey">
        <button v-if="query" class="compact clear" title="清空关键词" aria-label="清空关键词" @click="clear">清空</button>
        <button class="compact" title="关闭搜索" aria-label="关闭搜索" @click="close"><X/></button>
      </header>
      <LibraryListStatus :lists="lists"/>
      <p class="summary" aria-live="polite">{{query?(complete?'找到 ':'当前找到 ')+matches.length+' 个结果':'最近阅读与入库'}}</p>
      <div id="found-books" ref="list" role="listbox" aria-label="藏书结果">
        <button v-for="(hit,i) in shown" :id="'hit-'+i" :key="hit.target+hit.item.id" role="option" :aria-selected="active===i"
          tabindex="-1" @pointermove="select(i)" @click="choose(i)">
          <RecentCover :item="hit.item" local-only/>
          <span class="hit-copy"><strong>{{hit.item.title}}</strong><small :title="hit.meta">{{hit.meta}}</small></span>
          <small class="hit-progress">{{hit.progress}}</small><ArrowUpRight/>
        </button>
        <div v-if="complete&&!shown.length" class="blank"><BookOpen/><p>{{query?'没有找到匹配的藏书，试试作者或书名的一部分。':'还没有收藏书籍或漫画。'}}</p></div>
      </div>
      <footer>
        <button v-if="shown.length<matches.length" class="link" @click="limit+=30">显示更多</button>
        <button v-if="complete&&(!shown.length||query.trim())" class="link" @click="discover" title="把关键词带到找书，确认后再搜索">去找书<ArrowUpRight/></button>
        <small><template v-if="shown.length">↑ ↓ 选择　 <template v-if="active>=0">Enter 打开　 </template></template>Esc 关闭</small>
      </footer>
    </section>
  </dialog>
</template>
<style scoped>
.library-search{
  color:var(--ui-ink);width:min(650px,88vw);max-height:84vh;margin:clamp(44px,13vh,136px) auto auto;overflow:hidden;
  padding:0;background:var(--ui-control);border:1px solid var(--ui-line);border-radius:6px;box-shadow:0 18px 52px #0f211e1c;
}
.library-search::backdrop{background:var(--folio-scrim)}
.library-search section{display:flex;flex-direction:column;max-height:80vh}
.library-search :is(header,footer){display:flex;align-items:center;gap:10px;padding:12px 19px;flex:none}
.library-search header{border-bottom:1px solid var(--ui-line)}
.library-search .clear{width:auto;padding-inline:6px;white-space:nowrap;font-size:13px;color:var(--ui-muted)}
.library-search .clear+button{border-left:1px solid var(--ui-line);border-radius:0;padding-left:10px}
.library-search header>svg{width:21px;height:21px;color:var(--ui-muted)}
.library-search header input{background:none;border:none;box-shadow:none;font-size:17px;padding:5px;flex:1}
.library-search .summary{padding:12px 22px 5px;font-size:13px;color:var(--ui-muted)}
#found-books{overflow:auto;min-height:0;padding:4px 0 0;scroll-padding-block:8px}
#found-books button{display:flex;text-align:start;justify-content:flex-start;width:100%;border:none;gap:17px;background:none;padding:12px 23px;border-radius:0;border-top:1px solid var(--ui-line)}
#found-books button:is(:hover,[aria-selected=true]){background:var(--chosen)}
#found-books :is(.ink-book-cover,.ink-comic-cover){width:43px;height:62px;object-fit:contain;border-radius:2px}
#found-books .hit-copy{flex:1;min-width:0}
.hit-copy>*{display:block;overflow:hidden;text-overflow:ellipsis}
.hit-copy strong{font:650 18px/1.6 var(--ink-serif);margin-bottom:3px}
.hit-progress{max-width:32%;overflow:hidden;text-overflow:ellipsis}
#found-books button>svg:last-child{color:var(--ui-accent);opacity:0}
#found-books [aria-selected=true]>svg:last-child{opacity:1}
.library-search footer{justify-content:space-between;padding-block:9px;border-top:1px solid var(--ui-line)}
.library-search footer small{order:-1;margin-right:auto;font-size:12px}
</style>
