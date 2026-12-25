<script setup lang="ts">
import {ref,watch} from 'vue'
import {GalleryVerticalEnd} from 'lucide-vue-next'
import type {Book} from '../book_types'
import type {Comic} from '../comic_pages'
import Cover from './Cover.vue'

const props=defineProps<{item:Book|Comic;localOnly?:boolean}>()
const failed=ref(false)
watch(()=>props.item.id,()=>{failed.value=false})
</script>

<template>
  <!-- 首页和全局搜索不触发原站取图或网络漫画页面准备。 -->
  <Cover v-if="'format' in item" :book="localOnly&&item.format==='web'?{...item,cover_url:null}:item"/>
  <Cover v-else-if="localOnly&&(item.source==='network'||item.mixed_source)"
    :book="{title:item.title,author:item.author,format:'漫画',cover_url:null}"/>
  <span v-else class="ink-comic-cover" aria-hidden="true">
    <img v-if="!failed" :key="item.id" :src="'/api/comics/cover/'+encodeURIComponent(item.id)" alt="" loading="lazy" draggable="false" @error="failed=true">
    <GalleryVerticalEnd v-else/>
  </span>
</template>

<style scoped>
.ink-comic-cover{width:100%;aspect-ratio:172/248;display:grid;flex:none;place-items:center;overflow:hidden;
  background:var(--ui-surface);border-radius:2px 4px 4px 2px;box-shadow:0 1px 2px #17261d1f,1px 5px 12px #17261d18}
.ink-comic-cover img{min-width:0;min-height:0;width:100%;height:100%;object-fit:contain}
</style>
