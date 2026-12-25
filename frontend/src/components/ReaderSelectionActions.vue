<script setup lang="ts">
import { Copy, Highlighter, MessageCircle, PenLine, X } from 'lucide-vue-next'

defineProps<{
  busy:boolean
  online:boolean
  excess:number
  reselecting:boolean
  duplicate:boolean
}>()
defineEmits<{save:[]; write:[]; copy:[]; explain:[]; clear:[]}>()
</script>

<template>
  <div class="book-selection-actions" role="toolbar" aria-label="选文操作" :aria-busy="busy" @mousedown.prevent>
    <button v-if="!reselecting" class="book-quick-quote" aria-label="快速摘录" :disabled="busy"
      :title="excess?'选文超过 20,000 字，可先复制或缩短选文':duplicate?'此处已摘录，点击可核对心得':'直接保存选中的原文与出处'"
      @click="$emit('save')">
      <Highlighter/>{{busy?'保存中…':excess?'需减少 '+excess+' 字':duplicate?'已摘录':'快速摘录'}}
    </button>
    <button :aria-label="reselecting?'用这段原文':'写心得'" :disabled="busy" @click="$emit('write')">
      <PenLine/>{{reselecting?'用这段原文':'写心得'}}
    </button>
    <button aria-label="复制" @click="$emit('copy')"><Copy/>复制</button>
    <button v-if="!online" :disabled="busy" aria-label="解释选文" @click="$emit('explain')"><MessageCircle/>解释选文</button>
    <button class="book-selection-close" aria-label="取消选文" title="取消选文" :disabled="busy" @click="$emit('clear')"><X/></button>
  </div>
</template>
