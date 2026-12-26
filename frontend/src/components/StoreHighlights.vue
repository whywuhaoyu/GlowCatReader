<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight,RefreshCw,X} from 'lucide-vue-next'
import Cover from './Cover.vue'
import {type Hit, type Card, emptyFilters, searchText} from '../discovery'
import {itemId,workCover,workLength,type Work} from '../discovery_results'

type Filter=ReturnType<typeof emptyFilters>
type Field='author'|'source'|'genre'|'length'|'status'
interface Shelf {kind:string;label:string;field:Field;value:string;count:number}
const props=defineProps<{items:Card[];library:Map<string,Work>;comic:boolean;topics:boolean;pick:boolean;filter:Filter}>()
defineEmits<{apply:[patch:Partial<Filter>];hide:[area:'topics'|'pick'];open:[row:Hit]}>()
const cursor=ref(0)
const day=new Date()
const today=Math.floor(Date.UTC(day.getFullYear(),day.getMonth(),day.getDate())/86400000)
const chosen=computed(()=>props.items[(today+cursor.value)%props.items.length]?.main)
const book=computed(()=>props.library.get(itemId(chosen.value)||''))
const facts=computed(()=>[chosen.value.author,chosen.value.source_name].filter(Boolean).join(' · '))

// 只在符合本次筛选的书目中计数。每类先展示一个入口，再用其他题材补齐。
const shelves=computed(()=>{
  const by=new Map<string,Shelf>()
  function tag(field:Field,kind:string,value?:string,label=value){
    if(!value||!label||props.filter[field]||value.length>120)return
    const key=field+' '+value
    const option=by.get(key)
    if(option)option.count++
    else by.set(key,{field,kind,label,value,count:1})
  }
  for(const {main:r} of props.items){
    tag('author','作者',r.author?.trim())
    tag('source','来源',r.ref,r.source_name)
    for(const genre of new Set(r.genres))tag('genre','题材',genre)
    const length=workLength(r,props.library.get(itemId(r)||''))
    if(length)tag('length','篇幅',length,length==='long'?'长篇慢读':'短篇小集')
    if(r.completed!=null)tag('status','进度',r.completed?'done':'series',r.completed?'完结作品':'连载中')
  }
  const list=[...by.values()].filter(s=>s.count<props.items.length).sort((a,b)=>b.count-a.count)
  const top:Shelf[]=[]
  for(const s of list){
    if(s.field==='author'&&s.count===1||top.some(old=>old.field===s.field))continue
    top.push(s)
    if(top.length===3)break
  }
  for(const s of list){
    if(top.length===3)break
    if(!top.includes(s))top.push(s)
  }
  const genres=list.filter(s=>s.field==='genre'&&!top.includes(s)).slice(0,6)
  return {top,genres}
})
const showTopics=computed(()=>props.topics&&shelves.value.top.length>0)
const count=(s:Shelf)=>s.field==='author'?props.items.filter(({main})=>searchText(main.author||'').includes(searchText(s.value))).length:s.count
</script>
<template>
  <section v-if="chosen&&(pick||showTopics)" class="shop-spread" aria-label="书店选读" :class="{'shop-single':!showTopics||!pick}">
    <section v-if="showTopics" class="shop-topics">
      <header><h3>专题入口</h3><button aria-label="隐藏专题入口" class="link" @click="$emit('hide','topics')"><X/></button></header>
      <div class="shop-topics-grid">
        <button v-for="(s,i) in shelves.top" :key="s.field+s.value" :title="s.label" @click="$emit('apply',{[s.field]:s.value})">
          <span>{{s.kind}} · 0{{i+1}} <ArrowUpRight/></span>
          <strong>{{s.label}}</strong><small>本次选书 · {{count(s)}} {{comic?'部':'本'}}</small>
        </button>
      </div>
      <div v-if="shelves.genres.length" class="shop-genres"><span>更多题材</span>
        <button v-for="s in shelves.genres" :key="s.value" :title="s.label" @click="$emit('apply',{genre:s.value})">{{s.label}}</button>
      </div>
    </section>
    <aside v-if="pick" class="shop-pick">
      <header><h3>今日随便翻</h3><button class="link" aria-label="隐藏今日随便翻" @click="$emit('hide','pick')"><X/></button></header>
      <div class="shop-book">
        <Cover :book="workCover(chosen,book,comic)"/>
        <div><strong :title="chosen.title">{{chosen.title}}</strong><small :title="facts">{{facts}}</small>
          <p v-if="chosen.description||chosen.latest">{{chosen.description||chosen.latest}}</p></div>
      </div>
      <footer>
        <button class="primary" @click="$emit('open',chosen)">{{book?'查看藏书':'翻开预览'}}</button>
        <button v-if="items.length>1" @click="cursor++"><RefreshCw/>换一{{comic?'部':'本'}}</button>
      </footer>
    </aside>
  </section>
</template>
<style scoped>
.shop-spread{display:grid;grid-template-columns:minmax(0,1fr) clamp(296px,33%,424px);gap:var(--find-gap);min-width:0;margin:0 0 24px}
.shop-spread.shop-single{grid-template-columns:minmax(0,1fr)}
.shop-spread :is(header,footer,.shop-genres,.shop-book){display:flex;align-items:center;gap:9px;min-width:0}
.shop-spread header{justify-content:space-between}
.shop-spread h3{font:600 calc(17px * var(--font-scale))/1.4 var(--ink-serif);margin:0}
.shop-spread header button.link{padding:3px;min-height:24px;color:var(--ui-muted)}
.shop-spread svg{width:15px;height:15px}
.shop-topics{min-width:0;display:flex;flex-direction:column;gap:12px}
.shop-topics-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));gap:12px;flex:1}
.shop-spread .shop-topics-grid button{display:flex;min-width:0;min-height:116px;flex-direction:column;align-items:stretch;justify-content:flex-start;text-align:left;gap:5px;padding:14px;border:1px solid var(--ui-line);background:var(--ui-surface)}
.shop-spread .shop-topics-grid button:hover,.shop-spread .shop-genres button:hover{background:var(--chosen);border-color:var(--ui-accent)}
.shop-topics-grid span{display:flex;align-items:center;justify-content:space-between;color:var(--ui-accent);font:500 calc(12px * var(--font-scale))/1.5 var(--font-ui);letter-spacing:.06em}
.shop-spread :is(strong,small,.shop-genres button){display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;min-width:0}
.shop-spread strong{font:600 calc(16px * var(--font-scale))/1.55 var(--ink-serif);margin-top:auto}
.shop-spread :is(small,.shop-genres,.shop-book p){font-size:calc(13px * var(--font-scale));line-height:1.55;color:var(--ui-muted)}
.shop-genres{flex-wrap:wrap}
.shop-spread .shop-genres button{font-size:inherit;max-width:min(12em,100%);min-height:26px;padding:3px 9px;border-color:transparent;background:var(--ui-surface)}
.shop-pick{min-width:0;display:grid;gap:10px;align-content:space-between;background:color-mix(in srgb,var(--ui-accent) 6%,var(--ui-control));padding:14px 16px 16px;border-radius:5px}
.shop-single .shop-pick{grid-template-columns:1fr minmax(120px,190px);column-gap:24px}
.shop-single .shop-pick header{grid-column:1/-1}
.shop-single .shop-pick footer{align-self:center;flex-wrap:wrap}
.shop-pick h3{font:600 calc(13px * var(--font-scale))/1.5 var(--font-ui);color:var(--ui-accent);letter-spacing:.05em}
.shop-book>div{min-width:0}
.shop-book :deep(.ink-book-cover){overflow:hidden;flex:0 0 70px;aspect-ratio:172/248;box-shadow:1px 2px 6px #231c171c}
.shop-book :deep(.ink-book-cover>*){display:block;width:100%;height:100%;object-fit:contain}
.shop-book p{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;margin:7px 0 0;overflow:hidden;overflow-wrap:anywhere}
.shop-spread footer button{font-size:calc(13px * var(--font-scale));min-height:30px;white-space:nowrap}
.shop-spread footer button.primary{flex:1}
@container discovery (max-width: 876px){
  .shop-spread{grid-template-columns:minmax(0,1fr)}
  .shop-pick{grid-template-columns:1fr minmax(145px,34%);column-gap:16px}
  .shop-pick header{grid-column:1/-1}
  .shop-pick footer{align-self:center;flex-wrap:wrap}
}
@container discovery (max-width: 560px){
  .shop-spread .shop-pick{grid-template-columns:minmax(0,1fr)}
  .shop-spread .shop-topics-grid button{min-height:94px;padding:10px}
}
</style>
