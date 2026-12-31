<script setup lang="ts" generic="T extends Work">
import {computed,onMounted,ref,shallowRef,watch} from 'vue'
import {ArrowLeft,BookOpen,Shuffle,Layers,ChevronRight} from 'lucide-vue-next'
import {profile,workProgress,workRecent,workState,type Work} from '../catalogue'
import {readShelfFlags} from '../book_shelf'
import {deskCover} from '../desk'
import {bookSeries} from '../book_series'
import {canShow,coverMode,type Family} from '../privacy'
import {trailFilters,type Trail} from '../study'
import {coverSeed} from '../cover_design'
import type {ReadingTarget} from '../book_types'
import ShelfRoom from './ShelfRoom.vue'
import TrialLeaf from './TrialLeaf.vue'

const props=defineProps<{items:T[];family:Family;busy:boolean;paused:boolean;
 describe:(w:T)=>{line:string;amount:string;progress:number;action:string}}>()
const trail=defineModel<Trail>({required:true})
const emit=defineEmits<{close:[];read:[w:T];detail:[w:T];jump:[w:T,t:ReadingTarget];frame:[w:T,ch:string,page:number,offset?:number,half?:'left'|'right',review?:boolean]}>()
const room=shallowRef<{focusBook:()=>void;preview:(angle:number)=>void;stroll:()=>void}>()
const search=ref<HTMLInputElement>(),sample=ref(false)
const folded=computed(()=>trail.value.filter==='套书陈列')
const flags=readShelfFlags()
const allowed=computed(()=>props.items.filter(w=>canShow(w,props.family,'library')&&(folded.value||canShow(w,props.family,'random'))))
const fields=(w:T)=>[w.category,profile(w).tags,profile(w).series,'format' in w?'':w.tags]
const groupId=(w:T)=>{
 const label=profile(w).series
 if(label)return label
 const guess=bookSeries(w.title)
 return guess.numbered&&guess.name&&w.author?guess.name+' · '+w.author:''
}
const groups=computed(()=>{
 const index=new Map<string,T[]>()
 for(const w of allowed.value){
  const id=groupId(w)
  if(!id)continue
  const list=index.get(id)
  if(list)list.push(w)
  else index.set(id,[w])
 }
 const order=(w:T)=>profile(w)[trail.value.sort]||profile(w).volume||bookSeries(w.title).number||Infinity
 for(const [id,items] of index){
  if(items.length<2)index.delete(id)
  else items.sort((a,b)=>order(a)-order(b))
 }
 return index
})
const sets=computed(()=>Array.from(groups.value.values(),list=>list.find(w=>profile(w).main)||list[0]))
const openSet=computed(()=>folded.value&&groups.value.get(trail.value.series)||undefined)
const subset=computed(()=>{
 const t=trail.value
 if(folded.value)return openSet.value||sets.value
 const query=t.query.trim().toLocaleLowerCase()
 const rows=allowed.value.filter(w=>{
  switch(t.filter){
   case '久未打开':return Date.parse(workRecent(w))>0&&Date.parse(workRecent(w))<Date.now()-30*86400000
   case '尚未读过':return !workRecent(w)&&!workProgress(w)&&workState(w)==='未读'
   case '曾经喜欢':return !!(profile(w).precious||(profile(w).stars||0)>=4||('format' in w?flags[w.id]?.includes('favorite'):w.favorite))
   case '相同主题':return fields(w).some(v=>v?.trim()&&v.toLocaleLowerCase().includes(query))
   default:return true
  }
 })
 if(t.filter==='久未打开')return rows.sort((a,b)=>workRecent(a).localeCompare(workRecent(b)))
 // 种子只在本次漫游中有效，打开详情再回来不会重新洗牌。
 const value=new Map(rows.map(w=>[w.id,coverSeed(w.id+t.seed)]))
 return rows.sort((a,b)=>value.get(a.id)!-value.get(b.id)!)
})
const current=computed(()=>subset.value.find(w=>w.id===trail.value.selected)||subset.value[0])
const series=computed(()=>current.value&&folded.value?groups.value.get(groupId(current.value)):undefined)
const next=computed(()=>{
 const list=series.value,w=current.value
 if(!list||!w)return
 return openSet.value?list[list.indexOf(w)+1]:list.find(v=>workState(v)!=='已读')
})
function choose(id:string){trail.value.selected=id}
function flip(){
 const work=current.value
 if(!work||!series.value)return
 const group=groupId(work)
 if(openSet.value){
  trail.value.series=''
  choose(sets.value.find(w=>groupId(w)===group)?.id||'')
 }else{trail.value.series=group;choose(work.id)}
 void room.value?.focusBook()
}
function advance(){
 if(!next.value)return
 const work=next.value
 trail.value.series=groupId(work);choose(work.id)
 void room.value?.focusBook()
}
function keys(e:KeyboardEvent){
 if(e.defaultPrevented||e.isComposing||props.paused||sample.value||document.querySelector('dialog[open]'))return
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){e.preventDefault();search.value?.focus();return}
 if(e.key==='Escape'&&!(e.target instanceof HTMLSelectElement)){
  e.preventDefault()
  if(e.target===search.value&&trail.value.query)trail.value.query=''
  else if(openSet.value)flip()
  else emit('close')
 }
}
watch(()=>trail.value.filter,()=>{trail.value.series='';trail.value.selected='';trail.value.query='';sample.value=false})
watch(current,()=>sample.value=false)
onMounted(()=>room.value?.focusBook())
defineExpose({focus:()=>search.value?search.value.focus():room.value?.focusBook(),keys})
</script>

<template>
 <header class="study-bar walk-header">
  <button class="study-tool" aria-label="返回原陈列" @click="emit('close')"><ArrowLeft/>返回</button>
  <select aria-label="探索方式" v-model="trail.filter"><option v-for="f in trailFilters" :key="f">{{f}}</option></select>
  <div v-if="trail.filter==='相同主题'" class="study-search"><input ref="search" placeholder="分类、标签或系列" v-model="trail.query" aria-label="筛选主题"/></div>
  <template v-else-if="folded">
   <strong v-if="series&&current" class="clip">{{groupId(current)}} · {{series.length}} 册</strong>
   <span v-else class="clip">同系列有两册以上时可展开</span>
   <select v-if="openSet" aria-label="分册排序" v-model="trail.sort">
    <option value="reading">推荐顺序</option><option value="printed">出版顺序</option><option value="custom">自定顺序</option>
   </select>
   <button v-if="series" class="study-tool" @click="flip"><Layers/>{{openSet?'收起套书':'展开套书'}}</button>
   <button v-if="next" class="study-tool" @click="advance" :title="next.title">{{openSet?'下一卷':'下一未读卷'}}<ChevronRight/></button>
  </template>
  <span v-else class="walk-count">{{subset.length}} {{family==='comic'?'部':'本'}}</span>
  <button v-if="!folded" class="study-tool" :disabled="subset.length<2" @click="room?.stroll()"><Shuffle/>抽一本</button>
  <button class="study-tool" :disabled="!current" @click="room?.preview(149)">简介与目录</button>
  <button v-if="current&&coverMode(current,family)==='show'" class="study-tool" @click="sample=true"><BookOpen/>试读</button>
 </header>
 <ShelfRoom ref="room" :family="family" :items="subset" :initial="current?.id||''" :describe="describe"
  :cover="deskCover" walking :filtered="true" :busy="busy" :paused="paused||sample" @choose="choose" @clear="emit('close')"
  @jump="(w,t)=>emit('jump',w,t)" @frame="(w,c,p,y,h,r)=>emit('frame',w,c,p,y,h,r)" @read="emit('read',$event)"
  @detail="emit('detail',$event)" @more="()=>room?.preview(149)"/>
 <TrialLeaf v-if="sample&&current" :work="current" @close="sample=false" @read="sample=false;emit('read',current)"/>
</template>
<style scoped>
.walk-header select{color:var(--ui-ink);background:var(--ui-page);border:1px solid var(--ui-line);padding:6px 10px;border-radius:4px;font:inherit}
.walk-header :is(.walk-count,strong,.study-search){margin-right:auto;min-width:0}
.walk-header .walk-count{color:var(--ui-muted);white-space:nowrap}
.walk-header strong{font:600 17px/1.4 var(--ink-serif)}
@media(max-width:1080px){.walk-header .study-tool svg{display:none}.walk-header select{padding:5px 4px}.walk-header strong{font-size:14px}}
@media(max-width:800px){.ink-window .walk-header{flex-wrap:wrap}.walk-header .clip{max-width:130px}}
</style>
