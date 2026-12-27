<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {BookOpenText,RefreshCw,X} from 'lucide-vue-next'
import {api,ApiError} from '../api'
import type {Book,ChapterContent} from '../book_types'
import {bookProgressText,recentTime} from '../book_shelf'
import {canShow,coverMode,workRating} from '../privacy'
import RecentCover from './RecentCover.vue'

const props=defineProps<{books:Book[]}>()
const emit=defineEmits<{close:[];read:[id:string];import:[]}>()
const sheet=ref<HTMLDialogElement>(),paper=ref<HTMLElement>()
const order=shallowRef<Book[]>([]),index=ref(0),shown=ref(false)
const current=computed(()=>order.value[index.value])
const started=computed(()=>current.value&&(!!recentTime(current.value)||current.value.progress>0))
const last=computed(()=>index.value===order.value.length-1)
const sample=ref<string[]>([]),busy=ref(false),failed=ref(false)
let request:AbortController|undefined

// 只在打开这封信时处理一次书目，不读取私密、受限或需要联网的作品。
function eligible(book:Book){
  return !book.removed&&!book.source_id&&(book.format==='txt'||book.format==='epub')&&book.chapter_count>0
    &&canShow(book,'novel','recent')&&canShow(book,'novel','random')
    &&workRating(book,'novel')!=='adult'&&coverMode(book,'novel')==='show'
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
  if(e.altKey||e.ctrlKey||e.shiftKey||e.metaKey||e.isComposing||e.repeat)return
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault()
    move(e.key==='ArrowLeft'?-1:1)
  }
}

// 开篇只留可读纯文本，跳过扉页、署名、重复的章名与目录，不展示未揭晓的书目信息。
function opening(book:Book,chapter:ChapterContent){
  const title=book.title.trim(),author=book.author.trim()
  const lines:string[]=[]
  let remaining=186
  for(let line of chapter.text.slice(0,4096).split(/[\r\n]+/)){
    line=line.trim()
    if(!line)continue
    // 与导入时的题签识别一致。仅过滤开头的独立题签，避免单字书名误伤原文。
    if(!lines.length&&(line===chapter.title.trim()||line===title||line===author
      ||/^(?:书名|作品名称|作品名|作\s*者|译者|出版(?:社)?|版权|ISBN|著者)\s*[：:]/iu.test(line)
      ||/^《[^》]{1,200}》(?:\s*作\s*者\s*[:：].*)?$/u.test(line)
      ||/^(?:目录|封面|扉页|版权页|第[零〇一二两三四五六七八九十百千万\d]+[章节卷回部](?:\s+[^。！？]{1,24})?)$/u.test(line)))continue
    const chars=Array.from(line)
    if(chars.length>remaining){
      const cut=chars.slice(0,remaining).join('')
      const end=cut.search(/[。！？!?][”’」』]?[^。！？!?]{0,30}$/u)
      lines.push(end>0?cut.slice(0,end+1)+(cut[end+1]?.match(/[”’」』]/u)?.[0]||''):cut.replace(/[\ud800-\udbff]$/,'')+'…')
      break
    }
    lines.push(line)
    remaining-=chars.length
    if(remaining<22||lines.length===5)break
  }
  return lines
}
async function show(position:number){
  request?.abort()
  index.value=position
  shown.value=false;sample.value=[];failed.value=false
  const book=current.value
  if(!book)return
  request=new AbortController()
  const {signal}=request
  busy.value=true
  if(paper.value)paper.value.scrollTop=0
  try{
    for(let i=0;i<Math.min(4,book.chapter_count);i++){
      try{
        const part=await api<ChapterContent>('/books/'+encodeURIComponent(book.id)+'/chapters/'+i,undefined,signal)
        if(signal.aborted)return
        sample.value=opening(book,part)
        if(sample.value.length){failed.value=false;break}
      }catch(error){
        if(signal.aborted)return
        failed.value=true
        if(book.format!=='epub'||!(error instanceof ApiError)||error.status!==400)break
      }
    }
  }finally{if(!signal.aborted)busy.value=false}
}
function exit(){
  request?.abort()
  sheet.value?.close()
  emit('close')
}
function read(){
  const book=current.value
  if(!shown.value||!book||!eligible(book))return
  exit()
  emit('read',book.id)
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
        <button class="plain" aria-label="关闭盲读" title="关闭　Esc" @click="exit"><X/></button>
      </header>
      <section ref="paper" class="letter-paper" tabindex="0" autofocus aria-label="开篇试读" aria-live="polite" :aria-busy="busy">
        <div v-if="shown" class="signature">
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
          <h3>先选一本书放进书架</h3>
          <p>盲读会从最近页可见的本地 TXT 和 EPUB 中抽取开篇。隐藏或受限的作品不会参与。</p>
        </div>
        <p v-else-if="busy" class="letter-message" role="status">正在翻开第一页…</p>
        <div v-else-if="!sample.length" class="letter-message">
          <h3>{{failed?'这本书暂时打不开':'开篇没有可试读的文字'}}</h3>
          <p>{{failed?'可以重试，或回到书架检查文件。':'开头几章可能是插画或扉页。可以揭晓书名后打开原书。'}}</p>
          <button v-if="failed" @click="show(index)">重新读取</button>
        </div>
        <div v-else class="letter-text"><p v-for="(paragraph,i) in sample" :key="i">{{paragraph}}</p></div>
      </section>
      <footer>
        <small>{{shown&&started?'打开后从上次的位置继续':'仅在本机试读，不记进度'}}</small>
        <template v-if="current">
          <template v-if="order.length>1">
            <button class="plain" :aria-disabled="!index" title="上一本　←" @click="move(-1)">上一本</button>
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
footer button{min-height:35px;padding:6px 11px;gap:7px}
footer .primary{padding-inline:17px}
footer button[aria-disabled=true]{opacity:.55;cursor:default}
@media(max-width:625px){footer small{width:100%}footer{gap:4px;padding:10px}footer button,.blind-reading footer .primary{padding-inline:8px}}
@media(max-height:500px){header,footer{padding-block:6px}.letter-message{margin-top:6px}}
</style>
