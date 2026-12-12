<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import type {Book} from '../book_types'
const props=defineProps<{book:Book}>()
const broken=ref(false)
watch(()=>props.book.cover_url,()=>{broken.value=false})
const palettes=[
  ['#f3eee2','#22334b','#576d8a','#c08552'],
  ['#efece4','#345346','#798674','#c47942'],
  ['#f6efe1','#653425','#a75833','#d1a044'],
  ['#f0eee5','#4f4840','#8e8b80','#33393c'],
  ['#f8f3e8','#274a55','#51818a','#c5764e'],
  ['#f5e8d3','#703d31','#ad4c3b','#d1b381']
]
const seed=computed(()=>[...props.book.title].reduce((n,a)=>n+a.codePointAt(0)!,0))
const kind=computed(()=>{
  const t=props.book.title
  if(/海|港|灯塔/.test(t))return 0
  if(/冬|雪|花/.test(t))return 1
  if(/山河|峰|岭/.test(t))return 2
  if(/笺|书信|长日/.test(t))return 3
  if(/江|水|潮|河/.test(t))return 4
  if(/林|树|秋/.test(t))return 5
  return seed.value%palettes.length
})
const colors=computed(()=>palettes[kind.value])
// 竖排题名限于插画上方的留白，长标题分成均衡的两列。
const short=computed(()=>[...props.book.title.replace(/[《》]/g,'').trim()].slice(0,12))
const rows=computed(()=>short.value.length>6?Math.ceil(short.value.length/2):short.value.length)
</script>

<template>
  <span class="ink-book-cover" aria-hidden="true">
    <img v-if="book.cover_url&&!broken" :src="book.cover_url" alt="" draggable="false" @error="broken=true">
    <svg v-else viewBox="0 0 172 248" preserveAspectRatio="xMidYMid slice" class="diagram">
      <rect width="172" height="248" :fill="colors[0]"/>
      <rect x="2" width="4" height="248" :fill="colors[1]" opacity=".12"/>
      <path d="M9 0V248M11 0V248" :stroke="colors[1]" opacity=".15" stroke-width=".7"/>
      <circle v-if="kind!==3&&kind!==4&&kind!==1" cx="82" cy="94" :r="kind%2?30:23" :fill="colors[3]" opacity=".83"/>
      <g v-if="kind===0">
        <path d="M10 130l31-22 11 14 16-6 24 32-82 9Z" :fill="colors[2]"/>
        <path d="M47 119l4-41h10l5 48Z" :fill="colors[0]" :stroke="colors[1]" stroke-width="1.9"/>
        <path d="M45 79h22v3H45Zm2-11 9-9 9 9Zm3 1h12v9H50Z" :fill="colors[1]"/>
        <path v-for="j in 6" :key="j" :d="'M10 '+(123+j*13)+'q 17 -15 36 -4t38 0t39 0t48 -2v11q -24 7 -45 -1t-38 0t-38 1t-40 0Z'" :fill="j%3?colors[1]:colors[2]"/>
        <path d="M29 45q6-1 9 4q3-7 11-6M14 54q5-2 9 3q3-5 10-4" fill="none" :stroke="colors[1]" stroke-width="1.6"/>
      </g>
      <g v-else-if="kind===5">
        <path d="M9 180Q60 129 127 157L164 139V207H9Z" :fill="colors[2]" opacity=".6"/>
        <g v-for="j in 6" :key="j" :transform="'translate('+(12+j*14)+' '+(198-j*4)+') scale('+(1-j*.058)+')'">
          <path d="M-3 0L1-126 4-90 17-108 6-83 4-55 26-78 5-48 3 0ZM1-69l-22-25L2-76Z" :fill="colors[1]"/>
          <path d="M1-124Q19-149 32-134Q28-122 1-124M3-117Q-20-123-23-141Q-2-144 3-117" :fill="colors[2]" opacity=".76"/>
        </g>
        <path d="M10 190Q82 161 164 191V207H10Z" :fill="colors[1]"/>
      </g>
      <g v-else-if="kind===1">
        <path d="M13 206 39 146 40 114 29 61M37 152 88 80 100 29M39 135 61 112 80 47M62 115 93 103M36 103 20 90" fill="none" :stroke="colors[1]" stroke-width="2.2"/>
        <g v-for="(bud,n) in [[30,63],[40,90],[22,89],[74,59],[98,33],[90,81],[94,103],[80,45],[51,123],[63,113]]" :key="n" :transform="'translate('+bud+') rotate('+n*63+')'">
          <ellipse v-for="k in 5" :key="k" cy="-5" rx="3.4" ry="5" :transform="'rotate('+k*72+')'" :fill="n%3?'#fffcf4':colors[2]" />
          <circle r="2.2" :fill="colors[3]"/>
        </g>
        <path d="M8 196Q55 184 102 199T172 191V209H8Z" :fill="colors[2]"/>
        <path d="M8 195Q45 177 99 194Q135 204 172 184" fill="none" stroke="#fff" stroke-width="5"/>
      </g>
      <g v-else-if="kind===4">
        <circle cx="63" cy="124" r="49" :fill="colors[2]"/>
        <path v-for="j in 7" :key="j" :d="'M14 '+(125+j*4)+' C 35 '+(55+j*6)+' 115 '+(68+j*9)+' 87 '+(150+j*5)" fill="none" :stroke="colors[0]" stroke-width="1.8"/>
        <path d="M8 180C28 125 39 114 69 132C51 130 45 160 70 175Q127 156 136 177T172 181V209H8Z" :fill="colors[1]"/>
        <path d="M8 194Q37 178 72 188T121 189T172 194M8 199Q31 188 86 198T172 193" fill="none" :stroke="colors[0]" stroke-width="2"/>
        <circle cx="105" cy="57" r="12" :fill="colors[3]"/>
      </g>
      <g v-else-if="kind===3">
        <path d="M24 59H99V167H24Z" :stroke="colors[1]" fill="none" stroke-width="3"/>
        <path d="M61 59V166M24 105H99" :stroke="colors[1]" stroke-width="2"/>
        <path d="M25 168L102 168 171 206H80Z" :fill="colors[1]"/>
        <path d="M64 130L61 114 46 124V142Q46 157 63 152L81 159V163H41Q27 130 64 130Z" :fill="colors[2]"/>
        <path d="M38 170L94 206M86 166L150 206M91 180L132 180" :stroke="colors[0]" stroke-width="4"/>
      </g>
      <g v-else>
        <path d="M9 159L59 94 87 117 103 114 166 168V206H9Z" :fill="colors[2]"/>
        <path d="M13 158L59 94 65 106 61 101 50 121 53 106Z" :fill="colors[0]"/>
        <path d="M10 146L34 130 60 150 74 145 127 180 166 162V207H10Z" :fill="colors[1]"/>
        <path d="M12 165l19-13 12 4 34 20 10-4 32 19 41-17M12 174l18-12 12 4 36 19 9-4 32 19 41-17" :stroke="colors[0]" fill="none" stroke-width="2"/>
      </g>
      <g :fill="colors[1]" font-family="SimSun,serif" text-anchor="middle">
        <text v-for="(c,j) in short" :key="j" :x="short.length>6?(j<rows?146:124):139" :y="29+(j%rows)*(rows===6?18.5:22)" :font-size="rows===6?16:18" font-weight="700">{{c}}</text>
        <text x="87" y="229" font-size="9" letter-spacing="2">{{(book.author||book.format.toUpperCase()).slice(0,10)}}</text>
      </g>
    </svg>
  </span>
</template>

<style scoped>
.ink-book-cover {width:100%;aspect-ratio:172/248;display:block;flex:none;position:relative;box-shadow:1px 1px 0 #0002,3px 6px 10px #17261d22;background:#e8e5dd;overflow:hidden}
.ink-book-cover :is(svg,img){position:absolute;inset:0;width:100%!important;height:100%!important;object-fit:cover}
</style>
