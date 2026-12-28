<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {ChevronLeft,ChevronRight,Contrast,Pin,SlidersHorizontal,X} from 'lucide-vue-next'
import type {CoverBook,CoverChoice,WorkshopBook} from '../cover_design'
import {savedChoice,tones,type Tone} from '../cover_design'
import {editionArt,editionFor} from '../edition_art'
import {study} from '../study'
import BoundVolume from './BoundVolume.vue'
import ShelfRoom from './ShelfRoom.vue'
import Cover from './Cover.vue'

const props=defineProps<{
  book:WorkshopBook;collection:WorkshopBook[];neighbours:WorkshopBook[]
  proof:(book:CoverBook)=>CoverChoice;index:number;busy:boolean;compare:boolean
}>()
const emit=defineEmits<{step:[delta:number];use:[choice:CoverChoice];compare:[value:boolean]}>()
const family=computed(()=>props.book.format==='漫画'?'comic':'novel')
const style=computed(()=>props.proof(props.book))
const pose=ref('立体'),angle=ref(24),deep=ref(false),zoom=ref(92)
const poses:Record<string,number>={'正封':0,'书脊':90,'封底':180,'立体':24,'展开':0,'上架看':0}
const pinned=ref<CoverChoice[]>([])
const refine=ref(false)
const swatches:Tone[]=['stone','mint','night','soot','bronze','plum']
function spread(tone:Tone):CoverChoice{
  const [paper,ink]=tones[tone].colors
  return style.value.edition&&style.value.edition!==1?{...style.value,paper,ink}:{...style.value,tone}
}
const face=computed(()=>editionFor(props.book,style.value))
const back=computed(()=>editionArt(face.value,'back')),spine=computed(()=>editionArt(face.value,'spine'))
const stage=ref<HTMLElement>(),width=ref(0),height=ref(0)
let watcher:ResizeObserver|undefined
onMounted(()=>{
  watcher=new ResizeObserver(([entry])=>{width.value=entry.contentRect.width;height.value=entry.contentRect.height})
  watcher.observe(stage.value!)
})
onBeforeUnmount(()=>watcher?.disconnect())
const size=computed(()=>Math.max(60,Math.min(height.value*(pose.value==='立体'?.927:.955),width.value*(pose.value==='立体'?.78:1.12))*zoom.value/100))
const previewSet=computed(()=>{
  const index=props.neighbours.findIndex(b=>b.id===props.book.id)
  const rest=(index>=0?[...props.neighbours.slice(index+1,index+12),...props.neighbours.slice(Math.max(0,index-11),index)]:props.collection)
    .filter(b=>b.id!==props.book.id).slice(0,11)
  return [props.book,...rest]
})
const targets=computed(()=>new Set(props.collection.map(b=>b.id)))
function onShelf(b:WorkshopBook){return targets.value.has(b.id)?props.proof(b):savedChoice(b)}
function poseBook(label:string){
  emit('compare',false)
  refine.value=false
  pose.value=label
  angle.value=poses[label]
}
function pin(){
  const v=style.value
  if(pinned.value.some(c=>JSON.stringify(c)===JSON.stringify(v)))return
  pinned.value=[...pinned.value.slice(-1),{...v}]
  emit('compare',true)
}
let drag:{id:number;x:number;angle:number}|undefined
function move(e:PointerEvent){
  if(!drag||drag.id!==e.pointerId||!e.buttons)return
  angle.value=drag.angle+(e.clientX-drag.x)*.72
  pose.value='旋转'
}
function begin(e:PointerEvent){
  if(e.button!==0||!e.isPrimary)return
  drag={x:e.clientX,id:e.pointerId,angle:angle.value}
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
}
</script>

<template>
  <section class="proof-space" :class="{deep,compare,refine,opened:pose==='展开'&&!compare}">
    <div ref="stage" class="proof-stage">
      <div v-if="compare" class="paired" :style="{'--n':2+pinned.length}">
        <figure><Cover :book="book" /><figcaption>当前</figcaption></figure>
        <figure><Cover :book="book" :preview="style"/><figcaption>候选</figcaption></figure>
        <figure v-for="(item,i) in pinned" :key="i">
          <button :aria-label="'采用候选 '+(i+1)" @click="emit('use',item)"><Cover :book="book" :preview="item"/></button>
          <figcaption>固定 {{i+1}}<button :aria-label="'移除候选 '+(i+1)" @click="pinned.splice(i,1)"><X/></button></figcaption>
        </figure>
      </div>
      <div v-if="!compare&&pose==='展开'" class="binding-tools" aria-hidden="true">
        <i class="measure"/><i class="folder"/><i class="pencil"/><i class="thread"/>
      </div>
      <div v-if="!compare&&pose==='展开'" class="flat-jacket" :style="{'--cover-ratio':face.ratio,'--spine-ratio':face.d/260,'--jacket':face.bg,'--type':face.ink}">
        <span class="flap inner" aria-hidden="true"><b>{{face.imprint||face.title}}</b></span>
        <span v-html="back"/><span v-html="spine"/><Cover :book="book" :preview="style"/>
        <span class="flap" aria-hidden="true">
          <svg class="diagram" viewBox="0 0 95 340" fill="none">
            <path v-for="i in 23" :key="i" :d="'M-5 '+(205+i*3)+' C50 '+(254+i*4)+' 70 '+(125+i*.2)+' 100 '+(85+i*5)" stroke="currentColor" stroke-width=".42"/>
          </svg>
        </span>
      </div>
      <div v-else-if="!compare&&pose!=='上架看'" class="proof-turn" @pointerdown="begin" @pointermove="move"
        @pointercancel="drag=undefined" @lostpointercapture="drag=undefined" @pointerup="drag=undefined">
        <BoundVolume :book="book" :preview="style" :turn="angle" :height="size"
          :tilt="pose==='立体'?42:0" :roll="pose==='立体'?-34:0"/>
      </div>
      <div v-if="compare||pose==='上架看'" class="ink-window proof-shelf" :class="{'is-paired':compare}" inert>
        <ShelfRoom :items="previewSet" :initial="book.id" :family="family" :paused="true" :busy="false" :filtered="false"
          :cover="item=>item" :proof="onShelf" :describe="()=>({line:'',amount:'',action:'',progress:0})"/>
      </div>
    </div>
    <div v-if="!compare&&pose==='展开'" class="sheet-swatches" role="group" aria-label="书衣套色">
      <button v-for="tone in swatches" :key="tone" :aria-label="'书衣套色 · '+tones[tone].name" :disabled="busy"
        :aria-pressed="face.c===1?style.tone===tone:face.bg===tones[tone].colors[0]"
        @click="emit('use',spread(tone))">
        <i :style="{backgroundColor:tones[tone].colors[0],color:tones[tone].colors[1]}"><b>{{face.title}}</b></i>
        <span>{{tones[tone].name}}</span>
      </button>
    </div>
    <div class="proof-dock" role="group" aria-label="样书视角">
      <button v-if="!compare&&pose==='展开'" title="精调书衣" aria-label="精调书衣" :aria-pressed="refine" @click="refine=!refine"><SlidersHorizontal/></button>
      <button v-for="(_,label) in poses" :key="label" type="button" :aria-pressed="!compare&&pose===label"
        :title="label==='上架看'?'预览我的书房 · '+(study[family].name||'当前陈列'):label" @click="poseBook(String(label))">{{label}}</button>
      <button title="切换深浅背景" aria-label="深浅" :aria-pressed="deep" @click="deep=!deep"><Contrast/></button>
      <input v-if="!compare&&pose!=='上架看'&&pose!=='展开'" type="range" v-model.number="zoom" min="53" max="99" aria-label="样书大小">
      <button title="固定当前候选，最多两份" aria-label="固定候选" :disabled="busy" @click="pin"><Pin/></button>
    </div>
    <div v-if="collection.length>1" class="proof-page">
      <button class="compact" aria-label="上一本预览" :disabled="busy" @click="emit('step',-1)"><ChevronLeft/></button>
      <span>{{index+1}} / {{collection.length}}</span>
      <button class="compact" aria-label="下一本预览" :disabled="busy" @click="emit('step',1)"><ChevronRight/></button>
    </div>
  </section>
</template>
<style scoped>
.proof-space{display:grid;position:relative;min-height:0;min-width:0;grid-template-rows:minmax(0,1fr) auto;background-color:#f1ece2;
  background-image:radial-gradient(ellipse at 58% 18%,#fffaf2cf,transparent 84%),var(--tex-linen);background-size:auto,198px;
  background-blend-mode:normal,soft-light;overflow:hidden;container:proof / inline-size;--desk-plate:#faf9f5f2;--desk-text:#212a25;
  --desk-primary:#1b4c41;--desk-reversed:#fff}
.proof-space.deep{background-color:#202422;background-image:linear-gradient(112deg,#161a1966,#20282700),var(--tex-linen);
  --desk-text:#ede9de;--desk-plate:#222d29f5;--desk-primary:#d7bc91;--desk-reversed:#1a2421}
.proof-space.opened{
  background-color:#956038;--desk-plate:#191613ed;--desk-text:#eee6d6;--desk-primary:#bf9363;--desk-reversed:#21130c;
  background-image:radial-gradient(ellipse at 49% 15%,#ffebbd5e,transparent 69%),
    linear-gradient(106deg,#241006c2,transparent 31%,#4223133d 63%,#1c0b04cc),
    repeating-linear-gradient(0deg,#1d0b0347 0 1px,#ffebba33 1px 2px,transparent 3px 173px),
    url('../grain-nut.jpg'),url('../grain-pine.jpg');
  background-size:auto,auto,auto,1230px auto,700px auto;background-blend-mode:normal,normal,normal,overlay,normal
}
.proof-space.opened.deep{background-image:linear-gradient(150deg,#130c08e0,#33211782),url('../grain-nut.jpg');background-blend-mode:normal,normal}
.proof-space.opened .proof-stage{box-shadow:inset 0 7px 32px #1f0f079e}
.binding-tools{position:absolute;inset:0;overflow:hidden;pointer-events:none;filter:drop-shadow(1px 3px 3px #1b0b0580)}
.binding-tools i{position:absolute}
.binding-tools .measure{top:-6px;left:9%;width:64%;height:clamp(12px,3cqh,26px);transform:rotate(-.35deg);background:
 repeating-linear-gradient(90deg,#2c2116aa 0 1px,transparent 1px 40px) bottom / 100% 83%,
 repeating-linear-gradient(90deg,#3d302677 0 1px,transparent 1px 4px) bottom / 100% 34%,
 linear-gradient(#968369,#d1bd9c 58%,#c1ac8a);background-repeat:no-repeat;box-shadow:inset 0 -1px #503d2c,0 1px #d6bb9b}
.binding-tools .folder{width:18%;height:3.1%;right:8%;top:5.5%;border-radius:92% 14% 18% 77%/70% 36% 24% 61%;transform:rotate(-1.6deg);
 background:linear-gradient(#fff3cd,#f3e8cc 35%,#ceb692 82%,#8a6e4f);box-shadow:inset 0 1px 2px #fff3cb,0 2px 0 #5c402ae6}
.binding-tools .pencil{right:12%;top:10.6%;height:4px;width:13%;background:linear-gradient(#2c241a,#553a29,#140b04);transform:rotate(1deg)}
.binding-tools .pencil:before{content:'';position:absolute;inset:0 100% 0 auto;width:13px;background:linear-gradient(90deg,#12100a 28%,#ddc49e 29%);clip-path:polygon(0 50%,100% 0,100% 100%)}
.binding-tools .thread{right:-1.4%;top:6%;width:6%;aspect-ratio:1;transform:rotate(7deg) scaleY(.87);border-radius:50%;background:radial-gradient(circle at 53% 49%,#180c04 16%,#6d4931 23%,#ead3a5 24%,#c7a777 27%,transparent 29%),repeating-radial-gradient(#d7bf99 0 1px,#b9a47d 2px,#d7bb8f 3px);box-shadow:inset 0 -4px 6px #54301b8f,0 8px #ac926a,0 14px #927246,0 18px 6px #27190f98}
@container (max-height:315px){.binding-tools .pencil,.binding-tools .measure{display:none}}
.proof-space.opened .proof-dock{position:absolute;top:43%;left:1.2%;transform:translateY(-50%);flex-direction:column;gap:3px;margin:0;padding:7px 4px;border-radius:4px;font-size:13px}
.proof-space.opened .proof-dock button{padding:5px 7px;border-radius:2px}
.sheet-swatches{display:flex;gap:clamp(12px,2.75cqw,42px);align-items:center;justify-content:center;overflow:auto;min-width:0;
 padding:13px 16px 8px;background:#181614;color:#eee6d6;box-shadow:0 -4px 14px #21120763}
.sheet-swatches button{display:grid;justify-items:center;min-width:0;gap:6px;padding:2px;border:0;background:none;color:inherit;border-radius:0;font-size:13px}
.sheet-swatches button i{width:clamp(60px,8.85cqw,155px);max-width:100%;aspect-ratio:2.12;display:flex;justify-content:flex-end;align-items:center;
 font:500 10px var(--ink-serif);position:relative;background-image:var(--tex-linen);background-blend-mode:soft-light;background-size:106px;
 box-shadow:0 2px 8px #0006,inset 0 0 0 1px #f4e9d721}
.sheet-swatches button i:before{content:"";position:absolute;inset:0 47%;border-inline:1px solid currentColor;opacity:.3}
.sheet-swatches button i b{width:44%;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;text-align:center;font-weight:inherit}
.sheet-swatches button[aria-pressed=true] i,.sheet-swatches button:hover i{outline:2px solid #e2b772;outline-offset:3px}
.proof-stage{height:100%;min-height:0;min-width:0;position:relative;container-type:size}
.proof-turn{position:absolute;inset:0;perspective:1850px;touch-action:none;cursor:grab;filter:drop-shadow(-5px 9px 5px #27190c40) drop-shadow(-16px 28px 17px #28180754)}
.proof-turn:active{cursor:grabbing}
.proof-turn:not(:active) .bound-volume{transition:transform .33s cubic-bezier(.2,.72,.3,1)}
.flat-jacket{
  --span:calc(2.93 * var(--cover-ratio) + var(--spine-ratio));
  position:absolute;inset:0 0 0 5%;margin:auto;display:grid;align-items:stretch;
  height:min(70cqh,calc(85cqw / var(--span)));aspect-ratio:var(--span);
  grid-template-columns:.44fr 1fr calc(100% * var(--spine-ratio) / var(--span)) 1fr .49fr;
  filter:drop-shadow(-3px 5px 3px #170e0a55) drop-shadow(-9px 14px 12px #170b0770)
}
.flat-jacket span,.flat-jacket :deep(svg),.flat-jacket .ink-book-cover{min-width:0;width:100%;height:100%;display:block;border-radius:0;box-shadow:none}
.flat-jacket span{position:relative;overflow:hidden}
.flat-jacket .flap{background:var(--jacket);color:var(--type)}
.flat-jacket .flap.inner{background:linear-gradient(100deg,#ebdcbc,#f5ead7 60%,#c9ad87 99%);color:#584a37;display:grid;place-items:center}
.flat-jacket .flap.inner:before{content:'';position:absolute;inset:10% 24%;border-block:1px solid #94764880}
.flat-jacket :deep(.edition-drawing){background-color:var(--jacket)}
.flat-jacket:after{content:'';position:absolute;inset:0;pointer-events:none;background:linear-gradient(104deg,#fff9df22,transparent 38%,#05060525),var(--tex-linen) center/171px;mix-blend-mode:soft-light;opacity:.6}
.flat-jacket .flap.inner b{writing-mode:vertical-rl;font:500 clamp(10px,1.6cqh,20px)/1.65 var(--ink-serif);max-height:80%;letter-spacing:.18em;overflow:hidden}
.flat-jacket .flap svg{opacity:.54}
.flat-jacket span:after{content:"";position:absolute;inset:0;pointer-events:none;
 background:linear-gradient(90deg,#39201245,transparent 3% 96%,#fffbdf24 99%,#31140733),var(--tex-linen);
 background-size:auto,200px;mix-blend-mode:soft-light;box-shadow:inset 2px 0 3px #0f08032e,inset -1px 0 #ffebcf4d}
@media(max-height:620px){
 .proof-space.opened .proof-dock{gap:1px;padding:3px}
 .proof-space.opened .proof-dock button{min-height:24px;padding:3px 6px}
 .sheet-swatches{padding:7px 9px 4px}
 .sheet-swatches button i{width:68px}
}
@container proof (max-width:680px){
 .proof-space.opened .proof-dock{position:static;transform:none;flex-direction:row;justify-content:center;margin:0;border-radius:0;flex-wrap:wrap}
 .proof-space.opened{grid-template-rows:minmax(0,1fr) auto auto}
 .flat-jacket{inset:0}
 .sheet-swatches{gap:5px}
 .sheet-swatches button i b{visibility:hidden}
}
.proof-stage .proof-shelf.ink-window{display:flex;width:auto;height:auto;min-width:0;min-height:0;position:absolute;inset:4%;background:none;border:1px solid #74695538;box-shadow:0 9px 20px #1f191124;overflow:hidden}
.proof-stage .proof-shelf.is-paired{inset:61% 6% 2%}
.paired{position:absolute;inset:5% 6% 41%;display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:4%;align-items:end;justify-content:center}
.paired figure{margin:0;min-width:0;display:flex;flex-direction:column;align-items:center;gap:14px;height:100%;justify-content:end}
.paired figure>button,.paired figure>.ink-book-cover{width:min(100%,29cqh);padding:0;background:none;border:none;box-shadow:4px 9px 12px #24170842}
.paired figcaption{display:flex;align-items:center;gap:5px;height:30px;justify-content:center;white-space:nowrap;color:var(--desk-text)}
.paired figcaption button,.proof-space .proof-page button,.proof-space .proof-dock button{display:inline-flex;align-items:center;justify-content:center;border-radius:21px;color:var(--desk-text);border:0;background:none;padding:6px 13px;font-size:inherit;white-space:nowrap;min-height:31px}
.proof-page,.proof-dock{position:relative;z-index:3;margin:4px auto 18px;display:flex;align-items:center;justify-content:center;gap:3px;background:var(--desk-plate);color:var(--desk-text);
  border-radius:32px;padding:6px 10px;box-shadow:0 6px 18px #2c1e142e,0 0 0 1px #4a3a2319;font-size:clamp(14px,1.62cqw,19px)}
.proof-page{font-size:13px;padding:1px;position:absolute;top:12px;left:16px;font-variant-numeric:tabular-nums}
.proof-dock input{width:clamp(70px,10cqw,120px);accent-color:var(--desk-primary);margin:0 7px}
.proof-dock button:hover,.proof-page button:hover{background:#818a8029}
.proof-space .proof-dock button[aria-pressed=true]{background:var(--desk-primary);color:var(--desk-reversed)}
.proof-space button svg{width:17px;height:17px}
@container proof (max-width:690px){.proof-space .proof-dock button{padding:4px 8px}.proof-dock input{display:none}.proof-dock{gap:1px;padding:4px 7px;margin-bottom:10px}.proof-page{top:2px;left:6px}}
@container proof (max-width:416px){.proof-dock{flex-wrap:wrap;width:96%}.proof-space .proof-dock button{padding:3px 6px}}
@media(prefers-reduced-motion:reduce){.proof-turn .bound-volume{transition:none!important}}
:root[data-motion=reduce] .proof-turn .bound-volume{transition:none!important}
</style>
