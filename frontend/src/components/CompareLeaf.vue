<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef} from 'vue'
import {Bookmark,Check,ChevronDown,ChevronLeft,ChevronRight,Maximize2,Minimize2,Search,X} from 'lucide-vue-next'
import {api} from '../api'
import {alignImage,bookmarkAt,visibleImage} from '../epub_bookmarks'
import type {Book,BookDetail,BookMark,ChapterContent,ImageAnchor} from '../book_types'
import type {ReaderPosition,ReaderSelection} from '../pdf_reader'
import PdfReader from './PdfReader.vue'

const props=defineProps<{book:Book;generation:string;expanded:boolean}>()
const emit=defineEmits<{choose:[];enlarge:[];move:[value:number]}>()
const root=ref<HTMLElement>(),viewport=ref<HTMLElement>(),article=ref<HTMLElement>(),field=ref<HTMLInputElement>()
const base='/books/'+encodeURIComponent(props.book.id)
const isPdf=props.book.format==='pdf'
const pdf=shallowRef<InstanceType<typeof PdfReader>>(),pdfState=shallowRef<ReaderPosition>()
const detail=shallowRef<BookDetail>(),chapter=ref(0),content=shallowRef<ChapterContent>(),total=ref(props.book.chapter_count)
const quote=ref(''),message=ref(''),busy=ref(true),saving=ref(false),readable=ref(false)
const panel=ref<''|'find'|'directory'|'marks'>(''),limit=ref(80),query=ref(''),searched=ref(''),finding=ref(false)
const hits=shallowRef<{chapter:number;offset:number;quote:string}[]>([]),marks=shallowRef<BookMark[]>([])
const heading=computed(()=>isPdf?'第 '+(chapter.value+1)+' 页':content.value?.title||detail.value?.chapters[chapter.value]?.title||'')
const print=computed(()=>{
 const html=content.value?.html||''
 return props.book.format==='txt'?html.replace(/<p>([ \t\u3000\u00a0]+)/g,(_,s:string)=>'<p><span hidden aria-hidden="true">'+s+'</span>'):html
})
const fraction=ref(0),percent=computed(()=>Math.min(100,Math.round((chapter.value+(isPdf?1:fraction.value))*100/Math.max(total.value,1))))
let pageJob:AbortController|undefined,searchJob:AbortController|undefined,disposed=false,silent=-1
const loadJob=new AbortController()
function offsetAtTop(){
 const el=viewport.value,target=article.value
 if(!el||!target||!el.scrollTop)return 0
 const rect=el.getBoundingClientRect()
 // 浏览器的文本节点与后端所用偏移均按 UTF-16 计数。隐藏的原文换行也应当计入。
 const point=document.caretRangeFromPoint(target.getBoundingClientRect().left+2,rect.top+6)
 if(!point||!target.contains(point.startContainer))return Math.round(fraction.value*(content.value?.text.length||0))
 const range=document.createRange()
 range.selectNodeContents(target)
 range.setEnd(point.startContainer,point.startOffset)
 return range.toString().length
}
function reveal(offset:number){
 const el=viewport.value,target=article.value
 if(!el||!target)return
 el.scrollTop=0
 if(offset<=0)return
 const iterator=document.createTreeWalker(target,NodeFilter.SHOW_TEXT)
 let node:Node|null
 while((node=iterator.nextNode())){
  const len=node.textContent?.length||0
  if(offset<len&&!node.parentElement?.closest('[hidden]')){
   const range=document.createRange()
   range.setStart(node,offset);range.setEnd(node,Math.min(len,offset+1))
   const r=range.getBoundingClientRect()
   if(r.height){el.scrollTop=r.top-el.getBoundingClientRect().top-4;break}
  }
  offset=Math.max(0,offset-len)
 }
}
function scroll(){
 const el=viewport.value
 if(!el)return
 const size=el.scrollHeight-el.clientHeight
 fraction.value=size>1?Math.min(1,el.scrollTop/size):0
 if(Math.abs(el.scrollTop-silent)>1&&size>1)emit('move',fraction.value)
 silent=-1
}
function syncTo(ratio:number){
 const el=viewport.value
 if(!el||busy.value)return
 silent=ratio*(el.scrollHeight-el.clientHeight);el.scrollTop=silent
}
const picturesOnly=computed(()=>props.book.format==='epub'&&!content.value?.text.trim()&&print.value.includes('<img'))
function imagePosition(){
 const el=viewport.value,target=article.value
 if(el&&target&&picturesOnly.value)return visibleImage(target,el.getBoundingClientRect(),fraction.value)
}
async function go(index:number,offset=0,image?:ImageAnchor,scroll=0){
 if(!detail.value||index<0||index>=total.value||saving.value)return
 panel.value='';message.value=''
 if(isPdf){await pdf.value?.goTo(index+1);return}
 pageJob?.abort()
 const task=pageJob=new AbortController()
 busy.value=true
 try{
  const data=await api<ChapterContent>(base+'/chapters/'+index,undefined,task.signal)
  if(disposed||task.signal.aborted)return
  chapter.value=index;content.value=data;fraction.value=0
  await nextTick()
  if(task.signal.aborted)return
  if(picturesOnly.value&&article.value&&viewport.value){
   const target=article.value,el=viewport.value
   readable.value=false
   const pictures=Array.from(target.querySelectorAll('img'))
   // 插图尺寸稳定后再定位，防止前面的图加载时把目标向下挤开。
   for(const img of pictures)img.loading='eager'
   await Promise.all(pictures.map(img=>img.complete?undefined:new Promise<void>(done=>{
    const finish=()=>{img.removeEventListener('load',finish);img.removeEventListener('error',finish);task.signal.removeEventListener('abort',finish);done()}
    img.addEventListener('load',finish);img.addEventListener('error',finish);task.signal.addEventListener('abort',finish)
   })))
   if(task.signal.aborted||disposed)return
   if(!image||alignImage(target,el,el.getBoundingClientRect(),false,image)!=='aligned'){
    el.scrollTop=(image?.scroll??scroll)*(el.scrollHeight-el.clientHeight)
    if(image)message.value='原插图暂时无法显示，已按章内比例定位。'
   }
   readable.value=pictures.some(img=>!!img.naturalWidth)
   if(!readable.value)message.value='本章插图未能载入，无法添加书签。'
  }else{
   reveal(offset)
   readable.value=true
  }
 }catch{if(!task.signal.aborted)message.value='没有读到这一章，请在目录中重试或选择其他章节。'}
 finally{if(!task.signal.aborted)busy.value=false}
}
async function load(){
 try{
  const book=await api<BookDetail>(base,undefined,loadJob.signal)
  if(disposed)return
  if(book.removed||book.id!==props.book.id||book.sha256!==props.book.sha256)throw Error()
  detail.value=book;marks.value=book.bookmarks;total.value=book.chapter_count
  chapter.value=Math.max(0,Math.min(total.value-1,(isPdf?(book.state.page||1)-1:book.state.chapter)||0))
  if(isPdf){pdfState.value={...book.state,page:chapter.value+1};busy.value=false}
  else await go(chapter.value,book.state.offset,undefined,book.state.scroll)
 }catch{if(!disposed){busy.value=false;message.value='书籍或原件已变化，请关闭对照并重新打开。'}}
}
function toggle(key:'find'|'directory'|'marks'){
 limit.value=80;panel.value=panel.value===key?'':key
 if(panel.value==='find')void nextTick(()=>field.value?.focus())
}
function find(){
 if(isPdf)root.value?.querySelector<HTMLButtonElement>('.pdf-search-toggle')?.click()
 else{panel.value='';toggle('find')}
}
async function search(){
 const q=query.value.trim()
 if(!q||isPdf)return
 searchJob?.abort()
 const task=searchJob=new AbortController()
 finding.value=true;hits.value=[];searched.value='';message.value=''
 try{
  const data=await api<{items:typeof hits.value;partial?:boolean}>(base+'/search?q='+encodeURIComponent(q),undefined,task.signal)
  if(task.signal.aborted)return
  hits.value=data.items;searched.value=q
  if(data.partial)message.value='有章节未能解析，仅显示可读取内容。'
 }catch{if(!task.signal.aborted)message.value='查找未完成，请重试。'}
 finally{if(!task.signal.aborted)finding.value=false}
}
async function mark(){
 if(busy.value||saving.value||!readable.value)return
 const index=isPdf?(pdf.value?.position().page||chapter.value+1)-1:chapter.value
 const image=imagePosition()
 if(picturesOnly.value&&!image){message.value='请滚动到可见的插图后再添加书签。';return}
 const offset=isPdf||image?0:offsetAtTop()
 if(marks.value.some(m=>bookmarkAt(m,index,offset,image))){toggle('marks');return}
 saving.value=true
 try{
  const saved=await api<BookMark>(base+'/bookmarks',{generation:props.generation,chapter:index,offset,image_anchor:image,title:heading.value.slice(0,180)||'对照书签'})
  marks.value=[saved,...marks.value];panel.value='marks';message.value='书签已保存'
 }catch{message.value='未能保存书签。请检查书籍和书库是否仍可用。'}
 finally{saving.value=false}
}
function selected(){
 const selection=window.getSelection()
 if(!selection||selection.isCollapsed||!article.value?.contains(selection.anchorNode)||!article.value.contains(selection.focusNode))return
 quote.value=selection.toString().trim().slice(0,1000)
}
function pdfSelect(value:ReaderSelection|null){if(value?.quote)quote.value=value.quote.slice(0,1000)}
function textClick(e:MouseEvent){if((e.target as HTMLElement).closest('a'))e.preventDefault()}
function keys(e:KeyboardEvent){
 if(e.isComposing)return
 if(e.ctrlKey&&e.key.toLowerCase()==='f'){e.preventDefault();find()}
 if(e.key==='Escape'&&panel.value){e.preventDefault();panel.value=''}
}
onMounted(load)
onBeforeUnmount(()=>{disposed=true;loadJob.abort();pageJob?.abort();searchJob?.abort()})
defineExpose({saving,syncTo})
</script>
<template>
 <div ref="root" class="pair-leaf" @keydown="keys">
  <header>
   <button class="leaf-name" aria-label="更换书籍" :disabled="saving" @click="emit('choose')" :title="book.title+' · 点击换书'"><span>《{{book.title}}》{{book.author}}</span><ChevronDown/></button>
   <button class="leaf-heading" v-if="!isPdf" aria-label="本书目录" @click="toggle('directory')" :title="heading">{{heading}}</button>
   <div class="leaf-tools">
    <button v-if="!isPdf" aria-label="查找本书" title="查找本书（Ctrl + F）" @click="toggle('find')"><Search/></button>
    <button aria-label="查看书签" title="查看书签" @click="toggle('marks')"><Bookmark/></button>
    <button :aria-label="expanded?'恢复双栏':'单侧放大'" :title="expanded?'恢复双栏':'单侧放大'" @click="emit('enlarge')"><component :is="expanded?Minimize2:Maximize2"/></button>
   </div>
  </header>
  <div v-if="message" role="status" class="leaf-message">{{message}}<button aria-label="关闭提示" @click="message=''"><X/></button></div>
  <div v-if="!isPdf" ref="viewport" tabindex="0" class="leaf-flow" @scroll.passive="scroll" @mouseup="selected" @keyup.shift="selected">
   <article ref="article" v-html="print" @click="textClick"/>
   <p v-if="!busy&&!print">{{heading||'本章没有可显示的正文。'}}</p>
  </div>
  <div v-else class="pair-pdf">
   <PdfReader v-if="pdfState" ref="pdf" :url="'/api'+base+'/file'" :title="book.title" :initial-state="pdfState"
    @state="chapter=$event.page-1" @selection="pdfSelect" @ready="total=$event" @readable="readable=$event"/>
  </div>
  <small v-if="busy" role="status" class="leaf-busy">正在排版…</small>
  <aside v-if="panel" class="leaf-panel">
   <header>
    <strong>{{panel==='directory'?'目录':panel==='marks'?'本书书签':'查找本书'}}</strong>
    <button aria-label="收起面板" @click="panel='';message=''"><X/></button>
   </header>
   <template v-if="panel==='find'">
    <form @submit.prevent="search">
     <input ref="field" type="search" maxlength="500" v-model="query" aria-label="查找正文" placeholder="输入关键词后回车">
     <button :disabled="!query.trim()||finding">查找</button>
    </form>
    <small>{{finding?'正在查找…':searched?('“'+searched+'” · '+hits.length+' 处'+(hits.length===100?'，仅显示前 100 处':'')):''}}</small>
    <button class="pair-hit" v-for="(hit,i) in hits" :key="i" @click="go(hit.chapter,hit.offset)">{{hit.quote}}</button>
   </template>
   <template v-else-if="panel==='directory'">
    <button v-for="item in detail?.chapters.slice(0,limit)" :key="item.index" :disabled="!!item.error" :aria-current="item.index===chapter" @click="go(item.index)">{{item.title}}</button>
    <button v-if="(detail?.chapters.length||0)>limit" @click="limit+=80">更多章节</button>
   </template>
   <template v-else>
    <button class="mark-pair" :disabled="saving||busy||!readable" @click="mark"><Check/>{{saving?'保存中…':'添加当前位置'}}</button>
    <button class="pair-item" v-for="item in marks.slice(0,limit)" :key="item.id" @click="go(item.chapter,item.offset,item.image_anchor)">{{item.title||'书签'}} · 第 {{item.chapter+1}} {{isPdf?'页':'章'}}{{item.image_anchor?' · 图 '+(item.image_anchor.index+1):''}}</button>
    <button v-if="marks.length>limit" @click="limit+=80">更多书签</button>
   </template>
  </aside>
  <blockquote v-if="quote"><span>{{quote}}</span><button aria-label="取消选段" @click="quote=''"><X/></button></blockquote>
  <footer v-if="!isPdf">
   <button :disabled="!chapter||busy||saving" @click="go(chapter-1)"><ChevronLeft/>上一章</button>
   <button title="添加此处书签" aria-label="添加对照书签" :disabled="busy||saving||!readable" @click="mark">{{percent}}%</button>
   <button :disabled="chapter+1>=total||busy||saving" @click="go(chapter+1)">下一章<ChevronRight/></button>
  </footer>
 </div>
</template>
