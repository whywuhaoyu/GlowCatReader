<script lang="ts">
import type {CoverBook} from '../cover_design'

export interface Transfer{
  id:string;book:CoverBook;done:number;total:number;label:string;warning?:boolean;note?:string
  pause?:boolean;resume?:boolean;retry?:boolean
}
</script>

<script setup lang="ts">
import {computed,ref} from 'vue'
import {BookOpen,Pause,Play,RotateCw} from 'lucide-vue-next'
import {coverMode,privacy,type Family} from '../privacy'
import Cover from './Cover.vue'

const props=defineProps<{family:Family;entries:Transfer[];busy:boolean}>()
const emit=defineEmits<{action:[id:string,kind:'pause'|'resume'|'retry'];detail:[id:string]}>()
const chosen=ref('')
// 刷新下载状态时继续显示同一本书，避免重试后右侧明细突然跳到另一本。
const current=computed<Transfer|undefined>(previous=>
  props.entries.find(row=>row.id===chosen.value)||
  props.entries.find(row=>row.id===previous?.id)||
  props.entries.find(row=>row.warning)||props.entries[0])
const unit=computed(()=>props.family==='comic'?'话':'章')
</script>

<template>
 <section v-if="current" class="transfer" aria-label="分书下载进度">
  <div class="spool">
   <article v-for="row in entries" :key="row.id" :class="{chosen:current.id===row.id,warn:row.warning}">
    <button class="transfer-row" :aria-pressed="current.id===row.id" @click="chosen=row.id">
      <span class="transfer-book">
       <Cover v-if="coverMode(row.book,family)==='show'" :book="row.book"/><BookOpen v-else/>
      </span>
      <span class="transfer-info">
       <strong>《{{row.book.title}}》<span>— {{row.label}}</span></strong>
       <small><span>{{row.note}}</span><span>{{row.done}} / {{row.total}} {{unit}}</span></small>
       <progress :value="row.done" :max="row.total||1" :aria-label="row.book.title+'下载进度'"/>
      </span>
    </button>
    <div class="transfer-actions">
     <button v-if="row.pause" :disabled="busy" :aria-label="'暂停下载《'+row.book.title+'》'" title="暂停" @click="emit('action',row.id,'pause')"><Pause/></button>
     <button v-if="row.resume" :disabled="busy||privacy.localOnly" :aria-label="'继续下载《'+row.book.title+'》'" title="继续" @click="emit('action',row.id,'resume')"><Play/></button>
     <button v-if="row.retry" class="retry" :disabled="busy||privacy.localOnly" :aria-label="'重试《'+row.book.title+'》失败项'" title="仅重试失败项" @click="emit('action',row.id,'retry')"><RotateCw/></button>
    </div>
   </article>
  </div>
  <aside :key="current.id" class="transfer-detail" aria-label="下载明细">
   <header>
    <h3>《{{current.book.title}}》</h3>
    <small>{{[current.book.source_name,current.note!==current.book.source_name ? current.note : ''].filter(Boolean).join(' · ')}}</small>
   </header>
   <div class="transfer-scroll" tabindex="0" :aria-label="current.book.title+'下载任务'">
    <slot :id="current.id"/>
   </div>
   <footer>
    <button v-if="current.retry" :disabled="busy||privacy.localOnly" @click="emit('action',current.id,'retry')">{{unit==='话'?'只重试失败的分话':'仅重试失败章节'}}</button>
    <button @click="emit('detail',current.id)">查看目录</button>
   </footer>
  </aside>
 </section>
</template>

<style scoped>
.transfer{display:grid;align-items:start;grid-template-columns:minmax(0,1.9fr) minmax(258px,1fr);--gap:clamp(14px,2.2vw,42px);gap:var(--gap);color:var(--ui-ink);padding-block:clamp(16px,2.6vh,25px);font-variant-numeric:tabular-nums}
.transfer .spool article{--track:var(--ui-accent);display:flex;min-width:0;align-items:center;padding:clamp(12px,1.8vh,23px) clamp(9px,1.6vw,26px);gap:14px;border-radius:4px;margin-bottom:6px}
.transfer .spool article.warn{--track:var(--folio-rust)}
.transfer .spool article:hover{background:var(--ui-hover)}
.transfer .spool article.chosen{background:color-mix(in srgb,var(--ui-accent) 10%,var(--ui-page))}
.transfer .spool .transfer-row{display:grid;grid-template-columns:clamp(62px,min(6.8vw,9.5vh),107px) minmax(0,1fr);align-items:center;gap:clamp(12px,1.8vw,28px);min-width:0;flex:1;padding:0;text-align:left;background:none;color:inherit;border:none;box-shadow:none;white-space:normal}
.transfer-book{display:grid;place-items:center;aspect-ratio: .7;position:relative}
.transfer-book :deep(.ink-book-cover){position:absolute;inset:0;display:block;width:100%;height:100%;box-shadow:0 3px 6px #0002}
.transfer-book :deep(.ink-book-cover :is(svg,img)){display:block;width:100%;height:100%;object-fit:contain}
.transfer-info{min-width:0;line-height:1.54}
.transfer-info strong{font:560 clamp(17px,1.45vw,23px)/1.55 var(--ink-serif);overflow-wrap:anywhere;display:block;margin-left:-.48em}
.transfer-info strong span{font-size:.89em;white-space:nowrap}
.warn .transfer-info strong span,.transfer-actions .retry{color:var(--folio-rust)}
.transfer-info small{display:flex;justify-content:space-between;min-width:0;gap:10px;flex-wrap:wrap;margin-top:8px;font-size:clamp(13px,1.1vw,17px);color:var(--ui-muted)}
.transfer-info small span:last-child{margin-left:auto;white-space:nowrap;color:var(--ui-ink)}
.transfer .transfer-info progress{margin-top:6px;width:100%;appearance:none;border:none;display:block;height:4px}
.transfer-info progress::-webkit-progress-bar{background:color-mix(in srgb,var(--ui-ink) 20%,transparent)}
.transfer-info progress::-webkit-progress-value{background:var(--track)}
.transfer-actions{display:flex;flex-direction:column;gap:8px;width:32px}
.transfer .transfer-actions button{padding:0;width:32px;height:32px;min-width:0;min-height:0;border-radius:50%!important;border:1px solid currentColor;background:none}
.transfer .transfer-actions button:enabled:hover{background:var(--ui-control)}
.transfer-actions button svg{width:16px;height:16px}
.transfer-detail{min-width:0;display:flex;flex-direction:column;position:sticky;top:0;max-height:calc(100vh - 190px);gap:14px;padding-left:var(--gap);border-left:1px solid var(--ui-line)}
.transfer-detail h3{margin:0 0 8px -.45em;overflow-wrap:anywhere;font:600 clamp(19px,1.65vw,27px)/1.42 var(--ink-serif);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.transfer-detail header small{font-size:14px;overflow-wrap:anywhere;color:var(--ui-muted);display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.transfer-scroll{min-height:0;overflow:auto;overscroll-behavior:contain;scrollbar-width:thin;padding-right:4px}
.transfer-detail footer{display:flex;flex-wrap:wrap;gap:10px}
.transfer .transfer-detail footer button{flex:auto;font-size:14px;padding:8px;white-space:nowrap}
.transfer-detail footer button:first-child{background:var(--ui-surface)}
@media(max-width:1020px){
 .transfer{--gap:13px;grid-template-columns:minmax(0,1.52fr) minmax(230px,1fr)}
 .transfer .spool article{gap:7px;padding-inline:7px}
 .transfer .spool .transfer-row{grid-template-columns:52px minmax(0,1fr)}
 .transfer-info small{gap:3px;font-size:12px}
 .transfer-info strong{font-size:16px}
}
</style>
