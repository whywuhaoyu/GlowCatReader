<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {api} from '../api'
import {canReadPage,type Chapter} from '../comic_pages'
import type {BookChapter} from '../book_types'
import {novelPath} from '../online'
import {canShow,privateWork,type Family} from '../privacy'
import type {Card,Hit} from '../discovery'
import {entryMap,health} from '../source_center'
import {chapterCount,itemId,shelved,sourceFacts,type Work} from '../discovery_results'

const props=defineProps<{card:Card;library:Map<string,Work>;family:Family;busy:boolean;switching:boolean;inactive?:boolean}>()
const emit=defineEmits<{read:[id:string,chapter?:string,page?:number];detail:[row:Hit];later:[row:Hit];compare:[]}>()
const row=computed(()=>props.card.main)
const id=computed(()=>itemId(row.value))
const active=computed(()=>shelved(row.value,props.library))
const book=computed(()=>props.library.get(id.value||''))
const facts=computed(()=>sourceFacts(row.value,entryMap.value.get(row.value.ref)))
const description=computed(()=>row.value.description||(book.value&&'description' in book.value?book.value.description:''))
const count=computed(()=>chapterCount(book.value)||row.value.chapters)
const chapters=ref<{title:string;id?:string;page:number;disabled:boolean}[]>([]),unavailable=ref(false),limit=ref(3)
const started=computed(()=>book.value&&('state' in book.value?book.value.state?.updated_at:book.value.last_read))
const inspectable=computed(()=>{
 const work=book.value
 if(props.inactive||!active.value||!work||privateWork(work,props.family)||!canShow(work,props.family,'discovery'))return
 return id.value
})
// 只读本机已有目录。未入架的书由用户打开详情时再访问原站。
watch(inspectable,(key,_,cleanup)=>{
 chapters.value=[];unavailable.value=false;limit.value=3
 if(!key)return
 const controller=new AbortController(),{signal}=controller
 const timer=setTimeout(async()=>{
   try{
     const url=props.family==='comic'?'/comics/detail/'+encodeURIComponent(key):novelPath(key)
     const result=await api<{chapters:(Chapter|BookChapter)[]}>(url,undefined,signal)
     if(!signal.aborted)chapters.value=result.chapters.map(c=>({
       id:c.id,title:c.title,page:'index' in c?c.index+1:0,
       disabled:'index' in c?!!(c.error||c.missing&&!c.downloaded):!canReadPage(c)
     }))
   }catch{if(!signal.aborted)unavailable.value=true}
 },125)
 cleanup(()=>{clearTimeout(timer);controller.abort()})
},{immediate:true})
</script>

<template>
 <aside class="result-aside" aria-label="所选作品详情">
  <div class="aside-text">
   <h2>{{row.title}}</h2>
   <p v-if="row.author" class="byline">{{row.author}}</p>
   <p v-if="description" class="summary">{{description}}</p>
   <p class="edition">{{[facts,row.updated,row.genres?.slice(0,3).join(' · ')].filter(Boolean).join(' · ')}}</p>
   <h3 v-if="chapters.length||count||row.latest||book?.current_title">目录<small v-if="count">共 {{count}} {{family==='comic'?'话':'章'}}</small></h3>
   <p v-if="unavailable">本机目录暂时无法读取</p>
   <button class="aside-line" v-for="(chapter,i) in chapters.slice(0,limit)" :key="i" :disabled="chapter.disabled||switching"
     @click="id&&emit('read',id,chapter.id,chapter.page)">{{chapter.title}}</button>
   <button v-if="limit>3&&chapters.length>limit" class="link" @click="limit+=50">更多章节</button>
   <p v-if="row.latest" class="aside-line">最新　{{row.latest}}</p>
   <p v-if="book?.current_title" class="aside-line">读至　{{book.current_title}}</p>
   <template v-if="!row.local">
    <h3 v-if="card.variants.length>1">不同来源</h3>
    <button v-for="v in card.variants.slice(0,6)" :key="v.key" class="aside-line" @click="emit('detail',v)">
      <span>{{v.source_name}}</span><small v-if="entryMap.has(v.ref)">{{health(entryMap.get(v.ref)!)}}</small>
    </button>
    <button v-if="card.variants.length>1" class="link" @click="emit('compare')">比较 {{card.variants.length}} 个版本</button>
   </template>
  </div>
  <footer>
   <button v-if="id&&active&&!switching" class="primary" @click="emit('read',id)">{{started?'继续阅读':'开始阅读'}}</button>
   <button v-else-if="!id&&row.mode!=='file'&&!switching" class="primary" :disabled="busy" @click="emit('later',row)">{{family==='comic'?'加入想看':'加入待读'}}</button>
   <button v-if="row.local&&family==='novel'&&chapters.length>3" :aria-expanded="limit>3" @click="limit=limit>3?3:50">{{limit>3?'收起目录':'展开目录'}}</button>
   <button v-else-if="!row.local||family==='comic'" @click="emit('detail',row)">{{switching?'对照进度':id&&!active?'查看回收站':row.mode==='file'?'查看下载':'查看详情'}}</button>
  </footer>
 </aside>
</template>

<style scoped>
.result-aside{border-left:1px solid var(--ui-line);position:sticky;top:0;display:flex;flex-direction:column;min-width:0;max-height:calc(100vh - 210px);padding-left:clamp(15px,2.1vw,36px);gap:18px;align-self:start}
.aside-text{overflow:auto;min-height:0;scrollbar-width:thin;overflow-wrap:anywhere;font-size:var(--desk-size);padding-right:3px}
.result-aside h2{font:650 clamp(24px,2.1vw,34px)/1.35 var(--ink-serif);margin:0 0 6px}
.result-aside h3{display:flex;align-items:center;gap:8px;font:600 17px/1.6 var(--ink-serif);margin:20px 0 5px}
.result-aside p{font-size:inherit;line-height:1.65;margin:5px 0}
.result-aside .summary{display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden;white-space:pre-line}
.result-aside .byline{font-weight:530}
.result-aside .edition,.result-aside small{color:var(--ui-muted);font:400 13px/1.6 var(--font-ui)}
.result-aside .aside-line{margin:0;padding:9px 0;border:none;border-top:1px solid var(--ui-line);border-radius:0;width:100%;text-align:left;background:none;color:inherit;font-size:inherit;line-height:1.55;white-space:normal}
.result-aside button.aside-line{justify-content:space-between;gap:8px}
.result-aside button.aside-line:hover{color:var(--ui-accent);background:var(--ui-hover)}
.result-aside footer{display:flex;gap:9px;flex-wrap:wrap;margin-top:auto}
@media(min-height:660px) and (min-width:1200px){
  .result-aside{min-height:calc(100vh - 210px)}
  .aside-text{font-size:max(var(--desk-size),clamp(16px,1.23vw,19px))}
}
.result-aside footer button{flex:auto;min-height:37px;padding:6px 10px;white-space:nowrap}
@media(max-height:650px){.result-aside{max-height:calc(100vh - 148px)}}
</style>
