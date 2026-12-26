<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowRight} from 'lucide-vue-next'
import type {Book} from '../book_types'
import {coverDesign,coverProblem,seriesNames,type CoverBook} from '../cover_design'
import Cover from './Cover.vue'
import {coverMode} from '../privacy'
import CoverWorkshop from './CoverWorkshop.vue'

const props=defineProps<{books?:Book[];busy?:boolean}>()
const workshop=ref(false),notice=ref('')
const summary=computed(()=>{
  const names=coverDesign.value.favorites.map(id=>seriesNames[id])
  return names.length>2?names.slice(0,2).join('、')+' 等 '+names.length+' 款':names.join('、')||'自动搭配'
})
// 空书架用随程序提供的演示书名。预览只读取调用方允许展示的书，不查询来源或请求原图。
const demos:CoverBook[]=[
  ['雾港来信','林屿'],['花影','柏舟'],['最后一趟南行列车','顾和'],['山林手记','青石'],
  ['长日短笺','云灯'],['过了冬至','周岸'],['松林深处','沈遥'],['寄往南方的信笺','陈南'],
  ['雪线','乔岁'],['长夜未央','宋岑'],['潮痕','方白'],['纸上山河','阿辞'],
].map(([title,author])=>({title,author,format:'txt',cover_url:null}))
const eligible=computed(()=>props.books?.filter(b=>!b.removed&&b.format!=='web'&&!b.cover_url&&!b.cover_sha256&&coverMode(b,'novel')==='show'&&!coverDesign.value.books[b.id])||[])
const preview=computed(()=>eligible.value.length?eligible.value:demos)
</script>

<template>
  <section class="cover-preferences" aria-label="默认封面设计">
    <div>
      <h3>默认封面</h3>
      <p>{{summary}} · 仅用于缺图作品，保留原图和单书选择。</p>
      <button class="link" :disabled="busy||!!coverProblem" @click="notice='';workshop=true">封面工坊<ArrowRight aria-hidden="true"/></button>
      <p v-if="coverProblem" role="alert">{{coverProblem}}</p>
      <p v-else-if="notice" role="status">{{notice}}</p>
    </div>
    <button type="button" class="cover-lineup" aria-label="预览默认封面" :disabled="busy||!!coverProblem" @click="notice='';workshop=true">
      <Cover v-for="(item,i) in preview.slice(0,5)" :key="item.id||i" :book="item"/>
    </button>
    <CoverWorkshop v-if="workshop" :samples="preview" :demo="!eligible.length"
      @close="workshop=false" @saved="message=>{notice=message;workshop=false}"/>
  </section>
</template>

<style scoped>
.cover-preferences{
  display:flex;gap:18px;align-items:center;justify-content:space-between;flex-wrap:wrap;min-width:0
}
.cover-preferences h3{font:600 16px/1.5 var(--font-ui)}
.cover-preferences p{font-size:13px;line-height:1.7;margin:5px 0 0;color:var(--ui-muted)}
.cover-preferences p[role=status]{color:var(--ui-accent)}
.cover-preferences p[role=alert]{color:var(--danger)}
.cover-preferences .link{margin:4px 0 0 -5px}
.cover-preferences button.cover-lineup{
  display:flex;align-items:center;max-width:100%;gap:10px;padding:5px 6px 8px;border:0;background:transparent
}
.cover-lineup .ink-book-cover{width:clamp(47px,4.5vw,67px)}
@media(max-width:440px){.cover-preferences button.cover-lineup{gap:6px}.cover-lineup .ink-book-cover{width:min(15vw,47px)}}
</style>
