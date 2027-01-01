<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {pictureSize,type Fit,type Preferences} from '../comic_pages'
import cat from '../coast-cat.jpg'
import lighthouse from '../settings-lighthouse.jpg'
import tide from '../coast-comic.jpg'

const props=defineProps<{prefs:Preferences;layout:string;fit:Fit}>()
const frame=ref<HTMLDivElement>()
const area=ref({width:460,height:360})
const pair=computed(()=>props.prefs.mode==='spread')
const vertical=computed(()=>props.prefs.mode==='strip')
const count=computed(()=>pair.value?2:vertical.value||props.prefs.mode==='horizontal'?3:1)
const order=computed(()=>vertical.value?'从上到下':props.prefs.rtl?'从右到左':'从左到右')
const artwork={width:360,height:504,top:0,bottom:0,left:0,right:0}
const size=computed(()=>{
  const {width,height}=area.value
  const room=pair.value?Math.max(1,Math.floor((width-props.prefs.gap)/2)):width
  return pictureSize(artwork,{...props.prefs,fit:props.fit},room,height,props.prefs.mode)
})
const observer=new ResizeObserver(([{contentRect:r}])=>{area.value={width:Math.floor(r.width),height:Math.floor(r.height)}})
onMounted(()=>{if(frame.value)observer.observe(frame.value)})
onBeforeUnmount(()=>observer.disconnect())
watch([()=>props.prefs.mode,()=>props.prefs.rtl,()=>props.fit],()=>{
  frame.value?.scrollTo({left:0,top:0})
},{flush:'post'})
</script>

<template>
  <figure class="comic-proof">
    <header><h3>分镜预览</h3><span>{{layout}} · {{order}}</span></header>
    <div ref="frame" class="comic-pages" tabindex="0" role="region" :aria-label="'漫画分镜预览，'+order"
      :data-mode="prefs.mode" :data-fit="fit" :dir="!vertical&&prefs.rtl?'rtl':'ltr'"
      :style="{backgroundColor:prefs.bg,gap:prefs.gap+'px'}">
      <div v-for="page in count" :key="page" class="leaf"
        :style="{width:size.width+'px',height:size.height+'px'}">
        <svg viewBox="0 0 360 504" aria-hidden="true"
          :style="{width:size.rawW+'px',height:size.rawH+'px',transform:'rotate('+prefs.rotation+'deg)',filter:'brightness('+prefs.brightness+'%)'}">
          <rect width="360" height="504" fill="#fcfaf3"/>
          <g v-if="page===1">
            <svg x="18" y="20" width="324" height="136" viewBox="406 266 742 312" overflow="hidden">
              <image :href="tide" width="1376" height="768"/>
            </svg>
            <svg x="18" y="166" width="324" height="298" viewBox="180 125 632 581" overflow="hidden">
              <image :href="lighthouse" width="1264" height="848"/>
            </svg>
            <path d="M18 20H342V156H18ZM18 166H342V464H18Z" fill="none" stroke="#273c37" stroke-width="1.6"/>
          </g>
          <g v-else-if="page===2">
            <svg x="18" y="20" width="144" height="190" viewBox="189 164 218 288" overflow="hidden">
              <image :href="cat" width="896" height="1200"/>
            </svg>
            <svg x="172" y="20" width="170" height="190" viewBox="431 300 287 320" overflow="hidden">
              <image :href="cat" width="896" height="1200"/>
            </svg>
            <svg x="18" y="220" width="324" height="244" viewBox="132 538 626 471" overflow="hidden">
              <image :href="cat" width="896" height="1200"/>
            </svg>
            <path d="M18 20H162V210H18ZM172 20H342V210H172ZM18 220H342V464H18Z" fill="none" stroke="#273c37" stroke-width="1.6"/>
          </g>
          <g v-else>
            <svg x="18" y="20" width="324" height="444" viewBox="101 98 702 962" overflow="hidden">
              <image :href="cat" width="896" height="1200"/>
            </svg>
          </g>
          <text x="180" y="491" fill="#203c34" text-anchor="middle" font-size="19" font-family="Georgia, serif">0{{page}}</text>
        </svg>
      </div>
    </div>
    <figcaption>{{pair?(prefs.rtl?'左页 02　·　右页 01':'左页 01　·　右页 02'):'海岸手记　·　示例分镜'}}{{prefs.mode==='auto'?'　·　当前单页':''}}</figcaption>
  </figure>
</template>

<style scoped>
.comic-proof{min-width:0;margin:0;position:sticky;top:8px}
.comic-proof>header{display:flex;align-items:center;flex-wrap:wrap;justify-content:space-between;gap:8px;margin-bottom:14px;min-height:36px}
.comic-proof h3{font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.comic-proof span,.comic-proof figcaption{font-size:var(--desk-small);color:var(--ui-muted);line-height:1.6}
.comic-proof figcaption{text-align:center;margin-top:10px}
.comic-pages{
  display:flex;align-items:safe center;justify-content:safe center;overflow:auto;scrollbar-width:thin;
  padding:clamp(12px,1.6cqi,20px);height:clamp(252px,53vh,492px);border-radius:6px
}
.comic-pages:focus-visible{outline:2px solid var(--ui-focus);outline-offset:3px}
.comic-pages[data-mode=strip]{flex-direction:column}
.leaf{position:relative;flex:none;display:grid;place-content:center;box-shadow:0 3px 10px #0002}
.comic-pages[data-mode=spread] .leaf::after{
  content:'';inset:0;pointer-events:none;position:absolute;background:linear-gradient(to right,transparent 91%,#41342117 99%,#1d382c33)
}
.comic-pages[data-mode=spread][dir=ltr] .leaf:last-child::after,
.comic-pages[data-mode=spread][dir=rtl] .leaf:first-child::after{transform:scaleX(-1)}
.leaf>svg{max-width:none;max-height:none;display:block}
@media(max-height:700px){.comic-proof{position:static}}
</style>
