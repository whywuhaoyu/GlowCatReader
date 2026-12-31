<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {Check,ChevronLeft,ChevronRight,Pin,RotateCcw,Search,X} from 'lucide-vue-next'
import {catalogue,canUndo,placeWorks,undoLayout,workKey,profile,type Work,type Pose} from '../catalogue'
import {planPlacement,type PlacementChange} from '../placement'
import type {Family} from '../privacy'
import {updateStudy} from '../study'
import RecentCover from './RecentCover.vue'
const props=defineProps<{works:Work[];family:Family;current?:Work;ready:boolean}>()
const emit=defineEmits<{apply:[id:string,target:string];close:[];import:[]}>()
const plan=computed(()=>catalogue.value[props.family])
const ordered=computed(()=>{
 const rank=new Map(plan.value.order.map((key,i)=>[key,i]))
 return props.works.slice().sort((a,b)=>(rank.get(workKey(a))??Infinity)-(rank.get(workKey(b))??Infinity))
})
const keys=computed(()=>ordered.value.map(workKey))
const seed=props.current?workKey(props.current):''
const picked=ref<string[]>(keys.value.includes(seed)?[seed]:[])
const selected=computed(()=>new Set(picked.value))
const slots=computed(()=>ordered.value.map((work,i)=>({work,id:workKey(work),slot:i+1})))
const chosen=computed(()=>slots.value.filter(row=>selected.value.has(row.id)))
const dragging=ref(false),over=ref(''),at=ref<number|''>(''),page=ref(1),message=ref(''),query=ref('')
const confirming=ref<HTMLDialogElement>(),grid=ref<HTMLElement>(),review=ref<HTMLDialogElement>(),resetError=ref('')
const poseNames={front:'正面',spine:'书脊',stack:'横放'}
const entries=computed(()=>{
 const term=query.value.trim().toLocaleLowerCase()
 return term?slots.value.filter(({work})=>[work.title,work.author,profile(work).series].some(t=>t?.toLocaleLowerCase().includes(term))):slots.value
})
const included=computed(()=>new Set(entries.value.map(row=>row.id)))
const outside=computed(()=>chosen.value.filter(row=>!included.value.has(row.id)))
const slice=48,last=computed(()=>Math.max(1,Math.ceil(entries.value.length/slice)))
const pins=computed(()=>new Set(plan.value.fixed))
const isFixed=computed(()=>picked.value.length>0&&picked.value.every(k=>pins.value.has(k)))
const series=computed(()=>chosen.value.length&&profile(chosen.value[0].work).series||'')
const move=computed(()=>planPlacement(plan.value,keys.value,picked.value,{at:Number(at.value)}))
const allow=computed(()=>props.ready&&picked.value.length>0&&!outside.value.length)
const hasPlan=computed(()=>plan.value.order.some(k=>keysSet.value.has(k)))
const keysSet=computed(()=>new Set(keys.value))
const name=computed(()=>props.family==='comic'?'漫画架':'小说书架')
const targetText=computed(()=>{
 const dest=move.value.slots
 if(!dest.length)return ''
 if(dest.length===1)return '第 '+dest[0]+' 位'
 return '第 '+dest[0]+' 至 '+dest.at(-1)+' 位'+(dest.at(-1)!-dest[0]+1!==dest.length?'，跳过固定作品':'')
})
watch(query,()=>{page.value=1;message.value='';if(grid.value)grid.value.scrollTop=0})
watch(last,n=>{page.value=Math.min(page.value,n)})
watch(keys,()=>{picked.value=picked.value.filter(k=>keysSet.value.has(k))})
async function locate(id:string,focus=false){
 const index=entries.value.findIndex(row=>row.id===id)
 if(index<0)return
 page.value=Math.floor(index/slice)+1
 await nextTick()
 const node=grid.value?.querySelectorAll<HTMLElement>('button[data-slot]')[index%slice]
 node?.scrollIntoView({block:'nearest'})
 if(focus)node?.focus({preventScroll:true})
}
// 重排只跟随原本看得见的书位。浏览别处、翻组和查找都不应把人拉回去。
let anchor:HTMLElement|undefined,observedWidth=0,observedHeight=0
function rememberSlot(){
 const box=grid.value
 // 缩窗引起的滚动事件有时早于 ResizeObserver，此时仍需保留重排前的位置。
 if(!box||box.clientWidth!==observedWidth||box.clientHeight!==observedHeight)return
 const frame=box.getBoundingClientRect()
 const visible=(node:HTMLElement)=>{
  const rect=node.getBoundingClientRect()
  return rect.top<frame.bottom&&rect.bottom>frame.top
 }
 const focused=box.querySelector<HTMLElement>('button[data-slot]:focus')
 anchor=focused&&visible(focused)?focused:
  Array.from(box.querySelectorAll<HTMLElement>('button[data-slot][aria-pressed=true]')).find(visible)
}
const resize=new ResizeObserver(()=>{
 const box=grid.value
 if(!box)return
 observedWidth=box.clientWidth;observedHeight=box.clientHeight
 if(anchor&&box.contains(anchor)&&!dragging.value&&anchor.matches(':focus,[aria-pressed=true]')&&box.scrollHeight>observedHeight){
  anchor.scrollIntoView({block:'nearest',inline:'nearest'})
 }
 rememberSlot()
})
watch([picked,page,entries],rememberSlot,{flush:'post'})
onMounted(()=>{
 if(grid.value)resize.observe(grid.value)
 if(picked.value.length){at.value=chosen.value[0].slot;void locate(seed)}
})
onUnmounted(()=>resize.disconnect())
function flip(n:number){
 page.value=n
 if(grid.value)grid.value.scrollTop=0
}
function select(ids:string[]){
 picked.value=ids
 at.value=chosen.value[0]?.slot??''
 message.value=''
}
function toggle(id:string){select(selected.value.has(id)?picked.value.filter(k=>k!==id):[...picked.value,id])}
function chooseSeries(){
 if(!series.value)return
 select(ordered.value.filter(w=>profile(w).series===series.value).map(workKey))
 if(outside.value.length)review.value?.showModal()
}
function showSelected(){
 const first=chosen.value[0]?.id
 query.value=''
 review.value?.close()
 if(first)void nextTick(()=>locate(first,true))
}
function undo(){
 if(!props.ready)return
 if(!undoLayout(props.family)){message.value='无法撤销，请检查存储空间。';return}
 message.value='已撤销上次整理。'
 if(chosen.value.length){at.value=chosen.value[0].slot;void locate(chosen.value[0].id)}
}
function change(patch:PlacementChange){
 if(!props.ready||!patch.mode&&!allow.value)return
 const dest=targetText.value,first=chosen.value[0]?.id
 const error=placeWorks(props.family,props.works,picked.value,patch)
 if(error){
  if(patch.mode==='reset')resetError.value=error
  else message.value=error
  return
 }
 if(patch.pose)updateStudy(props.family,{poses:true})
 if(patch.mode==='reset')confirming.value?.close()
 message.value=patch.mode==='auto'?'已切回自动排序，可随时恢复。':patch.mode==='reset'?'已重置当前书架的摆放。':
  patch.mode==='manual'?'已恢复手动方案。':patch.at!==undefined?'已移到'+dest+'。':patch.pose?'已改为'+poseNames[patch.pose]+'。':patch.fixed?'已固定所选位置。':'已解除固定。'
 if(first){at.value=chosen.value[0].slot;void locate(first,patch.at!==undefined)}
}
function enterMove(event:KeyboardEvent){
 if(event.isComposing||event.keyCode===229)return
 // 定位后焦点移到新书位，拦截这次回车对新按钮的默认激活。
 event.preventDefault()
 if(!event.repeat)submitMove()
}
function submitMove(){
 if(allow.value&&!move.value.reason)change({at:Number(at.value)})
}
function drag(e:DragEvent,id:string){
 if(pins.value.has(id)||!props.ready){e.preventDefault();return}
 if(!selected.value.has(id))select([id])
 if(!allow.value||picked.value.some(k=>pins.value.has(k))){e.preventDefault();message.value='请先核对筛选外的选择并排除固定作品。';return}
 if(e.dataTransfer){e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','光猫书架')}
 dragging.value=true
}
function drop(n:number){
 if(!dragging.value)return
 over.value='';dragging.value=false;at.value=n
 if(move.value.reason){message.value=move.value.reason;return}
 if(move.value.slots[0]!==n){message.value='第 '+n+' 位已固定，将移到'+targetText.value+'。请核对后点「移动」。';return}
 submitMove()
}
function view(){
 const target=chosen.value[0]||entries.value[0]||slots.value[0]
 if(target)emit('apply','',target.work.id)
}
</script>
<template>
 <section class="cat-placement">
  <div class="placement-top">
   <h3>手动摆放</h3>
   <div class="placement-find"><Search/><input type="search" v-model="query" aria-label="查找待摆放作品" placeholder="书名、作者或系列" @keydown.esc="if(query&&!$event.isComposing){$event.preventDefault();query=''}">
    <button v-if="query" aria-label="清除查找" @click="query=''"><X/></button>
   </div>
   <div class="placement-group">
    <button :disabled="!ready||!canUndo(family)" @click="undo"><RotateCcw/>撤销</button>
    <button v-if="plan.manual" :disabled="!ready" @click="change({mode:'auto'})">切回自动排序</button>
    <button v-else :disabled="!ready||!hasPlan" @click="change({mode:'manual'})">恢复手动方案</button>
    <button :disabled="!ready||!hasPlan" @click="resetError='';confirming?.showModal()">重置摆放</button>
   </div>
  </div>
  <div class="placement-tools">
   <div class="placement-group">
    <button :disabled="!picked.length" @click="review?.showModal()">已选 {{picked.length}}<span v-if="outside.length"> · 筛选外 {{outside.length}}</span></button>
    <button aria-label="取消选择" title="取消选择" :disabled="!picked.length" @click="select([])"><X/></button>
   </div>
   <div class="placement-group poses" role="group" aria-label="摆放姿态">
    <button v-for="(name,p) in poseNames" :key="p" :aria-pressed="!!picked.length&&picked.every(id=>plan.pose[id]===p)" :disabled="!allow" @click="change({pose:p})">{{name}}</button>
   </div>
   <div class="placement-group">
    <button :disabled="!allow" :aria-pressed="isFixed" @click="change({fixed:!isFixed})"><Pin/>{{isFixed?'解除固定':'固定位置'}}</button>
    <button v-if="series" @click="chooseSeries">选择整套</button>
   </div>
   <div class="placement-group placement-target" role="group" :aria-label="'移到'+name+'指定位置'">
    <span>移到第</span><input v-model.number="at" aria-label="指定位置" type="number" min="1" step="1" :max="ordered.length" :disabled="!picked.length" @input="message=''" @keydown.enter="enterMove"><span>位</span>
    <button class="cat-main" :disabled="!allow||!!move.reason" @click="submitMove">移动</button>
   </div>
  </div>
  <div class="placement-summary" role="status">
   <span>{{name}} {{ordered.length}} 部<span v-if="query"> · 命中 {{entries.length}} 部</span> · {{plan.manual?'手动排列':hasPlan?'书架自动排序 · 下方为保留的手动方案':'自动排序'}}</span>
   <button v-if="outside.length" @click="review?.showModal()">核对筛选外的 {{outside.length}} 部</button>
   <span v-else-if="message">{{message}}</span>
   <span v-else-if="!ready">书目未完整载入，暂不能调整。</span>
   <span v-else-if="picked.length===1&&move.reason==='所选作品已经在目标位置。'">当前在第 {{at}} 位 · 按整架编号</span>
   <span v-else-if="move.reason">{{move.reason}}</span>
   <span v-else>按整架编号 · {{move.slots[0]!==at?'目标已固定，实际落在':'将移到'}}{{targetText}}</span>
  </div>
  <div ref="grid" class="cat-slots cat-scroll" @scroll.passive="rememberSlot" @focusin="rememberSlot">
   <button v-for="{work,id,slot} in entries.slice((page-1)*slice,page*slice)" :key="id" :data-slot="slot" :title="work.title"
    :draggable="ready&&!pins.has(id)" :class="{over:over===id}" :aria-pressed="selected.has(id)"
    @dragstart.stop="drag($event,id)" @dragover.prevent.stop="dragging&&(over=id)" @dragend="over='';dragging=false" @drop.stop.prevent="drop(slot)" @click="toggle(id)">
    <small><b>{{slot}}</b> {{poseNames[plan.pose[id]]||'随书房'}} <Pin v-if="pins.has(id)" aria-label="已固定"/><Check v-if="selected.has(id)"/></small>
    <RecentCover :item="work" local-only/><span>{{work.title}}</span>
   </button>
   <div v-if="!entries.length" class="placement-empty">
    <template v-if="ordered.length">没有匹配的作品。<button @click="query=''">清除查找</button></template>
    <template v-else-if="ready">当前书架还没有作品。<button @click="emit('import')">导入{{family==='comic'?'漫画':'书籍'}}</button></template>
   </div>
  </div>
  <footer>
   <div v-if="last>1" class="placement-group">
    <button aria-label="上一组" :disabled="page<=1" @click="flip(page-1)"><ChevronLeft/></button>
    <small>第 {{page}} / {{last}} 组</small>
    <button aria-label="下一组" :disabled="page>=last" @click="flip(page+1)"><ChevronRight/></button>
   </div>
   <button @click="emit('close')">返回原位置</button>
   <button class="cat-main" :disabled="!ordered.length||!ready||!plan.manual||!!outside.length" @click="view">清除筛选，在实体书架查看</button>
  </footer>
  <dialog ref="confirming" class="cat-prompt" aria-label="重置手动摆放" @click.stop @cancel.stop>
   <h3>重置手动摆放？</h3>
   <p>将清除{{name}}可见作品的手动顺序、固定位置和姿态，改用自动排序。可在下一次整理前撤销。</p>
   <p v-if="resetError" role="alert">{{resetError}}</p>
   <div class="cat-actions"><button autofocus @click="confirming?.close()">取消</button><button class="cat-main" :disabled="!ready" @click="change({mode:'reset'})">确认重置</button></div>
  </dialog>
  <dialog ref="review" class="cat-prompt" aria-label="核对选中作品" @click.stop @cancel.stop>
   <h3>已选 {{chosen.length}} 部 · 筛选外 {{outside.length}} 部</h3>
   <div class="cat-scroll">
    <div v-for="row in chosen" :key="row.id" class="cat-line"><span>{{row.slot}}　{{row.work.title}}</span><small v-if="!included.has(row.id)">筛选外</small>
     <button @click="toggle(row.id);if(!picked.length)review?.close()" :aria-label="'取消选择 '+row.work.title"><X/></button></div>
   </div>
   <div class="cat-actions">
    <button @click="review?.close()">返回</button>
    <button v-if="outside.length" @click="select(picked.filter(k=>included.has(k)));review?.close()">排除筛选外的作品</button>
    <button class="cat-main" @click="showSelected">{{query?'清除查找并定位':'定位所选'}}</button>
   </div>
  </dialog>
 </section>
</template>
