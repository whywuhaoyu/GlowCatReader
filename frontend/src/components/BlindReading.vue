<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {BookOpenText,RefreshCw,X} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import type {Book,ChapterContent,ReadingTarget} from '../book_types'
import {bookProgressText,recentTime,readShelfFlags} from '../book_shelf'
import {desk,saveDesk,mayExcerpt} from '../desk'
import {saveLibraryPreference} from '../preferences_sync'
import RecentCover from './RecentCover.vue'

const props=defineProps<{books:Book[]}>()
const emit=defineEmits<{close:[];read:[id:string,target?:ReadingTarget];import:[]}>()
const sheet=ref<HTMLDialogElement>(),paper=ref<HTMLElement>()
const order=shallowRef<Book[]>([]),index=ref(0),shown=ref(false)
const current=computed(()=>order.value[index.value])
const started=computed(()=>current.value&&(!!recentTime(current.value)||current.value.progress>0))
const last=computed(()=>index.value===order.value.length-1)
const sample=ref<string[]>([]),busy=ref(false),failed=ref(false)
let request:AbortController|undefined

const chooseStart=ref(false),startButton=ref<HTMLButtonElement>(),cancelStart=ref<HTMLButtonElement>()
function confirmStart(){
  if(!started.value){read(true);return}
  chooseStart.value=true
  void nextTick(()=>cancelStart.value?.focus())
}
function keepSample(){
  chooseStart.value=false
  void nextTick(()=>startButton.value?.focus())
}
const ranges=ref(false),guessing=ref(false),guess=ref(''),answer=ref(''),laterSaved=ref(false)
const filter=ref(''),exclusions=ref<string[]>([]),categories=ref<string[]>([])
const allowed=computed(()=>props.books.filter(b=>mayExcerpt(b)&&(b.format==='txt'||b.format==='epub')&&b.chapter_count))
const groups=computed(()=>[...new Map(allowed.value.filter(b=>b.category_id).map(b=>[b.category_id!,b.category||'未命名分类'])).entries()])
const shownBooks=computed(()=>allowed.value.filter(b=>(b.title+' '+b.author).toLowerCase().includes(filter.value.trim().toLowerCase())).slice(0,100))
function adjust(){
  chooseStart.value=false
  ranges.value=true;filter.value='';exclusions.value=[...desk.value.skip];categories.value=[...desk.value.categories]
}
function apply(){
  if(!saveDesk({skip:exclusions.value,categories:categories.value}))return
  ranges.value=false
  shuffle()
}
function eligible(book:Book){
  return mayExcerpt(book)&&(book.format==='txt'||book.format==='epub')&&book.chapter_count>0&&
    !desk.value.skip.includes(book.id)&&!(book.category_id&&desk.value.categories.includes(book.category_id))
}
function checkGuess(){
  const normalize=(s:string)=>s.normalize('NFKC').replace(/[《》\s]/g,'').toLocaleLowerCase()
  if(!current.value||!normalize(guess.value))return
  answer.value=normalize(guess.value)===normalize(current.value.title)?'猜对了':'还差一点，再想想？'
}
function later(){
  const book=current.value
  if(!book||!eligible(book))return
  const flags=readShelfFlags()
  const list=flags[book.id]||[]
  if(!list.includes('later'))list.push('later')
  try{saveLibraryPreference('inkdesk.shelf.markers',{...flags,[book.id]:list});laterSaved.value=true}
  catch{answer.value='待读没有保存，请检查本机空间。'}
}
function shuffle(){
  const previous=current.value
  const list=props.books.filter(eligible)
  for(let i=list.length-1;i>0;i--){
    const j=Math.floor(Math.random()*(i+1))
    const temp=list[i];list[i]=list[j];list[j]=temp
  }
  if(list.length>1&&list[0].id===previous?.id)list.push(list.shift()!)
  order.value=list
  show(0)
}
function move(step:1|-1){
  if(step===1&&last.value&&order.value.length>1)shuffle()
  else if(order.value[index.value+step])show(index.value+step)
}
function keys(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||ranges.value||e.target instanceof HTMLInputElement)return
  if(chooseStart.value){
    if(e.key==='Escape'){e.preventDefault();keepSample()}
    return
  }
  if(e.altKey||e.ctrlKey||e.shiftKey||e.metaKey||e.repeat)return
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault()
    move(e.key==='ArrowLeft'?-1:1)
  }
}

// 只在开篇范围挑选可独立阅读的段落。偏移沿用原文的 UTF-16 位置，不用清理后的长度推算。
function opening(book:Book,chapter:ChapterContent,from=0){
  if(/版权|扉页|^目\s*录$|^封面$|后记|终章|尾声|大结局|番外|致谢|出版说明|^contents$/iu.test(chapter.title.trim()))return
  const lines:string[]=[]
  let remaining=215,start=-1,next=0
  for(const match of chapter.text.slice(from,from+8200).matchAll(/[^\r\n]+/g)){
    const line=match[0].trim()
    if(!line)continue
    if(line===chapter.title.trim()||line===book.title.trim()||line===book.author.trim()
      ||/^(?:书名|作品名称|作品名|作\s*者|译者|出版(?:社)?|版权|ISBN|著者|制作|编者)\s*[：:]/iu.test(line)
      ||/^《[^》]{1,200}》(?:\s*作\s*者\s*[:：].*)?$/u.test(line)
      ||/^(?:目\s*录|封面|扉页|版权页|第[零〇一二两三四五六七八九十百千万\d]+[章节卷回部](?:\s+[^。！？]{1,24})?)$/u.test(line)
      ||/�|[\u0000-\u0008]|[.·…]{4,}\s*\d+$|版权所有|未经许可|All rights reserved|https?:\/\//iu.test(line))continue
    const pos=from+match.index!+match[0].indexOf(line)
    if(start<0)start=pos
    if(line.length>remaining){
      if(lines.length&&remaining<72)break
      const cut=line.slice(0,remaining).replace(/[\ud800-\udbff]$/,'')
      const end=cut.search(/[。！？!?][”’」』]?[^。！？!?]{0,58}$/u)
      const portion=end>0?cut.slice(0,end+1)+(cut[end+1]?.match(/[”’」』]/u)?.[0]||''):cut
      lines.push(portion+(end<0?'…':''))
      next=pos+portion.length
      break
    }
    lines.push(line)
    next=pos+line.length
    remaining-=line.length
    if(remaining<22||lines.length===5)break
  }
  if(lines.join('').length<10)return
  return {lines,start,next}
}
const chapterIndex=ref(0),offset=ref(0),nextOffset=ref(0),noMore=ref(false)
async function show(position:number,again=false){
  chooseStart.value=false
  request?.abort()
  index.value=position
  if(!again){
    guessing.value=false;shown.value=false;sample.value=[];guess.value='';answer.value='';noMore.value=false;laterSaved.value=false
    chapterIndex.value=0;nextOffset.value=0
  }
  failed.value=false
  const book=current.value
  if(!book){busy.value=false;return}
  request=new AbortController()
  const {signal}=request
  busy.value=true
  if(paper.value)paper.value.scrollTop=0
  try{
    const count=Math.min(5,Math.max(1,Math.ceil(book.chapter_count*.3)),book.chapter_count)
    for(let i=chapterIndex.value;i<count;i++){
      try{
        const part=await api<ChapterContent>('/books/'+encodeURIComponent(book.id)+'/chapters/'+i,undefined,signal)
        if(signal.aborted||!eligible(book))return
        const block=opening(book,part,i===chapterIndex.value?nextOffset.value:0)
        if(!block)continue
        sample.value=block.lines
        chapterIndex.value=i;offset.value=block.start;nextOffset.value=block.next
        failed.value=false
        return
      }catch(error){
        if(signal.aborted)return
        failed.value=true
        if(book.format!=='epub'||!(error instanceof ApiError)||error.status!==400)break
      }
    }
    if(again)noMore.value=true
  }finally{if(!signal.aborted)busy.value=false}
}
function exit(){
  request?.abort()
  sheet.value?.close()
  emit('close')
}
function read(here=false,review=false){
  const book=current.value
  if(!shown.value||!book||!eligible(book))return
  exit()
  emit('read',book.id,here?{page:chapterIndex.value+1,offset:offset.value,mode:review?'review':undefined}:undefined)
}
function reveal(){
  shown.value=true
  void nextTick(()=>paper.value?.scrollTo(0,0))
}
function importFile(){
  exit()
  emit('import')
}
onMounted(()=>{
  sheet.value?.showModal()
  shuffle()
})
watch(()=>props.books,books=>{
  // 书库异步刷新时保留抽取顺序，撤下失效或改为隐藏的候选，避免下一次换书仍取到旧内容。
  const active=current.value
  if(!active){shuffle();return}
  const available=new Map(books.filter(eligible).map(b=>[b.id,b]))
  if(!available.has(active.id)){exit();return}
  const remaining=order.value.flatMap(b=>available.get(b.id)??[])
  index.value=remaining.findIndex(b=>b.id===active.id)
  order.value=remaining
})
onBeforeUnmount(()=>request?.abort())
</script>

<template>
  <dialog ref="sheet" class="ui blind-reading" aria-labelledby="blind-title" @cancel.prevent="exit" @click.self="exit" @keydown="keys">
    <div class="letter">
      <header>
        <h2 id="blind-title"><BookOpenText/>盲读一页</h2>
        <button class="plain blind-range" @click="ranges?ranges=false:adjust()">{{ranges?'返回试读':'抽取范围'}}</button>
        <button class="plain" aria-label="关闭盲读" title="关闭　Esc" @click="exit"><X/></button>
      </header>
      <section v-if="ranges" class="letter-paper exclusions">
        <p>勾选后仅从盲读中排除，书架和阅读记录不变。</p>
        <div v-if="groups.length" class="blind-categories">
          <label v-for="[id,name] of groups" :key="id"><input type="checkbox" v-model="categories" :value="id">{{name}}</label>
        </div>
        <input v-model="filter" aria-label="筛选盲读书目" type="search" placeholder="按书名或作者查找">
        <label v-for="b in shownBooks" :key="b.id"><input type="checkbox" v-model="exclusions" :value="b.id"><span class="clip">{{b.title}}　{{b.author}}</span></label>
        <small v-if="shownBooks.length===100">当前列出前 100 本，可按书名继续筛选。</small>
      </section>
      <section v-else ref="paper" class="letter-paper" tabindex="0" autofocus aria-label="开篇试读" aria-live="polite" :aria-busy="busy">
        <div v-if="shown&&current" class="signature">
          <RecentCover :item="current" local-only/>
          <div>
            <h3>{{current.title}}</h3>
            <p>{{[current.author,current.format.toUpperCase(),started?bookProgressText(current):'未读'].filter(Boolean).join(' · ')}}</p>
          </div>
        </div>
        <svg v-else class="tide-mark" viewBox="0 0 44 28" aria-hidden="true">
          <circle cx="22" cy="6" r="5" fill="var(--folio-rust)"/>
          <path d="M3 16q4-2 9 0t10 0t10 0t9 0M8 22q4-2 9 0t10 0t9 0" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="1.45"/>
        </svg>
        <div v-if="!current" class="letter-message">
          <h3>{{allowed.length?'抽取范围内暂时没有书':'先选一本书放进书架'}}</h3>
          <p>盲读会从最近页可见的本地 TXT 和 EPUB 中抽取开篇。隐藏或受限的作品不会参与。</p>
        </div>
        <p v-else-if="busy" class="letter-message" role="status">正在翻开第一页…</p>
        <div v-else-if="!sample.length" class="letter-message">
          <h3>{{failed?'这本书暂时打不开':'开篇没有可试读的文字'}}</h3>
          <p>{{failed?'可以重试，或回到书架检查文件。':'开头几章可能是插画或扉页。可以揭晓书名后打开原书。'}}</p>
          <button v-if="failed" @click="show(index)">重新读取</button>
        </div>
        <template v-else>
          <div class="letter-text"><p v-for="(paragraph,i) in sample" :key="i">{{paragraph}}</p></div>
          <div class="letter-tools">
            <button class="plain" v-if="!noMore" @click="show(index,true)">再读一段</button>
            <small v-else>{{failed?'下一段无法读取':'已读到试读范围末尾'}}</small>
            <button v-if="!shown&&!guessing" class="plain" @click="guessing=true">猜猜书名</button>
            <form v-else-if="!shown" @submit.prevent="checkGuess">
              <input v-model="guess" aria-label="猜书名" placeholder="输入书名" maxlength="200" @input="answer=''">
              <button>看看答案</button>
            </form>
            <button v-if="shown" class="plain" @click="later" :disabled="laterSaved">{{laterSaved?'已加入待读':'加入待读'}}</button>
            <button v-if="shown" ref="startButton" class="plain" :aria-expanded="started?chooseStart:undefined" @click="confirmStart">从这里开始阅读</button>
            <small role="status">{{answer}}</small>
          </div>
        </template>
      </section>
      <footer v-if="ranges">
        <small>已排除 {{exclusions.length}} 本和 {{categories.length}} 个分类</small>
        <button @click="exclusions=[];categories=[]">全部恢复</button>
        <button class="primary" @click="apply">保存并重抽</button>
      </footer>
      <footer v-else-if="chooseStart" class="blind-start">
        <small role="status">临时回顾会保留上次位置。更新进度后，下次将从这次读到的位置继续。</small>
        <button ref="cancelStart" class="plain" @click="keepSample">取消</button>
        <button class="plain" @click="read(true)">从这里更新进度</button>
        <button class="primary" @click="read(true,true)">临时回顾</button>
      </footer>
      <footer v-else>
        <small>{{shown&&started?'继续阅读将打开上次的位置':'仅在本机试读，不记进度'}}</small>
        <template v-if="current">
          <template v-if="order.length>1">
            <button class="plain" :aria-disabled="!index" :tabindex="index?undefined:-1" title="上一本　←" @click="move(-1)">上一本</button>
            <button class="plain" :title="last?'本轮已看完，重新抽取　→':'换一本　→'" @click="move(1)"><RefreshCw/>{{last?'再来一轮':'换一本'}}</button>
          </template>
          <button class="primary" :aria-disabled="busy" @click="!busy&&(shown?read():reveal())">{{!shown?'揭晓书名':started?'继续阅读':'打开原书'}}</button>
        </template>
        <button v-else class="primary" @click="importFile">导入图书</button>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
dialog.ui.blind-reading{
  width:min(720px,94vw);max-width:none;max-height:none;overflow:hidden;border:1px solid var(--ui-line);
  padding:0;border-radius:6px;color:var(--ui-ink);background:var(--ui-page);box-shadow:0 14px 54px #12251f20;
  font:400 var(--desk-size)/1.6 var(--font-ui)
}
.blind-reading::backdrop{background:color-mix(in srgb,var(--ui-accent) 22%,transparent)}
:root[data-theme=dark] .blind-reading::backdrop{background:var(--folio-scrim)}
.letter{display:grid;grid-template-rows:auto minmax(0,1fr) auto;min-height:min(392px,92dvh);max-height:min(550px,92dvh)}
header,footer{display:flex;align-items:center;gap:10px;padding:13px clamp(16px,3vw,30px)}
header{justify-content:space-between;border-bottom:1px solid var(--ui-line)}
h2{display:flex;align-items:center;gap:9px;font:600 17px/1.6 var(--ink-serif);color:var(--ui-accent)}
h2 svg{width:19px;height:19px}
.letter-paper{overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable both-edges;padding:clamp(16px,3.5vh,32px) clamp(14px,5vw,48px)}
.blind-reading .blind-range{margin-left:auto;color:var(--ui-muted)}
.letter-tools,.letter-tools form,.blind-categories,.exclusions label{display:flex;align-items:center;gap:7px}
.letter-tools{flex-wrap:wrap;margin-top:16px;color:var(--ui-accent)}
.letter-tools button.plain{color:var(--ui-accent)}
.letter-tools input{max-width:180px}
.exclusions>input{width:100%;margin:12px 0}
.exclusions label{flex-direction:row;padding:5px 0}
.blind-categories{flex-wrap:wrap;margin-top:14px}
.letter-paper:focus-visible{outline:1px solid var(--ui-focus);outline-offset:-2px}
.letter-paper svg.tide-mark{display:block;width:39px;height:25px;margin:0 auto clamp(14px,3vh,26px);color:var(--ui-accent)}
.letter-text{font:400 calc(19px * var(--font-scale))/1.9 var(--ink-serif);line-break:strict;overflow-wrap:anywhere;white-space:pre-wrap;user-select:text}
.letter-text p{margin:0}
.letter-text p+p{margin-top:.78em}
.signature{display:flex;align-items:center;gap:20px;border-bottom:1px solid var(--ui-line);padding:0 0 17px;margin-bottom:18px}
.signature :deep(.ink-book-cover){width:66px;flex:none}
.signature>div:last-child{min-width:0}
.signature h3,.letter-message h3{font:600 23px/1.5 var(--ink-serif);overflow-wrap:anywhere;margin:0}
.signature p,.letter-message p{margin:6px 0 0;color:var(--ui-muted);overflow-wrap:anywhere}
.letter-message{max-width:25em;line-height:1.85;text-align:center;margin:clamp(14px,6vh,56px) auto 0}
.letter-message button{margin-top:1em}
footer{border-top:1px solid var(--ui-line);flex-wrap:wrap;justify-content:flex-end}
footer small{font-size:calc(13px * var(--font-scale));margin-right:auto;color:var(--ui-muted)}
.blind-start small{width:100%;color:var(--ui-ink)}
footer button{min-height:35px;padding:6px 11px;gap:7px}
footer .primary{padding-inline:17px}
footer button[aria-disabled=true]{color:var(--ui-muted);cursor:not-allowed}
@media(max-width:625px){footer small{width:100%}footer{gap:4px;padding:10px}footer button,.blind-reading footer .primary{padding-inline:8px}}
@media(max-height:500px){header,footer{padding-block:6px}.letter-message{margin-top:6px}}
</style>
