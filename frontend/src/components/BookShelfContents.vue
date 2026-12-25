<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {ChevronRight} from 'lucide-vue-next'
import type {BookChapter} from '../book_types'

const props=defineProps<{
  entries:BookChapter[]
  chapters:BookChapter[]
  current?:BookChapter
  pdf:boolean
}>()
const emit=defineEmits<{open:[entry:BookChapter]}>()
const pane=ref<HTMLElement>()
const scroll=ref(0),height=ref(0),stride=ref(52),cursor=ref(0)
// 长篇小说和大 PDF 只挂载当前可见的目录。始终用后端的 index 跳转，不能使用过滤后的序号。
const start=computed(()=>Math.max(0,Math.floor(scroll.value/stride.value)-5))
const end=computed(()=>Math.min(props.entries.length,Math.ceil((scroll.value+height.value)/stride.value)+5))
const shown=computed(()=>props.entries.slice(start.value,end.value))
const error=(entry:BookChapter)=>entry.error||props.chapters[entry.index]?.error
// 章节标题本身已有序号时省略数字列，保留完整原题。
const showIndex=computed(()=>!props.pdf&&props.entries.some(entry=>!/^\s*第\s*[\d０-９零〇一二三四五六七八九十百千万两]+\s*[卷部回章节]/u.test(entry.title)))

function position(index:number,center=false){
  const el=pane.value
  if(!el)return
  const top=index*stride.value
  if(center)el.scrollTop=top-(el.clientHeight-stride.value)/2
  else if(top<el.scrollTop)el.scrollTop=top
  else if(top+stride.value>el.scrollTop+el.clientHeight)el.scrollTop=top+stride.value-el.clientHeight
  scroll.value=el.scrollTop
}
async function focusAt(index:number){
  cursor.value=Math.min(props.entries.length-1,Math.max(0,index))
  position(cursor.value)
  await nextTick()
  pane.value?.querySelector<HTMLElement>('[data-at="'+cursor.value+'"]')?.focus({preventScroll:true})
}
function move(e:KeyboardEvent,index:number){
  if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.isComposing)return
  const page=Math.max(1,Math.floor(height.value/stride.value))
  const keys:Record<string,number>={Home:0,End:props.entries.length-1,ArrowUp:index-1,ArrowDown:index+1,PageUp:index-page,PageDown:index+page}
  if(!Object.hasOwn(keys,e.key))return
  e.preventDefault()
  void focusAt(keys[e.key])
}
watch(pane,(el,_,cleanup)=>{
  if(!el)return
  const measure=()=>{
    height.value=el.clientHeight
    stride.value=el.querySelector('button')?.getBoundingClientRect().height||stride.value
  }
  measure()
  const observer=new ResizeObserver(measure)
  observer.observe(el)
  cleanup(()=>observer.disconnect())
},{flush:'post'})
watch([pane,()=>props.entries,()=>props.current],async()=>{
  cursor.value=props.current?Math.max(0,props.entries.indexOf(props.current)):0
  scroll.value=0
  await nextTick()
  position(cursor.value,true)
},{flush:'post'})
defineExpose({focusFirst:()=>focusAt(0)})
</script>

<template>
  <div ref="pane" class="shelf-contents" @scroll="scroll=pane?.scrollTop||0">
    <div :style="{paddingBlock:start*stride+'px '+(entries.length-end)*stride+'px'}">
      <button v-for="(entry,i) in shown" :key="start+i" class="detail-chapter"
        :data-at="start+i" :aria-current="entry===current?'location':undefined"
        :tabindex="start+i===(cursor>=start&&cursor<end?cursor:start)?0:-1"
        :title="error(entry)||entry.title" :aria-disabled="!!error(entry)"
        @focus="cursor=start+i" @keydown="move($event,start+i)" @click="!error(entry)&&emit('open',entry)">
        <span v-if="showIndex" class="chapter-number">{{entry.index+1}}</span>
        <span class="chapter-name" :style="{paddingInlineStart:Math.min(4,entry.depth||0)*12+'px'}">{{entry.title}}</span>
        <small v-if="error(entry)">无法读取</small>
        <small v-else-if="entry===current">{{pdf?'当前页':'当前章'}}</small>
        <ChevronRight v-else aria-hidden="true"/>
      </button>
    </div>
  </div>
</template>

<style scoped>
.shelf-contents{flex:1;min-height:0;overflow:auto;overflow-anchor:none;overscroll-behavior:contain;scrollbar-width:thin}
.shelf-contents .detail-chapter{
  width:100%;height:max(52px,calc(48px * var(--font-scale,1)));min-height:0;display:flex;gap:12px;align-items:center;
  padding:0 10px;text-align:left;color:var(--ui-ink);background:none;border:0;border-radius:0;
  position:relative;font:inherit;line-height:1.5
}
.detail-chapter::after{content:"";position:absolute;inset:auto 0 0;border-bottom:1px solid var(--ui-line)}
.detail-chapter .chapter-number{font-size:.86em;color:var(--ui-muted);font-variant-numeric:tabular-nums;min-width:2.5ch}
.detail-chapter .chapter-name{
  flex:1;min-width:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;
  overflow:hidden;white-space:normal;overflow-wrap:anywhere
}
.detail-chapter :is(svg,small){flex:none;color:var(--ui-muted)}
.detail-chapter svg{width:15px;height:15px}
.detail-chapter:hover{background:var(--ui-surface)}
.detail-chapter:focus-visible{outline:2px solid var(--ui-focus);outline-offset:-2px}
.detail-chapter[aria-current]{background:var(--chosen);color:var(--ui-accent);font-weight:600}
.detail-chapter[aria-current] small{color:inherit}
.detail-chapter[aria-disabled=true]{color:var(--ui-muted);cursor:default}
.detail-chapter[aria-disabled=true] small{color:var(--folio-rust)}
</style>
