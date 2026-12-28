<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {editionArt,editionFor} from '../edition_art'
import {savedChoice,usePicture,type CoverBook,type CoverChoice} from '../cover_design'
import {coverMode} from '../privacy'
import Cover from './Cover.vue'
const props=defineProps<{book:CoverBook;height:number;turn?:number;tilt?:number;roll?:number;width?:number;ratio?:number;
  lite?:boolean;spineOnly?:boolean;preview?:CoverChoice;ribbon?:boolean}>()
const show=computed(()=>coverMode(props.book,props.book.format==='漫画'?'comic':'novel')==='show')
const choice=computed(()=>props.preview??savedChoice(props.book))
const binding=computed(()=>editionFor(props.book,show.value?choice.value:{}))
const color=ref('')
const picture=computed(()=>show.value&&(usePicture(props.book,choice.value)||choice.value.photo)?props.book.cover_url:null)
watch(picture,()=>{color.value=''},{flush:'sync'})
// 仅读取当前可见且已加载的本机缩略图。隐藏时不创建图片，也不发起第二次请求。
function sample(event:Event){
  const image=event.target
  if(!picture.value||!(image instanceof HTMLImageElement)||image.getAttribute('src')!==picture.value||
    !image.naturalWidth||!image.src.startsWith(location.origin+'/'))return
  const canvas=document.createElement('canvas')
  canvas.width=8;canvas.height=12
  const g=canvas.getContext('2d')
  if(!g)return
  try{
    g.drawImage(image,0,0,8,12)
    const data=g.getImageData(0,0,8,12).data
    const rgb=[0,0,0]
    for(let i=0;i<data.length;i+=4)for(let j=0;j<3;j++)rgb[j]+=data[i+j]
    color.value='#'+rgb.map(x=>Math.round(x/96).toString(16).padStart(2,'0')).join('')
  }catch{color.value=''}
}
const art=computed(()=>{
  const b=binding.value
  if(!picture.value||!color.value)return b
  const bg=color.value,ink=parseInt(bg.slice(1,3),16)*.299+parseInt(bg.slice(3,5),16)*.587+parseInt(bg.slice(5),16)*.114>143?'#161d20':'#fff6e6'
  return {...b,c:1,bg,ink}
})
const spine=computed(()=>show.value?editionArt(art.value,'spine'):'')
const back=computed(()=>show.value?editionArt(art.value,'back'):'')
const geometry=computed(()=>{
  const h=props.height,b=binding.value,d=props.width||Math.max(3,h*b.d/260)
  return {'--w':h*(props.ratio||b.ratio)+'px','--h':h+'px','--d':d+'px','--sx':Math.min(1.74,Math.max(.38,.14117*h/d)),
    '--x':(props.tilt||0)+'deg','--y':(props.turn||0)+'deg','--z':(props.roll||0)+'deg',
    '--cloth':show.value?art.value.bg:'var(--ui-muted)','--bleed':h*([3,6,8].includes(b.c)?.012:.004)+'px'}
})
</script>
<template>
  <span aria-hidden="true" class="bound-volume" :class="['c'+binding.c,{lite}]" :data-material="choice.material" :style="geometry">
    <i v-if="!spineOnly" class="bf front" @load.capture="sample"><Cover v-if="show" :book="book" :preview="preview"/><span v-else class="bound-private"/></i>
    <i v-if="!lite" class="bf spine" v-html="spine"/>
    <template v-if="!spineOnly&&!lite">
      <i class="bf back" v-html="back"/><i class="edge side"/><i class="edge top"/><i class="edge bottom"/>
    </template>
    <i v-if="(ribbon||choice.ribbon)&&show" class="ribbon"/>
  </span>
</template>
<style>
.bound-private{display:block;width:100%;height:100%;background:linear-gradient(90deg,#323f42,#526368 5%,#435254 6%,#455356 97%,#354447)}
.bound-volume{position:absolute;pointer-events:none;left:50%;top:50%;width:var(--w);height:var(--h);display:block;transform-style:preserve-3d;transform:translate(-50%,-50%) rotateZ(var(--z)) rotateX(var(--x)) rotateY(var(--y));transform-origin:center}
.bound-volume i{display:block;position:absolute;font-style:normal}
.bound-volume .bf{width:100%;height:100%;inset:0;background:var(--cloth);backface-visibility:hidden;border-radius:1px 3px 3px 1px;overflow:hidden;box-shadow:inset 1px 0 #fffb,0 .35px .95px #160d0b66}
.bound-volume .bf>svg{width:100%;height:100%;display:block}
.bound-volume .bf:before,.bound-volume .bf:after,.bound-volume .edge:before{content:"";position:absolute;inset:0;pointer-events:none}
.bound-volume .bf:before{background:var(--tex-linen);background-size:197px 197px;opacity:.12;mix-blend-mode:soft-light}
.bound-volume.c3 .bf:before,.bound-volume.c5 .bf:before,.bound-volume.c8 .bf:before{opacity:.53;background-size:182px 182px}
.bound-volume[data-material="paper"] .bf:before{opacity:.04}
.bound-volume[data-material="cloth"] .bf:before{opacity:.74;background-size:152px}
.bound-volume[data-material="hide"] .bf:before{opacity:.58;background-size:82px 124px;mix-blend-mode:multiply;filter:contrast(1.32)}
.bound-volume .front{transform:translateZ(calc(var(--d)/2))}
.bound-volume .back{transform:rotateY(180deg) translateZ(calc(var(--d)/2));border-radius:3px 1px 1px 3px}
.bound-volume .bf:after{background:linear-gradient(90deg,#130b0724,#130b070c 1.9%,#fff3 3.5%,#0001 4.7%,#fff1 5.5%,transparent 13%,transparent 98%,#fff1 99%,#0002);box-shadow:inset 0 1px #fff4,inset 0 -1px #0002,inset 0 -6px 20px #2016140e}
.bound-volume.c3 .front:after,.bound-volume.c6 .front:after,.bound-volume.c8 .front:after,.bound-volume .back:after{background:linear-gradient(90deg,#0005,#ffffff24 2.8%,#07061242 5%,#fff2 6%,transparent 7%,#ffffff08 70%,#00000007 99%,#fffffe4f);box-shadow:inset 0 1px #fff5,inset 0 -2px 2px #07071340,inset 0 0 28px #0001}
.bound-volume .back:after{transform:scaleX(-1)}
.bound-volume .spine{width:var(--d);left:calc((var(--w) - var(--d))/2);transform:rotateY(-90deg) translateZ(calc(var(--w)/2));border-radius:3px 3px 2px 2px;backface-visibility:hidden}
.bound-volume .spine:after{background:linear-gradient(90deg,#080a0b60,#12111116 8%,#fff3 30%,#fff1 43%,transparent 58%,#0001 78%,#070c0a42 96%,#ffffff1f);box-shadow:inset 0 1px 1px #fff5,inset 0 -3px 7px #0c0b0738}
.bound-volume .edge{left:var(--bleed);width:calc(var(--w) - 2 * var(--bleed));top:calc((var(--h) - var(--d))/2);height:var(--d);background:repeating-linear-gradient(0deg,#d7c8af 0,#f8edda 1px,#e3d7c0 2px,#e8dfcc 4px);border:calc(var(--bleed)*.64) solid var(--cloth);box-shadow:inset 0 0 5px #483c2659;backface-visibility:hidden}
.bound-volume .edge.top{transform:rotateX(90deg) translateZ(calc(var(--h)/2 - var(--bleed)))}
.bound-volume .edge.bottom{transform:rotateX(-90deg) translateZ(calc(var(--h)/2 - var(--bleed)))}
.bound-volume .edge.side{width:var(--d);height:calc(var(--h) - var(--bleed)*2);left:calc((var(--w) - var(--d))/2);top:var(--bleed);transform:rotateY(90deg) translateZ(calc(var(--w)/2 - var(--bleed)));background:repeating-linear-gradient(90deg,#d1c8b3 0,#f9f0dc 1px,#e5daca 2px,#efe4cc 4px)}
.bound-volume .edge:before{background:linear-gradient(#7761444d,#fff5 32%,#fff2 65%,#866a4844)}
.bound-volume .ribbon{left:14%;top:98.5%;width:3.35%;height:8%;background:linear-gradient(90deg,#5b191d,#983439 39%,#681921);transform:translateZ(.8px) rotateZ(6deg);clip-path:polygon(0 0,100% 0,100% 100%,50% 76%,0 100%)}
.bound-volume.lite .front{transform:none;box-shadow:-1px 1px #0002,2px 3px 4px #48361c29,5px 10px 13px #45361726}
.bound-volume.lite .ribbon{top:99%;height:6%}
.bound-volume .spine svg text{transform-box:fill-box;transform-origin:center;scale:var(--sx) 1}
.bound-volume .spine svg g text{scale:1}
.bound-volume .bf.front .ink-book-cover{display:block;width:100%;height:100%;aspect-ratio:auto;border-radius:inherit;box-shadow:none}
.bound-volume .bf.front .ink-book-cover::after{display:none}
.bound-volume .bf.front::before{z-index:1;pointer-events:none}
.bound-volume .bf.front::after{z-index:2;pointer-events:none}
.bound-volume .bf.front .ink-book-cover img{object-fit:contain;background:var(--cloth)}
:root[data-texture=flat] .bound-volume .bf:before{background:none}
:root{--tex-linen:url('./../grain-linen.jpg')}
</style>
