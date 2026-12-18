<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import type {Book} from '../book_types'
const props=defineProps<{book:Book}>()
const broken=ref(false)
watch(()=>props.book.cover_url,()=>{broken.value=false})
const palettes=[
  ['#f3eee2','#22334b','#576d8a','#c08552'],
  ['#e9eee5','#345346','#798674','#c47942'],
  ['#f6efe1','#653425','#a75833','#d1a044'],
  ['#f0eee5','#4f4840','#8e8b80','#33393c'],
  ['#e5efef','#214954','#51818a','#c5764e'],
  ['#f5e8d3','#703d31','#ad4c3b','#d1b381'],
  ['#e7eaf2','#313858','#6a789d','#c27659'],
  ['#f4e9e6','#563545','#9f6a76','#bb975f']
]
// 题名决定图案和纸色，换行、排序和在其他页面展示都不会改变同一本书的封面。
const title=computed(()=>props.book.title.trim().replace(/^《(.+)》$/u,'$1'))
const seed=computed(()=>[...title.value].reduce((n,a)=>Math.imul(n^a.codePointAt(0)!,16777619)>>>0,2166136261))
const kind=computed(()=>{
  const t=title.value
  if(/灯塔|港/.test(t))return 0
  if(/海/.test(t))return (seed.value&256)?4:0
  if(/冬|雪|花/.test(t))return 1
  if(/山河|峰|岭/.test(t))return 2
  if(/笺|书信|长日/.test(t))return 3
  if(/江|水|潮|河/.test(t))return 4
  if(/林|树|秋/.test(t))return 5
  return seed.value%6
})
const colors=computed(()=>palettes[seed.value%3===0?kind.value:(seed.value>>>16)%palettes.length])
// 短中文书名竖排。较长的书名、英文、卷号和标点由浏览器按词换行。
const vertical=computed(()=>/^\p{Script=Han}{1,12}$/u.test(title.value))
const chars=computed(()=>[...title.value])
const rows=computed(()=>chars.value.length>6?Math.ceil(chars.value.length/2):chars.value.length)
</script>

<template>
  <span class="ink-book-cover" aria-hidden="true">
    <img v-if="book.cover_url&&!broken" loading="lazy" :src="book.cover_url" alt="" draggable="false" @error="broken=true">
    <svg v-else viewBox="0 0 172 248" preserveAspectRatio="xMidYMid slice" class="diagram">
      <rect width="172" height="248" :fill="colors[0]"/>
      <rect x="2" width="4" height="248" :fill="colors[1]" opacity=".12"/>
      <path d="M9 0V248M11 0V248" :stroke="colors[1]" opacity=".15" stroke-width=".7"/>
      <g :transform="vertical?undefined:'translate(23 59) scale(.74)'">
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
      </g>
      <g v-if="vertical" :fill="colors[1]" font-family="SimSun,serif" text-anchor="middle">
        <text v-for="(c,j) in chars" :key="j" :x="chars.length>6?(j<rows?146:124):139" :y="29+(j%rows)*(rows===6?18.5:22)" :font-size="rows===6?16:18" font-weight="700">{{c}}</text>
      </g>
      <foreignObject v-else x="18" y="10" width="145" height="69" class="ink-cover-block">
        <span class="ink-cover-title" :style="{color:colors[1]}">{{title}}</span>
      </foreignObject>
      <foreignObject x="18" y="213" width="145" height="28">
        <span class="ink-cover-author" :style="{color:colors[1]}">{{book.author||book.source_name||book.format.toUpperCase()}}</span>
      </foreignObject>
    </svg>
  </span>
</template>

<style scoped>
.ink-book-cover {width:100%;aspect-ratio:172/248;display:block;flex:none;position:relative;box-shadow:1px 1px 0 #0002,3px 6px 10px #17261d22;background:#e8e5dd;overflow:hidden}
.ink-book-cover>img{pointer-events:none}
.ink-book-cover>:is(svg,img){position:absolute;inset:0;width:100%!important;height:100%!important;object-fit:cover}
.ink-cover-title,.ink-cover-author{display:block;text-align:center;overflow:hidden}
.ink-cover-block{align-content:center}
.ink-cover-title{
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;
  font:700 16px/21px Georgia,'SimSun',serif;white-space:normal;text-wrap:balance;overflow-wrap:anywhere;line-break:strict
}
.ink-cover-author{font:10px/28px Georgia,'SimSun',serif;white-space:nowrap;text-overflow:ellipsis;letter-spacing:1.2px}
</style>
