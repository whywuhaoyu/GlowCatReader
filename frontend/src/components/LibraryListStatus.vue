<script setup lang="ts">
import {computed} from 'vue'
import type {useLibraryList} from '../library_list'
const props=defineProps<{lists:ReturnType<typeof useLibraryList>[]}>()
const failed=computed(()=>props.lists.filter(l=>l.state.value==='failed'))
const loading=computed(()=>props.lists.filter(l=>l.state.value==='loading').map(l=>l.name))
</script>

<template>
  <div v-if="failed.length||loading.length" class="list-status" role="status">
    <span v-if="loading.length">正在读取{{loading.join('、')}}列表…</span>
    <div v-for="list in failed" :key="list.name" class="row">
      <span>{{list.message.value}}</span>
      <button class="link" :aria-label="'重试'+list.name+'列表'" @click="list.state.value==='failed'&&list.reload()">重试</button>
    </div>
  </div>
</template>

<style scoped>
.list-status{display:flex;align-items:center;flex-wrap:wrap;gap:4px 20px;flex:none;width:100%;max-width:1320px;margin:0 auto 14px;padding:8px 14px;background:var(--ui-surface);border-radius:var(--radius-card);font-size:14px;line-height:1.6}
</style>
