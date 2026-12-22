<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ChevronRight,GalleryVerticalEnd,PenLine} from 'lucide-vue-next'
import {api} from '../api'
import type {Book,ChapterContent} from '../book_types'
import {progressText,recentTime} from '../book_shelf'
import {pageLabel,type Comic} from '../comic_pages'
import type {ProjectSummary} from '../writing'
import Cover from './Cover.vue'

const props=defineProps<{books:Book[];comics:Comic[];projects:ProjectSummary[]}>()
const emit=defineEmits<{open:[tab:'shelf'|'comics'|'writing',id?:string]}>()
const started=(b:Book)=>!!recentTime(b)||b.progress>0
const label=(b:Book)=>b.status==='read'?'已读完':b.progress>0?'已读 '+progressText(b.progress):started(b)?'已开始':'未读'
function shortDate(stamp:string){
  const date=new Date(stamp)
  if(!Number.isFinite(date.getTime()))return ''
  return date.toLocaleDateString('zh-CN',{
    year:date.getFullYear()===new Date().getFullYear()?undefined:'numeric',month:'long',day:'numeric'
  })
}
// 阅读记录优先于新导入的内容。书籍与漫画都未打开过时，展示刚入库的那一本。
const comic=computed(()=>{
  const b=props.books[0],c=props.comics[0]
  if(!b||!c)return c
  if(c.last_read)return c.last_read>recentTime(b)?c:undefined
  if(!started(b)&&c.created_at>b.created_at)return c
})
const book=computed(()=>comic.value?undefined:props.books[0])
const project=computed(()=>book.value||comic.value?undefined:props.projects[0])
const moreBooks=computed(()=>props.books.slice(book.value?1:0,book.value?6:5))
const moreComics=computed(()=>props.comics.slice(comic.value?1:0,comic.value?4:3))
const moreWorks=computed(()=>props.projects.slice(project.value?1:0,project.value?4:3))
const when=computed(()=>book.value?recentTime(book.value):comic.value?.last_read||project.value?.updated_at)
const heading=computed(()=>{
  if(book.value)return started(book.value)?'接着读':'书架新书'
  if(comic.value)return comic.value.last_read?'接着看':'新入库的漫画'
  return '最近写作'
})
const place=computed(()=>{
  const b=book.value
  if(!b)return ''
  if(b.format==='pdf')return 'PDF · 第 '+(b.state.page||1)+' 页'
  if(b.current_missing)return '历史章节 · 原站已移除'
  if(b.chapter_count>1)return '第 '+(b.state.chapter+1)+' / '+b.chapter_count+' 章'
  return b.format.toUpperCase()
})
const failed=ref(new Set<string>())
const chapter=ref(''),excerpt=ref('')
watch(book,async(b,_,onCleanup)=>{
  chapter.value='';excerpt.value=''
  if(!b||b.format==='pdf')return
  if(b.source_id){chapter.value=b.current_title||'';excerpt.value=b.description||b.source_note||'';return}
  let current=true
  onCleanup(()=>{current=false})
  const text=await api<ChapterContent>('/books/'+encodeURIComponent(b.id)+'/chapters/'+b.state.chapter).catch(()=>null)
  if(!current||!text)return
  chapter.value=text.title
  const index=Math.max(0,b.state.offset)
  const first=text.text.slice(index,index+250).trim()||text.text.slice(0,250)
  const lines=first.split('\n').map(x=>x.trim()).filter(x=>x&&x!==text.title).join('　')
  const preview=Array.from(lines).slice(0,132).join('')
  excerpt.value=preview===lines?preview:preview.replace(/([。！？.!?][”」]?)[^。！？.!?]{1,40}$/u,'$1')
  if(excerpt.value===preview&&preview!==lines&&!/[。！？.!?][”」]?$/u.test(preview))excerpt.value+='…'
},{immediate:true})
const comicPlace=(c:Comic)=>[c.current_title,pageLabel(c)].filter(Boolean).join(' · ')||'共 '+c.count+' 话'
const cover=(c:Comic)=>'/api/comics/cover/'+encodeURIComponent(c.id)
</script>

<template>
  <div class="ink-home-body">
    <header class="ink-recency">
      <h1>{{heading}}</h1>
      <time v-if="when" :datetime="when">{{shortDate(when)}}</time>
    </header>
    <article v-if="book" class="ink-lead">
      <button class="cover-btn" :aria-label="book.title" @click="emit('open','shelf',book.id)"><Cover :key="book.id" :book="book"/></button>
      <div>
        <header>
          <h2 :title="book.title">{{book.title}}</h2>
          <div v-if="book.author||book.format!=='pdf'" class="ink-byline">
            <span class="clip">{{book.source_name||'本地图书'}}</span>
            <span v-if="book.author" class="clip" :title="book.author">{{book.author}}</span>
            <span v-if="chapter" class="clip" :title="chapter">{{chapter}}</span>
          </div>
        </header>
        <p v-if="book.format!=='pdf'" class="ink-sample">{{excerpt}}</p>
        <footer>
          <button class="primary" @click="emit('open','shelf',book.id)">{{started(book)?'继续阅读':'开始阅读'}}</button>
          <small>{{place}}</small><small>{{label(book)}}</small>
        </footer>
      </div>
    </article>
    <article v-else-if="comic" class="ink-lead">
      <button class="cover-btn" :aria-label="comic.title" @click="emit('open','comics',comic.id)">
        <span class="ink-comic-cover">
          <img v-if="!failed.has(comic.id)" :key="comic.id" :src="cover(comic)" alt="" @error="failed.add(comic.id)">
          <GalleryVerticalEnd v-else/>
        </span>
      </button>
      <div>
        <header>
          <h2 :title="comic.title">{{comic.title}}</h2>
          <div class="ink-byline"><span v-if="comic.author" class="clip" :title="comic.author">{{comic.author}}</span><span>漫画</span></div>
        </header>
        <p v-if="comic.current_title" :title="comic.current_title">{{comic.current_title}}</p>
        <footer>
          <button class="primary" @click="emit('open','comics',comic.id)">{{comic.last_read?'继续看漫画':'打开漫画'}}</button>
          <small v-if="pageLabel(comic)">{{pageLabel(comic)}}</small>
          <small>{{comic.last_read?'已读 '+comic.read_count+' / '+comic.count+' 话':'共 '+comic.count+' 话'}}</small>
        </footer>
      </div>
    </article>
    <article v-else-if="project" class="ink-lead">
      <div>
        <h2 :title="project.title">{{project.title}}</h2>
        <p v-if="project.goal">{{project.goal}}</p>
        <footer>
          <button class="primary" @click="emit('open','writing',project.id)">继续写作</button>
          <small>{{project.chapter_count?'共 '+project.chapter_count+' 章':'尚无章节'}}</small>
        </footer>
      </div>
    </article>
    <div v-if="moreBooks.length||moreComics.length||moreWorks.length" class="ink-recent" :class="{'has-books':moreBooks.length}">
      <section v-if="moreBooks.length">
        <h3><button class="ink-section-link" @click="emit('open','shelf')">{{moreBooks.every(started)?'最近读过':'我的书架'}}<ChevronRight/></button></h3>
        <div class="ink-row-books">
          <button v-for="b in moreBooks" :key="b.id" :title="b.title" class="cover-btn" @click="emit('open','shelf',b.id)">
            <Cover :book="b"/><strong>{{b.title}}</strong>
            <small class="reading-label">
              <span class="clip" :title="b.source_name||'本地图书'">{{b.source_name||'本地图书'}}</span>
              <span>{{label(b)}}</span>
            </small>
          </button>
        </div>
      </section>
      <aside v-if="moreComics.length||moreWorks.length">
        <section v-if="moreComics.length">
          <h3><button class="ink-section-link" @click="emit('open','comics')">{{moreComics.every(c=>c.last_read)?'最近看的漫画':'漫画书架'}}<ChevronRight/></button></h3>
          <button v-for="c in moreComics" :key="c.id" class="ink-return" @click="emit('open','comics',c.id)">
            <span class="ink-comic-cover"><img v-if="!failed.has(c.id)" :src="cover(c)" alt="" @error="failed.add(c.id)"><GalleryVerticalEnd v-else/></span>
            <span class="grow">
              <span class="clip" :title="c.title">{{c.title}}</span>
              <small :title="comicPlace(c)"><span class="clip">{{c.current_title||'共 '+c.count+' 话'}}</span><span v-if="pageLabel(c)">{{pageLabel(c)}}</span></small>
            </span>
          </button>
        </section>
        <section v-if="moreWorks.length">
          <h3><button class="ink-section-link" @click="emit('open','writing')">最近修改的文稿<ChevronRight/></button></h3>
          <button v-for="p in moreWorks" :key="p.id" class="ink-return" @click="emit('open','writing',p.id)">
            <PenLine/><span class="clip grow" :title="p.title">{{p.title}}</span><small>{{shortDate(p.updated_at)}}</small>
          </button>
        </section>
      </aside>
    </div>
  </div>
</template>
