<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {ArrowLeft,BookOpen,ChevronDown,ChevronUp,X} from 'lucide-vue-next'
import {api} from '../api'
import type {BookChapter} from '../book_types'
import Cover from './Cover.vue'
import NovelAlternatives from './NovelAlternatives.vue'
import type {Hit} from '../discovery'
import {friendlyError,type NetworkDetail,type NovelResult} from '../online'

const props=defineProps<{book:NetworkDetail;variants:Hit[];generation:string;item:NovelResult;chapters:BookChapter[];start:number;busy:boolean;error:string}>()
const emit=defineEmits<{close:[];add:[];later:[];choose:[row:Hit];save:[id:string,offset:number,text:string]}>()
const dialog=ref<HTMLDialogElement>(),body=ref<HTMLElement>(),article=ref<HTMLElement>()
const chosen=ref(props.start),ready=ref<{id:string;title:string;text:string}>(),loading=ref(false),warning=ref('')
const chapter=computed(()=>props.chapters[chosen.value])
const requested=ref(props.start)
const nearby=computed(()=>{
  const start=Math.max(0,Math.min(chosen.value-1,props.chapters.length-3))
  return props.chapters.slice(start,start+3)
})
let request:AbortController|undefined
async function read(index:number){
  const row=props.chapters[index]
  if(!row?.id||props.busy)return
  request?.abort()
  request=new AbortController()
  const signal=request.signal
  requested.value=index;loading.value=true;warning.value=''
  try{
    const result=await api<{id:string;text:string;title:string}>('/novel-sources/trial',{
      generation:props.generation,item:props.item,source:props.item.source,chapter_id:row.id
    },signal)
    if(signal.aborted)return
    if(result.id!==row.id||!result.text?.trim())throw Error('未取得这一章的正文，请返回目录核对。')
    chosen.value=index;ready.value=result
    await nextTick()
    if(body.value){body.value.scrollTop=0;body.value.focus()}
  }catch(e){if(!signal.aborted)warning.value=friendlyError(e)}
  finally{if(!signal.aborted)loading.value=false}
}
function save(){
  if(!ready.value||loading.value||props.busy)return
  const box=body.value?.getBoundingClientRect(),paper=article.value
  let offset=0
  if(box&&paper&&paper.getBoundingClientRect().top<box.top){
    // 试读正文只含单个原始文本节点，可直接使用浏览器的 UTF-16 文本位置。
    const rect=paper.getBoundingClientRect()
    const point=document.caretRangeFromPoint(rect.left+2,box.top+12)
    if(point?.startContainer===paper.firstChild)offset=point.startOffset
  }
  emit('save',ready.value.id,offset,ready.value.text)
}
onMounted(()=>{dialog.value?.showModal();void read(props.start)})
onBeforeUnmount(()=>{request?.abort();dialog.value?.close()})
</script>
<template>
  <dialog class="ui novel-trial" ref="dialog" aria-label="临时试读" @keydown.ctrl.f.stop.prevent @cancel.prevent="!busy&&emit('close')" @click.self="!busy&&emit('close')">
    <section class="sheet">
      <aside>
        <div class="trial-catalog">
          <div class="trial-about">
            <Cover :book="{title:book.title,author:book.author||item.author||'',format:'web',source_id:item.source,rating:book.rating||item.rating,source_name:item.source_name,tags:item.genres,cover_url:null}"/>
            <div><h2 :title="item.title">{{item.title}}</h2>
              <span v-if="item.author&&item.author!==item.source_name">{{item.author}}</span>
              <small>{{item.source_name}} · {{chapters.length}} 章</small>
            </div>
          </div>
          <p v-if="book.description||item.description">{{book.description||item.description}}</p>
          <NovelAlternatives :options="variants" :current="item" :busy="busy" @choose="emit('choose',$event)"/>
        </div>
        <div class="trial-actions">
          <button class="primary" :disabled="busy||loading||!ready" @click="save"><BookOpen/>入架并从这里读</button>
          <button v-if="!book.id" :disabled="busy" @click="emit('add')">加入书架</button>
          <div>
            <button v-if="!book.id" class="link" :disabled="busy" @click="emit('later')">稍后读</button>
            <button class="link" :disabled="busy" @click="emit('close')"><ArrowLeft/>回目录</button>
          </div>
        </div>
      </aside>
      <main>
        <header>
          <nav aria-label="相邻章节">
            <button v-for="ch in nearby" :key="ch.id" :aria-current="ch.index===chosen?'page':undefined"
              :title="ch.title" :disabled="busy||loading" @click="ch.index!==chosen&&read(ch.index)">{{ch.title}}</button>
          </nav>
          <button class="compact" aria-label="退出试读" title="返回作品详情" :disabled="busy" @click="emit('close')"><X/></button>
        </header>
        <div v-if="warning||error" class="harbor-error trial-message" role="alert">{{warning||error}}
          <button v-if="warning" class="link" :disabled="loading" @click="read(requested)">重新读取</button>
        </div>
        <div ref="body" class="trial-paper" tabindex="0" aria-label="试读正文">
          <h3>{{ready?.title||chapter?.title}}</h3>
          <p v-if="loading" role="status">正在读取原站正文…</p>
          <article v-if="ready" v-show="!loading" ref="article">{{ready.text}}</article>
        </div>
        <footer>
          <small>临时试读 · 不记录进度</small>
          <button class="link" :disabled="loading||busy||chosen===0" @click="read(chosen-1)"><ChevronUp/>上一章</button>
          <span>{{chosen+1}} / {{chapters.length}}</span>
          <button class="link" :disabled="loading||busy||chosen+1>=chapters.length" @click="read(chosen+1)">下一章<ChevronDown/></button>
        </footer>
      </main>
    </section>
  </dialog>
</template>
<style scoped>
.ui.novel-trial{width:min(962px,94vw);max-height:92vh;padding:0;overflow:hidden;background:var(--ui-page);color:var(--ui-ink);border-radius:5px}
.ui.novel-trial::backdrop{background:var(--folio-scrim);backdrop-filter:blur(2px)}
.novel-trial .sheet{display:grid;grid-template-columns:clamp(264px,29vw,300px) minmax(0,1fr);height:min(88vh,740px);max-height:92vh;border:0;background:var(--ui-page)}
.novel-trial :is(aside,main){min-height:0;min-width:0;display:flex;flex-direction:column}
.novel-trial aside{background:var(--ui-surface);padding:24px;gap:16px}
.trial-catalog{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}
.trial-about{display:flex;align-items:center;gap:16px;min-width:0}
.trial-about .ink-book-cover{flex:none;width:36%;aspect-ratio:172/248;box-shadow:0 2px 9px #1c221d1a}
.trial-about>div{min-width:0;overflow-wrap:anywhere}
.trial-about h2{font:600 calc(21px * var(--font-scale))/1.45 var(--ink-serif);margin:0 0 8px;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
.trial-about :is(span,small){display:block;line-height:1.6;font-size:calc(13px * var(--font-scale))}
.novel-trial small,.novel-trial footer span{font-size:calc(12px * var(--font-scale));color:var(--ui-muted)}
.trial-catalog p{font:400 calc(14px * var(--font-scale))/1.85 var(--ink-serif);overflow-wrap:anywhere;white-space:pre-line;max-height:12.9em;overflow:auto;margin:17px 0}
.trial-actions{display:grid;gap:8px;flex:none}
.trial-actions>div{display:flex;align-items:center;justify-content:space-evenly;gap:6px;flex-wrap:wrap}
.trial-actions button{min-height:36px}
.trial-actions .link{font-size:calc(13px * var(--font-scale));color:var(--ui-muted);padding-inline:7px}
.novel-trial :is(header,nav,footer){display:flex;align-items:center;gap:8px;min-width:0;flex:none}
.novel-trial header{padding:22px 24px 8px clamp(22px,3.2vw,42px)}
.novel-trial header nav{flex:1 1 0;overflow:hidden}
.novel-trial header>button{flex:none}
.novel-trial header nav button{max-width:100%;min-width:0;flex:0 1 auto;border:0;background:var(--ui-surface);display:block;text-overflow:ellipsis;overflow:hidden;font-size:calc(13px * var(--font-scale));white-space:nowrap;padding-inline:9px}
.novel-trial header nav button[aria-current=page]{background:var(--chosen);color:var(--ui-accent);font-weight:600}
.novel-trial .trial-message{padding:8px 24px;max-height:96px;overflow:auto}
.trial-paper{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;padding:18px clamp(22px,3.2vw,48px) 44px;color:var(--ui-ink);outline:none;user-select:text}
.trial-paper h3{margin:0 0 18px;font:600 calc(24px * var(--font-scale))/1.5 var(--ink-serif);overflow-wrap:anywhere}
.trial-paper article{white-space:pre-wrap;overflow-wrap:anywhere;font:400 calc(19px * var(--font-scale))/1.92 var(--ink-serif)}
.novel-trial footer{padding:8px 22px;border-top:1px solid var(--ui-line);justify-content:flex-end;flex-wrap:wrap}
.novel-trial footer small{margin-right:auto}
@media(max-width:850px){
  .novel-trial .sheet{grid-template-columns:clamp(185px,29vw,241px) minmax(0,1fr)}
  .novel-trial aside{padding:14px;gap:8px}
  .novel-trial .trial-about{gap:10px;align-items:start}
  .trial-about h2{font-size:calc(17px * var(--font-scale))}
  .novel-trial header{padding:12px 14px}
  .trial-paper{padding-inline:18px}
  .trial-paper article{font-size:calc(17px * var(--font-scale))}
  .novel-trial footer{padding:5px 14px;gap:4px}
  .novel-trial footer small{width:100%}
}
</style>
