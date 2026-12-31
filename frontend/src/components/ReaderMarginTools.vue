<script setup lang="ts">
import { ArrowLeft, Bookmark, CornerUpLeft, CaseSensitive, Ellipsis, Highlighter, List, Pin, Ruler, Search } from 'lucide-vue-next'

defineProps<{online:boolean; title:string; backLabel:string; reviewing:boolean; canReturn:boolean; searchReturn:boolean; returnTitle:string; busy:boolean; marked:boolean; guideMode:'off'|'follow'|'fixed'}>()
defineEmits<{back:[]; return:[]; browse:[panel:'toc'|'bookmarks'|'notes'|'search']; settings:[]; tools:[]; guide:[fixed:boolean]}>()
</script>

<template>
  <div class="book-resting-tools">
    <button class="book-resting-title" :title="backLabel+' · '+title" :aria-label="backLabel+' · '+title" @click="$emit('back')">
      <ArrowLeft/><span v-if="reviewing">{{backLabel}}</span><b>{{title.startsWith('《')?title:'《'+title+'》'}}</b>
    </button>
    <nav class="book-margin-tools" aria-label="页边工具">
      <button v-if="canReturn" class="book-margin-return" :aria-label="searchReturn?'回到查找前':'回到查阅前的位置'"
        :title="returnTitle"
        :disabled="busy" @click="$emit('return')"><CornerUpLeft/><span>{{searchReturn?'回到查找前':'回到查阅前'}}</span></button>
      <button aria-label="打开目录" title="目录、书签、摘录与笔记" @click="$emit('browse','toc')"><List/><span>目录</span></button>
      <button aria-label="书中搜索" title="搜索正文（Ctrl + F）" @click="$emit('browse','search')"><Search/><span>搜索</span></button>
      <button aria-label="查看书签" :title="marked?'查看书签 · 当前位置已加书签':'查看或添加书签'"
        @click="$emit('browse','bookmarks')"><Bookmark :fill="marked?'currentColor':'none'"/><span>书签</span></button>
      <button aria-label="摘录与笔记" title="查看摘录与笔记 · 选中正文即可写心得" @click="$emit('browse','notes')"><Highlighter/><span>笔记</span></button>
      <button class="guide-control" aria-label="阅读尺" aria-keyshortcuts="F8" :aria-pressed="guideMode!=='off'"
        title="阅读尺　F8 开关，Alt + ↑ ↓ 移动" @click="$emit('guide',false)"><Ruler/><span>阅读尺</span></button>
      <button v-if="guideMode!=='off'" class="guide-control" aria-label="固定阅读尺" aria-keyshortcuts="Shift+F8" :aria-pressed="guideMode==='fixed'"
        :title="(guideMode==='fixed'?'跟随鼠标':'固定阅读尺高度')+'　Shift + F8'" @click="$emit('guide',true)"><Pin/></button>
      <button v-if="online" class="book-margin-more" aria-label="展开阅读工具" title="展开阅读工具，按 Esc 收起" @click="$emit('tools')"><Ellipsis/></button>
      <button class="book-margin-format" aria-label="排版" title="阅读排版" @click="$emit('settings')"><CaseSensitive/><span>排版</span></button>
      <button v-if="!online" class="book-margin-more" aria-label="展开阅读工具" title="展开阅读工具，按 Esc 收起" @click="$emit('tools')"><Ellipsis/><span>更多工具</span></button>
    </nav>
  </div>
</template>
