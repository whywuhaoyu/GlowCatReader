<script setup lang="ts">
import {onMounted,onUnmounted,ref} from 'vue'
import {Import} from 'lucide-vue-next'

const props=defineProps<{enabled:boolean;where:string}>()
const emit=defineEmits<{books:[event:DragEvent]}>()
const count=ref(0)
let timer=0
function clear(){
  count.value=0
  clearTimeout(timer)
}
function outside(event:DragEvent){
  if(!event.relatedTarget)clear()
}
function receive(event:DragEvent){
  if(!event.dataTransfer?.types.includes('Files'))return
  const el=event.target
  const area=document.querySelector('.ink-home,.shelf-space,.cm-space:has(.cm-top)')
  // 分类、分组和漫画导入保留原有落点。同一批文件只交给一个接收方。
  if(!props.enabled||!area||!(el instanceof Element)||document.querySelector('dialog[open],[aria-modal=true]')
    ||el.closest('[data-drop]:not([data-drop=shelf]),.shelf-context,.filter-sheet,.books-categories,.books-menu,.cm-folders,[contenteditable=true]')){
    clear();return
  }
  if(props.where==='comics'){
    if(event.type==='drop')clear()
    return
  }
  event.preventDefault()
  event.stopPropagation()
  if(event.type==='drop'){
    clear()
    emit('books',event)
    return
  }
  event.dataTransfer.dropEffect='copy'
  count.value=event.dataTransfer.items.length||1
  clearTimeout(timer)
  timer=window.setTimeout(clear,1200)
}
onMounted(()=>{
  for(const kind of ['dragenter','dragover','drop'] as const)window.addEventListener(kind,receive,true)
  window.addEventListener('dragleave',outside,true)
  window.addEventListener('blur',clear)
  window.addEventListener('dragend',clear)
})
onUnmounted(()=>{
  clear()
  for(const kind of ['dragenter','dragover','drop'] as const)window.removeEventListener(kind,receive,true)
  window.removeEventListener('dragleave',outside,true)
  window.removeEventListener('blur',clear)
  window.removeEventListener('dragend',clear)
})
</script>

<template>
  <div v-if="enabled&&count" class="drop-paper" role="status">
    <div>
      <Import aria-hidden="true"/>
      <strong>松开，加入书架</strong>
      <span>TXT · EPUB · PDF　漫画支持 CBZ / ZIP</span>
      <small v-if="count>1">已选 {{count}} 项</small>
    </div>
  </div>
</template>

<style scoped>
.drop-paper{position:fixed;inset:12px 14px 14px calc(var(--folio-rail) + 12px);z-index:450;pointer-events:none;display:grid;place-items:center;border:2px dashed var(--ui-accent);border-radius:7px;background:color-mix(in srgb,var(--ui-page) 64%,transparent)}
.drop-paper>div{display:grid;justify-items:center;gap:9px;padding:27px 38px;background:var(--ui-control);color:var(--ui-ink);box-shadow:0 8px 30px #17261f1a;border:1px solid var(--ui-line);border-radius:6px}
strong{font:600 23px/1.5 var(--ink-serif)}
svg{width:34px;height:34px;stroke-width:1.5;color:var(--ui-accent)}
span,small{font-size:14px;color:var(--ui-muted)}
</style>
