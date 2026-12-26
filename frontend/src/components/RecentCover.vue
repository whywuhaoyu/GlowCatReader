<script setup lang="ts">
import type {Book} from '../book_types'
import type {Comic} from '../comic_pages'
import Cover from './Cover.vue'

defineProps<{item:Book|Comic;localOnly?:boolean}>()
</script>

<template>
  <!-- 首页和全局搜索不触发原站取图或网络漫画页面准备。 -->
  <Cover v-if="'format' in item" :book="localOnly&&item.format==='web'?{...item,cover_url:null}:item"/>
  <Cover v-else class="ink-comic-cover" :book="{...item,format:'漫画',
    cover_url:localOnly&&(item.source==='network'||item.mixed_source)?null:'/api/comics/cover/'+encodeURIComponent(item.id)+'?v='+encodeURIComponent(item.updated_at)}"/>
</template>
