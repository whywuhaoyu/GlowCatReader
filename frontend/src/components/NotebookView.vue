<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ArrowLeft,Download,Filter,Search,Star,X} from 'lucide-vue-next'
import type {useLibraryList} from '../library_list'
import {api} from '../api'
import {novelPath} from '../online'
import {keyFor,workKey,type Work} from '../catalogue'
import {caption,exportNotes,fetchNotes,labelKey,labelColors,labelOf,linkTo,notePairs,pigments,saveLabel,type Label,type NoteEntry,type Frame,type NotePlace} from '../notebook'
import type {ReadingTarget} from '../book_types'
import {searchText} from '../search_text'
import RecentCover from './RecentCover.vue'
import LibraryListStatus from './LibraryListStatus.vue'
import AppSelect from './AppSelect.vue'
import ExcerptCard from './ExcerptCard.vue'
import ReadingOrigin from './ReadingOrigin.vue'

const props=defineProps<{initial?:NotePlace;works:Work[];generation:string;lists:ReturnType<typeof useLibraryList>[]}>()
const emit=defineEmits<{close:[];search:[];open:[work:Work,position:ReadingTarget|undefined,frame:Frame|undefined,place:NotePlace,resume:boolean]}>()
const initial=props.initial,scroll=ref<HTMLElement>()
const rows=shallowRef<NoteEntry[]>([]),focus=ref(initial?.focus??''),busy=ref(false),complete=ref(false),message=ref(''),saving=ref(false)
const controls=ref(initial?.controls??false),query=ref(initial?.query??''),sort=ref(initial?.sort??'book'),starred=ref(initial?.starred??false)
const color=ref(initial?.color??''),topic=ref(initial?.topic??''),tag=ref(initial?.tag??''),work=ref(initial?.work??'')
const limit=ref(90),editing=ref(false),body=ref(''),labels=ref<Label>({}),design=ref(false)
const ready=computed(()=>props.lists.every(list=>list.state.value==='ready'))
const defined=(a:(string|undefined)[])=>[...new Set(a.filter(Boolean))] as string[]
const paired=computed(()=>notePairs(rows.value,props.works))
const topics=computed(()=>defined(paired.value.map(({n})=>labelOf(n).topic)))
const tags=computed(()=>defined(paired.value.map(({n})=>labelOf(n).tag)))
const titles=computed(()=>[{value:'',label:'全部作品'},...new Map(paired.value.map(({w})=>[workKey(w),{
 value:workKey(w),label:w.title,description:[w.author,'format' in w?w.format.toUpperCase():'漫画'].filter(Boolean).join(' · ')
}])).values()])
const options=(items:string[])=>[{value:'',label:'不限'},...items.map(value=>({label:value,value}))]
const shown=computed(()=>{
 const q=searchText(query.value)
 const matches=paired.value.filter(({w,n})=>{
  const l=labelOf(n)
  if(work.value&&work.value!==workKey(w)||starred.value&&!l.star||topic.value&&topic.value!==l.topic||
      tag.value&&tag.value!==l.tag||color.value&&l.color!==color.value)return false
  return !q||searchText([w.title,w.author,n.title,n.quote,n.body,n.heading,l.topic,l.tag].join(' ')).includes(q)
 })
 if(sort.value==='book')matches.sort((a,b)=>a.w.title.localeCompare(b.w.title,'zh-CN')||workKey(a.w).localeCompare(workKey(b.w))||a.n.kind.localeCompare(b.n.kind))
 return matches
})
const editKey=ref(''),editGeneration=ref('')
const current=computed(()=>editing.value?paired.value.find(({n})=>labelKey(n)===editKey.value):
 shown.value.find(({n})=>labelKey(n)===focus.value)||shown.value[0])
const selected=computed(()=>current.value?.n)
const paper=computed(()=>selected.value&&(selected.value.quote||selected.value.title||selected.value.body||'书签')||'')
const changedLabels=computed(()=>{
 const n=selected.value
 if(!n)return false
 const previous=labelOf(n)
 return (['color','topic','tag'] as const).some(key=>(previous[key]??'')!==(labels.value[key]??''))
})
const changedBody=computed(()=>{
 const n=selected.value
 return !n||body.value!==((n.kind==='annotation'?n.body:n.title)??'')
})
const hasChanges=computed(()=>changedBody.value||changedLabels.value)
const editor=ref<HTMLFormElement>(),bodySaved=ref(false)
let lastField:HTMLElement|undefined
function rememberField(event:FocusEvent){
 const field=event.target
 if(field instanceof HTMLElement&&field.closest('label'))lastField=field
}
function resumeEditing(){
 pendingExit.value=undefined
 void nextTick(()=>{
  const field=lastField&&editor.value?.contains(lastField)?lastField:editor.value?.querySelector<HTMLElement>('textarea,input')
  field?.focus()
 })
}
const isStar=computed(()=>!!selected.value&&!!labelOf(selected.value).star)
const tone=(n:NoteEntry)=>pigments[labelColors.indexOf(labelOf(n).color||'')]||'transparent'
let request:AbortController|undefined
watch(()=>props.works,async works=>{
 if(saving.value)return
 request?.abort();rows.value=[];complete.value=false;message.value=''
 if(!works.length){busy.value=false;return}
 busy.value=true
 const control=new AbortController()
 request=control
 try{
  let offset=0
  while(!control.signal.aborted){
   const data=await fetchNotes(props.generation,works,'',offset,control.signal)
   if(control.signal.aborted)return
   rows.value=rows.value.concat(data.items)
   if(!data.more){complete.value=true;return}
   offset+=data.items.length
   await new Promise(resolve=>setTimeout(resolve,5))
  }
 }catch{if(!control.signal.aborted)message.value='部分笔记未读到，请重新打开笔记中心。'}
 finally{if(!control.signal.aborted)busy.value=false}
},{immediate:true})
onBeforeUnmount(()=>request?.abort())
watch([query,sort,work,starred,color,topic,tag],()=>{
 limit.value=90;focus.value=''
 if(!saving.value)message.value=''
 scroll.value?.scrollTo(0,0)
})
watch([complete,ready],([loaded,settled])=>{
 if(!loaded||!settled||!focus.value)return
 const index=shown.value.findIndex(({n})=>labelKey(n)===focus.value)
 if(index<0){message.value='原笔记不在当前结果内。';return}
 limit.value=Math.max(limit.value,90*Math.ceil((index+1)/90))
 void nextTick(()=>{
  const entry=scroll.value?.querySelector<HTMLElement>('.note-entry[aria-pressed=true]')
  entry?.focus({preventScroll:true});entry?.scrollIntoView({block:'nearest'})
 })
})
function edit(){
 if(!selected.value)return
 if(busy.value||saving.value)return
 focus.value=labelKey(selected.value)
 editKey.value=focus.value
 editGeneration.value=props.generation
 labels.value={...labelOf(selected.value)}
 body.value=selected.value.kind==='annotation'?selected.value.body||'':selected.value.title||''
 editing.value=true;message.value='';bodySaved.value=false;lastField=undefined
 resumeEditing()
}
async function save(){
 const n=selected.value
 if(!n||saving.value||busy.value||!editing.value||editGeneration.value!==props.generation||labelKey(n)!==editKey.value){
  message.value='原笔记尚未载入，未写入其他笔记。';return
 }
 saving.value=true
 const value=body.value
 message.value=''
 try{
  const generation=props.generation
  if(n.kind==='annotation'&&value!==(n.body??'')){
   await api(novelPath(n.book_id)+'/annotations/'+encodeURIComponent(n.id)+'/edit',{generation,body:value})
   rows.value=rows.value.map(row=>row===n?{...n,body:value}:row)
   bodySaved.value=true
  }else if(n.family==='comic'&&value!==(n.title??'')){
   await api('/comics/bookmarks',{generation,id:n.book_id,chapter_id:n.chapter_id,page:n.page,offset:n.offset,note:value})
   rows.value=rows.value.map(row=>row===n?{...n,title:value}:row)
   bodySaved.value=true
  }
  if(changedLabels.value&&!saveLabel(n,labels.value)){
   message.value=bodySaved.value?'感想已保存，标签未保存。再次保存只重试标签。':'标签未保存，请重试。'
   return
  }
  editing.value=false;message.value='已保存'
 }catch{message.value='无法保存到原书，请检查作品和书签是否仍然可用。'}
 finally{
  saving.value=false
  if(editing.value)void nextTick(()=>editor.value?.querySelector<HTMLButtonElement>('button[type=submit]')?.focus())
 }
}
function go(resume=false){
 if(!current.value||current.value.n.missing)return
 const {position,frame}=linkTo(current.value.n)
 emit('open',current.value.w,position,frame,{
  query:query.value,sort:sort.value,starred:starred.value,color:color.value,topic:topic.value,tag:tag.value,
  work:work.value,focus:labelKey(current.value.n),controls:controls.value
 },resume)
}
function toggle(n:NoteEntry){
 if(saveLabel(n,{...labelOf(n),star:!labelOf(n).star}))message.value=labelOf(n).star?'已收藏':'已取消收藏'
 else message.value='收藏状态未能保存，请重试。'
}
async function download(){
 if(!shown.value.length||saving.value||!complete.value||!ready.value)return
 const batch=shown.value.slice()
 saving.value=true;message.value='正在导出 '+batch.length+' 条阅读手记…'
 try{message.value=await exportNotes(batch)?'已按点击时的筛选导出 '+batch.length+' 条阅读手记。':'已取消导出。'}
 catch{message.value='导出未完成，请核对保存位置与可用空间。'}
 finally{saving.value=false}
}
const pendingExit=shallowRef<()=>void>()
function requestExit(next:()=>void){
 if(saving.value){message.value='正在保存，请稍后再关闭。';return}
 if(design.value){message.value='请先完成卡片编辑。';return}
 if(editing.value&&hasChanges.value){
  pendingExit.value=next
  void nextTick(()=>scroll.value?.closest('.note-section')?.querySelector<HTMLButtonElement>('.note-confirm button')?.focus())
  return
 }
 editing.value=false
 next()
}
function discard(){
 const next=pendingExit.value
 pendingExit.value=undefined
 editing.value=false
 next?.()
}
function onEscape(event:KeyboardEvent){
 if(event.isComposing||event.keyCode===229||event.defaultPrevented)return
 event.preventDefault();event.stopPropagation()
 close()
}
function close(){
 if(pendingExit.value){resumeEditing();return}
 if(design.value){design.value=false;return}
 requestExit(()=>emit('close'))
}
function identify(n:NoteEntry){return keyFor(n.family,n.book_id)}
defineExpose({close,requestExit})
</script>
<template>
 <section class="ls-section note-section" @keydown.esc="onEscape">
  <div class="ls-main">
   <header>
    <button title="返回搜索" aria-label="返回搜索" :disabled="editing||saving" @click="emit('search')"><ArrowLeft/></button>
    <div><Search/><input v-model="query" type="search" aria-label="搜索笔记与书签" placeholder="搜索笔记、书签或摘录" :disabled="editing"></div>
    <button title="筛选笔记" aria-label="筛选笔记" :aria-pressed="controls" :disabled="editing" @click="controls=!controls"><Filter/></button>
    <button aria-label="导出筛选结果为 Markdown" :title="'导出当前筛选的全部 '+shown.length+' 条笔记与书签'" :disabled="!ready||!complete||!shown.length||saving||editing" @click="download"><Download/></button>
   </header>
   <nav aria-label="笔记视图">
    <button :disabled="editing" :aria-pressed="sort==='book'" @click="sort='book'">按书籍</button>
    <button :disabled="editing" :aria-pressed="sort==='date'" @click="sort='date'">按时间</button>
    <button :disabled="editing" :aria-pressed="starred" @click="starred=!starred">收藏</button>
    <AppSelect v-model="work" :disabled="editing" label="按作品筛选笔记" :options="titles" searchable search-placeholder="搜索书名或作者"/>
   </nav>
   <div v-if="controls" class="ls-impression">
    <label>颜色<AppSelect v-model="color" label="筛选颜色" :disabled="editing" :options="options(labelColors)"/></label>
    <label>标签<AppSelect v-model="tag" label="筛选标签" :disabled="editing" :options="options(tags)" :searchable="tags.length>8"/></label>
    <label>主题<AppSelect v-model="topic" label="筛选主题" :disabled="editing" :options="options(topics)" :searchable="topics.length>8"/></label>
   </div>
   <LibraryListStatus v-if="!editing&&!saving" :lists="lists"/>
   <div ref="scroll" class="note-scroll">
    <template v-for="({n,w},i) in shown.slice(0,limit)" :key="labelKey(n)">
     <h3 v-if="!i||(sort==='book'?identify(shown[i-1].n)!==identify(n):n.created_at.slice(0,10)!==shown[i-1].n.created_at.slice(0,10))">{{sort==='book'?'《'+w.title+'》':n.created_at.slice(0,10)}}</h3>
     <button :disabled="editing||saving" :aria-pressed="current?.n===n" class="note-entry" :style="{'--note-color':tone(n)}" @click="focus=labelKey(n);message=''">
      <RecentCover :item="w" local-only/>
      <span class="hit-copy"><strong>{{n.quote||n.title||n.body||'书签'}}</strong>
       <small>{{sort==='book'?n.created_at.slice(0,10):w.title}}　{{caption(n,w)}}　{{labelOf(n).tag}}</small></span>
      <Star v-if="labelOf(n).star" fill="currentColor"/>
     </button>
    </template>
    <button v-if="shown.length>limit" @click="limit+=90">继续查看</button>
    <p v-if="!shown.length&&!busy" class="ls-notice">暂无匹配的书签和笔记。</p>
   </div>
   <footer><span role="status">{{(!editing&&message)||(busy?'正在读取笔记…':shown.length+' 条 · 导出当前筛选结果')}}</span></footer>
  </div>
  <div class="ls-preview">
   <button aria-label="关闭笔记中心" class="ls-x" :disabled="saving" @click="close"><X/></button>
   <section v-if="pendingExit" class="note-confirm" role="alert"><strong>{{!changedBody&&changedLabels?'标签更改还没有保存':'笔记还没有保存'}}</strong><button autofocus @click="resumeEditing">继续编辑</button><button @click="discard">放弃更改</button></section>
   <section v-if="current&&selected" v-show="!pendingExit" :key="labelKey(selected)">
    <template v-if="editing">
     <form ref="editor" class="note-edit" @focusin="rememberField" @submit.prevent="save">
      <h2>编辑笔记</h2>
      <label v-if="selected.kind==='annotation'||selected.family==='comic'">我的感想<textarea v-model="body" @input="message=''" :disabled="saving" :maxlength="selected.family==='comic'?500:100000" rows="5"/></label>
      <label>标签<input :disabled="saving" maxlength="120" v-model="labels.tag"></label>
      <label>主题<input :disabled="saving" maxlength="120" v-model="labels.topic"></label>
      <label>颜色<AppSelect label="笔记颜色" :model-value="labels.color??''" :options="[{value:'',label:'不标色'},...labelColors.map(v=>({value:v,label:v}))]" :disabled="saving" @update:model-value="labels.color=$event"/></label>
      <span v-if="message" class="note-save-notice" role="alert">{{message}}</span>
      <div><button type="submit" class="ls-primary" :disabled="saving||!hasChanges">{{saving?'正在保存…':'保存更改'}}</button><button type="button" :disabled="saving" @click="requestExit(()=>{message=''})">取消</button></div>
     </form>
    </template>
    <template v-else>
     <div class="note-print">
      <p>{{paper}}</p>
      <span>{{current.w.author}}《{{current.w.title}}》</span>
      <svg viewBox="0 0 180 76" aria-hidden="true">
       <circle cx="118" cy="32" r="14" fill="#b36747"/>
       <path v-for="i in 11" :key="i" :d="'M6 '+(49+i*2)+' Q27 '+(57+i)+' 49 '+(24+i*4)+' Q75 '+(i*6-15)+' 87 '+(34+i*3)+' T170 '+(47+i*2)" fill="none" stroke="#365c56" stroke-width="1.1"/>
      </svg>
      <small>{{caption(selected,current.w)}}{{labelOf(selected).topic?' · '+labelOf(selected).topic:''}}</small>
     </div>
     <p v-if="selected.body" class="note-memo">{{selected.body}}</p>
     <div class="note-acts">
      <button @click="toggle(selected)" aria-label="收藏这则笔记" :aria-pressed="isStar"><Star :fill="isStar?'currentColor':'none'"/>收藏</button>
      <button :disabled="busy||saving" @click="edit">编辑笔记</button>
     </div>
    </template>
   </section>
   <div v-else-if="editing&&!pendingExit" class="ls-blank">原笔记暂不可用，草稿尚未提交。<button @click="requestExit(()=>{message=''})">退出编辑</button></div>
   <div v-else-if="!pendingExit" class="ls-blank">阅读时保存的摘录、感想和书签会汇集在这里。</div>
   <ReadingOrigin v-if="!editing" :disabled="!selected||selected.missing||saving" @open="go">
    <button :disabled="!selected||!paper||saving" @click="design=true">保存卡片</button>
   </ReadingOrigin>
  </div>
  <ExcerptCard v-if="design&&current" :source="caption(current.n,current.w)" :quote="paper" :author="current.w.author" :title="current.w.title" :date="current.n.created_at.slice(0,10)" :memo="current.n.body===paper?'':current.n.body||''" @close="design=false"/>
 </section>
</template>
<style scoped>
.note-save-notice{font:inherit;color:var(--ui-ink);padding:8px 12px;border-inline-start:3px solid var(--ui-accent);background:var(--ui-control)}
</style>
