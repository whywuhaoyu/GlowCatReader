<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { FileText } from 'lucide-vue-next'
import type { RenderTask } from 'pdfjs-dist'
import type { PdfDocument } from '../pdf_reader'

const props=defineProps<{
  file:PdfDocument
  page:number
  outline:{title:string;page:number;depth:number}[]
  paused:boolean
}>()
const emit=defineEmits<{visit:[page:number]}>()

// 每个预览保留相同的行高，横版、竖版与长页切换时，滚动条不会随异步绘制跳动。
const maxWidth=ref(88)
const maxHeight=computed(()=>Math.round(maxWidth.value*1.36))
const rowHeight=computed(()=>maxHeight.value+42)
const list=ref<HTMLElement>()
const first=ref(1),last=ref(1),focused=ref(0)
const visible=computed(()=>Array.from({length:last.value-first.value+1},(_,i)=>first.value+i))
// 缩略图列表仅占用一个 Tab 位置，方向键只移动焦点，回车才真正切页。
const tabStop=computed(()=>{
  for(const number of [focused.value,props.page]){
    if(number>=first.value&&number<=last.value)return number
  }
  return Math.min(last.value,first.value+1)
})
const titles=computed(()=>{
  const entries=new Map<number,string>()
  for(const item of props.outline){
    if(entries.has(item.page))continue
    const title=item.title.trim().replace(/^(\d+)(?:\.(?!\d)|、)\s*/,(prefix,n)=>Number(n)===item.page?'':prefix)
    if(title&&title!==String(item.page))entries.set(item.page,title)
  }
  return entries
})
function caption(page:number){
  const title=titles.value.get(page)
  return title?page+' · '+title:'第 '+page+' 页'
}

let observer:ResizeObserver|undefined
let drawing=false,disposed=false
let task:RenderTask|undefined
function measure(){
  const el=list.value
  if(!el)return
  first.value=Math.max(1,Math.floor(el.scrollTop/rowHeight.value))
  last.value=Math.min(props.file.numPages,Math.ceil((el.scrollTop+el.clientHeight)/rowHeight.value)+1)
}
function reveal(number:number,center=false){
  const el=list.value
  if(!el)return
  const top=(number-1)*rowHeight.value,bottom=top+rowHeight.value+12
  if(top<el.scrollTop||bottom>el.scrollTop+el.clientHeight){
    el.scrollTop=center?top-(el.clientHeight-rowHeight.value-12)/2:top<el.scrollTop?top:bottom-el.clientHeight
  }
  measure()
}
function followPage(){focused.value=0;reveal(props.page,true)}
async function navigate(event:KeyboardEvent,number:number){
  const el=list.value
  if(!el||event.isComposing||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return
  const step=Math.max(1,Math.floor(el.clientHeight/rowHeight.value))
  let next=number
  switch(event.key){
    case 'ArrowUp':next--;break
    case 'ArrowDown':next++;break
    case 'PageUp':next-=step;break
    case 'PageDown':next+=step;break
    case 'Home':next=1;break
    case 'End':next=props.file.numPages;break
    default:return
  }
  event.preventDefault()
  next=Math.min(props.file.numPages,Math.max(1,next))
  reveal(next)
  await nextTick()
  if(!disposed)el.querySelector<HTMLButtonElement>('button[data-page="'+next+'"]')?.focus({preventScroll:true})
}

// 一次只绘制一个缩略图，正文在绘制时暂停取下一页。预览失败仍保留页码入口。
async function drawVisible(){
  if(drawing||disposed)return
  drawing=true
  try{
    while(list.value&&!disposed&&!props.paused){
      const canvas=list.value.querySelector<HTMLCanvasElement>('canvas:not([data-state])')
      if(!canvas)break
      try{
        const source=await props.file.getPage(Number(canvas.dataset.page))
        if(disposed||props.paused)break
        if(!canvas.isConnected)continue
        const original=source.getViewport({scale:1})
        const scale=Math.min(maxWidth.value/original.width,maxHeight.value/original.height)
        const viewport=source.getViewport({scale})
        const ratio=Math.min(2,window.devicePixelRatio||1)
        canvas.width=Math.max(1,Math.ceil(viewport.width*ratio))
        canvas.height=Math.max(1,Math.ceil(viewport.height*ratio))
        canvas.style.width=viewport.width+'px'
        canvas.style.height=viewport.height+'px'
        task=source.render({canvas,viewport,transform:[ratio,0,0,ratio,0,0]})
        try{
          await task.promise
          canvas.dataset.state='ready'
        }finally{
          // 缩略图只保留绘制结果，避免滑过的整本扫描件都留在 PDF.js 页缓存中。
          if(source.pageNumber!==props.page)source.cleanup()
        }
      }catch{
        if(!disposed)canvas.dataset.state='error'
      }finally{task=undefined}
    }
  }finally{drawing=false}
}

watch(()=>props.page,followPage,{flush:'post'})
watch(maxWidth,()=>{if(!disposed&&list.value)reveal(props.page,true)},{flush:'post'})
watch([first,last,maxWidth,()=>props.paused],drawVisible,{flush:'post'})
onMounted(()=>{
  followPage()
  observer=new ResizeObserver(()=>{
    const el=list.value
    if(!el||disposed)return
    const width=Math.min(el.clientWidth-32,Math.floor(el.clientHeight*.22))
    maxWidth.value=Math.max(72,Math.min(178,Math.floor(width/4)*4))
    measure()
  })
  if(list.value)observer.observe(list.value)
  void drawVisible()
})
onBeforeUnmount(()=>{disposed=true;observer?.disconnect();task?.cancel()})
</script>

<template>
  <nav ref="list" class="pdf-thumbnails" :style="{'--mini-height':maxHeight+'px'}" aria-label="文档缩略图" @scroll.passive="measure">
    <div :style="{height:file.numPages*rowHeight+'px'}">
      <button v-for="number in visible" :key="number" class="pdf-thumbnail" :data-page="number"
        :style="{top:(number-1)*rowHeight+'px',height:rowHeight+'px'}" :aria-current="number===page?'page':undefined"
        :aria-label="'第 '+number+' 页缩略图'" :aria-description="titles.get(number)" :title="caption(number)"
        :tabindex="number===tabStop?0:-1" @focus="focused=number" @blur="focused=0"
        @keydown="navigate($event,number)" @click="emit('visit',number)">
        <span class="pdf-miniature">
          <span class="pdf-mini-sheet">
            <canvas :key="maxWidth" :data-page="number" aria-hidden="true"/>
            <FileText aria-hidden="true"/>
          </span>
        </span>
        <span class="pdf-caption">
          <span>{{number}}</span>
          <span v-if="titles.has(number)" class="pdf-caption-title">· {{titles.get(number)}}</span>
        </span>
      </button>
    </div>
  </nav>
</template>

<style scoped>
.pdf-thumbnails {
  flex: none;
  width: var(--pdf-rail);
  min-height: 0;
  padding: 6px 0;
  overflow-anchor: none;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: color-mix(in srgb,var(--ui-muted) 35%,transparent) transparent;
  background: color-mix(in srgb,var(--ui-page) 65%,var(--ui-surface));
  border-inline-end: 1px solid var(--ui-line);
}
.pdf-thumbnails > div { position:relative; }
.pdf-thumbnails .pdf-thumbnail {
  position:absolute; inset-inline:0; display:flex; flex-direction:column;
  align-items:center; justify-content:center; gap:8px;
  width:100%; padding:6px; line-height:1.4; border:0; border-radius:0;
  box-shadow:none; background:transparent; color:var(--ui-muted);
  font-size:calc(12px * var(--font-scale,1)); font-variant-numeric:tabular-nums;
}
.pdf-thumbnails .pdf-thumbnail:focus-visible { outline-offset:-3px; }
.pdf-thumbnails .pdf-thumbnail:hover {
  background:color-mix(in srgb,var(--ui-accent) 3%,transparent); color:var(--ui-ink);
}
.pdf-thumbnails .pdf-thumbnail[aria-current] {
  background:transparent; color:var(--ui-accent); font-weight:650;
}
.pdf-caption { display:flex; gap:4px; line-height:18px; max-width:100%; white-space:nowrap; }
.pdf-caption-title { display:none; min-width:0; overflow:hidden; text-overflow:ellipsis; }
@container pdf-reader (min-width:960px) {
  .pdf-caption-title { display:block; }
}
.pdf-miniature { display:grid; place-items:center; height:var(--mini-height); width:100%; }
.pdf-miniature canvas { display:none; max-width:100%; max-height:var(--mini-height); }
.pdf-miniature canvas[data-state=ready] {
  display:block;
  background:white;
  box-shadow:0 0 0 1px #26383020,0 2px 5px #0e211b18;
}
.pdf-mini-sheet { display:block; max-width:100%; }
.pdf-thumbnail:hover .pdf-mini-sheet:has(canvas[data-state=ready]) {
  outline:1px solid color-mix(in srgb,var(--ui-muted) 35%,transparent); outline-offset:1px;
}
.pdf-thumbnail[aria-current] .pdf-mini-sheet:has(canvas[data-state=ready]) {
  outline:2px solid var(--ui-accent); outline-offset:2px;
}
.pdf-miniature canvas[data-state=ready] + svg { display:none; }
.pdf-miniature svg { width:24px; height:24px; opacity:.65; }
@media(prefers-reduced-motion:no-preference){
  .pdf-thumbnail .pdf-mini-sheet { transition:outline-color var(--folio-tap); }
}
@media(prefers-reduced-motion:reduce){
  .pdf-thumbnails .pdf-thumbnail { transition:none; }
}
</style>
