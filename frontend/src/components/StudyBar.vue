<script setup lang="ts">
import {computed,ref,useId,onBeforeUnmount,watch} from 'vue'
import {ArrowUpDown,ChevronDown,Ellipsis,FolderInput,Minimize2,Search,SlidersHorizontal,X} from 'lucide-vue-next'
import {study,studyImmersive} from '../study'
import type {ShelfView} from '../shelf_layout'
import ShelfViewPicker from './ShelfViewPicker.vue'
const props=defineProps<{heading:string;comic?:boolean;columns:number;folders:boolean;busy:boolean;canImport:boolean;canOrganize:boolean;count:number}>()
const view=defineModel<ShelfView>('view',{required:true})
const density=defineModel<string>('density',{required:true})
const query=defineModel<string>('query',{required:true})
const emit=defineEmits<{folders:[];import:[];organize:[];preview:[]}>()
const input=ref<HTMLInputElement>(),more=ref<HTMLElement>(),sort=ref<HTMLElement>(),uid=useId()
const current=computed(()=>study.value[props.comic?'comic':'novel'])
function focus(){
  input.value?.focus()
  input.value?.select()
}
function show(el:HTMLElement|undefined,e:MouseEvent){
  if(!el)return
  const rect=(e.currentTarget as HTMLElement).getBoundingClientRect()
  el.style.right=Math.max(10,innerWidth-rect.right)+'px'
  el.style.top=rect.bottom+8+'px'
  el.style.maxHeight=Math.max(100,innerHeight-rect.bottom-16)+'px'
}
function keyboard(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||!studyImmersive.value||e.key!=='Escape'||document.querySelector('dialog[open],:popover-open'))return
  e.preventDefault()
  studyImmersive.value=false
}
watch(studyImmersive,v=>{if(v)window.addEventListener('keydown',keyboard);else window.removeEventListener('keydown',keyboard)},{immediate:true})
onBeforeUnmount(()=>{studyImmersive.value=false;window.removeEventListener('keydown',keyboard)})
defineExpose({focus})
</script>
<template>
  <button v-if="studyImmersive" class="leave-room" title="退出沉浸浏览（Esc）" aria-label="退出沉浸浏览" @click="studyImmersive=false"><Minimize2/></button>
  <header v-show="!studyImmersive" class="study-bar" :data-layout="current.physical?current.style:''">
    <button class="study-title" :aria-expanded="folders" :aria-controls="comic?'cm-organizer':'book-folders'" :aria-label="comic?'漫画分类与分组':'分类与分组'"
      :title="heading+' · '+count+(comic?' 部':' 本')+'，管理分类与分组'" @click="emit('folders')"><span>{{heading}}</span><ChevronDown/></button>
    <div class="study-search">
      <Search/><input ref="input" v-model="query" :placeholder="comic?'搜索漫画或作者':'搜索书名或作者'" :aria-label="comic?'搜索漫画':'搜索书架'" aria-keyshortcuts="Control+f" @keydown.enter.prevent="emit('preview')" @keydown.esc.prevent.stop="query=''">
      <button v-if="query" aria-label="清空搜索" @click="query='';focus()"><X/></button>
    </div>
    <slot name="filter"/>
    <button class="study-tool" title="排序" aria-label="排序" :popovertarget="uid+'-sort'" @click="show(sort,$event)"><ArrowUpDown/><span>排序</span></button>
    <div popover="auto" class="study-small-menu" ref="sort" :id="uid+'-sort'" @click="($event.target as Element).closest('button')&&sort?.hidePopover()"><slot name="sort"/></div>
    <ShelfViewPicker v-model:view="view" v-model:density="density" :columns="columns" :comic="comic"/>
    <button class="study-tool" :aria-label="comic?'导入漫画':'导入书籍'" title="导入" :disabled="busy||!canImport" @click="emit('import')"><FolderInput/><span>导入</span></button>
    <button class="study-tool" :aria-label="comic?'整理漫画':'整理书架'" title="整理" :disabled="busy||!canOrganize" @click="emit('organize')"><SlidersHorizontal/><span>整理</span></button>
    <button class="study-tool" title="更多操作" aria-label="更多操作" :popovertarget="uid+'-more'" @click="show(more,$event)"><Ellipsis/></button>
    <div popover="auto" class="study-small-menu" :id="uid+'-more'" ref="more" @click="($event.target as Element).closest('button')&&more?.hidePopover()">
      <slot name="more"/>
    </div>
  </header>
</template>
