<script setup lang="ts" generic="T extends {id:string;title:string;author:string}">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowLeft,BookOpen,ChevronLeft,ChevronRight,Search,X} from 'lucide-vue-next'
import {normalize} from '../book_shelf'
import {roomDisplay,type Scene} from '../shelf_room'
import {shelfSurface} from '../window_palette'

const props=defineProps<{
  items:T[];initial:string;comic?:boolean;paused:boolean;busy:boolean;error:string
  describe:(item:T)=>{line:string;amount:string;progress:number;action:string}
}>()
const emit=defineEmits<{close:[];read:[item:T];detail:[item:T]}>()
const scenes=[{id:'walnut',label:'胡桃书墙'},{id:'oak',label:'白橡展台'},{id:'tide',label:'海上夜航'}] as const
const preference='inkdesk.shelf.room'
const scene=ref<Scene>('walnut')
try{
  const saved=localStorage.getItem(preference)
  scene.value=scenes.find(s=>s.id===saved)?.id??scene.value
}catch{}
const sheet=ref<HTMLDialogElement>(),stage=ref<HTMLElement>(),find=ref<HTMLInputElement>()
const width=ref(0),height=ref(0),motion=ref(false)
const query=ref(''),choice=ref(props.initial),match=ref('')
const term=computed(()=>normalize(query.value))
const results=computed(()=>term.value
  ?props.items.filter(book=>normalize(book.title).includes(term.value)||normalize(book.author).includes(term.value))
  :props.items)
// 搜索有自己的光标，清空后恢复原位。阅读后原列表可能按时间重排，不能靠下标定位。
const index=computed(()=>{
  const id=term.value?match.value:choice.value
  return Math.max(0,results.value.findIndex(b=>b.id===id))
})
const current=computed(()=>results.value[index.value])
const summary=computed(()=>current.value&&props.describe(current.value))
const total=computed(()=>results.value.length)
const display=computed(()=>roomDisplay(scene.value,results.value,index.value,width.value,height.value))
const night=computed(()=>scene.value==='tide')
const paged=computed(()=>!night.value&&total.value>display.value.capacity)
const number=(n:number)=>String(n).padStart(2,'0')
watch(term,()=>{match.value='';motion.value=false},{flush:'sync'})
watch([term,()=>current.value?.id],([search,id])=>{
  // 首个搜索结果也按 ID 留位。原书不再符合筛选时，把焦点交给下一本。
  if(id){
    if(search)match.value=id
    else choice.value=id
  }
  if(stage.value?.contains(document.activeElement))void focusBook()
})
watch(()=>props.busy,busy=>{
  // 请求失败时没有新弹窗接手。原按钮禁用后浏览器会把焦点丢到 body。
  if(!busy&&sheet.value?.open&&document.activeElement===document.body)void focusBook()
},{flush:'post'})
watch(sheet,(el,_,cleanup)=>{
  if(!el)return
  el.showModal()
  shelfSurface.value=el
  const space=stage.value!
  const measure=()=>{
    motion.value=false
    width.value=space.clientWidth
    height.value=space.clientHeight
  }
  measure()
  const observer=new ResizeObserver(measure)
  observer.observe(space)
  cleanup(()=>{
    observer.disconnect()
    if(shelfSurface.value===el)shelfSurface.value=undefined
    el.close()
    resetDrag()
  })
  void focusBook()
},{flush:'post'})
onBeforeUnmount(()=>sheet.value?.close())
async function focusBook(){
  await nextTick()
  if(!sheet.value?.open)return
  const target=stage.value?.querySelector<HTMLButtonElement>('[aria-pressed=true]')||find.value
  target?.focus({preventScroll:true})
}
function changeScene(next:Scene){
  if(scene.value===next)return
  resetDrag()
  scene.value=next
  try{localStorage.setItem(preference,next)}catch{}
}
function choose(i:number,focus=false){
  const item=results.value[i]
  if(!item)return
  if(term.value)match.value=item.id
  else choice.value=item.id
  if(focus)void focusBook()
}
function step(delta:number,focus=false){
  if(total.value<2)return
  choose((index.value+delta+total.value)%total.value,focus)
}
function turnPage(sign:number,focus=false){
  const {capacity}=display.value
  const pages=Math.ceil(total.value/capacity)
  if(pages<=1)return
  const page=(Math.floor(index.value/capacity)+sign+pages)%pages
  choose(Math.min(total.value-1,page*capacity+index.value%capacity),focus)
}
function activate(item:T){
  if(!props.busy&&summary.value?.action&&item.id===current.value?.id)emit('read',item)
}
function cancel(){
  if(query.value){query.value='';find.value?.focus()}
  else emit('close')
}
function keys(e:KeyboardEvent){
  if(e.isComposing||e.defaultPrevented)return
  motion.value=false
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){
    e.preventDefault()
    find.value?.focus()
    find.value?.select()
    return
  }
  if(e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return
  if(e.key==='Escape'){
    e.preventDefault()
    cancel()
    return
  }
  if(props.busy)return
  if(e.target===find.value){
    if(e.key==='Enter'&&current.value){e.preventDefault();void focusBook()}
    return
  }
  if(!current.value)return
  if(e.key==='Home'||e.key==='End')choose(e.key==='Home'?0:total.value-1,true)
  else if(e.key==='ArrowLeft'||e.key==='ArrowRight')step(e.key==='ArrowLeft'?-1:1,true)
  else if(e.key==='ArrowUp'||e.key==='ArrowDown'){
    const delta=(e.key==='ArrowUp'?-1:1)*display.value.columns
    choose(Math.max(0,Math.min(total.value-1,index.value+delta)),true)
  }else if(e.key==='PageUp'||e.key==='PageDown'){
    const sign=e.key==='PageUp'?-1:1
    if(paged.value)turnPage(sign,true)
    else choose(Math.max(0,Math.min(total.value-1,index.value+sign*(night.value?5:display.value.columns))),true)
  }else return
  e.preventDefault()
}

// 越过拖动阈值才接管指针，普通单击仍由原生按钮处理。
let drag:{id:number;x:number;y:number}|undefined
const shift=ref(0)
function beginDrag(e:PointerEvent){
  if(props.busy||!night.value||total.value<2||!e.isPrimary||e.button!==0||(e.target as Element).closest('.room-edge'))return
  drag={id:e.pointerId,x:e.clientX,y:e.clientY}
}
function moveDrag(e:PointerEvent){
  if(drag?.id!==e.pointerId||!stage.value)return
  if(!(e.buttons&1)){resetDrag();return}
  const x=e.clientX-drag.x
  if(!stage.value.hasPointerCapture(e.pointerId)){
    if(Math.abs(x)<8||Math.abs(x)<Math.abs(e.clientY-drag.y))return
    stage.value.setPointerCapture(e.pointerId)
  }
  shift.value=Math.max(-90,Math.min(90,x*.55))
}
function resetDrag(){
  drag=undefined
  shift.value=0
}
function endDrag(e:PointerEvent){
  if(drag?.id!==e.pointerId)return
  const x=e.clientX-drag.x
  const change=stage.value?.hasPointerCapture(e.pointerId)&&Math.abs(x)>Math.min(68,width.value*.06)
  resetDrag()
  if(change)step(x>0?-1:1,true)
}
function sizeCover(event:Event){
  const image=event.target
  if(image instanceof HTMLImageElement)image.toggleAttribute('data-wide',image.naturalWidth>=image.naturalHeight)
}
</script>

<template>
  <dialog v-if="!paused" ref="sheet" class="shelf-room" :data-scene="scene" aria-label="仿真书架"
    :class="{'room-motion':motion}" @cancel.prevent="cancel" @keydown="keys" @pointerdown.capture="motion=true">
    <header class="room-head">
      <div class="room-brand">
        <button type="button" class="room-back" @click="emit('close')"><ArrowLeft/>{{comic?'返回漫画架':'返回书架'}}</button>
        <h1>仿真书架</h1>
      </div>
      <div :inert="busy" role="group" aria-label="书架陈列" class="room-scenes">
        <button v-for="s in scenes" :key="s.id" :aria-pressed="scene===s.id" @click="changeScene(s.id)">{{s.label}}</button>
      </div>
      <label class="room-find" :inert="busy">
        <Search aria-hidden="true"/><input ref="find" v-model="query" placeholder="在架上找书" autocomplete="off"
          aria-label="在架上找书" aria-keyshortcuts="Control+f" title="在当前书架中查找书名或作者（Ctrl + F）"/>
        <button v-if="query" aria-label="清空架内搜索" @click="query='';find?.focus()"><X/></button>
      </label>
    </header>
    <section ref="stage" class="room-stage" :inert="busy" @load.capture="sizeCover" :aria-label="comic?'漫画陈列':'书籍陈列'"
      @pointerdown="beginDrag" @pointermove="moveDrag" @pointerup="endDrag"
      @pointercancel="resetDrag" @lostpointercapture.self="resetDrag" @dragstart.prevent>
      <div v-if="current" :key="scene" class="room-set" :class="{'room-drag':shift}" :style="{'--face':display.face+'px','--tall':display.bookHeight+'px',transform:'translateX('+shift+'px)'}">
        <span v-for="base in display.boards" :key="'ledge'+base" class="room-ledge" :style="{top:base+'px'}" aria-hidden="true"/>
        <button v-for="v in display.books" :key="v.item.id" type="button" class="room-volume" :style="v.style"
          :data-depth="v.depth" :data-cloth="v.seed%9" :aria-pressed="v.index===index" :tabindex="v.index===index?0:-1"
          :aria-label="(v.index===index?summary?.action||'查看详情':'选中')+' '+v.item.title"
          :title="[v.item.title,v.item.author].filter(Boolean).join(' · ')"
          @click="v.index!==index?choose(v.index,true):summary?.action?activate(v.item):emit('detail',v.item)">
          <span v-if="scene==='walnut'" aria-hidden="true" class="room-spine">
            <b>{{v.item.title}}</b><small>{{number(v.index+1)}}</small>
          </span>
          <Transition name="room-turn">
            <span v-if="scene!=='walnut'||v.index===index" class="room-front" aria-hidden="true">
              <slot name="cover" :item="v.item"/>
              <span class="room-plate"><b>{{v.item.title}}</b><small>{{v.item.author}}</small></span>
            </span>
          </Transition>
        </button>
      </div>
      <div v-else class="room-empty" role="status">
        <Search/><h2>{{term?'当前书架没有匹配的作品':'当前书架暂无作品'}}</h2>
        <button v-if="query" @click="query='';find?.focus()">清空搜索</button>
        <button v-else @click="emit('close')">返回</button>
      </div>
      <template v-if="paged||night&&total>1">
        <button v-for="sign in [-1,1]" :key="sign" class="room-edge" :class="sign<0?'room-prev':'room-next'"
          :aria-label="night?(sign<0?'向左选书':'向右选书'):(sign<0?'上一架':'下一架')"
          :title="night?'拖动或按左右方向键选书':(sign<0?'上一架 · Page Up':'下一架 · Page Down')"
          @click="night?step(sign):turnPage(sign)"><ChevronLeft v-if="sign<0"/><ChevronRight v-else/></button>
      </template>
    </section>
    <footer class="room-foot">
      <template v-if="current&&summary">
        <div class="room-nav" :inert="busy">
          <button aria-label="上一本" title="上一本 · ←" :disabled="total<2" @click="step(-1)"><ChevronLeft/></button>
          <button aria-label="下一本" title="下一本 · →" :disabled="total<2" @click="step(1)"><ChevronRight/></button>
          <span class="room-count">{{number(index+1)}} / {{number(total)}}</span>
        </div>
        <div class="room-caption" aria-live="polite" aria-atomic="true">
          <h2 :title="current.title">{{current.title}}</h2>
          <p :title="summary.line">{{summary.line}}</p>
          <div class="room-progress"><progress :value="summary.progress" max="100" aria-label="阅读进度" :aria-valuetext="summary.amount"/>{{summary.amount}}</div>
        </div>
        <div class="room-actions">
          <button :disabled="busy" @click="emit('detail',current)">查看详情</button>
          <button v-if="summary.action" class="room-read" :disabled="busy" @click="activate(current)"><BookOpen/>{{summary.action}}</button>
        </div>
      </template>
      <span v-else class="room-count">00 / 00</span>
      <p v-if="error" class="room-error" role="alert">{{error}}</p>
    </footer>
  </dialog>
</template>

<style scoped src="../shelf-room.css"></style>
