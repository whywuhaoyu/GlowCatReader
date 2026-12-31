<script setup lang="ts">
import {quietReading} from '../privacy'

defineProps<{disabled?:boolean}>()
defineEmits<{open:[resume:boolean]}>()
</script>

<template>
  <div v-if="!disabled" class="ls-origin">
    <span>{{quietReading?'无痕阅读不更新进度':'回看不改变阅读进度'}}</span>
    <button v-if="!quietReading" title="从此处开始阅读，更新这本书的续读位置" @click="$emit('open',true)">从此处续读</button>
  </div>
  <footer>
    <button class="ls-primary" :disabled="disabled" @click="$emit('open',false)">回到原文</button>
    <slot/>
  </footer>
</template>
