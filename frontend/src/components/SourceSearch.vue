<script setup lang="ts">
import {ref} from 'vue'
import {Search,X} from 'lucide-vue-next'

defineProps<{label:string;hint:string}>()
const query=defineModel<string>({required:true})
const field=ref<HTMLInputElement>()
function clear(){
  query.value=''
  field.value?.focus()
}
function escape(event:KeyboardEvent){
  if(!query.value||event.isComposing||event.keyCode===229)return
  event.preventDefault()
  event.stopPropagation()
  clear()
}
</script>

<template>
  <div class="field-search source-search">
    <Search aria-hidden="true"/>
    <input ref="field" type="search" v-model="query" :aria-label="label" :placeholder="hint" @keydown.esc="escape">
    <button v-if="query" type="button" class="compact" aria-label="清空搜索" @click="clear"><X aria-hidden="true"/></button>
  </div>
</template>
