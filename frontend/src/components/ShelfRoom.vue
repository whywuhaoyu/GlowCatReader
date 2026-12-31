<script setup lang="ts" generic="T extends RoomWork">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {ArrowLeft,ChevronLeft,ChevronRight,BookOpen,BookMarked,Check,Palette,RotateCw,Shuffle} from 'lucide-vue-next'
import {showStudio} from '../catalogue'
import {roomDisplay,type RoomWork} from '../shelf_room'
import {rooms,studyFor,studyImmersive,type Study} from '../study'
import {headland,night} from '../edition_art'
import {api} from '../api'
import {previewLines} from '../desk'
import {novelPath} from '../online'
import BookBack from './BookBack.vue'
import type {ChapterContent,ReadingTarget} from '../book_types'
import {canShow,coverMode,curtainOpen,shield,type Family} from '../privacy'
import {printedTitle,type CoverBook,type CoverChoice} from '../cover_design'
import BoundVolume from './BoundVolume.vue'
import emptyPrint from '../harbor-cat.svg?inline'

const props=defineProps<{
  items:T[];initial:string;family:Family;catalogueOrder?:()=>string[]|undefined;previewStudy?:Study;paused:boolean;busy:boolean;filtered:boolean;walking?:boolean
  picked?:ReadonlySet<string>;unavailable?:(item:T)=>boolean
  cover:(item:T)=>CoverBook;proof?:(item:T)=>CoverChoice|undefined
  describe:(item:T)=>{line:string;amount:string;progress:number;action:string}
}>()
const emit=defineEmits<{check:[event:MouseEvent,item:T];choose:[id:string];read:[item:T];detail:[item:T];more:[event:MouseEvent,item:T];
  workshop:[item:T];clear:[];import:[];jump:[item:T,target:ReadingTarget];frame:[item:T,chapter:string,page:number,offset?:number,half?:'left'|'right',review?:boolean]}>()
const pref=computed(()=>props.previewStudy??studyFor(props.family))
const batchBar=ref<HTMLElement>()
const stage=ref<HTMLElement>(),room=ref<HTMLElement>(),width=ref(0),height=ref(0)
const choice=ref(props.initial),rotation=ref<number>(),returning=ref(false)
const total=computed(()=>props.items.length)
const index=computed(()=>Math.max(0,props.items.findIndex(item=>item.id===choice.value)))
const current=computed(()=>props.items[index.value])
const summary=computed(()=>current.value&&props.describe(current.value))
function openRecord(){if(current.value)showStudio(props.family,current.value.id,'藏书卡',props.catalogueOrder?.())}
const display=computed(()=>roomDisplay(props.items,index.value,Math.max(230,width.value),Math.max(160,height.value),pref.value,props.family,props.cover,props.proof))
const active=computed(()=>display.value.books.find(b=>b.b.id===current.value?.id))
const lifted=computed(()=>rotation.value!==undefined&&!!active.value)
const reverse=computed(()=>lifted.value&&Math.cos(rotation.value!*Math.PI/180)<-.45)
const measureH=computed(()=>Math.min(height.value*(reverse.value?.726:.722),width.value*.91))
const engraving=computed(()=>display.value.engraved?headland(width.value,Math.min(height.value*.18,128)):'')
const moon=computed(()=>pref.value.decorate&&(display.value.r===3||pref.value.room===3)
    ?night(width.value*.054,height.value*.084,width.value*.892,height.value*.547):'')
const number=(n:number)=>String(n).padStart(2,'0')
const record=computed(()=>!props.proof&&pref.value.style==='B'&&!studyImmersive.value)
const excerpt=ref('')
const readable=computed(()=>current.value&&!props.paused&&!curtainOpen.value&&!shield.value&&
  canShow(current.value,props.family,'library')&&coverMode(current.value,props.family)==='show')
const readTitle=computed(()=>{
  if(!readable.value||!current.value||props.picked)return
  const title=active.value?printedTitle(active.value.b.book):current.value.title
  return title.startsWith('《')?title:'《'+title+'》'
})
const details=computed(()=>readable.value?(current.value?.description?.trim()||excerpt.value):'')
// 复用本地章节的只读入口。只取卷首，不提前透露后文，不记进度，不访问远程书源。
watch(()=>{
  if(!readable.value||props.family!=='novel'||(!reverse.value&&!record.value)||current.value.description?.trim())return
  const b=props.cover(current.value)
  if((b.format==='txt'||b.format==='epub')&&!current.value.id.startsWith('web-'))return current.value.id
},(id,_,cleanup)=>{
  excerpt.value=''
  if(!id)return
  const request=new AbortController()
  const timer=window.setTimeout(async()=>{
    try{
      const result=await api<ChapterContent>(novelPath(id)+'/chapters/0',undefined,request.signal)
      if(request.signal.aborted||current.value?.id!==id||!readable.value)return
      const line=previewLines(result.text.slice(0,1024),result.title)
      const glyphs=Array.from(line)
      if(line)excerpt.value='「'+glyphs.slice(0,84).join('')+(glyphs.length>84?'…':'')+'」'
    }catch{/* 文件暂不可用时，保留题录和阅读位置。 */}
  },220)
  cleanup(()=>{clearTimeout(timer);request.abort()})
},{immediate:true,flush:'sync'})
const note=computed(()=>{
  const author=current.value?.author,line=summary.value?.line
  if(!author||!line)return line
  if(line===author)return ''
  const prefix=author+' · '
  return line.startsWith(prefix)?line.slice(prefix.length):line
})
const canDress=computed(()=>current.value&&coverMode(current.value,props.family)==='show')
let closeTimer=0
let restoreIndex=0
function resetPreview(){
  clearTimeout(closeTimer)
  rotation.value=undefined
  returning.value=false
  drag=undefined;shift.value=0
}
function choose(item?:T,focus=false){
  if(!item||props.busy||props.paused)return
  resetPreview()
  choice.value=item.id
  restoreIndex=index.value
  emit('choose',item.id)
  if(focus)void focusBook()
}
watch(()=>props.initial,id=>{if(id&&id!==choice.value){resetPreview();choice.value=id}})
watch(()=>props.items,items=>{
  if(!items.length){resetPreview();return}
  if(!items.some(b=>b.id===choice.value)){
    resetPreview()
    choice.value=items[Math.min(items.length-1,restoreIndex)].id
    if(!props.proof)emit('choose',choice.value)
  }
  restoreIndex=index.value
})
watch(()=>[pref.value.room,pref.value.layout,pref.value.spacing,pref.value.style],(n,p)=>{
  if(n.some((v,i)=>v!==p[i]))resetPreview()
})
async function focusBook(){
  await nextTick()
  stage.value?.querySelector<HTMLButtonElement>('.room-book.here')?.focus({preventScroll:true})
}
function step(delta:number,focus=true){
  if(total.value<2)return
  choose(props.items[((index.value+delta)%total.value+total.value)%total.value],focus)
}
function turnPage(sign:number){
  const {capacity,pages,frameNo,columns}=display.value
  if(pages<=1){step(sign*Math.min(columns,Math.max(1,total.value-1)));return}
  const page=(frameNo+sign+pages)%pages
  choose(props.items[Math.min(page*capacity+index.value%capacity,total.value-1)],true)
}
function stroll(){
  const eligible=props.items.filter(item=>item.id!==choice.value&&canShow(item,props.family,'random'))
  if(eligible.length)choose(eligible[Math.floor(Math.random()*eligible.length)],true)
}
function preview(angle=44){
  if(props.picked||!current.value||props.busy||props.paused)return
  clearTimeout(closeTimer)
  returning.value=false
  rotation.value=angle
  void nextTick(()=>stage.value?.querySelector<HTMLElement>('.room-pivot')?.focus({preventScroll:true}))
}
watch(()=>!!props.picked,on=>{
  if(on){studyImmersive.value=false;resetPreview()}
})
// 用书脊顶部而不是包围框左上角做落点。横放书与箱中书取实际可见的边。
function markPosition(p:typeof display.value.books[number]){
  if(p.flatLay&&p.hit)return {left:'50%',top:'50%'}
  if(p.tab)return {left:'calc(50% + var(--tab-x))',top:'calc(50% + var(--tab-y))'}
  const roll=p.rz*Math.PI/180,tilt=p.rx*Math.PI/180
  const depth=p.ry===90?p.b.ratio*p.h/2:p.z/2
  const rise=p.h/2*Math.cos(tilt)+depth*Math.sin(tilt)
  return {left:'calc(50% + '+rise*Math.sin(roll)+'px)',top:'calc(50% - '+rise*Math.cos(roll)+'px)'}
}
function pick(event:MouseEvent,item:T){
  if(props.busy||props.paused||Math.abs(shift.value)>0)return
  // 勾选不切主书。艺术展台、倾斜书堆等会随主书重新排布，连点时不能把另一本移到指针下。
  if(props.picked||(!props.proof&&!props.walking&&(event.ctrlKey||event.metaKey||event.shiftKey))){
    if(!props.unavailable?.(item))emit('check',event,item)
    return
  }
  const selected=current.value?.id===item.id
  choose(item,true)
  const {r,poster}=display.value
  if(selected||(!poster&&r!==3&&r!==5))preview()
}
function putBack(){
  if(!lifted.value||returning.value)return
  returning.value=true
  const finish=()=>{resetPreview();void focusBook()}
  if(document.documentElement.dataset.motion==='reduce'||matchMedia('(prefers-reduced-motion: reduce)').matches)finish()
  else closeTimer=window.setTimeout(finish,207)
}
function jump(target:ReadingTarget){
 if(!current.value||!readable.value||props.busy)return
 resetPreview()
 emit('jump',current.value,target)
}
function frame(chapter:string,page:number,offset?:number,half?:'left'|'right',review=false){
 if(!current.value||!readable.value||props.busy)return
 resetPreview()
 emit('frame',current.value,chapter,page,offset,half,review)
}
function action(type:'read'|'detail'|'workshop'){
  const item=current.value
  if(!item||props.busy||props.paused)return
  resetPreview()
  emit('choose',item.id)
  if(type==='workshop')emit('workshop',item)
  else if(type==='read'&&summary.value.action)emit('read',item)
  else emit('detail',item)
}
function keys(e:KeyboardEvent){
  if(props.paused||e.defaultPrevented||e.isComposing||e.ctrlKey||e.metaKey||e.altKey||
    (e.target as Element)?.closest('input,select,textarea,[contenteditable]')||document.querySelector('dialog[open],:popover-open'))return
  if(e.key==='Escape'&&lifted.value){e.preventDefault();putBack();return}
  if(!current.value||props.busy||e.shiftKey)return
  const browsing=(e.target===document.body||(e.target as Element)?.closest('.room-book,.room-edge,.room-turner,.room-stepper,.room-pivot'))
  if(!browsing)return
  if(e.key==='Home'||e.key==='End')choose(props.items[e.key==='Home'?0:total.value-1],true)
  else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    const sign=e.key==='ArrowLeft'?-1:1
    if(lifted.value)rotation.value!+=sign*45
    else step(sign)
  }else if(e.key==='ArrowUp'||e.key==='ArrowDown'){
    const jump=(e.key==='ArrowUp'?-1:1)*display.value.columns
    choose(props.items[Math.max(0,Math.min(total.value-1,index.value+jump))],true)
  }else if(e.key==='PageUp'||e.key==='PageDown')turnPage(e.key==='PageUp'?-1:1)
  else if((e.target as Element)?.closest('.room-turner,.room-stepper,.room-edge'))return
  else if(props.picked)return // 保留按钮原生 Enter、空格和组合选择，不打开书。
  else if(e.key==='Enter')action('read')
  else if(e.code==='Space'){
    if(lifted.value)putBack()
    else preview(3)
  }else return
  e.preventDefault()
}
let drag:{id:number;x:number;y:number;rotation?:number}|undefined
const shift=ref(0)
function beginDrag(e:PointerEvent){
  if(props.busy||props.paused||!e.isPrimary||e.button!==0||!current.value||(e.target as Element).closest('.room-edge,.room-turner,.room-summary'))return
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,rotation:rotation.value}
}
function moveDrag(e:PointerEvent){
  if(drag?.id!==e.pointerId||!stage.value)return
  if(!(e.buttons&1)){resetDrag();return}
  const x=e.clientX-drag.x
  if(!stage.value.hasPointerCapture(e.pointerId)){
    if(Math.abs(x)<8||Math.abs(x)<Math.abs(e.clientY-drag.y))return
    // 触摸从封面移交给场景时，封面的 lostpointercapture 会冒泡。仅场景自身失去捕获时重置。
    stage.value.setPointerCapture(e.pointerId)
  }
  if(drag.rotation!==undefined)rotation.value=drag.rotation+x*.81
  else shift.value=Math.max(-90,Math.min(90,x*.55))
}
function resetDrag(){drag=undefined;shift.value=0}
function endDrag(e:PointerEvent){
  if(drag?.id!==e.pointerId)return
  const x=e.clientX-drag.x
  const change=drag.rotation===undefined&&stage.value?.hasPointerCapture(e.pointerId)&&Math.abs(x)>Math.min(68,width.value*.06)
  resetDrag()
  if(change)step(x>0?-1:1)
}
let observer:ResizeObserver|undefined
onMounted(()=>{
  const el=stage.value!
  const measure=()=>{width.value=el.clientWidth;height.value=el.clientHeight}
  measure()
  observer=new ResizeObserver(measure)
  observer.observe(el)
  restoreIndex=index.value
  window.addEventListener('keydown',keys,true)
})
onBeforeUnmount(()=>{
  observer?.disconnect()
  window.removeEventListener('keydown',keys,true)
  clearTimeout(closeTimer)
})
defineExpose({focusBook,preview,stroll,batchBar})
</script>
<template>
  <section ref="room" class="study-room" :class="{'with-record':record,'has-back':reverse,'is-immersive':studyImmersive}" :aria-label="rooms[pref.room]">
    <div ref="stage" class="room-scene" :class="['lay'+display.r,'space'+pref.room,{poster:display.poster,dense:pref.spacing==='dense',dragging:!!shift}]"
      :data-wood="pref.wood" :data-edge="pref.edge" :data-warmth="pref.warmth"
      :style="{'--shift':shift+'px','--light':pref.light+'%'}" @pointerdown="beginDrag" @pointermove="moveDrag" @pointerup="endDrag" @pointercancel="resetDrag" @lostpointercapture.self="resetDrag">
      <div v-if="engraving" class="engraved"><div v-html="engraving"/><b>{{pref.name||rooms[0]}}</b></div>
      <svg v-if="pref.decorate&&display.r===2&&pref.room===2" class="room-leaves" aria-hidden="true" viewBox="0 0 360 300">
        <g v-for="(a,i) in [-9,21,53]" :key="a" :transform="'translate(0 '+(i*34)+') rotate('+a+') scale('+(1-i*.16)+')'">
          <path d="M-12 0Q90 35 144 104T304 176Q211 174 140 110T-12 13Z"/>
          <g v-for="n in 9" :key="n" :transform="'translate('+(n*29)+' '+(n*20)+') rotate('+(n%2?-32+n*3:70+n*5)+')'">
            <path d="M0 0Q28-21 89-9Q33 10 0 0Z"/>
          </g>
        </g>
      </svg>
      <div v-if="moon" class="room-night" v-html="moon"/>
      <i v-for="(part,i) in display.boards" :key="i" :class="part.kind" :style="part.style" aria-hidden="true"/>
      <span v-if="pref.decorate&&pref.plaque&&display.r===1&&!display.poster&&!pref.poses" class="cabinet-label" aria-hidden="true">{{pref.name||rooms[pref.room]}}</span>
      <span v-for="(slip,i) in display.slips" :key="'label'+i" class="slip" :style="slip.style">{{slip.text}}</span>
      <span v-for="item in display.labels" :key="'print'+item.id" :style="item.style" class="plabel">{{number(item.index)}} 《{{item.title}}》</span>
      <button v-for="p in display.books" :key="p.b.id" class="room-book" type="button" :style="p.style"
        :class="{'upright-spine':p.ry===90&&!p.stacked&&!p.crate,'bin-volume':p.crate,'laid-volume':p.flatLay,'resting-volume':p.stacked&&p.rx!==0,wrapped:p.wrapped,here:p.b.id===current?.id,vacant:lifted&&p.b.id===current?.id,stacked:p.stacked}"
        :data-work="p.b.id" :role="picked?'checkbox':undefined" :aria-checked="picked?.has(p.b.id)"
        :aria-disabled="picked&&unavailable?.(p.b.item)||undefined" :aria-pressed="picked?undefined:p.b.id===current?.id" :tabindex="!lifted&&p.b.id===current?.id?0:-1"
        :aria-description="picked?'用方向键换书，按空格勾选或取消。':undefined"
        :aria-label="picked?(unavailable?.(p.b.item)?'网络书籍需单独管理：':family==='novel'?'选择书籍：':'选择漫画：')+p.b.item.title:[p.b.item.title,p.b.item.author].filter(Boolean).join('，')"
        :title="picked&&unavailable?.(p.b.item)?'网络书籍需单独管理':[p.b.item.title,p.b.item.author].filter(Boolean).join(' · ')"
        :inert="lifted" :disabled="busy" @dragstart.prevent @click="pick($event,p.b.item)" @contextmenu.prevent="!picked&&!paused&&!busy&&(choose(p.b.item),emit('more',$event,p.b.item))">
        <BoundVolume v-if="!lifted||p.b.id!==current?.id" :book="p.b.book" :preview="proof?.(p.b.item)" :height="p.h" :turn="p.ry" :roll="p.rz" :tilt="p.rx" :width="p.z"
          :ratio="p.b.ratio" :lite="p.flat" :spine-only="p.ry===90&&!p.rx&&!p.b.book.cover_url"
          :ribbon="pref.trace&&p.ry!==90&&describe(p.b.item).progress>0&&describe(p.b.item).progress<100"/>
        <em v-if="picked&&!unavailable?.(p.b.item)" class="room-check" :style="markPosition(p)" aria-hidden="true"><Check v-if="picked.has(p.b.id)"/></em>
        <em v-else-if="!picked&&p.b.id===current?.id&&!lifted" class="selection-tab" aria-hidden="true"/>
      </button>
      <div v-if="lifted&&active&&current" class="room-inspect" :class="{returning,reverse}" @click.self="putBack">
        <div class="room-pivot" tabindex="0" :style="{'--home-x':active.x-.5*width+'px','--home-y':active.y-height*.455+'px','--home-size':active.h/measureH,'--home-angle':active.ry+'deg','--home-roll':active.rz+'deg','--home-tilt':active.rx+'deg','--now-angle':(rotation||0)+'deg'}">
          <BoundVolume :book="active.b.book" :height="measureH" :turn="rotation" :tilt="reverse?-11:-6" :width="reverse?Math.max(measureH*.145,measureH*active.b.d/260):undefined" :ribbon="pref.trace&&summary&&summary.progress>0&&summary.progress<100"/>
        </div>
        <div v-if="reverse" class="room-turner compact">
          <button aria-label="向左旋转" @click="rotation=(rotation||0)-30"><ChevronLeft/></button>
          <input aria-label="旋转角度" type="range" min="0" max="360" :value="((rotation||0)%360+360)%360" @input="rotation=Number(($event.target as HTMLInputElement).value)">
          <button aria-label="向右旋转" @click="rotation=(rotation||0)+30"><ChevronRight/></button>
          <button @click="rotation=3">正封</button>
        </div>
        <div v-else class="room-turner">
          <button @click="putBack" title="归位（Esc）"><ArrowLeft/>归位</button>
          <button @click="rotation=3">正封</button><button @click="rotation=54">斜侧</button>
          <button @click="rotation=149">封底</button><button @click="rotation=(rotation||0)+45" title="旋转书籍" aria-label="旋转书籍"><RotateCw/></button>
          <button v-if="!walking&&canDress" aria-label="封面工坊" title="封面工坊" @click="action('workshop')"><Palette/></button>
          <button class="room-read" @click="action('read')">{{summary.action?'翻开':'详情'}}</button>
        </div>
      </div>
      <i v-if="pref.warmth||pref.light!==100" class="room-light" aria-hidden="true"/>
      <div v-if="!current" class="room-empty" role="status">
        <img v-if="!filtered&&pref.decorate&&display.r===0" alt="" :src="emptyPrint" draggable="false">
        <BookOpen v-else/>
        <strong>{{filtered?'没有符合条件的作品':family==='comic'?'从第一部漫画开始':'从第一本书开始'}}</strong>
        <p>{{walking?'换一种条件，或返回原来的陈列。':filtered?'试试清空搜索或切回全部藏书。':family==='comic'?'导入本地漫画，按原有页序阅读。':'导入本地 TXT、EPUB 或 PDF，原文件留在原处。'}}</p>
        <button class="room-read" :disabled="busy" @click="filtered?emit('clear'):emit('import')">{{walking?'返回原陈列':filtered?'查看全部':family==='comic'?'导入漫画':'导入图书'}}</button>
      </div>
      <template v-if="!proof&&!lifted&&display.pages>1">
        <button class="room-edge left" aria-label="上一架" title="上一架 · Page Up" @click="turnPage(-1)"><ChevronLeft/></button>
        <button class="room-edge right" aria-label="下一架" title="下一架 · Page Down" @click="turnPage(1)"><ChevronRight/></button>
      </template>
    </div>
    <BookBack v-if="current&&summary&&reverse&&!proof" @studio="openRecord" :family="family" :work-id="current.id" :title="current.title" :author="current.author"
      :amount="summary.amount" :line="note" :action="summary.action" :details="details" :allowed="!!readable" :plaque="pref.plaque"
      @read="action('read')" @detail="action('detail')" @jump="jump" @frame="frame" @close="putBack"/>
    <aside v-else-if="current&&summary&&!studyImmersive&&!proof" class="room-record" :class="{aside:record}" :inert="!!picked" aria-label="选中作品">
      <div class="room-stepper">
        <button :disabled="total<2" aria-label="上一本" @click="step(-1)"><ChevronLeft/></button>
        <span>{{number(index+1)}} / {{number(total)}}</span>
        <button :disabled="total<2" aria-label="下一本" @click="step(1)"><ChevronRight/></button>
      </div>
      <button class="room-title" @click="preview(3)" :title="current.title">{{active?printedTitle(active.b.book):current.title}}</button>
      <span v-if="current.author" class="room-byline" :title="current.author">{{current.author}}</span>
      <p v-if="record&&details" class="room-desc">{{details}}</p>
      <div class="room-progress" role="progressbar" aria-label="阅读进度" :aria-valuenow="Math.round(Math.min(100,Math.max(0,summary.progress)))" :style="{'--percent':Math.min(100,Math.max(0,summary.progress))+'%'}"></div>
      <div class="room-location">
        <span class="room-chapter" :title="note">{{note}}</span>
        <span class="room-amount" :title="summary.amount">{{summary.amount}}</span>
      </div>
      <div class="room-actions">
        <button v-if="summary.action" class="room-read" :disabled="busy" :data-tooltip="readTitle"
          :aria-label="readTitle?summary.action+' '+readTitle:undefined" @click="action('read')">{{summary.action}}</button>
        <button :disabled="busy" @click="action('detail')">查看详情</button>
      </div>
      <div v-if="!walking" class="room-secondary">
        <button title="私人藏书 · 藏书卡与收藏" aria-label="藏书卡与收藏" :disabled="busy" @click="openRecord"><BookMarked/></button>
        <button v-if="canDress" title="封面工坊" aria-label="封面工坊" @click="action('workshop')"><Palette/></button>
        <button v-if="total>1" title="随意逛逛" aria-label="随意逛逛" @click="stroll"><Shuffle/></button>
      </div>
    </aside>
    <!-- 共用原有题录的网格位置和尺寸，整理前后不改变可见册数、页码和封面落点。 -->
    <div v-if="!proof&&!walking" v-show="picked" ref="batchBar" class="room-batch-dock" :class="{aside:record&&!!current}"/>
  </section>
</template>
<style src="../shelf-room.css"></style>
