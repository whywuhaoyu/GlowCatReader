<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,shallowRef} from 'vue'
import {api} from '../api'
import type {Book} from '../book_types'

type Status={indexed:string[];total?:number;done?:number;empty?:number;unchanged?:number;failed?:number;partial?:number;running:boolean;paused:boolean;cancelling:boolean;message?:string}
const props=defineProps<{generation:string;source:Book[];ready:boolean;selected?:Book}>()
const emit=defineEmits<{indexed:[ids:string[]]}>()
const status=shallowRef<Status>(),panel=ref<HTMLElement>(),error=ref(''),sending=ref(false)
const local=computed(()=>props.source.filter(w=>!w.source_id&&w.format!=='web').map(b=>b.id))
const present=computed(()=>new Set(status.value?.indexed||[]))
const indexed=computed(()=>local.value.filter(k=>present.value.has(k)).length)
const controller=new AbortController()
let timer=0,last=''
async function action(name:string){
 if(sending.value||controller.signal.aborted)return
 clearTimeout(timer)
 sending.value=true;error.value=''
 try{
  const build=name==='build'||name==='rebuild'
  if(build&&(!props.ready||!local.value.length))return
  const params=build?{book_ids:name==='rebuild'?[props.selected!.id]:local.value,rebuild:name==='rebuild'}:{action:name}
  const s=await api<Status>('/books/index/'+(build?'build':'control'),{generation:props.generation,...params},controller.signal)
  if(controller.signal.aborted)return
  status.value=s
  const key=JSON.stringify(s.indexed)+String(s.running)
  if(key!==last&&(!s.running||!last||s.paused)){last=key;emit('indexed',s.indexed)}
  if(s.running)timer=window.setTimeout(()=>void action('status'),s.paused?1500:680)
 }catch{if(!controller.signal.aborted)error.value='索引暂不可用，请稍后刷新。'}
 finally{sending.value=false}
}
function open(e:MouseEvent){
 const rect=(e.currentTarget as HTMLElement).getBoundingClientRect()
 if(panel.value){panel.value.style.left=Math.max(8,Math.min(rect.left,innerWidth-445))+'px';panel.value.style.bottom=(innerHeight-rect.top+6)+'px'}
}
onMounted(()=>void action('status'))
onBeforeUnmount(()=>{clearTimeout(timer);controller.abort()})
</script>
<template>
 <button popovertarget="search-index-status" aria-label="管理正文索引" @click="open">
  <span v-if="status?.running">{{status.paused?'索引暂停':'索引更新中'}} {{status.done}} / {{status.total}}</span>
  <span v-else>仅查本地 · 正文已索引 {{indexed}} / {{local.length}}</span>
 </button>
 <div popover="auto" id="search-index-status" ref="panel" class="reading-index">
  <strong>本机全文索引</strong>
  <p>当前范围内有 {{local.length}} 本本地图书。本次打开软件期间保留索引，关闭后释放。更新时跳过未变化的原件。</p>
  <p>支持 TXT、EPUB 和带文字层的 PDF。扫描件与纯图片无法按正文查找，不访问在线来源。</p>
  <p role="status">{{error||status?.message}}</p>
  <p v-if="status?.total">完成 {{status.done}} / {{status.total}}　未变化 {{status.unchanged}}　无文字 {{status.empty}}　部分可用 {{status.partial}}　失败 {{status.failed}}</p>
  <div>
   <template v-if="status?.running">
    <button :disabled="sending||status.cancelling" @click="action(status.paused?'resume':'pause')">{{status.paused?'继续':'暂停'}}</button>
    <button :disabled="sending||status.cancelling" @click="action('cancel')">{{status.cancelling?'正在停止':'取消建立'}}</button>
   </template>
   <template v-else>
    <button class="ls-primary" :disabled="!ready||!local.length||sending" @click="action('build')">{{indexed?'增量更新':'建立索引'}}</button>
    <button :disabled="!ready||!selected||!local.includes(selected.id)||sending" @click="action('rebuild')">重建所选书</button>
    <button :disabled="sending||!present.size" @click="action('clear')">释放全部索引</button>
   </template>
   <button v-if="error" @click="action('status')">刷新</button>
  </div>
 </div>
</template>
