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
// 题名决定图案，署名与来源参与选色。同名书更容易分辨，排序、换页不改变封面。
const title=computed(()=>props.book.title.trim().replace(/^《(.+)》$/u,'$1'))
function coverSeed(text:string,initial=2166136261){
  return [...text].reduce((n,a)=>Math.imul(n^a.codePointAt(0)!,16777619)>>>0,initial)
}
const seed=computed(()=>coverSeed(title.value))
const motifs=['beacon','plum','ridge','window','wave','woods','snow','moon','train','lotus','letter'] as const
const kind=computed(()=>{
  const t=title.value
  if(/灯塔|港/.test(t))return 'beacon'
  if(/海/.test(t))return (seed.value&256)?'wave':'beacon'
  if(/雪|霜|冰原/.test(t))return 'snow'
  if(/冬|梅/.test(t))return 'plum'
  if(/花|莲|荷塘/.test(t))return 'lotus'
  if(/山河|峰|岭/.test(t))return 'ridge'
  if(/长日|窗|小猫/.test(t))return 'window'
  if(/笺|书信|邮|信札/.test(t))return 'letter'
  if(/列车|火车|车站|铁道/.test(t))return 'train'
  if(/江|水|潮|河/.test(t))return 'wave'
  if(/林|树|秋/.test(t))return 'woods'
  if(/夜|月|星辰/.test(t))return 'moon'
  return motifs[seed.value%motifs.length]
})
const colors=computed(()=>{
  const credit=[props.book.author?.trim(),props.book.source_name?.trim()].filter(Boolean).join(' · ')
  const tone=coverSeed(credit,seed.value)
  return palettes[(tone>>>16)%palettes.length]
})
// 短中文书名竖排。较长的书名、英文、卷号和标点由浏览器按词换行。
const vertical=computed(()=>/^\p{Script=Han}{1,12}$/u.test(title.value))
const chars=computed(()=>[...title.value])
const rows=computed(()=>chars.value.length>6?Math.ceil(chars.value.length/2):chars.value.length)
</script>

<template>
  <span class="ink-book-cover" aria-hidden="true">
    <img v-if="book.cover_url&&!broken" :key="book.cover_url" loading="lazy" decoding="async" :src="book.cover_url" alt="" draggable="false" @error="broken=true">
    <svg v-else viewBox="0 0 172 248" preserveAspectRatio="xMidYMid slice" class="diagram">
      <rect width="172" height="248" :fill="colors[0]"/>
      <rect x="2" width="4" height="248" :fill="colors[1]" opacity=".12"/>
      <path d="M9 0V248M11 0V248" :stroke="colors[1]" opacity=".15" stroke-width=".7"/>
      <g :transform="vertical?undefined:'translate(25 67) scale(.70)'">
        <circle v-if="kind==='beacon'||kind==='ridge'||kind==='woods'" cx="82" cy="94" :r="kind==='woods'?30:23" :fill="colors[3]" opacity=".83"/>
        <g v-if="kind==='beacon'">
          <path d="M10 130l31-22 11 14 16-6 24 32-82 9Z" :fill="colors[2]"/>
          <path d="M47 119l4-41h10l5 48Z" :fill="colors[0]" :stroke="colors[1]" stroke-width="1.9"/>
          <path d="M45 79h22v3H45Zm2-11 9-9 9 9Zm3 1h12v9H50Z" :fill="colors[1]"/>
          <path v-for="j in 6" :key="j" :d="'M10 '+(123+j*13)+'q 17 -15 36 -4t38 0t39 0t48 -2v11q -24 7 -45 -1t-38 0t-38 1t-40 0Z'" :fill="j%3?colors[1]:colors[2]"/>
          <path d="M29 45q6-1 9 4q3-7 11-6M14 54q5-2 9 3q3-5 10-4" fill="none" :stroke="colors[1]" stroke-width="1.6"/>
        </g>
        <g v-else-if="kind==='woods'">
          <path d="M9 180Q60 129 127 157L164 139V207H9Z" :fill="colors[2]" opacity=".6"/>
          <g v-for="j in 6" :key="j" :transform="'translate('+(12+j*14)+' '+(198-j*4)+') scale('+(1-j*.058)+')'">
            <path d="M-3 0L1-126 4-90 17-108 6-83 4-55 26-78 5-48 3 0ZM1-69l-22-25L2-76Z" :fill="colors[1]"/>
            <path d="M1-124Q19-149 32-134Q28-122 1-124M3-117Q-20-123-23-141Q-2-144 3-117" :fill="colors[2]" opacity=".76"/>
          </g>
          <path d="M10 190Q82 161 164 191V207H10Z" :fill="colors[1]"/>
        </g>
        <g v-else-if="kind==='plum'">
          <path d="M13 206 39 146 40 114 29 61M37 152 88 80 100 29M39 135 61 112 80 47M62 115 93 103M36 103 20 90" fill="none" :stroke="colors[1]" stroke-width="2.2"/>
          <g v-for="(bud,n) in [[30,63],[40,90],[22,89],[74,59],[98,33],[90,81],[94,103],[80,45],[51,123],[63,113]]" :key="n" :transform="'translate('+bud+') rotate('+n*63+')'">
            <ellipse v-for="k in 5" :key="k" cy="-5" rx="3.4" ry="5" :transform="'rotate('+k*72+')'" :fill="n%3?'#fffcf4':colors[2]" />
            <circle r="2.2" :fill="colors[3]"/>
          </g>
          <path d="M8 196Q55 184 102 199T172 191V209H8Z" :fill="colors[2]"/>
          <path d="M8 195Q45 177 99 194Q135 204 172 184" fill="none" stroke="#fff" stroke-width="5"/>
        </g>
        <g v-else-if="kind==='wave'">
          <circle cx="63" cy="124" r="49" :fill="colors[2]"/>
          <path v-for="j in 7" :key="j" :d="'M14 '+(125+j*4)+' C 35 '+(55+j*6)+' 115 '+(68+j*9)+' 87 '+(150+j*5)" fill="none" :stroke="colors[0]" stroke-width="1.8"/>
          <path d="M8 180C28 125 39 114 69 132C51 130 45 160 70 175Q127 156 136 177T172 181V209H8Z" :fill="colors[1]"/>
          <path d="M8 194Q37 178 72 188T121 189T172 194M8 199Q31 188 86 198T172 193" fill="none" :stroke="colors[0]" stroke-width="2"/>
          <circle cx="105" cy="57" r="12" :fill="colors[3]"/>
        </g>
        <g v-else-if="kind==='window'">
          <path d="M24 59H99V167H24Z" :stroke="colors[1]" fill="none" stroke-width="3"/>
          <path d="M61 59V166M24 105H99" :stroke="colors[1]" stroke-width="2"/>
          <path d="M25 168L102 168 171 206H80Z" :fill="colors[1]"/>
          <path d="M64 130L61 114 46 124V142Q46 157 63 152L81 159V163H41Q27 130 64 130Z" :fill="colors[2]"/>
          <path d="M38 170L94 206M86 166L150 206M91 180L132 180" :stroke="colors[0]" stroke-width="4"/>
        </g>
        <g v-else-if="kind==='snow'">
          <circle cx="39" cy="77" r="21" :fill="colors[3]" opacity=".85"/>
          <path d="M10 139 57 79 68 91 82 62 110 116 146 147 164 153V184H10Z" :fill="colors[2]" opacity=".62"/>
          <path d="M35 109 57 79 68 91 82 62 104 105 84 88 79 99 75 93 64 116 63 103 53 97Z" fill="#fffcf6"/>
          <path d="M10 150Q48 132 92 151T164 155V204H10Z" :fill="colors[2]"/>
          <path d="M10 171Q58 185 91 167T164 151V207H10Z" fill="#fffcf6"/>
          <g v-for="(tree,i) in [[30,161,1],[53,168,.62],[128,147,.34],[141,148,.48]]" :key="i"
             :transform="'translate('+tree[0]+' '+tree[1]+') scale('+tree[2]+')'" :fill="colors[1]">
            <path d="M0-57 10-30 5-32 15-13 8-16 19 0 2-4V7H-2V-4L-19 0-8-16-15-13-5-32-10-30Z"/>
          </g>
          <path d="M10 186Q51 186 82 198T164 189V207H10Z" :fill="colors[1]"/>
        </g>
        <g v-else-if="kind==='moon'">
          <circle cx="62" cy="98" r="48" :fill="colors[1]"/>
          <path d="M67 63A24 24 0 1 0 89 96A23 23 0 0 1 67 63Z" :fill="colors[0]"/>
          <path d="M38 82v10m-5-5h10m44-13v8m-4-4h8m-13 33v10m-5-5h10M53 117v5m-2.5-2.5h5" :stroke="colors[3]" stroke-width="2"/>
          <path d="M10 137 36 122 55 138 71 124 96 144 108 138 121 143 143 135 164 148V173H10Z" :fill="colors[2]"/>
          <path d="M10 158 30 143 48 158H58V143L70 134 82 143V162H99V154L116 142 135 155 148 147 164 158V183H10Z" :fill="colors[1]"/>
          <path d="M27 163h7m31-14h10m-10 9h10m36 2h9m24 3h8" :stroke="colors[3]" stroke-width="5"/>
          <path d="M10 187H164M99 192H151M18 192H74M43 197H131M63 202H95" :stroke="colors[2]" stroke-width="2"/>
        </g>
        <g v-else-if="kind==='train'">
          <circle cx="68" cy="83" r="29" :fill="colors[3]" opacity=".84"/>
          <path d="M10 97 36 82 81 120 102 113 147 151H10Z" :fill="colors[2]" opacity=".6"/>
          <path d="M10 112 28 101 91 148H10ZM10 163 46 179 75 201 115 183 164 156V207H10Z" :fill="colors[2]"/>
          <path d="M10 147H164V156H10ZM17 143V125H92Q105 125 111 143Z" :fill="colors[1]"/>
          <path d="M23 132H93" :stroke="colors[0]" stroke-width="5" stroke-dasharray="7 4"/>
          <path d="M10 190V155H164V190H158V175a15 15 0 0 0-30 0V195H122V175a15 15 0 0 0-30 0V201H85V175a15 15 0 0 0-30 0V195H49V175a15 15 0 0 0-30 0V190Z" :fill="colors[1]"/>
          <path d="M10 183 51 196 85 207H10ZM164 175 124 194 104 207H164Z" :fill="colors[1]"/>
        </g>
        <g v-else-if="kind==='lotus'">
          <path d="M64 184Q68 142 56 100M95 181Q82 138 104 116" fill="none" :stroke="colors[1]" stroke-width="2.2"/>
          <path d="M58 112Q28 91 55 48Q82 82 58 112ZM100 123Q93 107 108 96Q114 117 100 123Z" :fill="colors[3]"/>
          <path d="M59 115Q24 111 25 68Q59 81 59 115ZM59 115Q59 83 88 66Q93 111 59 115Z" :fill="colors[2]" :stroke="colors[0]" stroke-width="2"/>
          <path d="M58 114Q39 91 11 93Q23 124 58 114Q83 124 100 90Q72 94 58 114Z" :fill="colors[1]"/>
          <path d="M45 158 16 166C-1 153 39 139 57 154Q90 177 26 170ZM107 146 82 141C95 127 142 136 149 143Q145 155 85 150Z" :fill="colors[2]"/>
          <path d="M103 181 55 176C73 162 158 161 162 181C167 199 63 202 44 184Z" :fill="colors[1]"/>
          <path d="M13 181h26m-14 8h14m75 11h36m-75 4h54" :stroke="colors[2]" stroke-width="2"/>
        </g>
        <g v-else-if="kind==='letter'">
          <circle cx="47" cy="110" r="30" :fill="colors[3]" opacity=".74"/>
          <path d="M15 76 111 42 60 93 49 109 43 86Z" :fill="colors[2]"/>
          <path d="M44 86 111 42 76 114 54 92Z" :fill="colors[1]"/>
          <path d="M44 86 111 42 54 92 49 109" fill="none" :stroke="colors[0]" stroke-width="1.8"/>
          <path d="M31 109C-32 197 130 191 99 152C75 127 47 206 163 192" fill="none" :stroke="colors[1]" stroke-width="2" stroke-dasharray="5 4"/>
          <path d="M11 179Q46 191 76 190Q119 210 164 198V207H11Z" :fill="colors[2]"/>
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
        <span class="ink-cover-title" :class="{'long-title':chars.length>24}" :style="{color:colors[1]}">{{title}}</span>
      </foreignObject>
      <foreignObject x="18" y="213" width="145" height="28">
        <span class="ink-cover-author" :style="{color:colors[1]}">{{book.author||book.source_name||book.format.toUpperCase()}}</span>
      </foreignObject>
    </svg>
  </span>
</template>

<style scoped>
.ink-book-cover {
  width:100%;aspect-ratio:172/248;display:block;flex:none;position:relative;overflow:hidden;
  background:var(--ui-surface);box-shadow:0 1px 2px #17261d1a,1px 5px 12px #17261d15
}
.ink-book-cover::after{
  content:'';position:absolute;inset:0;pointer-events:none;
  box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--ui-ink) 9%,transparent);border-radius:inherit
}
.ink-book-cover>:is(svg,img){position:absolute;inset:0;width:100%;height:100%}
/* 非标准封面保留书名与作者，空出的边缘沿用当前窗口的中性色。 */
.ink-book-cover>img{pointer-events:none;object-fit:contain;background:var(--ui-surface)}
.ink-cover-title,.ink-cover-author{display:block;text-align:center;overflow:hidden}
.ink-cover-block{align-content:center}
.ink-cover-title{
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;
  font:700 16px/21px Georgia,'SimSun',serif;white-space:normal;text-wrap:balance;overflow-wrap:anywhere;line-break:strict
}
.ink-cover-title.long-title{font-size:14px;line-height:17px;-webkit-line-clamp:4}
.ink-cover-author{font:11px/28px Georgia,'SimSun',serif;white-space:nowrap;text-overflow:ellipsis;letter-spacing:1px}
</style>
