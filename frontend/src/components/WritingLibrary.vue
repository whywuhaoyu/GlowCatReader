<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowRight,BookOpenText,Feather,PenLine,Plus,Search,X} from 'lucide-vue-next'
import Cover from './Cover.vue'
import {normalize} from '../book_shelf'
import {resumeChapter,writingLocations,type ProjectSummary,type WritingLibraryPlace} from '../writing'

const props=defineProps<{projects:ProjectSummary[];generation:string}>()
const emit=defineEmits<{create:[];open:[id:string,chapter?:string]}>()
const query=defineModel<string>('query',{required:true})
const projectId=defineModel<string>('projectId',{required:true})
const place=defineModel<WritingLibraryPlace>('place')
const resume=ref<HTMLButtonElement>()
const search=ref<HTMLInputElement>(),list=ref<HTMLElement>(),contents=ref<HTMLElement>()
const chapterQuery=ref(''),chapterSearch=ref<HTMLInputElement>()
const locations=computed(()=>writingLocations(props.generation))
const searchText=(s:string)=>normalize(s.normalize('NFKC'))
const term=computed(()=>searchText(query.value))
const spines=['#28554a','#a45f43','#46576c','#827459','#62556c','#7a443d']
const index=computed(()=>props.projects.map(work=>{
  const chapter=resumeChapter(work,locations.value)
  const visited=locations.value.some(item=>item.project===work.id&&item.chapter===chapter?.id)
  const entries=(work.chapters||[]).map((c,i)=>({...c,key:searchText(c.title),order:i+1}))
  const words=entries.reduce((n,c)=>n+c.words,0)
  const date=new Date(work.updated_at)
  const updated=Number.isFinite(date.getTime())?date.toLocaleDateString('zh-CN',{
    year:'numeric',month:'long',day:'numeric'
  }):''
  const cover={title:work.title,author:'',format:'手稿' as const,cover_url:null}
  const spine=spines[Array.from(work.id).reduce((v,s)=>v+s.charCodeAt(0),0)%spines.length]
  return {work,chapter,visited,entries,words,updated,cover,spine,key:searchText(work.title)}
}))
const results=computed(()=>term.value?index.value.filter(item=>
  item.key.includes(term.value)||item.entries.some(c=>c.key.includes(term.value))
):index.value)
const selected=computed(()=>{
  const id=projectId.value||locations.value[0]?.project
  return results.value.find(item=>item.work.id===id)||results.value[0]
})
const hasChapterNumbers=computed(()=>selected.value?.entries.every(c=>
  /^\s*第\s*[0-9０-９〇一二两三四五六七八九十百千万零]+\s*[章回节卷部]/.test(c.title)
))
const chapters=computed(()=>{
  const needle=searchText(chapterQuery.value)
  return selected.value?.entries.filter(c=>!needle||c.key.includes(needle))||[]
})
function openWork(id:string,from:WritingLibraryPlace['from'],chapter?:string){
  const current=selected.value?.work.id===id
  place.value={
    project:id,chapter,term:query.value,chapterQuery:current?chapterQuery.value:'',
    listTop:list.value?.scrollTop||0,indexTop:current?contents.value?.scrollTop||0:0,from
  }
  emit('open',id,chapter)
}
function restore(p:WritingLibraryPlace){
  void nextTick(()=>{
    if(list.value)list.value.scrollTop=p.listTop
    if(contents.value)contents.value.scrollTop=p.indexTop
    const item=Array.from(contents.value?.querySelectorAll<HTMLButtonElement>('[data-chapter]')??[])
      .find(el=>el.dataset.chapter===p.chapter)
    const target=p.from==='works'?search.value:p.from==='chapter'?chapterSearch.value:
      p.from==='list'?list.value?.querySelector<HTMLButtonElement>('.chosen .work-continue'):
      p.from==='index'?item:resume.value
    const focus=target??chapterSearch.value??search.value
    focus?.focus({preventScroll:true})
    focus?.scrollIntoView({block:'nearest'})
  })
}
function searchKey(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||!selected.value)return
  if(e.key==='Enter'){
    const byTitle=e.target===search.value&&selected.value.key.includes(term.value)
    if(e.target===search.value&&results.value.length!==1)return
    if(byTitle)openWork(selected.value.work.id,'works')
    else if(chapters.value.length===1)openWork(selected.value.work.id,e.target===search.value?'works':'chapter',chapters.value[0].id)
    else contents.value?.querySelector<HTMLButtonElement>('button')?.focus()
  }else if(e.key==='ArrowDown'){
    const item=e.target===search.value?list.value?.querySelector<HTMLButtonElement>('.chosen h3 button'):
      contents.value?.querySelector<HTMLButtonElement>('button')
    if(item){e.preventDefault();item.focus()}
  }
}
function moveRow(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.altKey||e.shiftKey||e.ctrlKey||e.metaKey)return
  const works=e.currentTarget===list.value
  const rows=Array.from((e.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>(works?'h3 button':'.list-row'))
  const at=rows.indexOf(e.target as HTMLButtonElement)
  if(at<0)return
  e.preventDefault()
  const target=rows[at+(e.key==='ArrowDown'?1:-1)]
  if(!target){
    if(at===0&&e.key==='ArrowUp')(works?search.value:chapterSearch.value)?.focus()
    return
  }
  if(works)target.click()
  target.focus()
}
function reveal(){
  void nextTick(()=>{
    list.value?.querySelector('.chosen')?.scrollIntoView({block:'nearest'})
    const current=contents.value?.querySelector('[aria-current=true]')
    if(current&&!chapterQuery.value)current.scrollIntoView({block:'nearest'})
    else contents.value?.scrollTo(0,0)
  })
}
// 仅命中章名时，直接显示该作品内命中的章节。下方搜索框可以独立清空或改查。
let initial=place.value
watch([()=>selected.value?.work.id,query],()=>{
  const saved=initial
  initial=undefined
  if(saved&&saved.project===selected.value?.work.id&&saved.term===query.value){
    chapterQuery.value=saved.chapterQuery
    restore(saved)
    return
  }
  chapterQuery.value=selected.value&&!selected.value.key.includes(term.value)?query.value:''
  reveal()
},{immediate:true})
watch(chapterQuery,()=>{if(chapterQuery.value)contents.value?.scrollTo(0,0);else reveal()})
function shortcut(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||document.querySelector('dialog[open],[aria-modal=true]'))return
  if(e.ctrlKey&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==='f'&&search.value){
    e.preventDefault();search.value.focus();search.value.select()
  }else if(e.key==='Escape'){
    if(e.target===search.value)query.value=''
    else if(e.target===chapterSearch.value)chapterQuery.value=''
  }
}
onMounted(()=>{
  if(query.value&&projectId.value&&!results.value.some(item=>item.work.id===projectId.value))query.value=''
  window.addEventListener('keydown',shortcut)
})
onUnmounted(()=>window.removeEventListener('keydown',shortcut))
</script>

<template>
  <main class="ui panel ink-works">
    <header class="works-head">
      <h1>我的作品</h1>
      <template v-if="projects.length">
        <div class="works-search">
          <Search aria-hidden="true"/>
          <input ref="search" v-model="query" type="search" aria-label="搜索作品" placeholder="搜索作品或章节"
            title="搜索作品或章节  Ctrl + F" aria-keyshortcuts="Control+F" @keydown="searchKey">
          <button v-if="query" class="compact" aria-label="清空作品搜索" @click="query='';search?.focus()"><X/></button>
        </div>
        <button class="primary" @click="emit('create')"><Plus/>新建作品</button>
      </template>
    </header>
    <div v-if="!projects.length" class="blank">
      <Feather aria-hidden="true"/><h2>写下第一个故事</h2>
      <p>先取一个书名，人物、章纲和正文都可以慢慢补上。</p>
      <button class="primary" @click="emit('create')"><Plus/>新建作品</button>
    </div>
    <div v-else-if="!selected" class="blank">
      <Search aria-hidden="true"/><h2 role="status">没有找到匹配的作品或章节</h2>
      <button @click="query='';search?.focus()">查看全部作品</button>
    </div>
    <div v-else class="ink-library">
      <section class="works-register" aria-label="作品列表">
        <header><h2>手稿索引</h2><small role="status">{{term?'找到 ':''}}{{results.length}} 部</small></header>
        <div ref="list" class="works-list" @keydown.up="moveRow" @keydown.down="moveRow">
          <article v-for="{work,chapter,updated,spine} in results" :key="work.id"
            :class="{chosen:selected.work.id===work.id}" @click="projectId=work.id">
            <i class="work-spine" :style="{'--spine':spine}" aria-hidden="true"/>
            <div class="work-info">
              <h3><button class="plain" :aria-pressed="selected.work.id===work.id"
                :title="work.title" @click.stop="projectId=work.id">{{work.title}}</button></h3>
              <small><time v-if="updated" :datetime="work.updated_at" :title="'修订于 '+updated"><span>修订于 </span>{{updated}}</time><span>{{work.chapter_count}} 章</span></small>
            </div>
            <button class="plain work-continue" :aria-label="chapter?'继续写作':'开始写作'"
              :title="chapter?'继续写作 · '+chapter.title:'开始写作 · '+work.title" @click.stop="openWork(work.id,'list')"><PenLine/></button>
          </article>
        </div>
      </section>
      <aside aria-label="作品目录">
        <div class="work-focus">
          <div class="work-title">
            <h2 :title="selected.work.title">{{selected.work.title}}</h2>
            <p :key="selected.work.id" class="works-goal" tabindex="0"
              :aria-label="selected.work.goal?'创作想法':'作品设定'">{{selected.work.goal||selected.work.setting||'还没写下创作想法。'}}</p>
          </div>
          <Cover :book="selected.cover"/>
        </div>
        <div class="work-resume">
          <div>
            <small>{{selected.chapter?(selected.visited?'上次写到':'最近修订'):'尚未建立章节'}} · {{selected.words.toLocaleString()}} 字</small>
            <strong v-if="selected.chapter" class="clip" :title="selected.chapter.title">{{selected.chapter.title}}</strong>
          </div>
          <button ref="resume" class="primary" @click="openWork(selected.work.id,'resume')">
            {{selected.chapter?'继续写作':'开始写作'}}<ArrowRight/>
          </button>
        </div>
        <div class="works-contents">
          <h3>章节目录</h3>
          <small role="status">{{chapterQuery.trim()?chapters.length+' / ':''}}{{selected.work.chapter_count}} 章</small>
          <div v-if="selected.work.chapter_count" class="chapter-search">
            <Search aria-hidden="true"/>
            <input ref="chapterSearch" v-model="chapterQuery" type="search" aria-label="查找章节" placeholder="查找章节"
              @keydown="searchKey">
            <button v-if="chapterQuery" class="compact" aria-label="清空章节搜索" @click="chapterQuery='';chapterSearch?.focus()"><X/></button>
          </div>
        </div>
        <section v-if="selected.work.chapter_count" ref="contents" class="works-index" aria-label="正文章节"
          @keydown.up="moveRow" @keydown.down="moveRow">
          <button v-for="c in chapters" :key="c.id" class="list-row" :title="c.title"
            :data-chapter="c.id" :aria-current="selected.chapter?.id===c.id" @click="openWork(selected.work.id,'index',c.id)">
            <small v-if="!hasChapterNumbers" aria-hidden="true" class="work-number">{{String(c.order).padStart(2,'0')}}</small>
            <span class="clip grow">{{c.title}}</span>
            <i v-if="selected.chapter?.id===c.id" class="work-current" aria-label="续写位置"/>
            <small>{{c.words.toLocaleString()}} 字</small>
          </button>
          <p v-if="!chapters.length">没有匹配的章节。<button class="link" @click="chapterQuery='';chapterSearch?.focus()">显示全部</button></p>
        </section>
        <p v-else class="work-unstarted"><BookOpenText aria-hidden="true"/>开始写作后，可以建立第一章。</p>
      </aside>
    </div>
  </main>
</template>
<style scoped>
.ink-window .ui.ink-works{
  display:flex;flex-direction:column;overflow:hidden;container:works / inline-size;padding:0;
  --works-inset:clamp(22px,3.2vw,60px);--work-rule:color-mix(in srgb,var(--ui-line) 78%,transparent)
}
.works-head,.ink-library{width:100%;max-width:calc(var(--folio-measure) + 2 * var(--works-inset));margin-inline:auto}
.works-head{display:flex;align-items:center;gap:18px;min-height:var(--folio-bar);padding:10px var(--works-inset);border-bottom:1px solid var(--ui-line)}
.works-head h1{flex:1;font:650 var(--desk-title)/1.4 var(--ink-serif)}
.works-head>.works-search{width:clamp(200px,21vw,320px)}
.works-head .primary,.blank .primary,.work-resume .primary{min-height:38px;padding-inline:18px;font-size:var(--desk-size)}
.ink-works :is(.works-search,.chapter-search){
  display:flex;align-items:center;gap:8px;min-width:0;height:max(38px,2.5em);padding-inline:11px 4px;flex:none;
  background:var(--ui-surface);color:var(--ui-muted);border-radius:var(--radius-control);border:1px solid var(--ui-line)
}
.ink-works :is(.works-search,.chapter-search):focus-within{background:var(--ui-control);border-color:var(--ui-accent)}
.ink-works :is(.works-search,.chapter-search) input[type=search]{
  flex:1;min-width:0;height:100%;background:transparent;font-size:var(--desk-size);color:var(--ui-ink);padding:0;border:0;box-shadow:none
}
.ink-works input::-webkit-search-cancel-button{display:none}
.ink-works .compact{padding:3px;width:29px;min-height:29px;flex:none}
.works-head .primary{height:max(38px,2.5em)}
.works-list :is(h3 button,.work-continue):focus-visible,.works-index .list-row:focus-visible{outline:2px solid var(--ui-focus)}
.ink-works .blank>svg{color:var(--folio-rust);stroke-width:1.4}
.ink-works .blank h2{font:600 var(--desk-title)/1.5 var(--ink-serif)}
.ink-library{
  display:grid;grid-template-columns:minmax(300px,33%) minmax(0,1fr);min-height:0;flex:1
}
.ink-library small{font-variant-numeric:tabular-nums}
.works-register,.ink-library aside{min-height:0;display:flex;flex-direction:column;min-width:0}
.works-register{padding:clamp(22px,3.7vh,36px) 0 0;border-right:1px solid var(--ui-line)}
.works-register>header,.work-resume,.works-contents{display:flex;align-items:center;gap:12px;min-width:0}
.works-register>header{padding:0 var(--works-inset) 16px;justify-content:space-between}
.works-register h2,.works-contents h3{font:650 var(--desk-subtitle)/1.5 var(--ink-serif)}
.works-list,.works-index,.works-goal{overflow:auto;min-height:0;overscroll-behavior:contain}
.works-list{padding:0 clamp(14px,1.7vw,32px)}
.works-list article{
  display:flex;align-items:center;gap:16px;padding:19px 12px 19px clamp(14px,1.5vw,28px);
  cursor:pointer;border-bottom:1px solid var(--work-rule);transition:background var(--folio-tap)
}
.works-list article:hover{background:var(--ui-surface)}
.works-list article.chosen{background:var(--folio-paper)}
.work-spine{
  position:relative;flex:none;width:12px;height:58px;border-radius:2px 1px 1px 2px;background:var(--spine);
  box-shadow:inset 2px 0 1px #0002,inset -1px 0 1px #ffffff30,1px 1px 2px #2026201a
}
.work-spine::after{content:"";position:absolute;inset:7px 0;border-block:1px solid #f3d8acaa}
.works-list .work-continue{color:var(--ui-muted);width:34px;height:36px}
.works-list article:hover .work-continue,.works-list article.chosen .work-continue{color:var(--ui-accent)}
.work-info{min-width:0;flex:1}
.work-info h3 .plain{
  display:block;max-width:100%;padding:0;overflow:hidden;text-overflow:ellipsis;background:none;
  color:var(--ui-ink);font:600 var(--desk-book)/1.55 var(--ink-serif);text-align:left
}
.work-info h3 .plain:hover,.chosen .work-info h3 .plain{color:var(--ui-accent)}
.work-info small{display:flex;align-items:center;gap:10px;white-space:nowrap;margin-top:6px}
.work-info time{min-width:0;overflow:hidden;text-overflow:ellipsis}
.work-info time+span{border-left:1px solid var(--ui-line);padding-left:10px}
.ink-library aside{padding:clamp(28px,5vh,56px) var(--works-inset) 16px clamp(28px,4.1vw,80px)}
.work-focus{display:flex;gap:clamp(24px,3vw,64px);align-items:flex-start;min-width:0}
.work-focus .ink-book-cover{width:clamp(78px,12vh,120px);flex:none;box-shadow:1px 2px 3px #17261d20,3px 8px 16px #17261d14}
.work-title{flex:1;min-width:0}
.work-focus h2{
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;
  font:650 var(--desk-title)/1.4 var(--ink-serif);overflow-wrap:anywhere;user-select:text
}
.work-focus .works-goal{
  white-space:pre-wrap;overflow-wrap:anywhere;user-select:text;max-height:5.7em;margin-top:14px;padding-right:6px;
  color:var(--ui-muted);font:var(--desk-book)/1.9 var(--ink-serif)
}
.works-goal:focus-visible{outline:1px solid var(--ui-accent);outline-offset:3px}
.work-resume{margin:clamp(16px,3vh,36px) 0 0;padding-bottom:clamp(18px,3.2vh,40px);border-bottom:1px solid var(--ui-line)}
.work-resume>div{flex:1;min-width:0}
.work-resume strong{display:block;font:600 var(--desk-book)/1.5 var(--ink-serif);margin-top:3px}
.work-resume .primary{min-height:43px;padding-inline:22px}
.works-contents{padding:clamp(16px,3vh,32px) 0 13px;flex:none}
.works-contents small{flex:1;white-space:nowrap}
.works-contents .chapter-search{width:clamp(148px,16vw,235px);background:transparent}
.works-index{border-top:1px solid var(--work-rule)}
.works-index .list-row{padding:14px 10px;font-size:var(--desk-size);border-bottom:1px solid var(--work-rule);font-weight:400}
.works-index .list-row:focus-visible{outline-offset:-2px}
.works-index .list-row[aria-current=true]{font-weight:600;color:var(--ui-accent);background:var(--folio-paper)}
.work-current{width:7px;height:7px;flex:none;background:var(--folio-rust);border-radius:50%}
.works-index .list-row small{flex:none;font-weight:400;white-space:nowrap}
.works-index .work-number{min-width:2em;text-align:center}
.works-index p,.ink-library .work-unstarted{display:flex;gap:8px;align-items:center;color:var(--ui-muted);padding:16px 0}
@container works (max-width:980px){
  .works-head{gap:12px}
  .ink-library{grid-template-columns:minmax(255px,35%) minmax(0,1fr)}
  .works-list{padding:0 10px}
  .works-list article{gap:11px;padding:14px 6px 14px 12px}
  .work-spine{height:51px;width:10px}
  .work-info small{gap:6px;font-size:var(--desk-small)}
  .work-info time>span{display:none}
  .work-info time+span{padding-left:6px}
  .work-focus{gap:16px}
  .work-focus .ink-book-cover{width:73px}
  .work-focus .works-goal{font-size:var(--desk-size);margin-top:9px;max-height:3.8em}
  .work-resume .primary{padding:7px 12px;min-height:38px}
  .works-index .list-row{padding:10px 6px;gap:8px}
  .works-contents{gap:8px}
}
@media(max-height:640px){
  .works-head{padding-block:7px}
  .ink-library aside{padding-top:18px}
  .work-focus .ink-book-cover{width:60px}
  .work-focus .works-goal{max-height:3.8em;margin-top:6px}
  .work-resume{margin-top:10px;padding-bottom:13px}
  .works-contents{padding:10px 0}
}
@container works (max-width:660px){
  .works-head{flex-wrap:wrap;gap:8px;min-height:max-content}
  .works-head>.works-search{width:100%;order:1}
  .ink-library{grid-template-columns:minmax(0,1fr);grid-auto-rows:max-content;overflow:auto}
  .works-register{border-right:0}
  .works-list{max-height:30vh}
  .works-list article{padding:9px 14px}
  .works-index{max-height:42vh}
}
@container works (max-width:420px){
  .works-contents{gap:7px;flex-wrap:wrap}
  .works-contents .chapter-search{width:100%}
}
</style>
