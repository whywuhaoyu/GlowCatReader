<script setup lang="ts">
/** 山海木刻。纸张露白随山势转折，水纹在远处收紧。 */
import linen from '../grain-linen.jpg'
defineProps<{scroll?:boolean}>()
const ridges=[
  [2,190,96,97],[61,168,119,117],[123,150,128,64],[206,149,129,48],[312,145,140,50],
  [-33,273,178,201],[94,227,112,101],[201,204,98,42],[267,243,164,60],
  [-10,342,167,153],[31,332,135,49],[218,345,170,64]
]
function ridge(i:number){
  const a=(i*31%19)*.41-3
  return 'M0 96 Q9 90 12 73L19 60Q26 39 29 36L37 29Q42 '+(4+a)+' 46 2L51 0L57 3Q66 15 65 21L71 25Q78 45 79 52L90 65Q95 88 110 95L121 101L87 98L77 101L52 98L37 103L27 99L10 104Z'
}
function grain(i:number,j:number){
  const x=50+(j-9)*2.08,y=5+Math.abs(j-9)*3.22+(i*17+j*7)%8,a=(j-9)*.18
  return 'M'+x+' '+y+' q'+a*1.5+' 12 '+(a*4+1)+' 20 t'+a*5+' 19 q'+a*1.6+' 7 '+a*6+' '+(19-(i+j*3)%9)
}
const water=Array.from({length:46},(_,i)=>{
  const x=38+(i*79)%68,y=135+Math.pow(i,1.23)*1.64
  return Array.from({length:7},(_,j)=>{
    const a=.5+Math.sin(i*.65+j)*(i*.125+1)
    return 'M'+(x+j*63+(i*j*19)%22)+' '+(y+j%3)+'q13 '+a+' 27 0t'+(14+((i+39)*(j+12))%25)+' 0'
  }).join('')
})
</script>
<template>
 <svg v-if="scroll" class="diagram scroll-print" viewBox="0 0 378 154" preserveAspectRatio="none" fill="none" stroke="currentColor" aria-hidden="true">
  <rect x="4" y="5" width="370" height="144" stroke-width="1.3"/>
  <path v-for="i in 34" :key="i" :d="'M'+(i*59%374)+' 0l-14 13M'+(i*147%389)+' 155l-12 -11'" stroke-width=".55"/>
  <circle cx="82" cy="43" r="15"/><circle cx="82" cy="43" r="12.5" stroke-width=".65"/>
  <path v-for="i in 36" :key="'sun'+i" :d="'M82 26v-'+(i%3?3+i%5:11+i%4)" :transform="'rotate('+10*i+' 82 43)'" :stroke-width="i%3?.7:1.5"/>
  <path d="M8 104h161m16 0h63M12 101h41m6 0h82m32 0h46M33 55h14m-3 6h57m13 0h24m-23 -29h66m-14 -3h50M161 47h96m-193 38h35m157 -14h58m9 0h27M139 71q6 -3 11 2q0 -5 10 -6m21 15q3 -3 8 -1q2 -4 8 -4" stroke-width=".98"/>
  <path v-for="i in 15" :key="'tide'+i" :d="'M5 '+(104+i*2.45)+'q'+(8+i)+' -2 23 0t21 0t24 0t17 0t26 0t'+(42-i)+' 0t37 0t28 0t30 0t26 0t30 0t16 0t35 0t29 0'" :stroke-width=".37+(i%3)*.28"/>
  <path d="M178 123q34 -11 42 -19l16 -4l6 -8l16 -1l9 -8l17 2l8 -6l12 2l18 -7l12 3l14 -3l12 5l16 -3v52l-29 5l-23 -8l-25 8l-36 -6l-17 3l-24 -8l-29 6z" fill="var(--scroll-paper)" stroke-width="1.6"/>
  <path v-for="i in 12" :key="'rock'+i" :d="'M'+(207+i*9)+' '+(119-i*3)+'l13 -1l7 -5l8 2l14 -8l18 -1l19 -8l26 4l7 -6l21 -2l9 -4'" :stroke-width="i%3?1:2"/>
  <g stroke-width="1.8" fill="var(--scroll-paper)">
   <path d="M284 86l5 -46h15l5 43l-17 -2zM286 40v-7h21v7zM290 33V22h13v11zM287 22l9 -7l10 7zM296 15v-6"/>
   <path d="M288 53l17 1l1 10l-19 -2zM293 33v-9m7 9v-9M304 83l-2 -12h-5l-1 9" fill="currentColor"/>
  </g>
  <path d="M3 7h368M9 146h361M258 23l-35 -6m31 12l-53 3m108 -8l46 -11" stroke-width=".63"/>
 </svg>
 <svg v-else class="diagram desk-print" viewBox="0 0 508 350" preserveAspectRatio="none" aria-hidden="true">
  <defs>
    <clipPath id="desk-paper"><rect x="25" y="25" width="458" height="300"/></clipPath>
    <pattern id="desk-linen" width="140" height="140" patternUnits="userSpaceOnUse">
      <image :href="linen" width="140" height="140"/>
    </pattern>
  </defs>
  <rect width="508" height="350" rx="5" fill="#efe7d3"/>
  <rect x="19" y="19" width="470" height="312" fill="#f5ecd9" stroke="#914935" stroke-width="2"/>
  <rect x="23" y="23" width="462" height="304" fill="none" stroke="#a35b44" stroke-width="1.4"/>
  <g clip-path="url(#desk-paper)">
    <g fill="none" stroke="#994d38" opacity=".9">
      <path v-for="i in 13" :key="i" :d="'M16 '+(20+4.4*i)+' h'+(150-i*8+Math.sin(i)*25)+'m42 -1h'+(105-i*4)" :stroke-width="i%3===1?1.6:.7"/>
      <path d="M250 44h117m-143 1h21m46 14h182M65 76h66m-87 3h72m52 -12h18m48 12h98M183 82h80M73 52h110"/>
    </g>
    <circle cx="370" cy="99" r="37" fill="#b05238"/>
    <g fill="none" stroke="#1a3935"><path v-for="(line,i) in water" :key="i" :d="line" :stroke-width=".65+i*.031"/></g>
    <g v-for="([x,y,w,h],i) in ridges" :key="i" :transform="'translate('+x+' '+(y-h)+') scale('+w/100+' '+h/100+')'">
      <g :transform="'skewX('+[-8,2,-4,7,-1,6,14,6,-8,9,7,-6][i]+')'">
      <path :d="ridge(i)" :fill="i<5?'#f5ecd9':'#183b36'" :stroke="i<5?'#173732':'#f3ead7'" :stroke-width="i<5?2:1.3"/>
      <path v-for="j in 17" :key="j" :d="grain(i,j)" stroke-linejoin="round" stroke-linecap="round"
        :stroke="i<5?'#173732':'#f5ecd9'" :stroke-width="j%5===0?1.62:j%3===1?.74:.39" fill="none"/>
      <path d="M19 80Q36 61 38 50L46 22L43 48L25 79M64 44L70 59L74 62L87 83L79 77L79 71L72 65Z"
        :fill="i<5?'#173732':'#f5ecd9'"/>
      <path d="M34 84Q54 81 72 84M35 89Q50 86 78 89M31 92l24 -1" stroke-width=".55" fill="none" :stroke="i<5?'#173732':'#f5ecd9'"/>
      </g>
    </g>
    <path d="M222 95q7 -3 11 1q3 -8 11 -9m9 10q5 -2 8 2q4 -7 9 -6" fill="none" stroke="#283835" stroke-width="1.6"/>
  </g>
  <rect width="508" height="350" fill="url(#desk-linen)" opacity=".18" style="mix-blend-mode:multiply"/>
 </svg>
</template>
