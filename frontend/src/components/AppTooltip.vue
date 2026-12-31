<script setup lang="ts">
import {nextTick,onMounted,onUnmounted,ref} from 'vue'
const text=ref(''),left=ref(0),top=ref(0),bubble=ref<HTMLElement>()
let target:HTMLElement|null=null,timer:ReturnType<typeof setTimeout>|undefined,description:string|null=null
const changes=new MutationObserver(hide)
function hide(){clearTimeout(timer);changes.disconnect();text.value='';if(target){if(description===null)target.removeAttribute('aria-describedby');else target.setAttribute('aria-describedby',description)}target=null;description=null}
async function show(element:HTMLElement){
  hide()
  if(!element.isConnected||!element.dataset.tooltip||!element.getClientRects().length)return
  target=element;text.value=element.dataset.tooltip
  changes.observe(element,{attributes:true,attributeFilter:['data-tooltip']})
  description=element.getAttribute('aria-describedby');element.setAttribute('aria-describedby',[description,'app-tooltip'].filter(Boolean).join(' '));await nextTick()
  if(target!==element||!element.isConnected)return
  const rect=element.getBoundingClientRect(),box=bubble.value?.getBoundingClientRect();if(!box)return
  left.value=Math.max(12,Math.min(rect.left,window.innerWidth-box.width-12))
  top.value=rect.bottom+8+box.height<window.innerHeight-12?rect.bottom+8:Math.max(12,rect.top-box.height-8)
}
function over(event:Event){const element=(event.target as HTMLElement)?.closest<HTMLElement>('[data-tooltip]');if(!element||element===target)return;clearTimeout(timer);timer=setTimeout(()=>void show(element),350)}
function focus(event:Event){const element=(event.target as HTMLElement)?.closest<HTMLElement>('[data-tooltip]');if(element)void show(element);else hide()}
function out(event:MouseEvent){
  if(!target){clearTimeout(timer);return}
  if(target.contains(event.target as Node)&&!target.contains(event.relatedTarget as Node)&&!target.matches(':focus-visible'))hide()
}
function onScroll(event:Event){
  if(!target||!target.isConnected||event.target instanceof Node&&event.target.contains(target))hide()
}
function key(event:KeyboardEvent){if(!event.isComposing&&event.keyCode!==229&&event.key==='Escape'&&text.value){hide();event.preventDefault();event.stopImmediatePropagation()}}
onMounted(()=>{document.addEventListener('mouseover',over);document.addEventListener('mouseout',out);document.addEventListener('focusin',focus);document.addEventListener('focusout',hide);document.addEventListener('keydown',key,true);document.addEventListener('scroll',onScroll,true);window.addEventListener('resize',hide)})
onUnmounted(()=>{hide();document.removeEventListener('mouseover',over);document.removeEventListener('mouseout',out);document.removeEventListener('focusin',focus);document.removeEventListener('focusout',hide);document.removeEventListener('keydown',key,true);document.removeEventListener('scroll',onScroll,true);window.removeEventListener('resize',hide)})
</script>
<template><Teleport to="body"><div v-if="text" id="app-tooltip" ref="bubble" role="tooltip" class="app-tooltip" :style="{left:left+'px',top:top+'px'}">{{text}}</div></Teleport></template>
