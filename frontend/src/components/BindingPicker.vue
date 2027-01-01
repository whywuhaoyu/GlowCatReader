<script setup lang="ts">
import {computed,nextTick,ref} from 'vue'
import {Check} from 'lucide-vue-next'
import {allSeries,allTones,bindingFor,seriesNames,tones,type CoverBook,type CoverChoice} from '../cover_design'
import {editionArt,editionFor,editionNames,editionPrints,representative} from '../edition_art'
import Cover from './Cover.vue'
import BoundVolume from './BoundVolume.vue'
import AppSelect from './AppSelect.vue'

const props=defineProps<{book:CoverBook;choice:CoverChoice;art:boolean;gallery?:boolean;mix?:CoverChoice[]}>()
const emit=defineEmits<{browse:[id:number];apply:[choice:CoverChoice];set:[patch:CoverChoice]}>()
const edition=computed(()=>props.choice.edition||1)
const sample=computed(()=>({...props.book,cover_url:null}))
const names=editionNames.slice(1)
const spines=computed(()=>props.gallery?names.map((_,i)=>editionArt(editionFor(sample.value,representative(i+1)),'spine')):[])
const notes=['','主题插画与套色','宽留白与清爽字排','布面与烫金海图','海岸摄影与图窗','竖排题签与装订线','书脊依卷序联景','分镜与醒目刊头','贴票与纪念印章']
const variants=computed(()=>edition.value===1?allSeries.map(series=>({name:seriesNames[series],choice:{series} as CoverChoice})):
  editionPrints[edition.value].map((name,print)=>({name,choice:{edition:edition.value,print} as CoverChoice})))
const materials=[{value:'',label:'随版式'},{value:'cloth',label:'亚麻布面'},{value:'paper',label:'纸面'},{value:'hide',label:'皮纹'}] as const
const picker=ref<HTMLElement>()
const same=(a:CoverChoice,b:CoverChoice)=>a.series?b.series===a.series:b.edition===a.edition&&(b.print||0)===(a.print||0)
const visibleStyle=computed(()=>!props.gallery&&edition.value===1&&!props.choice.series?
  {series:bindingFor(props.book,props.choice).series}:props.choice)
const proofTitle=computed(()=>{
  if(!props.art)return '按每本书的题名自动搭配'
  const variant=variants.value.find(v=>same(v.choice,props.choice))
  return [editionNames[edition.value],variant?.name].filter(Boolean).join(' · ')
})
function chosen(style:CoverChoice){
  return props.mix?props.mix.some(c=>same(style,c)):props.art&&same(style,visibleStyle.value)
}
function move(event:KeyboardEvent){
  if(event.ctrlKey||event.altKey||event.metaKey||event.isComposing||event.keyCode===229)return
  if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key))return
  const group=event.currentTarget as HTMLElement
  const buttons=Array.from(group.querySelectorAll<HTMLButtonElement>('button'))
  const start=buttons.indexOf(event.target as HTMLButtonElement)
  if(start<0)return
  event.preventDefault()
  const columns=getComputedStyle(group).gridTemplateColumns.split(' ').length
  const index=event.key==='Home'?0:event.key==='End'?buttons.length-1:
    start+(event.key==='ArrowUp'?-columns:event.key==='ArrowDown'?columns:event.key==='ArrowLeft'?-1:1)
  buttons[Math.max(0,Math.min(buttons.length-1,index))]?.focus()
}
function select(style:CoverChoice){
  if(props.gallery)emit('apply',style)
  else emit('set',style.series?{series:style.series,variant:undefined}:{print:style.print})
}
function includesCategory(id:number){
  return props.mix?props.mix.some(c=>(c.edition||1)===id):props.art&&edition.value===id
}
function browse(id:number,event:MouseEvent){
  emit('browse',id)
  reveal(event.detail===0)
}
function reveal(focus:boolean){
  void nextTick(()=>{
    const el=picker.value
    if(!el)return
    if(!props.gallery){
      el.querySelector('.press-current')?.scrollIntoView({block:'nearest'})
      return
    }
    // 默认样书下方有固定操作区。让选中款或首款完整可见，键盘选类时直接接着选款。
    const sample=el.querySelector<HTMLButtonElement>('.press-samples [aria-current=true]')||
      el.querySelector<HTMLButtonElement>('.press-samples [aria-pressed=true]')||
      el.querySelector<HTMLButtonElement>('.press-samples button')
    if(focus)sample?.focus({preventScroll:true})
    const heading=el.querySelector<HTMLElement>('.press-current')
    const bar=el.closest('.cover-preferences')?.querySelector('footer')
    // 已在视口内的校样不跳动。切换类别后，保留标题和返回入口，并让当前款露出底栏。
    if(!sample||!bar)return
    const edge=bar.getBoundingClientRect().top
    const box=sample.getBoundingClientRect()
    if(box.top>=8&&box.bottom+8<=edge)return
    heading?.scrollIntoView({block:'start'})
    if(sample.getBoundingClientRect().bottom+8>edge)sample.scrollIntoView({block:'center'})
  })
}
defineExpose({reveal})
function returnToTypes(){
  const current=picker.value?.querySelector<HTMLButtonElement>('[data-cover-edition="'+edition.value+'"]')
  current?.focus({preventScroll:true})
  current?.scrollIntoView({block:'center'})
}
</script>
<template>
  <div ref="picker" class="binding-picker" :class="{gallery}">
    <div class="binding-layout">
      <div class="binding-catalog">
        <div class="binding-types" role="group" aria-label="装帧类别" @keydown="move">
          <button v-for="(name,i) in names" :key="name" type="button" :data-cover-edition="i+1"
            :aria-pressed="edition===i+1&&art" :aria-label="name"
            :aria-description="mix?(includesCategory(i+1)?'已加入混搭':'未加入混搭'):undefined" @click="browse(i+1,$event)">
            <span v-if="gallery" class="sample-volume" aria-hidden="true">
              <i v-html="spines[i]"/>
              <Cover :book="sample" :preview="representative(i+1)"/>
            </span>
            <span>{{name}}</span>
            <small v-if="gallery">{{notes[i+1]}}</small>
            <Check v-if="includesCategory(i+1)" aria-hidden="true"/>
          </button>
        </div>
        <slot/>
        <div class="press-current">
          <strong>{{editionNames[edition]}}</strong>
          <small>{{variants.length}} 款{{mix?' · 点选版式加入或移出混搭':''}}</small>
          <button v-if="gallery" type="button" class="link press-back" @click="returnToTypes">返回类别</button>
        </div>
        <div class="press-samples" :class="{classics:edition===1}" role="group" @keydown="move" :aria-label="edition===1?'装帧系列':'版式'">
          <button v-for="item in variants" :key="item.name" :aria-label="item.name" :title="item.name"
            :aria-current="mix&&same(item.choice,choice)?'true':undefined" :aria-pressed="chosen(item.choice)" @click="select(item.choice)">
            <Cover :book="sample" :preview="{...item.choice,tone:choice.tone}"/>
            <span>{{item.name}}</span><Check v-if="chosen(item.choice)" aria-hidden="true"/>
          </button>
        </div>
        <small v-if="edition===4&&!choice.photo">这里使用随软件提供的海岸样图。{{gallery?'原有图片仍会保留。':'有原图时可在图片选项中改用原图取景。'}}</small>
      </div>
      <div class="binding-proof">
        <template v-if="gallery">
          <div class="proof-header"><h3>装帧校样</h3><small>{{mix?(chosen(choice)?'已加入混搭':'尚未加入'):art?'当前试样':'自动搭配'}}</small></div>
          <figure>
            <div class="proof-book"><BoundVolume :book="sample" :preview="art?choice:{series:bindingFor(sample,{},[]).series}" :height="202" :turn="-16" :tilt="1"/></div>
            <figcaption>{{proofTitle}}</figcaption>
          </figure>
          <p v-if="mix&&!chosen(choice)" class="proof-hint">选一个版式加入混搭，再调整配色和材质。</p>
        </template>
        <div class="binding-finish" v-if="!mix||chosen(choice)">
          <strong v-if="gallery" class="ink-title">{{edition===1?'封面配色':'纸墨套色'}}</strong>
          <div v-if="edition===1" class="binding-inks" role="group" aria-label="封面配色">
            <button :aria-pressed="!choice.tone" @click="emit('set',{tone:undefined})">随款</button>
            <button v-for="id in allTones" :key="id" :aria-label="tones[id].name" :title="tones[id].name"
              :style="{background:tones[id].colors[0],color:tones[id].colors[1]}" :aria-pressed="choice.tone===id" @click="emit('set',{tone:id})">
              <Check v-if="choice.tone===id"/>
            </button>
          </div>
          <div class="press-option">材质
            <AppSelect :model-value="choice.material||''" :options="materials" label="装帧材质" @update:model-value="emit('set',{material:$event||undefined})"/>
          </div>
          <div v-if="edition!==1&&gallery" class="binding-inks" role="group" aria-label="纸墨套色">
            <button :aria-pressed="!choice.paper" @click="emit('set',{paper:undefined,ink:undefined})">随款</button>
            <button v-for="id in allTones" :key="id" :aria-label="tones[id].name" :title="tones[id].name"
              :style="{background:tones[id].colors[0],color:tones[id].colors[1]}" :aria-pressed="choice.paper===tones[id].colors[0]"
              @click="emit('set',{paper:tones[id].colors[0],ink:tones[id].colors[1]})">
              <Check v-if="choice.paper===tones[id].colors[0]"/>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
<style scoped>
.binding-picker{display:grid;min-width:0;grid-template-columns:minmax(0,1fr);gap:14px;container-type:inline-size}
.binding-layout,.binding-catalog,.binding-proof{display:contents}
.binding-types,.press-samples{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.binding-picker .binding-types button,.binding-picker .press-samples button{
  position:relative;display:flex;justify-content:center;align-items:center;white-space:normal;line-height:1.45;
  min-width:0;gap:6px;text-align:center;min-height:36px;padding:6px 8px;border:1px solid var(--ui-line);
  font-size:var(--desk-small);background:var(--ui-control);color:var(--ui-ink);text-wrap:balance
}
.binding-picker .binding-types button{padding-inline:5px 19px}
.binding-picker :is(.binding-types,.press-samples) button:focus-visible{outline:2px solid var(--ui-focus);outline-offset:2px;scroll-margin-block:14px 112px}
.binding-picker :is(.binding-types,.press-samples) button:enabled:hover{background:var(--ui-hover);border-color:var(--ui-muted)}
.binding-picker :is(.binding-types,.press-samples) button[aria-pressed=true]{
  color:var(--ui-accent);background:var(--chosen);border-color:var(--ui-accent);box-shadow:inset 0 0 0 1px var(--ui-accent)
}
.binding-picker :is(.binding-types,.press-samples) button>svg{
  position:absolute;right:4px;top:50%;transform:translateY(-50%);width:14px;height:14px;stroke-width:2.4
}
.binding-picker .press-current,.press-option,.binding-inks{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;min-width:0}
.binding-picker .press-current{line-height:1.5;border-top:1px solid var(--ui-line);padding-top:12px;scroll-margin:12px}
.binding-picker .press-current strong{font-size:var(--desk-book)}
.binding-picker .press-samples{grid-template-columns:repeat(auto-fit,minmax(5.6em,1fr));gap:8px}
.binding-picker .press-samples button{flex-direction:column;justify-content:flex-start;background:transparent;border-color:transparent;padding:6px}
.binding-picker .press-samples button>.ink-book-cover{width:min(100%,76px)}
.binding-picker .press-samples button>svg,.binding-picker.gallery .binding-types button>svg{
  transform:none;top:4px;right:4px;background:var(--ui-accent);color:var(--ui-on-accent);border-radius:3px;width:18px;height:18px;padding:2px
}
.binding-finish{display:grid;grid-template-columns:minmax(0,1fr);gap:12px}
.press-option .app-select{width:64%;min-width:124px}
.binding-inks{justify-content:flex-start;gap:8px}
.binding-inks button{min-height:32px;min-width:32px;border:1px solid var(--ui-line);padding:4px}
.binding-inks button[aria-pressed=true]{outline:2px solid var(--ui-accent);outline-offset:1px}
.binding-inks button:focus-visible{outline:3px double var(--ui-focus);outline-offset:3px}
.gallery .binding-layout{
 display:grid;grid-template-columns:minmax(0,1fr) minmax(17em,29%);gap:clamp(22px,2.6cqw,36px);align-items:start
}
.gallery .binding-catalog,.gallery .binding-proof{display:grid;min-width:0;gap:14px;grid-template-columns:minmax(0,1fr)}
.gallery .binding-proof{
 position:sticky;top:16px;padding-left:clamp(18px,2.2cqw,28px);border-left:1px solid var(--ui-line)
}
.gallery .proof-header{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
.gallery .proof-header h3{font:600 var(--desk-subtitle)/1.45 var(--ink-serif);margin:0}
.gallery .proof-header small,.gallery .proof-hint,.gallery figcaption{
 font:400 var(--desk-small)/1.55 var(--font-ui);color:var(--ui-muted);text-wrap:pretty
}
.gallery figure{
 min-width:0;margin:0;border-radius:5px;border:1px solid var(--ui-line);padding:4px 10px 12px;
 background:color-mix(in srgb,var(--ui-accent) 5%,var(--ui-page))
}
.gallery figcaption{text-align:center;color:var(--ui-ink)}
.gallery .proof-book{height:252px;position:relative;perspective:940px}
.gallery .proof-book :deep(.front){box-shadow:4px 10px 17px #1b150e40}
.gallery .binding-types{grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.gallery .binding-catalog{gap:12px}
.binding-picker.gallery .binding-types button{padding:10px 8px;flex-direction:column;justify-content:flex-start;gap:4px}
.gallery .binding-types button>span:not(.sample-volume){font-size:var(--desk-size);font-weight:600}
.gallery .binding-types small{font-size:var(--desk-small);color:var(--ui-muted)}
.gallery .binding-types button[aria-pressed=true] small{color:inherit}
.gallery .binding-types button:not([aria-pressed=true]):not(:hover){background:transparent}
.gallery .sample-volume{display:flex;position:relative;width:clamp(64px,9cqw,82px);margin:0 auto 5px;box-shadow:1px 6px 10px #2c241d30}
.gallery .sample-volume .ink-book-cover{width:100%}
.gallery .sample-volume i{position:absolute;inset:0 100% 0 -11%;transform:skewY(-15deg);transform-origin:right;border-radius:2px 0 0 2px;overflow:hidden;filter:brightness(.8)}
.gallery .sample-volume i :deep(svg){display:block;width:100%;height:100%}
.gallery .press-current small{margin-right:auto;color:var(--ui-muted);font-size:var(--desk-small)}
.gallery .press-current .press-back{font-size:var(--desk-small);padding-inline:8px;min-height:32px}
.gallery .binding-inks{gap:8px;display:grid;grid-template-columns:repeat(6,minmax(0,1fr))}
.gallery .binding-inks button{padding:3px;min-width:0;min-height:36px;white-space:nowrap}
.gallery .binding-inks button:first-child{font-size:var(--desk-small);grid-column:span 2}
.gallery .binding-inks button svg{width:17px;height:17px}
.gallery .press-samples{grid-template-columns:repeat(auto-fit,minmax(6.25em,1fr))}
.gallery .ink-title{font-size:var(--desk-size);font-weight:500}
.gallery .press-option{gap:12px;grid-row:3;border-top:1px solid var(--ui-line);padding-top:14px}
.gallery .binding-finish .app-select{width:max(60%,8em)}
@media(max-height:760px){
 .gallery .sample-volume{width:72px;margin-bottom:4px}

 .gallery .binding-proof{top:8px;gap:9px}
 .gallery .proof-book{height:185px}
 .gallery .proof-book :deep(.bound-volume){scale:.78;transform-origin:0 0}
 .gallery .press-option{padding-top:10px}
}
@container(max-width:58em){
 .gallery .binding-layout{grid-template-columns:minmax(0,1fr);gap:18px}
 .gallery .binding-proof{
  position:static;padding:16px 0 0;border:0;border-top:1px solid var(--ui-line);
  grid-template-columns:minmax(0,44fr) minmax(0,56fr);gap:10px 24px;align-items:center
 }
 .gallery .proof-header{grid-column:1/-1}
 .gallery .binding-types button{gap:4px}
 .gallery .sample-volume{width:68px}
}
@container(max-width:46em){
 .gallery .binding-types{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
 .binding-picker.gallery .binding-types button{
  display:grid;grid-template-columns:auto minmax(0,1fr);grid-template-rows:1fr 1fr;
  padding:9px 14px;gap:3px 14px;justify-items:start;text-align:left;text-wrap:pretty
 }
 .gallery .binding-types button>span:nth-child(2){align-self:end;line-height:1.4}
 .gallery .binding-types button>small{align-self:start}
 .gallery .sample-volume{width:42px;grid-row:1/3;margin:0;box-shadow:1px 3px 5px #2c241d2d}
 .gallery .binding-types button>svg{width:16px;height:16px;right:2px;top:2px}
}
@container(max-width:46em){
 @media(max-height:650px){
  .gallery .binding-types{gap:6px 8px}
  .binding-picker.gallery .binding-types button{padding:7px 11px;gap:2px 12px}
  .gallery .sample-volume{width:36px}
 }
}
@container (max-width:30em){
 .gallery .binding-inks{grid-template-columns:repeat(4,minmax(0,1fr))}
 .gallery .binding-proof{grid-template-columns:minmax(0,1fr)}
 .gallery .binding-types{grid-template-columns:minmax(0,1fr)}
}
/* 六款按一排或两排均分，预留最宽的五字款名和勾选边线。 */
@container (min-width:20em){
  .gallery .press-samples:has(>button:nth-child(6):last-child){grid-template-columns:repeat(3,minmax(0,1fr))}
}
@container (min-width:38em){
  .gallery .press-samples:is(.classics,:has(>button:nth-child(6):last-child)){grid-template-columns:repeat(6,minmax(0,1fr))}
  .gallery .press-samples button{padding-inline:4px}
}
@container (min-width:28em) and (max-width:47em){
  .gallery .press-samples:has(>button:nth-child(7):last-child){grid-template-columns:repeat(4,minmax(0,1fr))}
}
@container (max-width:18em){.binding-picker .binding-types{grid-template-columns:minmax(0,1fr)}}
</style>
