<script setup lang="ts">
import {computed} from 'vue'
import type {Entry} from '../source_center'

const props=defineProps<{site:Entry}>()
// 图形指代来源类型与题材，均为本地线稿，不请求站点图标。
const motif=computed(()=>{
  const s=props.site
  if(s.platform)return s.family==='novel'?'store':'cinema'
  if(s.access==='server')return 'cloud'
  if(s.access==='volume')return 'stack'
  const text=[s.name,...s.genres||[]].join(' ')
  if(/科幻|科学|科普|技术|奇幻|幻想|SCP|太空|XKCD/i.test(text))return 'star'
  if(/古籍|古典|古文|国学|汉籍|经史|古代|繁体|文言/.test(text))return 'bound'
  if(/悬疑|推理|怪谈|后室|阈限|冒险|旅行/.test(text))return 'compass'
  if(/儿童|童话|寓言|诗歌|散文|故事|自然/.test(text))return 'sprout'
  if(s.family==='comic')return 'comic'
  if(s.kind==='legado')return 'rule'
  return 'beacon'
})
</script>

<template>
  <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <g v-if="motif==='beacon'">
      <path d="M12.5 19 14 10h4l1.5 9M13 10h6m-5-3h4v3h-4zM5 22q4-2.5 8 0t8 0q3-2 6-.7M9 26q2-1 5 .4t8-.2"/>
      <path class="print" d="m13 7 3-2 3 2M9 8H6m17 0h3"/>
    </g>
    <g v-else-if="motif==='bound'">
      <rect x="6" y="4" width="20" height="24" rx="1.5"/><path d="M11 4v24M6 10h5M6 16h5M6 22h5m8-14h3v9h-3z"/>
      <path class="print" d="M6 13h5M6 19h5"/>
    </g>
    <g v-else-if="motif==='compass'">
      <circle cx="16" cy="16" r="10.5"/><path d="m10 22 4.2-8L22 10l-4 7.8zM16 3v3m0 20v3M3 16h3m20 0h3"/>
      <path class="print" d="m14.2 14 3.8 3.8 4-7.8z"/>
    </g>
    <g v-else-if="motif==='sprout'">
      <path d="M16 27V10m0 12c-5 0-9-3-10-8 4 0 9 2 10 8Zm0-6q1-8 10-8-1 7-10 8ZM12 28h8"/>
      <path class="print" d="M16 11q-5-2-5-7 5 .5 5 7z"/>
    </g>
    <g v-else-if="motif==='star'">
      <path d="M16 4q1 11 11 12-10 1-11 12-1-11-11-12 10-1 11-12Z"/><circle cx="16" cy="16" r="12" stroke-dasharray="1 3"/>
      <path class="print" d="M23 5v5m-2.5-2.5h5M7 21v3m-1.5-1.5h3"/>
    </g>
    <g v-else-if="motif==='comic'">
      <rect x="5" y="6" width="22" height="20" rx="1.5"/><path d="M5 20l6-6 7 7 4-4 5 5M5 22l5-5"/>
      <circle class="print" cx="20" cy="12" r="2.3"/>
    </g>
    <g v-else-if="motif==='stack'||motif==='rule'">
      <path d="m16 5 12 6-12 6-12-6zM4 16l12 6 12-6M4 21l12 6 12-6"/>
      <path class="print" d="m12 11 4 2 4-2"/>
    </g>
    <g v-else-if="motif==='cloud'">
      <path d="M11 20H9a5 5 0 0 1 0-10 7 7 0 0 1 14 .5A5 5 0 0 1 23 20h-2M7 26h18"/>
      <path class="print" d="M16 17v9m-3-6 3-3 3 3"/>
    </g>
    <g v-else-if="motif==='store'">
      <path d="M6 14V26H26V14M4 11l3-6h18l3 6q0 6-6 3-3 3-6 0-3 3-6 0-6 3-6-3ZM10 26v-8h5v8m4-7h3v3h-3z"/>
      <path class="print" d="M10 11l2-6m4 6V5m6 6-2-6"/>
    </g>
    <g v-else>
      <path d="M5 6h22v20H5zM5 16h22M13 6v10m8 0v10M5 22l5-3 5 4"/><path class="print" d="M17 10h6m-6 3h4"/>
    </g>
  </svg>
</template>
<style scoped>
.print{stroke:var(--folio-rust)}
</style>
