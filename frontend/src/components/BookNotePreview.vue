<script setup lang="ts">
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {ArrowUpRight, BookOpen, X} from 'lucide-vue-next'
import {workbenchApi, workbenchError, type ReadingDetail} from '../workbench'
import {date} from '../types'
import type {BookAnnotation, BookDetail} from '../book_types'

const props=defineProps<{id:string;book?:BookDetail}>()
const emit=defineEmits<{close:[];open:[page:number,offset:number,mark?:BookAnnotation]}>()
const dialog=ref<HTMLDialogElement>()
const note=ref<ReadingDetail>(),problem=ref(''),retry=ref(0)

// 关联笔记可有多个出处。只展示当前书的链接，缺版本、异版及无效页码都不猜测定位。
const sources=computed(()=>{
  const book=props.book
  if(!book)return []
  return (note.value?.source_links||[]).filter(link=>link.system==='InkDesk'&&link.book_id===book.id).map(link=>{
    const pdf=book.format==='pdf',page=link.page||0
    const title=pdf?'第 '+page+' 页':book.chapters.find(c=>c.index===page-1)?.title||'第 '+page+' 章'
    const validPage=link.location_unit===(pdf?'page':'chapter')&&Number.isInteger(page)&&page>0&&page<=book.chapter_count
    const reason=!link.version||link.version!==book.sha256?'书籍版本不符，无法定位原文':
      !validPage?'未记录具体位置':''
    const precise=Number.isInteger(link.offset)&&link.offset!=null&&link.offset>=0
    const offset=precise?link.offset!:0
    const matches=!reason&&precise&&link.quote?book.annotations.filter(mark=>
      mark.chapter===page-1&&mark.offset===offset&&mark.quote===link.quote):[]
    // PDF 同页同句可能重复出现，缺少唯一文字锚点时只跳页，避免高亮了另一个位置。
    const mark=matches.length===1?matches[0]:undefined
    const exact=pdf?!!mark?.pdf_anchor:precise
    return {title:validPage?title:link.title,quote:link.quote,reason,page,offset,mark:exact?mark:undefined,
      action:exact?'查看原文':pdf?'前往此页':'前往章首'}
  })
})
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
watch([()=>props.id,retry],async ([id],_,cleanup)=>{
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  problem.value=''
  note.value=undefined
  try{
    const current=await workbenchApi<ReadingDetail>('/materials/'+encodeURIComponent(id)+'/reading',undefined,controller.signal)
    if(controller.signal.aborted)return
    if(current.material.kind!=='note'||current.material.id!==id)throw new Error('笔记已变化，请关闭后重新打开。')
    note.value=current
  }catch(error){
    if(!controller.signal.aborted)problem.value=workbenchError(error)
  }
},{immediate:true})
</script>

<template>
  <dialog ref="dialog" class="book-note-preview" aria-modal="true" aria-labelledby="book-note-title"
    @click.self="emit('close')" @cancel.prevent="emit('close')" @keydown.stop>
    <div>
      <header>
        <div>
          <h2 id="book-note-title" :title="note?.material.title">{{note?.material.title||'关联笔记'}}</h2>
          <small v-if="note">更新于 {{date(note.material.updated_at,'compact')}}</small>
        </div>
        <button aria-label="关闭关联笔记" @click="emit('close')"><X/></button>
      </header>
      <section v-if="note" tabindex="0" aria-label="笔记内容">{{note.body||'这篇笔记暂无正文。'}}</section>
      <section v-else-if="problem" role="alert">{{problem}}<button @click="dialog?.focus({preventScroll:true});retry++">重新读取</button></section>
      <section v-else role="status">正在打开笔记…</section>
      <footer v-if="sources.length" aria-label="本书出处">
        <h3><BookOpen aria-hidden="true"/>{{book?.title}}<span v-if="sources.length>1"> · {{sources.length}} 处</span></h3>
        <div v-for="(source,index) in sources" :key="index" class="note-origin">
          <div>
            <strong>{{source.title}}</strong>
            <blockquote v-if="source.quote">{{source.quote}}</blockquote>
            <small v-if="source.reason">{{source.reason}}</small>
          </div>
          <button v-if="!source.reason" :aria-label="source.action+' '+source.title"
            title="回到原文，不改进度" @click="emit('open',source.page,source.offset,source.mark)">{{source.action}}<ArrowUpRight aria-hidden="true"/></button>
        </div>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.book-note-preview{
  width:min(620px,calc(100vw - 56px));max-height:calc(100dvh - 64px);overflow:hidden;
  border:1px solid var(--ui-line);border-radius:12px;background:var(--ui-control);
  box-shadow:0 12px 56px #0002;color:var(--ui-ink);font:inherit;padding:0;overflow-wrap:anywhere
}
.book-note-preview::backdrop{background:rgb(12 20 18 / 28%)}
.book-note-preview>div{display:flex;flex-direction:column;max-height:calc(100dvh - 68px)}
header{padding:22px 22px 18px 28px;display:flex;align-items:flex-start;justify-content:space-between;gap:16px;border-bottom:1px solid var(--ui-line)}
header>div{min-width:0}
h2{color:inherit;font:700 21px/1.5 var(--ink-serif);margin:0;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;user-select:text}
small{display:block;color:var(--ui-muted);font-size:12px;margin-top:4px}
header button{display:grid;place-items:center;flex:none;width:32px;height:32px;padding:0;border:0;background:transparent;color:var(--ui-muted)}
header button:hover{background:var(--ui-surface);color:var(--ui-ink)}
header svg{width:17px;height:17px}
section{padding:24px 28px 32px;min-height:96px;font:16px/1.9 var(--ink-serif);overflow:auto;overscroll-behavior:contain;white-space:pre-wrap;user-select:text}
section button{display:block;margin-top:14px}
footer{border-top:1px solid var(--ui-line);padding:16px 28px;background:var(--ui-surface);max-height:30vh;overflow:auto;flex-shrink:0}
h3{display:flex;gap:8px;align-items:center;font:500 13px/1.5 var(--font-ui);color:var(--ui-muted);margin:0 0 8px}
footer svg{flex:none;width:16px;height:16px}
.note-origin{display:flex;gap:16px;align-items:center;justify-content:space-between}
.note-origin+.note-origin{margin-top:12px;padding-top:12px;border-top:1px solid var(--ui-line)}
.note-origin strong{font:600 14px/1.6 var(--font-ui)}
.note-origin blockquote{margin:4px 0 0;color:var(--ui-muted);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font:15px/1.7 var(--ink-serif);user-select:text}
.note-origin button{display:flex;align-items:center;gap:6px;flex:none;padding:7px 12px;font-size:14px;min-height:36px;border-radius:6px;color:var(--ui-accent);border:1px solid var(--ui-line);background:var(--ui-control)}
.note-origin button:hover{background:var(--chosen)}
</style>
