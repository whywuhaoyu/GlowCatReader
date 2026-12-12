<script setup lang="ts">
import {nextTick,onMounted,onUnmounted,ref} from 'vue'
const text=ref(''),left=ref(0),top=ref(0),bubble=ref<HTMLElement>()
let target:HTMLElement|null=null,timer:ReturnType<typeof setTimeout>|undefined,description:string|null=null
function hide(){clearTimeout(timer);text.value='';if(target){if(description===null)target.removeAttribute('aria-describedby');else target.setAttribute('aria-describedby',description)}target=null;description=null}
async function show(element:HTMLElement){
  hide();target=element;text.value=element.dataset.tooltip||'';if(!text.value)return
  description=element.getAttribute('aria-describedby');element.setAttribute('aria-describedby',[description,'app-tooltip'].filter(Boolean).join(' '));await nextTick()
  if(target!==element||!element.isConnected)return
  const rect=element.getBoundingClientRect(),box=bubble.value?.getBoundingClientRect();if(!box)return
  left.value=Math.max(12,Math.min(rect.left,window.innerWidth-box.width-12))
  top.value=rect.bottom+8+box.height<window.innerHeight-12?rect.bottom+8:Math.max(12,rect.top-box.height-8)
}
function over(event:Event){const element=(event.target as HTMLElement)?.closest<HTMLElement>('[data-tooltip]');if(!element||element===target)return;clearTimeout(timer);timer=setTimeout(()=>void show(element),350)}
function focus(event:Event){const element=(event.target as HTMLElement)?.closest<HTMLElement>('[data-tooltip]');if(element)void show(element);else hide()}
function out(event:MouseEvent){if(target&&!target.contains(event.relatedTarget as Node))hide();else if(!target)clearTimeout(timer)}
function key(event:KeyboardEvent){if(event.key==='Escape'&&text.value){hide();event.stopImmediatePropagation()}}
onMounted(()=>{document.addEventListener('mouseover',over);document.addEventListener('mouseout',out);document.addEventListener('focusin',focus);document.addEventListener('keydown',key,true);document.addEventListener('scroll',hide,true);window.addEventListener('resize',hide)})
onUnmounted(()=>{hide();document.removeEventListener('mouseover',over);document.removeEventListener('mouseout',out);document.removeEventListener('focusin',focus);document.removeEventListener('keydown',key,true);document.removeEventListener('scroll',hide,true);window.removeEventListener('resize',hide)})
</script>
<template><Teleport to="body"><div v-if="text" id="app-tooltip" ref="bubble" role="tooltip" class="app-tooltip" :style="{left:left+'px',top:top+'px'}">{{text}}</div></Teleport></template>
