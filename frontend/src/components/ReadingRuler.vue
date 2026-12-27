<script setup lang="ts">
import {onBeforeUnmount,ref,watch} from 'vue'

const props=defineProps<{
  host:HTMLElement
  text:HTMLElement
  viewport:(host:HTMLElement)=>DOMRect
  fixed:boolean
  paused:boolean
  lineHeight:number
  chapter:number
  shift:number
  mode:'scroll'|'page'
}>()
const guide=ref<HTMLElement>()
let level=.43,frame=0,step=0,hover=0
let realign=true

// 从当前显示的栏中取字形边界。只读布局，不拆正文节点，也不改选区与滚动位置。
function place(){
  frame=0
  const band=guide.value,surface=band?.parentElement
  if(!band||!surface||props.paused)return
  const view=props.viewport(props.host),bounds=surface.getBoundingClientRect()
  const height=props.lineHeight
  const target=view.top+view.height*level
  const direction=step
  step=0
  let center=target
  // 连续滚动保留锁定高度。切章、翻到另一栏或重新排版之后，用新字行校正一次。
  if(!props.fixed||realign||band.hidden||direction){
    let found:DOMRect|undefined
    const middle=view.left+view.width*.42
    const text=props.text.getBoundingClientRect()
    const start=direction?target:Math.max(text.top+1,Math.min(target,text.bottom-1))
    for(const distance of direction?[1,1.5,2,2.5,3]:[0,.5,-.5,1,-1,2,-2,3,-3]){
      const y=start+(direction||1)*distance*height
      if(y<view.top||y>=view.bottom)continue
      const range=document.caretRangeFromPoint(middle,y)
      if(!range||!(range.startContainer instanceof Text)||!props.text.contains(range.startContainer))continue
      const rect=range.getBoundingClientRect()
      if(!rect.height||rect.top<view.top-.5||rect.bottom>view.bottom+.5||rect.left<view.left-1||rect.left>view.right+1)continue
      const hit=(rect.top+rect.bottom)/2
      if(direction&&(hit-target)*direction<height*.38)continue
      found=rect
      break
    }
    if(!found){
      if(!direction)band.hidden=true
      return
    }
    center=(found.top+found.bottom)/2
    level=(center-view.top)/view.height
    realign=false
  }
  const half=Math.min(height/2,center-view.top,view.bottom-center)
  const inset=Math.max(0,Math.min(10,view.left-bounds.left,bounds.right-view.right))
  band.style.width=(view.width+2*inset)+'px'
  band.style.height=(half*2)+'px'
  band.style.transform='translate('+(view.left-bounds.left-inset)+'px,'+(center-half-bounds.top)+'px)'
  band.hidden=false
}
function schedule(){
  if(!frame&&!props.paused)frame=requestAnimationFrame(place)
}
function stopFollow(){window.clearTimeout(hover)}
function follow(event:PointerEvent){
  stopFollow()
  if(props.paused||props.fixed||event.buttons||event.pointerType==='touch')return
  const {clientX,clientY}=event
  // 等指针在正文上停稳。移向页眉按钮、侧栏和空白边缘时不带走当前行。
  hover=window.setTimeout(()=>{
    const box=props.viewport(props.host)
    if(clientX<box.left||clientX>box.right||clientY<box.top||clientY>=box.bottom)return
    level=(clientY-box.top)/box.height
    schedule()
  },60)
}
function nudge(direction:number){
  stopFollow()
  if(props.paused||!guide.value||guide.value.hidden)return
  step=direction
  schedule()
}
function reflow(){
  realign=true
  schedule()
}
function onScroll(){
  if(props.mode==='page')reflow()
  else if(!props.fixed||guide.value?.hidden)schedule()
}
watch(()=>[props.chapter,props.lineHeight,props.mode],reflow,{flush:'post'})
watch(()=>[props.paused,props.fixed,props.shift],()=>{
  stopFollow()
  step=0
  schedule()
},{flush:'post'})
watch(()=>[props.host,props.text],([host,text],_,cleanup)=>{
  const resize=new ResizeObserver(reflow)
  resize.observe(host)
  resize.observe(text)
  host.addEventListener('scroll',onScroll,{passive:true})
  host.addEventListener('pointermove',follow,{passive:true})
  host.addEventListener('pointerleave',stopFollow)
  cleanup(()=>{
    stopFollow()
    resize.disconnect()
    host.removeEventListener('scroll',onScroll)
    host.removeEventListener('pointermove',follow)
    host.removeEventListener('pointerleave',stopFollow)
  })
},{immediate:true})
onBeforeUnmount(()=>cancelAnimationFrame(frame))
defineExpose({nudge})
</script>

<template>
  <div ref="guide" class="line-guide" :class="{paused}" aria-hidden="true" hidden></div>
</template>

<style scoped>
.line-guide{
  position:absolute;top:0;left:0;pointer-events:none;user-select:none;
  background:color-mix(in srgb,var(--reader-action) 8%,transparent);
  border-left:2px solid var(--reader-action)
}
.reader-night .line-guide{background:color-mix(in srgb,var(--reader-action) 13%,transparent)}
.line-guide.paused,.line-guide[hidden]{display:none}
</style>
