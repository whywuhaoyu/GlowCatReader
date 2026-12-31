<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {ChevronLeft,ChevronRight,Contrast,Pin,SlidersHorizontal,X} from 'lucide-vue-next'
import type {CoverBook,CoverChoice,WorkshopBook} from '../cover_design'
import {effectiveChoice,tones,type Tone} from '../cover_design'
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
function resetPose(){pose.value='立体';angle.value=24;zoom.value=92;refine.value=false}
const refine=ref(false)
const swatches:Tone[]=['stone','mint','night','soot','bronze','plum']
function spread(tone:Tone):CoverChoice{
  const [paper,ink]=tones[tone].colors
  return style.value.edition&&style.value.edition!==1?{...style.value,paper,ink}:{...style.value,tone}
}
const face=computed(()=>editionFor(props.book,style.value))
// 摄影画册竖立展示，露出右侧切口。拖动从当前可见角度起算，避免起手跳到另一侧。
const album=computed(()=>face.value.c===4&&(pose.value==='立体'||pose.value==='画册旋转'))
const turn=computed(()=>album.value&&pose.value==='立体'?-32:angle.value)
const back=computed(()=>editionArt(face.value,'back')),spine=computed(()=>editionArt(face.value,'spine'))
const stage=ref<HTMLElement>(),width=ref(0),height=ref(0)
let watcher:ResizeObserver|undefined
onMounted(()=>{
  watcher=new ResizeObserver(([entry])=>{width.value=entry.contentRect.width;height.value=entry.contentRect.height})
  watcher.observe(stage.value!)
})
onBeforeUnmount(()=>watcher?.disconnect())
const size=computed(()=>{
  const oblique=pose.value==='立体'
  const available=Math.min(height.value*(album.value ? .845 : oblique ? .927 : .955),
    width.value*(album.value ? .95 : oblique ? .78 : 1.12))
  return Math.max(60,available*zoom.value/100)
})
const previewSet=computed(()=>{
  const index=props.neighbours.findIndex(b=>b.id===props.book.id)
  const rest=(index>=0?[...props.neighbours.slice(index+1,index+12),...props.neighbours.slice(Math.max(0,index-11),index)]:props.collection)
    .filter(b=>b.id!==props.book.id).slice(0,11)
  return [props.book,...rest]
})
const targets=computed(()=>new Set(props.collection.map(b=>b.id)))
function onShelf(b:WorkshopBook){return targets.value.has(b.id)?props.proof(b):effectiveChoice(b)}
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
  pose.value=album.value?'画册旋转':'旋转'
}
function begin(e:PointerEvent){
  if(e.button!==0||!e.isPrimary)return
  drag={x:e.clientX,id:e.pointerId,angle:turn.value}
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
}
</script>

<template>
  <section class="proof-space" :class="{deep,compare,refine,opened:pose==='展开'&&!compare}">
    <div ref="stage" class="proof-stage">
      <div v-if="compare" class="paired" :class="{four:pinned.length===2}" :style="{'--n':2+pinned.length}">
        <figure><Cover :book="book" /><figcaption>当前</figcaption></figure>
        <figure class="draft"><Cover :book="book" :preview="style"/><figcaption>草稿</figcaption></figure>
        <figure v-for="(item,i) in pinned" :key="i">
          <button :aria-label="'采用候选 '+(i+1)" @click="emit('use',item)"><Cover :book="book" :preview="item"/></button>
          <figcaption>固定候选 {{i+1}}<button :aria-label="'移除候选 '+(i+1)" @click="pinned.splice(i,1)"><X/></button></figcaption>
        </figure>
      </div>
      <div v-if="!compare&&pose==='展开'" class="bench-scale" aria-hidden="true">
        <i v-for="n of 6" :key="n">{{(n-1)*100}}</i>
      </div>
      <div v-if="!compare&&pose==='展开'" class="proof-spread" :data-edition="face.c" :data-material="style.material"
        :style="{'--cover-ratio':face.ratio,'--spine-ratio':face.d/260,'--jacket':face.bg}">
        <div class="flat-jacket" :class="{'album-sheet':face.c===4&&!face.v&&!style.photo}">
          <span class="endpaper" aria-hidden="true"/>
          <Cover :book="book" :preview="style"/>
          <span class="proof-spine" v-html="spine"/><span v-html="back"/>
        </div>
        <Cover class="loose-proof" :book="book" :preview="style"/>
      </div>
      <div v-else-if="!compare&&pose!=='上架看'" class="proof-turn" :class="{album}" @pointerdown="begin" @pointermove="move"
        @pointercancel="drag=undefined" @lostpointercapture="drag=undefined" @pointerup="drag=undefined">
        <BoundVolume :book="book" :preview="style" :turn="turn" :height="size"
          :tilt="album?-18:pose==='立体'?42:0" :roll="pose==='立体'&&!album?-34:0"/>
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
      <button v-if="!compare&&pose!=='上架看'&&pose!=='展开'" @click="resetPose" title="还原角度和缩放">归位</button>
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
.proof-space.opened{background:#382317;--desk-plate:#191613ed;--desk-text:#eee6d6;--desk-primary:#bf9363;--desk-reversed:#21130c}
/* 把纸样和工具固定在同一块台面上。尺规占据工作区的边缘，不挡住画面。 */
.proof-space.opened .proof-stage{
  isolation:isolate;background:url('../binding-bench.jpg') center/100% 100% no-repeat;
  box-shadow:inset 0 0 40px #2513044a
}
.proof-space.opened .proof-stage:after{content:'';position:absolute;inset:0;pointer-events:none;
  background:linear-gradient(101deg,#23160913 13%,transparent 31% 50%,#130b0316 57%,transparent 68% 78%,#25130016)}
.proof-space.opened.deep .proof-stage:before{content:'';position:absolute;inset:0;background:#1a100991}
.bench-scale{position:absolute;inset:0 0 auto 0;height:clamp(14px,2.6cqh,22px);display:flex;align-items:flex-start;
  justify-content:space-between;padding-inline:5.5% 3.5%;background:#29231ecf;color:#d6c9ad;font:10px/1.3 var(--font-ui)}
.bench-scale:after,.bench-scale:before{content:'';position:absolute;pointer-events:none}
.bench-scale:after{inset:58% 0 0;background:repeating-linear-gradient(90deg,#b3a387a3 0 1px,transparent 1px .76cqw)}
.bench-scale:before{left:0;top:100%;height:100cqh;width:clamp(10px,1.2cqw,20px);
  background:repeating-linear-gradient(#a79479ba 0 1px,transparent 1px .76cqw) right/54% 100% no-repeat,#29231ed6}
.bench-scale i{font-style:normal;letter-spacing:.1em;text-shadow:0 1px 1px #281707}
.bench-scale i:nth-child(4){color:#efbc73}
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
.proof-turn.album{perspective:4200px;filter:drop-shadow(2px 4px 2px #190e0730) drop-shadow(15px 21px 15px #2a1e1048)}
.proof-turn.album :deep(.edge){
 filter:grayscale(.82);border:0;box-shadow:inset 0 1px 0 #fff6,inset 0 -1px 0 #120b047a
}
.proof-turn.album :deep(.edge.side){
 background:linear-gradient(90deg,transparent 89%,#1b1b1b 90%),repeating-linear-gradient(90deg,#efede7 0,#dbd9d1 2px,#f4f3ec 3px,#e1dfd7 7px,#cbc9c0 8px,#ebe8e1 10px)
}
.proof-turn.album :deep(.edge.top){
 background:linear-gradient(0deg,transparent 87%,#262528 88%),repeating-linear-gradient(#f8f6ec,#dedbd0 3px,#eeeae1 5px)
}
.proof-turn.album :deep(.edge.top:before){background:linear-gradient(0deg,#fff3,#fff5 55%,#ffffff00 80%);box-shadow:inset 0 3px 7px #0906033a}
.proof-turn.album :deep(.front:after){
 background:linear-gradient(90deg,#1a1919 0,#353434 2.8%,#11100f 4%,#06040131 4.7%,transparent 7.5%),linear-gradient(130deg,#fff2,transparent 48%,#0001)
}
.proof-turn.album :deep(.edge.side:before){background:linear-gradient(90deg,#160e069e,#231c1074 29%,#221e1755 86%,#14120b81),repeating-linear-gradient(91deg,#07071124,transparent 3px 6px)}
.proof-turn:active{cursor:grabbing}
.proof-turn:not(:active) .bound-volume{transition:transform .33s cubic-bezier(.2,.72,.3,1)}
.proof-spread{
  --span:calc(3.78 * var(--cover-ratio) + var(--spine-ratio));
  position:absolute;inset:2% 0 0 4%;margin:auto;aspect-ratio:var(--span);
  height:min(53cqh,calc(81cqw / var(--span)));
  display:grid;grid-template-columns:calc(100% * (2.69 * var(--cover-ratio) + var(--spine-ratio)) / var(--span)) 1fr;
  column-gap:calc(100% * .14 * var(--cover-ratio) / var(--span));grid-template-rows:minmax(0,1fr);
}
.flat-jacket{
  position:relative;display:grid;grid-template-columns:.69fr 1fr calc(100% * var(--spine-ratio) / (2.69 * var(--cover-ratio) + var(--spine-ratio))) 1fr;
  min-width:0;grid-template-rows:minmax(0,1fr);background:var(--jacket);
  box-shadow:-1px 1px 1px #110b0694,0 3px 3px #1b0b0099,1px 9px 6px #20130573,7px 23px 18px #1d0d0080
}
.flat-jacket:before{content:'';position:absolute;left:24%;right:3%;bottom:-6.2%;height:8%;z-index:-1;
 background:#19090180;filter:blur(11px)}
.flat-jacket>span,.flat-jacket :deep(svg.edition-drawing),.proof-spread .ink-book-cover{
 min-width:0;width:100%;height:100%;display:block;border-radius:0;box-shadow:none}
.flat-jacket>span{position:relative;overflow:hidden}
/* 衬纸、布面与印相纸分开打光。书衣和单张校样使用同一套印版，压槽只留在装订处。 */
.flat-jacket .endpaper{
 border:clamp(2px,.34cqw,6px) solid var(--jacket);border-right:0;border-radius:2px 1px 0 2px;
 background:linear-gradient(92deg,#41270e1c,transparent 12% 64%,#412f1117 76%,#fffdf56b 79%,#54350914 96%,#3c261a30),
  linear-gradient(178deg,#f9f6e8,#e9e1cf 63%,#d9ceba);
 box-shadow:inset 0 0 3px #2d1b0961,inset -3px 0 6px #170d0328
}
.flat-jacket .endpaper:before,.flat-jacket>span:after,.flat-jacket:after,.proof-spread .ink-book-cover:before{
 content:'';position:absolute;inset:0;pointer-events:none
}
.flat-jacket .endpaper:before{
 background:var(--tex-stock) 59% 46%/cover;mix-blend-mode:multiply;opacity:.6
}
.flat-jacket .endpaper:after{
 background:linear-gradient(90deg,#60481e1c,transparent 1%,#fff8 1.4%,transparent 2.6% 74%,#96764b24 77%,#fffcf987 78.1%,#97795418 78.8%,transparent 81%),
   linear-gradient(180deg,transparent 95%,#765c3814 95.5%,#fff3 96%,transparent 97%);
 box-shadow:inset 5px 6px 14px #3a28111a
}
.proof-space .proof-spread .ink-book-cover:before,.flat-jacket>span:nth-child(n+3):after,
.flat-jacket.album-sheet>span:last-child:before{
 background:var(--binding-surface,var(--tex-stock) center/286px);opacity:var(--binding-strength,.36);
 mix-blend-mode:var(--binding-blend,multiply);z-index:1
}
.proof-spread .ink-book-cover:after,.flat-jacket>span:last-child:before{
 content:'';position:absolute;inset:0;pointer-events:none;z-index:2;
 background:linear-gradient(90deg,#fff1de28,transparent 2% 95%,#110e0e28 99%,#0106074f);
 box-shadow:inset 1px 1px 1px #fff2,inset 0 -1px 2px #1d0e0442
}
.flat-jacket>span:last-child:before{transform:scaleX(-1)}
.flat-jacket>.proof-spine{
  --sx:clamp(.38,calc(.14117 / var(--spine-ratio)),1.74);
 z-index:1;box-shadow:-1px 2px 4px #0e0e0a80,1px 1px 4px #0e0e0aa3;transform:scaleY(1.006);border-radius:4%
}
.flat-jacket>span:nth-child(3):before{
 content:'';position:absolute;inset:0;pointer-events:none;
 background:linear-gradient(90deg,#02060978,#0a101621 7%,#ffffff0a 17%,#fbfbf418 50%,#0001 91%,#0006)
}
.flat-jacket:after{
 background:linear-gradient(101deg,#271c121f,transparent 35%,#060b0f13 48%,#fbf3dc10 59%,transparent 68%,#25170e0d 93%);
 z-index:2
}
.proof-space .album-sheet>span:nth-child(3):before{background:linear-gradient(90deg,#0007,#10100e33 21%,#ffffff09 62%,#0008)}
/* 只在展开打样时标裁切线，照片本身、保存结果和书架不带标记。 */
.proof-space .album-sheet>span:is(.ink-book-cover,:last-child):after{
 opacity:1;mix-blend-mode:normal;--rule:#ad572a42;
 background:linear-gradient(90deg,transparent 7%,var(--rule) 7% calc(7% + 1px),transparent 0 93%,var(--rule) 93% calc(93% + 1px),transparent 0),
   linear-gradient(transparent 5%,var(--rule) 5% calc(5% + 1px),transparent 0 95%,var(--rule) 95% calc(95% + 1px),transparent 0)
}
.proof-spread .loose-proof{
 align-self:end;height:95%;
 box-shadow:-1px 1px #e4d7bf,0 2px 2px #2113065c,2px 7px 7px #24120261,5px 13px 16px #2e160b59
}
.proof-spread .loose-proof.ink-book-cover:after{
 background:linear-gradient(102deg,#fff2db05,#fbf2e620 28%,#ffefde0d 49%,#f9f8f630 63%,#f1ead809 82%,#120b0421);
 box-shadow:inset 0 0 0 1px #ffffff26,inset 0 -1px 1px #291c0c28
}
:root[data-texture=flat] .proof-spread{--tex-stock:none}
:root[data-texture=flat] .flat-jacket:after,:root[data-texture=flat] .proof-spread .loose-proof:after{background:none}
@media(max-height:620px){
 .proof-space.opened .proof-dock{gap:1px;padding:3px}
 .proof-space.opened .proof-dock button{min-height:24px;padding:3px 6px}
 .sheet-swatches{padding:7px 9px 4px}
 .sheet-swatches button i{width:68px}
}
@container proof (max-width:680px){
 .proof-space.opened .proof-dock{position:static;transform:none;flex-direction:row;justify-content:center;margin:0;border-radius:0;flex-wrap:wrap}
 .proof-space.opened{grid-template-rows:minmax(0,1fr) auto auto}
 .proof-spread{inset:1% 0 0 2%;height:min(53cqh,calc(92cqw / var(--span)))}
 .sheet-swatches{gap:5px}
 .sheet-swatches button i b{visibility:hidden}
}
.proof-stage .proof-shelf.ink-window{display:flex;width:auto;height:auto;min-width:0;min-height:0;position:absolute;inset:4%;background:none;border:1px solid #74695538;box-shadow:0 9px 20px #1f191124;overflow:hidden}
.proof-stage .proof-shelf.is-paired{inset:61% 6% 2%}
.paired{position:absolute;inset:5% 6% 41%;display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:4%;align-items:end;justify-content:center}
.paired figure{margin:0;min-height:0;min-width:0;display:flex;flex-direction:column;align-items:center;gap:14px;height:100%;justify-content:end}
.paired figure>button,.paired figure>.ink-book-cover{width:min(100%,29cqh);padding:0;background:none;border:none;box-shadow:4px 9px 12px #24170842}
.paired .draft>.ink-book-cover{outline:2px solid var(--desk-primary);outline-offset:5px}
.paired .draft figcaption{color:var(--desk-primary);font-weight:650}
.paired figcaption{display:flex;align-items:center;gap:5px;height:30px;justify-content:center;white-space:nowrap;color:var(--desk-text)}
.paired figcaption button,.proof-space .proof-page button,.proof-space .proof-dock button{display:inline-flex;align-items:center;justify-content:center;border-radius:21px;color:var(--desk-text);border:0;background:none;padding:6px 13px;font-size:inherit;white-space:nowrap;min-height:31px}
.proof-page,.proof-dock{position:relative;z-index:3;margin:4px auto 18px;display:flex;align-items:center;justify-content:center;gap:3px;background:var(--desk-plate);color:var(--desk-text);
  border-radius:32px;padding:6px 10px;box-shadow:0 6px 18px #2c1e142e,0 0 0 1px #4a3a2319;font-size:clamp(14px,1.62cqw,19px)}
.proof-page{font-size:13px;padding:1px;position:absolute;top:12px;left:16px;font-variant-numeric:tabular-nums}
.proof-dock input{width:clamp(70px,10cqw,120px);accent-color:var(--desk-primary);margin:0 7px}
.proof-dock button:hover,.proof-page button:hover{background:#818a8029}
.proof-space .proof-dock button[aria-pressed=true]{background:var(--desk-primary);color:var(--desk-reversed)}
.proof-space button svg{width:17px;height:17px}
@container proof (max-width:800px){
 .proof-space .proof-dock button{padding:4px 8px;min-height:32px}
 .proof-dock{flex-wrap:wrap;max-width:96%;gap:2px;padding:4px 7px;margin-bottom:10px;border-radius:12px}
 .proof-page{top:2px;left:6px}
 .paired figcaption{font-size:13px;gap:2px}
 .paired figcaption button{padding:4px}
}
@container proof (max-width:560px){
 .proof-space:not(.opened) .proof-dock{gap:1px;padding-inline:5px}
 .proof-space:not(.opened) .proof-dock button{padding-inline:5px;min-width:30px}
 .proof-dock input{margin-inline:3px}
}
@container proof (max-width:510px){
 .proof-stage .proof-shelf.ink-window.is-paired{display:none}
 .paired{inset:3% 5%;gap:3%;grid-auto-rows:minmax(0,1fr)}
 .paired figure{gap:10px;justify-content:center}
 .paired figure>button,.paired figure>.ink-book-cover{width:min(92%,38cqh)}
 .paired.four{grid-template-columns:repeat(2,minmax(0,1fr))}
 .paired.four figure>button,.paired.four figure>.ink-book-cover{width:min(88%,20cqh)}
}
@container proof (max-width:416px){.proof-dock{flex-wrap:wrap;width:96%}.proof-space .proof-dock button{padding:3px 6px}}
@media(prefers-reduced-motion:reduce){.proof-turn .bound-volume{transition:none!important}}
:root[data-motion=reduce] .proof-turn .bound-volume{transition:none!important}
</style>
