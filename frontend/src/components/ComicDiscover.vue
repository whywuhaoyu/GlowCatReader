<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowLeft,ChevronLeft,ChevronRight,X} from 'lucide-vue-next'
import {api} from '../api'
import Cover from './Cover.vue'
import {friendlyError} from '../online'
import {sessions,type Hit} from '../discovery'
import {comicPosition,type Comic} from '../comic_pages'
import {changeSources,entryMap,type CenterEntry} from '../source_center'
import {privacyVersion} from '../privacy'
type Sample={chapters:number;titles:{title:string;id:string}[];chapter_id:string;page:number;pages:number;first:string;cover:string;author?:string;description?:string}
const props=defineProps<{generation:string;from?:Comic}>()
const emit=defineEmits<{open:[id:string];read:[id:string,chapter:string,page:number];refresh:[];downloads:[];manage:[target:CenterEntry]}>()
const base='/comics/sources',volumes='/comics/downloads/volumes'
const popup=ref<HTMLDialogElement>(),body=ref<HTMLElement>(),row=ref<Hit>(),sample=ref<Sample>(),reading=ref(false)
const source=computed(()=>entryMap.value.get(row.value?.ref||''))
const details=ref<{format:string;size:number}>(),busy=ref(false),saving=ref(false),error=ref('')
const size=(bytes?:number)=>bytes?(bytes/1048576).toFixed(1)+' MB':'原站未标明大小'
const current=computed(()=>sample.value?.titles.find(t=>t.id===sample.value?.chapter_id))
let version=0,controller:AbortController|undefined
function close(){
  version++;controller?.abort()
  popup.value?.close();busy.value=saving.value=false
  sample.value=details.value=row.value=undefined
}
watch(privacyVersion,close)
onBeforeUnmount(close)
async function run(task:(signal:AbortSignal)=>Promise<void>,save=false){
  if(busy.value)return
  const id=++version
  controller=new AbortController()
  busy.value=true;saving.value=save;error.value=''
  try{await task(controller.signal)}
  catch(e){if(id===version)error.value=friendlyError(e)}
  finally{if(id===version){busy.value=false;saving.value=false}}
}
function preview(chapter='',page=0,full=false){
  const item=row.value!
  return run(async signal=>{
    const res=await api<Sample>(base+'/preview',{generation:props.generation,source:item.source,item,chapter_id:chapter,page,sample:full,directory:!full},signal)
    if(signal.aborted)return
    sample.value=res;reading.value=full
    await nextTick()
    body.value?.scrollTo(0,0)
  })
}
async function show(item:Hit){
  if(busy.value)return
  saving.value=false;row.value=item;error.value='';reading.value=false;sample.value=details.value=undefined
  await nextTick()
  popup.value?.showModal()
  if(item.mode!=='file')await preview()
  else if(source.value?.allow_download!==false)await inspect()
}
function inspect(){
  const item=row.value!,site=source.value
  return run(async signal=>{
    if(!site?.enabled)throw Error('请先在来源中心启用此来源。')
    if(!site.builtin&&site.allow_download===false)await changeSources(props.generation,[site],{allow_download:true})
    details.value=await api(volumes+'/inspect',{source:item.source,item},signal)
  })
}
function queue(){
  const item=row.value!
  return run(async signal=>{
    const res=await api<{id?:string}>(volumes+'/start',{generation:props.generation,source:item.source,item})
    if(signal.aborted)return
    close()
    if(res.id)emit('open',res.id)
    else emit('downloads')
  },true)
}
function add(continueHere=false){
  const item=row.value!,selected=sample.value
  return run(async signal=>{
    const res=await api<{id:string;chapter_id?:string}>(base+'/add',{generation:props.generation,
      source:item.source,item,chapter_id:continueHere?selected?.chapter_id:''})
    if(signal.aborted)return
    sessions.comic.bindShelf(item,res.id)
    emit('refresh');close()
    if(continueHere&&res.chapter_id&&selected)emit('read',res.id,res.chapter_id,selected.page)
    else emit('open',res.id)
  },true)
}
defineExpose({show})
</script>
<template>
  <dialog class="ui find-sample" :class="{'reading-sample':reading}" ref="popup" :aria-label="row?.mode==='file'?'核对整卷下载':'漫画预览'"
    @click.self="!saving&&close()" @cancel.prevent="!saving&&close()">
    <section v-if="row" class="sheet">
      <header class="sheet-top">
        <button v-if="reading" class="link" :disabled="busy" @click="reading=false;error='';body?.scrollTo(0,0)"><ArrowLeft/>目录</button>
        <h2>{{row.title}}</h2>
        <button class="compact" aria-label="关闭预览" :disabled="saving" @click="close"><X/></button>
      </header>
      <p v-if="error" class="sample-banner harbor-error" role="alert">{{error}} <button v-if="!sample&&row.mode!=='file'" @click="preview()">重试</button></p>
      <div ref="body" class="sheet-body">
        <p v-if="from" class="sample-position">原作《{{from.title}}》{{[from.author,from.source_name,from.version,comicPosition(from)].filter(Boolean).join(' · ')}}。请核对画面和页序，两个版本的进度分别保存。</p>
        <p v-if="busy&&!sample" role="status">{{row.mode==='file'?'正在核对文件…':'正在读取目录和首张预览…'}}</p>
        <template v-if="row.mode==='file'">
          <h3>{{details?'确认整卷下载':'核对来源与下载许可'}}</h3>
          <p>{{source?.name}} · {{source?.host}}　{{details?.format}} {{size(details?.size||row.size)}}</p>
          <p v-if="source?.allow_download===false">仅在原站允许下载时为此来源开启离线功能。下一步先核对文件格式和大小。</p>
          <p v-else>下载完成后还会核对文件、章节与页数。需要再次确认才会加入漫画架。</p>
        </template>
        <template v-else-if="sample">
          <template v-if="!reading">
            <div class="sample-about">
              <button class="preview-cover" aria-label="试读本话" :disabled="busy" @click="preview(sample.chapter_id,0,true)">
                <Cover :book="{title:row.title,author:sample.author||row.author||'',format:'漫画',source_id:row.source,source_name:row.source_name,
                  rating:row.rating,cover_url:row.cover?.startsWith('data:image/jpeg;base64,')?row.cover:null}"/>
              </button>
              <div><h3>{{sample.author||row.author||row.source_name}}</h3>
                <p>{{[row.source_name,row.language,row.version,sample.chapters+' 话'].filter(Boolean).join(' · ')}}</p>
                <p>{{sample.description||row.description}}</p>
                <p v-if="source?.note">{{source.note}}</p>
                <p v-if="!from">点选章节可以临时试读。关闭预览不会添加收藏。</p>
              </div>
            </div>
            <div class="sample-toc">
              <button v-for="(ch,i) in sample.titles" :key="ch.id" :disabled="busy" :title="ch.title" @click="preview(ch.id,0,true)">
                <small>{{i+1}}</small><span>{{ch.title}}</span>
              </button>
            </div>
          </template>
          <img v-else-if="sample.cover" class="sample-page" :src="sample.cover" :alt="current?.title+' 第 '+(sample.page+1)+' 页'">
        </template>
      </div>
      <footer class="sheet-actions">
        <template v-if="row.mode==='file'">
          <button :disabled="saving" @click="close">取消</button>
          <button class="primary" :disabled="busy" @click="details?queue():inspect()">{{details?'确认下载':source?.allow_download===false?'已确认此来源允许下载':'核对文件'}}</button>
        </template>
        <template v-else>
          <div v-if="sample&&reading" class="sample-controls">
            <span :title="current?.title">{{current?.title}}</span>
            <button :disabled="busy||!sample.page" aria-label="上一页" @click="preview(sample.chapter_id,sample.page-1,true)"><ChevronLeft/></button>
            <small>{{sample.page+1}} / {{sample.pages}}</small>
            <button :disabled="busy||sample.page+1>=sample.pages" aria-label="下一页" @click="preview(sample.chapter_id,sample.page+1,true)"><ChevronRight/></button>
          </div>
          <button v-if="sample&&!reading" :disabled="busy" @click="preview(sample.titles[0].id,0,true)">试读首话</button>
          <button class="primary" :disabled="busy" @click="add(reading)">{{reading?'收藏并从此页阅读':'收藏并查看章节'}}</button>
        </template>
      </footer>
    </section>
  </dialog>
</template>
<style scoped>
.ui.find-sample{width:min(740px,94vw)}
.ui.reading-sample{width:min(980px,95vw)}
.find-sample .sheet{max-height:92vh}
.find-sample .sheet-body{min-height:100px;overflow:auto;display:block}
.find-sample p{line-height:1.75;color:var(--ui-muted);margin-block:8px;overflow-wrap:anywhere}
.find-sample .sample-banner{margin:12px 24px 0;color:var(--danger)}
.find-sample .sample-position{padding:9px 13px;margin:0 0 14px;background:var(--ui-surface);border-inline-start:2px solid var(--ui-accent);color:var(--ui-ink)}
.sample-about{display:flex;align-items:flex-start;gap:22px;padding-bottom:16px}
.find-sample .sample-about button{padding:0;flex:none;overflow:hidden;max-width:32%;border:0}
.find-sample .sample-about button.preview-cover{width:132px;aspect-ratio:172/248;background:none;border-radius:3px}
.preview-cover :deep(.ink-book-cover),.preview-cover :deep(.ink-book-cover>svg){width:100%;height:100%;display:block}
.preview-cover :deep(img){width:100%;height:100%;object-fit:contain}
.sample-about img{max-width:100%;max-height:220px}
.sample-toc{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,225px),1fr));gap:6px 18px}
.find-sample .sample-toc button{justify-content:start;background:transparent;border:0;border-bottom:1px solid var(--ui-line);padding:9px 6px}
.sample-toc small{font-variant-numeric:tabular-nums;color:var(--ui-muted);min-width:24px}
.sample-toc span,.sample-controls span,.find-sample h2{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sample-page{display:block;max-width:100%;margin:auto}
.sample-controls{display:flex;align-items:center;min-width:0;gap:9px;margin-right:auto}
.sample-controls small{white-space:nowrap}
</style>
