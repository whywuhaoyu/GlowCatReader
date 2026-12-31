<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef} from 'vue'
import {X} from 'lucide-vue-next'
import {api} from '../api'
import type {Book} from '../book_types'

type Status={indexed:string[];total?:number;done?:number;empty?:number;unchanged?:number;failed?:number;partial?:number;running:boolean;paused:boolean;cancelling:boolean;message?:string}
const props=defineProps<{generation:string;source:Book[];ready:boolean;selected?:Book}>()
const emit=defineEmits<{indexed:[ids:string[]];unavailable:[];finished:[]}>()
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
  if(build&&(!props.ready||!local.value.length||name==='rebuild'&&(!props.selected||!local.value.includes(props.selected.id))))return
  if(build)last=''
  const params=build?{book_ids:name==='rebuild'?[props.selected!.id]:local.value,rebuild:name==='rebuild'}:{action:name}
  const s=await api<Status>('/books/index/'+(build?'build':'control'),{generation:props.generation,...params},controller.signal)
  if(controller.signal.aborted)return
  const finished=build||status.value?.running
  status.value=s
  const key=JSON.stringify(s.indexed)+String(s.running)
  if(key!==last&&(!s.running||!last||s.paused)){last=key;emit('indexed',s.indexed)}
  if(s.running)timer=window.setTimeout(()=>void action('status'),s.paused?1500:680)
  else if(finished&&s.total&&s.done===s.total&&!s.failed&&!s.empty&&!s.partial&&name!=='cancel'&&panel.value?.matches(':popover-open')){
   panel.value.hidePopover()
   emit('finished')
  }
 }catch{if(!controller.signal.aborted){error.value='索引暂不可用，请稍后刷新。';last='';emit('unavailable')}}
 finally{sending.value=false}
}
const trigger=ref<HTMLButtonElement>()
function position(){
 if(!panel.value||!trigger.value)return
 const rect=trigger.value.getBoundingClientRect()
 Object.assign(panel.value.style,{left:Math.max(8,Math.min(rect.left,innerWidth-438))+'px',bottom:(innerHeight-rect.top+6)+'px',maxHeight:Math.max(0,rect.top-14)+'px'})
}
function close(){
 panel.value?.hidePopover()
 trigger.value?.focus()
}
onMounted(()=>{void action('status');window.addEventListener('resize',position)})
onBeforeUnmount(()=>{clearTimeout(timer);controller.abort();window.removeEventListener('resize',position)})
</script>
<template>
 <button ref="trigger" popovertarget="search-index-status" aria-label="管理正文索引" @click="position">
  <span v-if="error">索引不可用 · 刷新</span>
  <span v-else-if="!status">正在核对索引…</span>
  <span v-else-if="status.running">{{status.paused?'索引暂停':'索引更新中'}} {{status.done}} / {{status.total}}</span>
  <span v-else>仅查本地 · 正文已索引 {{indexed}} / {{local.length}}</span>
 </button>
 <div popover="auto" id="search-index-status" ref="panel" class="reading-index" @toggle="nextTick(position)">
  <div class="index-heading"><strong>本机全文索引</strong><button aria-label="关闭索引详情" @click="close"><X/></button></div>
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
<style scoped>
.library-search .reading-index{position:fixed;inset:auto;padding:14px 18px 18px}
.reading-index .index-heading{justify-content:space-between}
.index-heading button{min-width:32px;min-height:32px}
.index-heading svg{width:16px;height:16px}
</style>
