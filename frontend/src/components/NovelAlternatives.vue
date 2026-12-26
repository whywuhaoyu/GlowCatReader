<script setup lang="ts">
import {Check} from 'lucide-vue-next'
import type {Hit} from '../discovery'
import {sourceFacts} from '../discovery_results'
import {entryMap,health} from '../source_center'
import type {NovelResult} from '../online'

defineProps<{options:Hit[];current:NovelResult;busy:boolean}>()
defineEmits<{choose:[value:Hit]}>()
function summary(v:Hit){
  const site=entryMap.value.get(v.ref)
  return [v.chapters?v.chapters+' 章':'',sourceFacts(v,site),v.book_id?(v.removed?'回收站':'已入架'):'',site?health(site):''].filter(Boolean).join(' · ')
}
</script>
<template>
  <section class="edition-pick" v-if="options.length>1" aria-label="版本与来源对比">
    <header><strong>版本与来源对比</strong><small>本次找到 {{options.length}} 项</small></header>
    <div>
      <button v-for="v in options" :key="v.key" :disabled="busy||!entryMap.get(v.ref)?.enabled"
        :aria-pressed="current.url===v.url&&current.source===v.source" :title="[v.source_name,summary(v),v.latest].filter(Boolean).join(' · ')"
        @click="(current.url!==v.url||current.source!==v.source)&&$emit('choose',v)">
        <span>{{v.source_name}}<Check v-if="current.url===v.url&&current.source===v.source"/></span>
        <small>{{summary(v)}}</small>
        <small v-if="v.latest">{{v.latest}}</small>
      </button>
    </div>
  </section>
</template>
<style scoped>
.edition-pick{min-width:0;color:var(--ui-ink);font-size:calc(13px * var(--font-scale))}
.edition-pick header,.edition-pick span{display:flex;align-items:center;justify-content:space-between;gap:6px;line-height:1.5}
.edition-pick header{flex-wrap:wrap;margin-bottom:8px}
.edition-pick>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(198px,100%),1fr));gap:6px;max-height:220px;overflow:auto;overscroll-behavior:contain}
.edition-pick small{color:var(--ui-muted);font-size:calc(12px * var(--font-scale));line-height:1.5;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.edition-pick button{display:grid;grid-template-columns:minmax(0,1fr);gap:3px;width:100%;min-width:0;padding:9px 11px;align-content:start;background:var(--ui-control);text-align:left;font-size:inherit}
.edition-pick button span{white-space:normal;overflow-wrap:anywhere;font-weight:600}
.edition-pick button svg{flex:none;width:15px;height:15px}
.edition-pick button[aria-pressed=true]{background:var(--chosen);border-color:var(--ui-accent);color:var(--ui-accent)}
</style>
