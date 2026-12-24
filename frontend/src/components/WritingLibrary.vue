<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowRight,Bookmark,PenLine,Plus,Search,X} from 'lucide-vue-next'
import {normalize} from '../book_shelf'
import {resumeChapter,writingLocations,type ProjectSummary} from '../writing'

const props=defineProps<{projects:ProjectSummary[];generation:string}>()
const emit=defineEmits<{create:[];open:[id:string,chapter?:string]}>()
const query=defineModel<string>('query',{required:true})
const projectId=defineModel<string>('projectId',{required:true})
const search=ref<HTMLInputElement>(),list=ref<HTMLElement>(),contents=ref<HTMLElement>()
const chapterQuery=ref(''),chapterSearch=ref<HTMLInputElement>()
const locations=writingLocations(props.generation)
const totals=computed(()=>props.projects.map(work=>{
  const chapter=resumeChapter(work,locations)
  const words=work.chapters?.reduce((n,c)=>n+c.words,0)||0
  const date=new Date(work.updated_at)
  const updated=Number.isFinite(date.getTime())?date.toLocaleDateString('zh-CN',{
    year:date.getFullYear()===new Date().getFullYear()?undefined:'numeric',month:'long',day:'numeric'
  }):''
  return {work,chapter,words,updated}
}))
const results=computed(()=>{
  const term=normalize(query.value)
  return term?totals.value.filter(item=>normalize(item.work.title).includes(term)):totals.value
})
const selected=computed(()=>{
  const id=projectId.value||locations[0]?.project
  return results.value.find(item=>item.work.id===id)||results.value[0]
})
const chapters=computed(()=>{
  const term=normalize(chapterQuery.value)
  return selected.value?.work.chapters?.filter(c=>!term||normalize(c.title).includes(term))||[]
})
function reveal(){
  void nextTick(()=>{
    list.value?.querySelector('.chosen')?.scrollIntoView({block:'nearest'})
    const current=contents.value?.querySelector('[aria-current=true]')
    if(current)current.scrollIntoView({block:'nearest'})
    else contents.value?.scrollTo(0,0)
  })
}
watch(()=>selected.value?.work.id,()=>{chapterQuery.value='';reveal()})
watch(chapterQuery,()=>{if(chapterQuery.value)contents.value?.scrollTo(0,0);else reveal()})
function shortcut(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||document.querySelector('dialog[open],[aria-modal=true]'))return
  if(e.ctrlKey&&e.key.toLowerCase()==='f'&&search.value){
    e.preventDefault();search.value.focus();search.value.select()
  }else if(e.key==='Escape'){
    if(e.target===search.value)query.value=''
    else if(e.target===chapterSearch.value)chapterQuery.value=''
  }
}
onMounted(()=>{
  if(query.value&&projectId.value&&!results.value.some(item=>item.work.id===projectId.value))query.value=''
  reveal()
  window.addEventListener('keydown',shortcut)
})
onUnmounted(()=>window.removeEventListener('keydown',shortcut))
</script>

<template>
  <main class="ui panel ink-works">
    <header class="works-head">
      <h1>我的作品</h1>
      <small role="status">{{query.trim()?'找到 '+results.length:'共 '+projects.length}} 部</small>
      <div v-if="projects.length" class="works-search">
        <Search/>
        <input ref="search" v-model="query" type="search" aria-label="搜索作品" placeholder="搜索作品名" title="搜索作品名  Ctrl + F">
        <button v-if="query" class="compact" aria-label="清空作品搜索" @click="query='';search?.focus()"><X/></button>
      </div>
      <button class="primary" @click="emit('create')"><Plus/>新建作品</button>
    </header>
    <div v-if="!projects.length" class="blank"><PenLine/><h2>还没有作品</h2><p>先取一个书名。正文、大纲和人物设定都可以稍后再写。</p></div>
    <div v-else-if="!selected" class="blank">
      <Search/><h2>没有找到这部作品</h2>
      <button @click="query='';search?.focus()">查看全部作品</button>
    </div>
    <div v-else class="ink-library">
      <section ref="list" class="works-list" aria-label="作品列表">
        <article v-for="{work,chapter,words,updated} in results" :key="work.id"
          :class="{chosen:selected.work.id===work.id}" @click="projectId=work.id">
          <div class="work-info">
            <h3><button class="plain" :aria-pressed="selected.work.id===work.id" :title="work.title" @click="projectId=work.id">{{work.title}}</button></h3>
            <small>{{work.chapter_count}} 章 · {{words.toLocaleString()}} 字<span v-if="updated"> · {{updated}}修改</span></small>
            <p :title="chapter?.title||work.goal"><template v-if="chapter"><span>续写</span>{{chapter.title}}</template><template v-else>{{work.goal||'尚未建立章节'}}</template></p>
          </div>
          <button :class="selected.work.id===work.id?'primary':'link'" :title="chapter?.title||work.title" @click.stop="emit('open',work.id)">
            {{chapter?'继续写作':'开始写作'}}<ArrowRight/>
          </button>
        </article>
      </section>
      <aside aria-label="作品目录">
        <h3><Bookmark/>章节目录
          <small class="clip work-context" :title="selected.work.title">{{selected.work.title}}</small>
          <small>{{selected.work.chapter_count}} 章</small>
        </h3>
        <div v-if="selected.work.chapter_count>6" class="works-search">
          <Search/><input ref="chapterSearch" v-model="chapterQuery" type="search" aria-label="查找章节" placeholder="查找章节">
          <button v-if="chapterQuery" class="compact" aria-label="清空章节搜索" @click="chapterQuery='';chapterSearch?.focus()"><X/></button>
        </div>
        <section v-if="selected.work.chapter_count" ref="contents" class="works-index" aria-label="正文章节">
          <button v-for="c in chapters" :key="c.id" class="list-row" :title="c.title"
            :aria-current="selected.chapter?.id===c.id" @click="emit('open',selected.work.id,c.id)">
            <span class="clip grow">{{c.title}}</span><PenLine v-if="selected.chapter?.id===c.id" aria-label="续写位置"/>
            <small>{{c.words.toLocaleString()}} 字</small>
          </button>
          <p v-if="!chapters.length">没有匹配的章节</p>
        </section>
        <button v-else class="link" @click="emit('open',selected.work.id)">开始第一章<ArrowRight/></button>
        <div class="works-goal">
          <h3>{{selected.work.goal?'创作想法':'作品设定'}}</h3>
          <p class="explanation">{{selected.work.goal||selected.work.setting||'尚未填写作品设定。'}}</p>
        </div>
      </aside>
    </div>
  </main>
</template>

<style scoped>
.ink-window .ui.ink-works{
  display:flex;flex-direction:column;overflow:hidden;container:works / inline-size;
  padding:clamp(22px,3.8vh,44px) clamp(24px,3.7vw,68px)
}
.works-head,.ink-library{width:100%;max-width:1320px;margin-inline:auto}
.works-head{display:flex;align-items:center;gap:12px;padding-bottom:20px;border-bottom:1px solid var(--ui-line)}
.works-head small{flex:1;white-space:nowrap}
.works-head>.works-search{width:clamp(165px,24vw,310px)}
.works-search{display:flex;align-items:center;gap:8px;min-width:0;padding:0 10px;height:36px;color:var(--ui-muted);border:1px solid var(--ui-line);border-radius:7px;background:var(--ui-surface);flex:none}
.works-search:focus-within{background:var(--ui-control);border-color:var(--ui-accent)}
.works-search input{flex:1;min-width:0;background:transparent!important;font-size:14px;outline:0!important;box-shadow:none!important;color:var(--ui-ink);border:0!important;padding:0!important}
.works-search input::-webkit-search-cancel-button{display:none}
.works-search .compact{padding:3px}
.ink-works :is(button,div,h3)>svg{width:16px;height:16px;flex:none}
.ink-works .blank>svg{width:32px;height:32px;color:var(--ui-muted);stroke-width:1.5}
.ink-library{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(252px,1fr);gap:clamp(20px,3vw,44px);padding-top:24px;min-height:0;flex:1}
.works-list,.works-index,.works-goal{overflow:auto;min-height:0;overscroll-behavior:contain}
.works-list{padding-right:5px}
.works-list article{display:flex;align-items:center;gap:12px;padding:17px 20px;border-radius:8px;cursor:pointer}
.works-list article+article{margin-top:6px}
.works-list article:hover{background:var(--ui-surface)}
.works-list article.chosen{background:var(--chosen)}
.works-list article.chosen h3{color:var(--ui-accent)}
.works-list article:focus-within{outline:1px solid var(--ui-line);outline-offset:-1px}
.works-list article>button{padding:7px 10px;font-size:14px}
.works-list article .link{color:var(--ui-accent)}
.work-info{min-width:0;flex:1;line-height:1.6}
.work-info h3 .plain{display:block;max-width:100%;white-space:nowrap;padding:0;text-align:left;overflow:hidden;text-overflow:ellipsis;font-weight:600;background:transparent}
.work-info h3 .plain:hover{color:var(--ui-accent);background:transparent}
.work-info p{font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:9px}
.work-info p span{font-size:13px;color:var(--ui-muted);margin-right:8px}
.work-info small,.ink-library aside small{font-variant-numeric:tabular-nums}
.ink-library aside{min-height:0;display:flex;flex-direction:column;gap:12px;border-left:1px solid var(--ui-line);padding-left:clamp(20px,2.3vw,36px)}
.ink-library aside h3{display:flex;align-items:center;gap:7px;font-size:16px;flex:none}
.ink-library aside h3 small{flex:none;margin-left:auto;font-weight:400}
.ink-library aside h3 .work-context{flex:1;margin-left:5px;text-align:left}
.works-index{padding:1px 4px}
.works-index .list-row{padding:10px 7px;width:100%;font-size:14px}
.works-index .list-row:focus-visible{outline-offset:-2px}
.works-index .list-row[aria-current=true]{font-weight:600;color:var(--ui-accent);background:color-mix(in srgb,var(--chosen) 64%,var(--ui-page))}
.works-index .list-row small{flex:none;margin-left:auto;font-weight:400}
.works-index p{color:var(--ui-muted);padding:12px 0}
.works-goal{border-top:1px solid var(--ui-line);margin-top:7px;padding-top:17px;max-height:34%;flex:none}
.works-goal p.explanation{margin-top:9px;font-size:14px;user-select:text}
@container works (max-width:820px){
  .works-head{gap:8px;padding-bottom:15px}
  .ink-library{gap:14px;padding-top:16px;grid-template-columns:minmax(0,1.45fr) minmax(232px,1fr)}
  .ink-library aside{padding-left:14px}
  .works-list article{padding:13px 12px}
  .works-list article>button{padding:6px 8px}
  .works-goal{max-height:29%}
}
@container works (max-width:565px){
  .works-head{flex-wrap:wrap}
  .works-head>.works-search{width:100%;order:1}
  .ink-library{grid-template-columns:1fr;overflow:auto}
  .works-list{max-height:42vh}
  .ink-library aside{border:0;padding:0}
  .works-index,.works-goal{max-height:36vh}
}
</style>
