<script setup lang="ts">
import {computed,ref,shallowRef,watch} from 'vue'
import {api} from '../api'
import {novelPath} from '../online'
import type {Family} from '../privacy'
import type {BookAnnotation,BookDetail,ReadingTarget} from '../book_types'
import {catalogue,keyFor} from '../catalogue'
import {canReadPage,type Chapter} from '../comic_pages'

type ComicDetail={chapters:Chapter[];bookmarks:{id:string;chapter_id:string;note:string;page:number;offset?:number;half?:'left'|'right'}[]}
const props=defineProps<{family:Family;workId:string;title:string;author:string;line?:string;amount:string;action:string;details:string;allowed:boolean;plaque:boolean}>()
const emit=defineEmits<{studio:[];read:[];detail:[];close:[];jump:[target:ReadingTarget];frame:[chapter:string,page:number,offset?:number,half?:'left'|'right',review?:boolean]}>()
const tabs=['内容简介','目录','笔记'] as const
const tab=ref<typeof tabs[number]>('内容简介'),limit=ref(70),state=ref('')
const novel=shallowRef<BookDetail>(),comic=shallowRef<ComicDetail>()
const data=computed(()=>props.allowed?catalogue.value.profiles[keyFor(props.family,props.workId)]||{}:{})
const byline=computed(()=>[data.value.series,data.value.publisher,data.value.published].filter(Boolean).join(' · '))
const date=computed(()=>novel.value?.last_opened_at?.slice(0,10))
const busy=ref(false)
const signature=computed(()=>[data.value.stamp&&'「'+data.value.stamp+'」',data.value.collected?.replaceAll('-','.'),data.value.keepsake].filter(Boolean))
watch(()=>[props.family,props.workId,props.allowed],(_,__,cleanup)=>{
 tab.value='内容简介';state.value='';novel.value=undefined;comic.value=undefined
 if(!props.allowed)return
 const controller=new AbortController(),{signal}=controller
 busy.value=true
 const timer=window.setTimeout(async()=>{
  try{
   if(props.family==='novel'){
    const b=await api<BookDetail>(novelPath(props.workId),undefined,signal)
    if(!signal.aborted)novel.value=b
   }else{
    const c=await api<ComicDetail>('/comics/detail/'+encodeURIComponent(props.workId),undefined,signal)
    if(!signal.aborted)comic.value=c
   }
  }catch{if(!signal.aborted)state.value='暂时无法读取这部作品的目录，请在详情中核对原件。'}
  finally{if(!signal.aborted)busy.value=false}
 },180)
 cleanup(()=>{clearTimeout(timer);controller.abort();busy.value=false})
},{immediate:true})
watch(tab,()=>limit.value=70)
function jump(mark:BookAnnotation){emit('jump',{mode:'review',page:mark.chapter+1,offset:mark.offset,chapterId:mark.chapter_id||novel.value?.chapters[mark.chapter]?.id,mark})}
</script>
<template>
 <aside class="book-reverse" aria-label="封底资料">
  <header>
   <h2>{{title}} <small>{{author}}</small></h2>
   <span>{{[line,amount].filter(Boolean).join('　')}}</span>
  </header>
  <nav aria-label="随书翻阅">
   <button v-for="name in tabs" :key="name" :aria-pressed="name===tab" @click="tab=name">{{family==='comic'&&name==='笔记'?'书签':name}}</button>
  </nav>
  <div v-if="!allowed" class="reverse-paper"><p>作品资料已隐藏。</p></div>
  <div v-else :key="tab" class="reverse-paper">
   <template v-if="tab==='内容简介'">
    <small v-if="byline">{{byline}}</small>
    <p v-if="data.intro||details">{{data.intro||details}}</p>
    <small v-else>尚未填写简介</small>
    <p v-if="data.memo">{{data.memo}}</p>
    <small v-if="data.stars">{{'★'.repeat(data.stars)}}</small>
    <small v-if="date">上次阅读　{{date}}</small>
    <small v-if="novel&&(novel.bookmarks?.length||novel.annotations?.length)">{{novel.bookmarks?.length||0}} 枚书签　{{novel.annotations?.length||0}} 则笔记</small>
    <button v-if="plaque" class="reverse-label" @click="emit('studio')">
     <strong>{{data.precious?'我的典藏':'藏书短笺'}}</strong><span v-for="(v,i) in signature" :key="i">{{v}}</span>
     <span v-if="!signature.length">写下收藏缘由</span>
    </button>
    <button v-else @click="emit('studio')">编辑藏书卡</button>
   </template>
   <p v-else-if="busy">正在翻阅…</p>
   <p v-else-if="state" role="alert">{{state}}</p>
   <template v-else-if="tab==='目录'">
    <button v-for="ch in novel?.chapters.slice(0,limit)" :key="ch.index" class="reverse-entry" :disabled="!!ch.error||ch.missing&&!ch.downloaded" @click="emit('jump',{page:ch.index+1,offset:0,chapterId:ch.id})">{{ch.title}}</button>
    <button v-for="ch in comic?.chapters.slice(0,limit)" :key="ch.id" class="reverse-entry" :disabled="!canReadPage(ch)" @click="emit('frame',ch.id,0)">{{ch.title}}</button>
    <button v-if="(novel?.chapters.length||comic?.chapters.length||0)>limit" @click="limit+=70">继续展开</button>
    <p v-if="!novel?.chapters.length&&!comic?.chapters.length">暂无可用目录</p>
   </template>
   <template v-else>
    <button v-for="mark in novel?.annotations?.slice(0,limit)" :key="mark.id" class="reverse-entry" title="回到原文，不改进度" @click="jump(mark)">
     <small>{{novel?.chapters[mark.chapter]?.title}}</small>{{mark.quote}}<span>{{mark.body}}</span>
    </button>
    <button v-for="m in comic?.bookmarks?.slice(0,limit)" :key="m.id" class="reverse-entry" title="回看书签，不改进度" @click="emit('frame',m.chapter_id,m.page,m.offset,m.half,true)">
     <small>{{comic?.chapters.find(ch=>ch.id===m.chapter_id)?.title}} · 第 {{m.page+1}} 页{{m.half==='right'?' · 右半页':m.half==='left'?' · 左半页':''}}</small>{{m.note}}
    </button>
    <button v-if="(novel?.annotations?.length||comic?.bookmarks?.length||0)>limit" @click="limit+=70">继续展开</button>
    <p v-if="!novel?.annotations?.length&&!comic?.bookmarks?.length">{{family==='comic'?'还没有书签。':'还没有笔记。'}}</p>
   </template>
  </div>
  <footer>
   <button class="room-read" @click="action?emit('read'):emit('detail')">{{action||'详情'}}</button><button @click="emit('close')">归位</button>
  </footer>
 </aside>
</template>
<style scoped>
.book-reverse{grid-column:2;grid-row:1;min-height:0;box-sizing:border-box;width:clamp(253px,32cqw,460px);padding:clamp(16px,3.15cqw,50px) clamp(16px,2.8cqw,42px) clamp(17px,2.5cqw,36px);display:flex;flex-direction:column;gap:clamp(12px,2.7vh,32px);background:var(--ui-page);color:var(--ui-ink);font:400 clamp(15px,1.54cqw,22px)/1.7 var(--ink-serif);overflow-wrap:anywhere}
.book-reverse :is(h2,p){margin:0;font-weight:400}
.book-reverse h2{font-size:clamp(24px,3.5cqw,46px);line-height:1.44;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.book-reverse small,.book-reverse header span{font-size:clamp(13px,1.34cqw,18px);color:var(--ui-muted);display:block}
.book-reverse h2 small{display:inline}
.book-reverse header span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.book-reverse nav,.book-reverse footer{display:flex;align-items:center;justify-content:space-between;gap:4px}
.book-reverse nav{border-bottom:1px solid var(--ui-line)}
.ink-window .book-reverse nav button{padding:6px 3px;border-radius:0;font-size:1em;white-space:nowrap}
.ink-window .book-reverse nav button[aria-pressed=true]{color:var(--ui-accent);box-shadow:0 2px var(--ui-accent)}
.reverse-paper{display:flex;flex-direction:column;gap:12px;overflow:auto;flex:1;min-height:0;scrollbar-width:thin;scrollbar-color:var(--ui-line) transparent}
.reverse-paper>*{flex:none}
.ink-window .book-reverse .reverse-entry{display:block;text-align:left;border-bottom:1px solid var(--ui-line);font-size:.91em;white-space:pre-line}
.reverse-entry span{display:block;color:var(--ui-muted)}
.ink-window .book-reverse .reverse-label{margin-top:auto;flex-direction:column;gap:2px;padding:clamp(12px,2cqw,26px) 16px;border-radius:0;background:var(--tex-linen) center/190px,#f1eee2;background-blend-mode:soft-light;color:#202d26;outline:1px solid #6c674c60;outline-offset:-8px;text-align:center;white-space:pre-line;font-size:.9em}
.reverse-label strong{font-size:1.25em;font-weight:500}
.book-reverse footer button{width:48%;border:1px solid var(--ui-accent);color:var(--ui-accent);padding:6px;white-space:nowrap}
@media(max-height:600px){.book-reverse{padding:12px;gap:8px}.book-reverse h2{font-size:24px}.book-reverse footer button{padding:3px 5px}.reverse-paper{gap:7px}}
</style>
