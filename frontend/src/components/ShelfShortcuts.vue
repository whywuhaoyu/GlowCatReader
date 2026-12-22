<script setup lang="ts" generic="Key extends string">
import type {Component} from 'vue'

defineProps<{
  items:readonly {id:Key;label:string;icon:Component;n:number}[]
  current:string
  disabled?:boolean
  hideCounts?:boolean
  bookDrop?:boolean
}>()
defineEmits<{select:[id:Key]}>()
</script>

<template>
  <!-- 全部、在读和收藏之后优先展示用户自己的分类和分组。 -->
  <template v-for="(entry,index) in items" :key="entry.id">
    <slot v-if="index===3" />
    <button class="books-category" :aria-pressed="current===entry.id" :disabled="disabled"
      :data-drop="bookDrop&&entry.id==='trash'?'trash':undefined" @click="$emit('select',entry.id)">
      <component :is="entry.icon" aria-hidden="true"/><span>{{entry.label}}</span><small v-if="!hideCounts">{{entry.n}}</small>
    </button>
  </template>
</template>
