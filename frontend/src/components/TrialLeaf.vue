<script setup lang="ts">
import {onBeforeUnmount,onMounted,ref,shallowRef} from 'vue'
import {X} from 'lucide-vue-next'
import {api} from '../api'
import {workFormat,type Work} from '../catalogue'
import type {ChapterContent} from '../book_types'
import type {Chapter} from '../comic_pages'
import PdfReader from './PdfReader.vue'

const props=defineProps<{work:Work}>()
const emit=defineEmits<{read:[];close:[]}>()
const panel=ref<HTMLDialogElement>(),copy=ref(''),pictures=shallowRef<string[]>([]),failure=ref(''),page=ref(0)
const request=new AbortController(),id=encodeURIComponent(props.work.id)
onBeforeUnmount(()=>request.abort())
onMounted(async()=>{
 panel.value?.showModal()
 const work=props.work
 try{
  if('format' in work){
   if(work.format==='pdf')return
   if(work.source_id||work.format==='web'){
    copy.value=work.description||'这部作品来自在线书源，试读不会请求远程章节。请在详情核对离线情况。'
    return
   }
   for(let i=0;i<Math.min(work.chapter_count,3);i++){
    const c=await api<ChapterContent>('/books/'+id+'/chapters/'+i,undefined,request.signal)
    const sample=c.text.trim()
    if(sample&&(!copy.value||sample.length>=100))copy.value=Array.from(sample.slice(0,3001)).slice(0,1500).join('')+(sample.length>1500?'…':'')
    if(sample.length>=100)break
   }
   if(!copy.value)failure.value='开篇没有可以预览的文字，请翻开原书查看图文。'
  }else{
   const comic=await api<{chapters:(Chapter&{source:string})[];description?:string}>('/comics/detail/'+id,undefined,request.signal)
   const first=comic.chapters.find(c=>!c.missing)
   if(first&&['copy','local'].includes(first.source)){
    pictures.value=Array.from({length:Math.min(3,first.page_count)},(_,i)=>'/api/comics/chapters/'+encodeURIComponent(first.id)+'/pages/'+i)
   }else copy.value=comic.description||'这部漫画没有可直接预览的本机原件。'
  }
 }catch{if(!request.signal.aborted)failure.value='暂时无法试读，请在作品详情中核对原件。'}
})
</script>
<template>
 <dialog class="trial" ref="panel" aria-label="作品试读" @keydown.stop @cancel.prevent="emit('close')">
  <header><h3 class="clip">{{work.title}}</h3><span>{{workFormat(work)}}</span><button class="plain" aria-label="结束试读" @click="emit('close')"><X/></button></header>
  <div class="trial-paper">
   <p v-if="failure" role="status">{{failure}}</p>
   <PdfReader v-else-if="'format' in work&&work.format==='pdf'" :url="'/api/books/'+id+'/file'" :title="work.title" :initial-state="{page:1,zoom:1,scroll:0}"/>
   <img v-else-if="pictures.length" :src="pictures[page]" :alt="'试读第 '+(page+1)+' 页'" @error="failure='预览页无法读取，请在详情核对本机文件。'">
   <p v-else>{{copy||'正在翻开…'}}</p>
  </div>
  <footer><small>试读不改变阅读进度</small>
   <template v-if="pictures.length>1&&!failure"><button class="plain" :disabled="!page" @click="page--">上一页</button><button class="plain" :disabled="page===pictures.length-1" @click="page++">下一页</button></template>
   <button class="primary" @click="emit('read')">打开原书</button>
  </footer>
 </dialog>
</template>
<style scoped>
dialog.trial{margin:auto;padding:0;background:var(--ui-page);color:var(--ui-ink);width:min(875px,93vw);height:min(890px,92vh);border:1px solid var(--ui-line);border-radius:6px;box-shadow:0 22px 80px #040e1680}
.trial[open]{display:grid;grid-template-rows:auto minmax(0,1fr) auto}
.trial::backdrop{background:#03101180}
.trial :is(header,footer){display:flex;align-items:center;gap:12px;padding:12px 22px;color:var(--ui-muted)}
.trial h3,.trial small{margin:0 auto 0 0}
.trial h3{font:600 21px/1.6 var(--ink-serif);color:var(--ui-ink)}
.trial header{border-bottom:1px solid var(--ui-line)}
.trial footer{border-top:1px solid var(--ui-line)}
.trial-paper{min-height:0;overflow:auto;display:flex;flex-direction:column;position:relative;overscroll-behavior:contain}
.trial-paper p{font:400 21px/2 var(--ink-serif);white-space:pre-line;padding:5% 9%;overflow-wrap:anywhere;margin:0}
.trial-paper img{width:100%;height:auto;object-fit:contain;margin:auto}
</style>
