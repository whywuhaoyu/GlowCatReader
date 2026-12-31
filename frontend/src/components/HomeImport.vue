<script setup lang="ts">
import {computed,nextTick,onUnmounted,ref,watch} from 'vue'
import {api} from '../api'
import {categoryOptions,type Category} from '../material_types'
import type {BookGroup} from '../book_types'
import BookShelfImport from './BookShelfImport.vue'

const props=defineProps<{generation:string}>()
const emit=defineEmits<{comics:[ids:string[]];comicChange:[];changed:[];read:[id:string];locate:[id:string];imported:[ids:string[]];error:[message:string]}>()
const importer=ref<InstanceType<typeof BookShelfImport>>()
const categories=ref<Category[]>([]),groups=ref<BookGroup[]>([])
const choices=computed(()=>[{value:'',label:'未分类'},...categoryOptions(categories.value).map(c=>({value:c.id,label:c.path}))])
const working=computed(()=>!!importer.value?.working)
let request:AbortController|undefined
function start(pick:'file'|DragEvent){
  if(!importer.value||working.value||importer.value.dialog)return
  request?.abort()
  const controller=request=new AbortController()
  categories.value=[];groups.value=[]
  // 在原始拖放事件中立刻交给桌面获取路径。分类与分组同扫描并行读取。
  const origin=pick==='file'&&document.activeElement instanceof HTMLButtonElement?document.activeElement:null
  void importer.value.start(pick,'','').then(async()=>{
    if(!origin||importer.value?.dialog)return
    await nextTick()
    if(origin.isConnected&&document.activeElement===document.body)origin.focus({preventScroll:true})
  })
  void Promise.all([
    api<Category[]>('/books/categories',undefined,controller.signal),
    api<{items:BookGroup[]}>('/books/groups',undefined,controller.signal)
  ]).then(([cats,list])=>{
    if(controller.signal.aborted)return
    categories.value=cats;groups.value=list.items
  }).catch(()=>{
    if(!controller.signal.aborted)emit('error','分类或分组暂时无法读取，可以先导入，稍后在书架整理。')
  })
}
watch(()=>importer.value?.dialog,open=>{if(!open)request?.abort()})
onUnmounted(()=>request?.abort())
defineExpose({start,working})
</script>

<template>
  <BookShelfImport ref="importer" @comics="emit('comics',$event)" @comic-change="emit('comicChange')" :generation="props.generation" :categories="choices" :groups="groups"
    @changed="emit('changed')" @read="emit('read',$event)" @locate="emit('locate',$event)"
    @imported="emit('imported',$event)" @error="emit('error',$event)"/>
</template>
