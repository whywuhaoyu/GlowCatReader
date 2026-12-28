<script setup lang="ts">
import type {Book} from '../book_types'
import type {Comic} from '../comic_pages'
import Cover from './Cover.vue'
import {asComicCover} from '../cover_design'

defineProps<{item:Book|Comic;localOnly?:boolean}>()
</script>

<template>
  <!-- 首页和全局搜索不触发原站取图或网络漫画页面准备。 -->
  <Cover v-if="'format' in item" :book="localOnly&&item.format==='web'?{...item,cover_url:null}:item"/>
  <Cover v-else class="ink-comic-cover" :book="asComicCover(item,!(localOnly&&(item.source==='network'||item.mixed_source)))"/>
</template>
