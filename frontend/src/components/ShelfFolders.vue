<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ChevronDown,Search,X} from 'lucide-vue-next'

defineProps<{comic?:boolean}>()
const query=defineModel<string>({required:true})
const parts=[{id:'categories',title:'我的分类'},{id:'groups',title:'我的分组'}] as const
const expanded=ref({categories:true,groups:true})
const matches=ref({categories:true,groups:true})
const open=computed(()=>query.value.trim()?matches.value:expanded.value)
watch(query,()=>{matches.value={categories:true,groups:true}})
function reveal(id:'categories'|'groups'){
  query.value=''
  expanded.value[id]=true
}
defineExpose({reveal})
const search=ref<HTMLInputElement>()
function clear(){
  query.value=''
  search.value?.focus()
}
</script>

<template>
  <div class="folder-browser">
    <label class="folder-search">
      <Search aria-hidden="true"/>
      <input ref="search" v-model="query" placeholder="查找分类或分组" :aria-label="comic?'查找漫画分类或分组':'查找分类或分组'" @keydown.esc.stop="clear">
      <button v-if="query" aria-label="清空查找" @click="clear"><X/></button>
    </label>
    <section v-for="part in parts" :key="part.id" class="folder-section">
      <div class="folder-heading" :data-drop="!comic&&part.id==='categories'?'root':undefined">
        <button class="folder-toggle" :aria-expanded="open[part.id]"
          @click="open[part.id]=!open[part.id]">
          <ChevronDown aria-hidden="true"/>{{part.title}}
        </button>
        <div class="folder-create" @click="reveal(part.id)"><slot :name="part.id+'Actions'" /></div>
      </div>
      <div v-show="open[part.id]" class="folder-items">
        <slot :name="part.id" />
        <small v-if="query.trim()" class="folder-none">没有匹配项</small>
      </div>
    </section>
  </div>
</template>
