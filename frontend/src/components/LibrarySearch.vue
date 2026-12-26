<script setup lang="ts">
import {computed,nextTick,onMounted,ref,watch} from 'vue'
import {BookOpen,Search} from 'lucide-vue-next'
import type {Book} from '../book_types'
import {bookProgressText,localEditionLabels,readShelfFlags,recentTime,sourceLabels} from '../book_shelf'
import {searchText} from '../search_text'
import {entryMap} from '../source_center'
import {comicSource,followsComic,pageLabel,type Comic} from '../comic_pages'
import type {useLibraryList} from '../library_list'
import LibraryListStatus from './LibraryListStatus.vue'
import RecentCover from './RecentCover.vue'

type SearchTarget={target:'shelf'|'comics';id:string}
const props=defineProps<{initial?:SearchTarget&{query:string};books:Book[];comics:Comic[];lists:ReturnType<typeof useLibraryList>[]}>()
const emit=defineEmits<{close:[];discover:[query:string,family:'novel'|'comic'];open:[kind:'shelf'|'comics',id:string,query:string]}>()
const panel=ref<HTMLDialogElement>(),input=ref<HTMLInputElement>(),list=ref<HTMLElement>()
const query=ref(props.initial?.query||''),active=ref(0),limit=ref(30)
const filters={all:'全部',shelf:'图书',comics:'漫画',favorite:'收藏',later:'待读与想看',following:'追更'}
const scope=ref<keyof typeof filters>('all')
const flags=readShelfFlags()
const collection=computed(()=>{
  const sources=sourceLabels(props.books),edition=localEditionLabels(props.books)
  const books=props.books.map(b=>({
    target:'shelf' as const,item:b,stamp:recentTime(b),
    edition:edition.get(b.id),meta:[b.author,sources.get(b.source_id||'')||b.source_name,b.format.toUpperCase()].filter(Boolean).join(' · '),
    progress:b.status==='read'?'已读完':b.current_missing?'历史章节已移除':b.format==='pdf'&&b.state.page?'第 '+b.state.page+' 页':
      b.progress?bookProgressText(b):recentTime(b)?'已开始':'未读',
    favorite:!!flags[b.id]?.includes('favorite'),later:!!flags[b.id]?.includes('later'),following:!!b.follow,
    exact:searchText(b.title),key:searchText([b.title,b.author,sources.get(b.source_id||'')||b.source_name||'本地图书',b.format,edition.get(b.id)].join(' '))
  }))
  const comics=props.comics.map(c=>({
    target:'comics' as const,item:c,stamp:c.last_read||'',
    edition:'',meta:[c.author,comicSource(c)].filter(Boolean).join(' · '),
    progress:[c.current_title,pageLabel(c)].filter(Boolean).join(' · ')||c.count+' 话',
    favorite:!!c.favorite,later:c.status==='want',following:followsComic(c),
    exact:searchText(c.title),key:searchText([c.title,c.author,comicSource(c),c.tags,c.category,c.group_name,
      entryMap.value.get('comic:'+c.source_id)?.name].join(' '))
  }))
  return [...books,...comics].sort((a,b)=>b.stamp.localeCompare(a.stamp)||b.item.created_at.localeCompare(a.item.created_at))
})
const matches=computed(()=>{
  const q=searchText(query.value),kind=scope.value
  const rows=kind==='all'?collection.value:collection.value.filter(row=>
    kind==='shelf'||kind==='comics'?row.target===kind:row[kind])
  if(!q)return rows
  return rows.filter(entry=>entry.key.includes(q)).sort((a,b)=>Number(b.exact===q)-Number(a.exact===q))
})
const shown=computed(()=>matches.value.slice(0,limit.value))
const complete=computed(()=>props.lists.every(l=>l.state.value==='ready'))
// 三份列表并行返回。用户主动选择后按来源和 ID 跟随同一本书，避免迟到的结果改变回车目标。
let selected:SearchTarget|undefined=props.initial
watch([query,scope],()=>{selected=undefined;active.value=0;limit.value=30;list.value?.scrollTo(0,0)},{flush:'sync'})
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
function discover(family:'novel'|'comic'){panel.value?.close();emit('discover',query.value.trim(),family)}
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
        <button class="compact" title="关闭搜索" aria-label="关闭搜索" @click="close">退出 Esc</button>
      </header>
      <div class="local-filter" role="group" aria-label="本地检索范围">
        <button v-for="(label,key) in filters" :key="key" :aria-pressed="scope===key" @click="scope=key;input?.focus()">{{label}}</button>
        <p class="summary" aria-live="polite">{{query||scope!=='all'?(complete?'找到 ':'当前找到 ')+matches.length+' 个结果':'最近阅读与入库'}}</p>
      </div>
      <LibraryListStatus :lists="lists"/>
      <div id="found-books" ref="list" role="listbox" aria-label="藏书结果">
        <button v-for="(hit,i) in shown" :id="'hit-'+i" :key="hit.target+hit.item.id" role="option" :aria-selected="active===i"
          tabindex="-1" @pointermove="select(i)" @click="choose(i)">
          <RecentCover :item="hit.item" local-only/>
          <span class="hit-copy"><span class="hit-edition"><strong :title="hit.item.title">{{hit.item.title}}</strong>
            <em v-if="hit.edition" :title="hit.edition">{{hit.edition}}</em></span><small :title="hit.meta">{{hit.meta}}</small></span>
          <small class="hit-progress" :title="hit.progress">{{hit.progress}}</small>
          <kbd v-if="active===i">回车打开</kbd>
        </button>
        <div v-if="complete&&!shown.length" class="blank"><BookOpen/><p>{{query||scope!=='all'?'没有找到匹配的藏书，试试作者或书名的一部分。':'还没有收藏书籍或漫画。'}}</p></div>
      </div>
      <footer>
        <button v-if="shown.length<matches.length" class="link" @click="limit+=30">显示更多</button>
        <button @click="discover('novel')" title="把关键词带到发现，确认后再联网">找小说</button>
        <button class="primary" @click="discover('comic')" title="把关键词带到发现，确认后再联网">找漫画</button>
        <small>仅查本地藏书，不自动联网。<template v-if="shown.length">　↑ ↓ 选择</template></small>
      </footer>
    </section>
  </dialog>
</template>
<style scoped>
.library-search{
  color:var(--ui-ink);width:min(710px,91vw);max-height:88vh;margin:clamp(24px,7.5vh,80px) auto auto;overflow:hidden;
  padding:0;background:var(--ui-control);border:1px solid var(--ui-line);border-radius:6px;box-shadow:0 18px 52px #0f211e1c;
}
.library-search::backdrop{background:var(--folio-scrim);backdrop-filter:blur(2px)}
.library-search section{display:flex;flex-direction:column;max-height:min(82vh,640px)}
.library-search :is(header,footer){display:flex;align-items:center;gap:10px;padding:12px 19px;flex:none}
.library-search footer{flex-wrap:wrap}
.library-search header{border-bottom:1px solid var(--ui-line)}
.library-search .clear{width:auto;padding-inline:6px;white-space:nowrap;font-size:13px;color:var(--ui-muted)}
.library-search header .compact:last-child{font:500 calc(12px * var(--font-scale))/1.6 var(--font-ui);background:var(--ui-surface);white-space:nowrap;padding:4px 7px;width:auto;min-height:26px;border:0}
.library-search header>svg{width:21px;height:21px;color:var(--ui-muted)}
.library-search header input{background:none;border:none;box-shadow:none;font-size:calc(17px * var(--font-scale));padding:5px;flex:1;min-width:0}
.library-search .local-filter{display:flex;gap:4px;align-items:center;flex-wrap:wrap;padding:6px 22px;background:var(--ui-surface);border-bottom:1px solid var(--ui-line)}
.library-search .local-filter button{color:var(--ui-muted);background:none;padding:4px 9px;font-size:calc(13px * var(--font-scale));border:0;min-height:28px}
.library-search .local-filter button:is(:hover,[aria-pressed=true]){color:var(--ui-accent);font-weight:650}
.library-search .local-filter button:hover{background:var(--chosen)}
.library-search .summary{padding:0;font-size:calc(13px * var(--font-scale));color:var(--ui-muted);margin:0 0 0 auto}
#found-books{overflow:auto;min-height:60px;padding:4px 9px;scroll-padding-block:8px}
#found-books button{display:flex;text-align:start;justify-content:flex-start;width:100%;border:none;gap:16px;background:none;padding:8px 15px;border-radius:4px;border-left:3px solid transparent;min-height:72px}
#found-books button:is(:hover,[aria-selected=true]){background:var(--chosen)}
#found-books button[aria-selected=true]{border-color:var(--ui-accent)}
#found-books button[aria-selected=true] :is(strong,.hit-progress){color:var(--ui-accent)}
#found-books .hit-edition{display:flex;gap:8px;min-width:0;align-items:center}
#found-books .hit-edition>*{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#found-books em,#found-books kbd{font:500 calc(11px * var(--font-scale))/1.5 var(--font-ui);color:var(--ui-ink);background:var(--ui-surface);padding:2px 6px;border-radius:2px;white-space:nowrap}
#found-books button[aria-selected=true] em{background:color-mix(in srgb,var(--ui-accent) 13%,transparent);color:var(--ui-accent)}
#found-books kbd{background:var(--ui-control)}
#found-books em{max-width:46%;flex:none}
#found-books .hit-copy small,.hit-progress{font-size:calc(13px * var(--font-scale));line-height:1.6;color:var(--ui-muted);white-space:nowrap}
@media(max-width:770px){#found-books kbd{display:none}}
#found-books :is(.ink-book-cover,.ink-comic-cover){width:38px;height:54px;object-fit:contain;border-radius:2px}
#found-books .hit-copy{flex:1;min-width:0}
.hit-copy>*{display:block;overflow:hidden;text-overflow:ellipsis}
.hit-copy strong{font:600 calc(16px * var(--font-scale))/1.6 var(--ink-serif);margin-bottom:2px}
.hit-progress{max-width:24%;overflow:hidden;text-overflow:ellipsis}
.library-search footer{justify-content:space-between;padding-block:9px;background:var(--ui-surface);border-top:1px solid var(--ui-line)}
.library-search footer small{order:-1;margin-right:auto;font-size:calc(12px * var(--font-scale));color:var(--ui-muted)}
</style>
