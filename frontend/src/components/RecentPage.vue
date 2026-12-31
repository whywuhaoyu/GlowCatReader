<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {CalendarDays,ArrowRight,Pin,PinOff,Smartphone,Plus,Quote,X,ChevronLeft,ChevronRight,Eye,BookOpen,Info,LibraryBig,PanelsTopLeft,PenLine} from 'lucide-vue-next'
import {api} from '../api'
import BoundVolume from './BoundVolume.vue'
import DeskPrint from './DeskPrint.vue'
import {study,studyFor} from '../study'
import {printedTitle} from '../cover_design'
import {desk,deskCover,deskKey,mayExcerpt,previewLines,saveDesk,toggleFixed} from '../desk'
import type {Book,BookNote,ChapterContent,ReadingTarget} from '../book_types'
import {bookProgressText,localEditionLabels,readShelfFlags,recentTime,sourceLabels} from '../book_shelf'
import {quietReading} from '../privacy'
import {canReadPage,comicSource,comicCompletion,pageLabel,type Chapter,type Comic} from '../comic_pages'
import type {ProjectSummary} from '../writing'
import RecentCover from './RecentCover.vue'
import ReadingAlmanac from './ReadingAlmanac.vue'
const review=defineModel<import('../notebook').ReviewPlace>('review')
const showHistory=ref(!!review.value)
const room=computed(()=>study.value.extend?studyFor(study.value.last).room:undefined)
const engraved=computed(()=>room.value===undefined||[0,1,4,6].includes(room.value))
import emptyPrint from '../harbor-cat.svg?inline'

const props=defineProps<{books:Book[];comics:Comic[];projects:ProjectSummary[];canImport:boolean;incomplete:boolean;generation:string}>()
const selected=defineModel<string>('previewKey',{required:true})
const emit=defineEmits<{
  open:[tab:'shelf'|'comics'|'writing',id?:string]
  inspect:[kind:'shelf'|'comics',id:string]
  create:[]
  blind:[]
  notebook:[]
  excerptReady:[]
  phone:[]
  jump:[id:string,target:ReadingTarget]
  frame:[id:string,target:import('../notebook').Frame]
  importComic:[]
  sources:[]
  import:[source:'file'|DragEvent]
}>()
const dragged=ref(false)
function drag(event:DragEvent){
  dragged.value=props.canImport&&!!event.dataTransfer?.types.includes('Files')
}
function leave(event:DragEvent){
  if(event.currentTarget instanceof HTMLElement&&event.relatedTarget instanceof Node&&event.currentTarget.contains(event.relatedTarget))return
  dragged.value=false
}
function drop(event:DragEvent){
  dragged.value=false
  if(props.canImport)emit('import',event)
}
function progress(b:Book){
  if(b.status==='read')return '已读'
  if(b.progress<=0)return recentTime(b)?'已开始':'未读'
  const value=bookProgressText(b)
  return value==='末页'?'读到末页':value
}
function shortDate(stamp:string){
  const date=new Date(stamp)
  if(!Number.isFinite(date.getTime()))return ''
  return date.toLocaleDateString('zh-CN',{
    year:date.getFullYear()===new Date().getFullYear()?undefined:'numeric',month:'long',day:'numeric'
  })
}
const sources=computed(()=>sourceLabels(props.books))
const editions=computed(()=>localEditionLabels(props.books))
// 久别重逢按上次实际阅读时间选取，不把新书入库日期当阅读日期。
const skipped=ref<string[]>([])
const lostKeys=computed(()=>{
  const before=Date.now()-30*86400000
  return [
    ...props.books.filter(b=>b.progress>0||b.note_count).map(b=>[deskKey(b),Date.parse(recentTime(b))] as const),
    ...props.comics.filter(c=>c.read_count||c.progress?.chapter_id).map(c=>[deskKey(c),Date.parse(c.last_read)] as const)
  ].filter(([key,t])=>t>0&&t<before&&!skipped.value.includes(key)&&!desk.value.fixed.includes(key))
    .sort((a,b)=>a[1]-b[1]).slice(0,5).map(([key])=>key)
})
function candidates<T extends Book|Comic>(items:T[]){
  const extras=new Set([...desk.value.fixed,...lostKeys.value,selected.value])
  return items.filter((item,i)=>i<13||extras.has(deskKey(item)))
}
const books=computed(()=>candidates(props.books).map(b=>({
  kind:'shelf' as const,key:'book-'+b.id,item:b,stamp:recentTime(b),started:!!recentTime(b)||b.progress>0,
  credit:[editions.value.get(b.id),b.author,sources.value.get(b.source_id||'')||b.source_name||b.format.toUpperCase()].filter(Boolean).join(' · '),
  place:b.current_missing?'原站已移除本章':b.format==='pdf'?'第 '+(b.state.page||1)+' 页':
    b.current_title||(b.chapter_count>1?'第 '+(b.state.chapter+1)+' / '+b.chapter_count+' 章':'正文'),
  progress:progress(b)
})))
const comics=computed(()=>candidates(props.comics).map(c=>({
  kind:'comics' as const,key:'comic-'+c.id,item:c,stamp:c.last_read||'',started:!!c.last_read,
  credit:[c.author,comicSource(c)].filter(Boolean).join(' · '),
  place:c.current_title||'共 '+c.count+' 话',progress:pageLabel(c)||(c.last_read?'已看 '+c.read_count+' 话':'未读')
})))
type Entry=typeof books.value[number]|typeof comics.value[number]
// 已读是手动状态，收起进度线即可，保留书里的续读位置。漫画只按已看完的话数计算。
function meter(entry:Entry){
  const value=entry.kind==='shelf'?entry.item.progress:
    entry.item.count?entry.item.read_count/entry.item.count*100:0
  return Math.max(0,Math.min(100,value))+'%'
}
// 两个列表都已按最近阅读排序。只合并首页可见部分，未打开的新书排在已有进度之后。
const recent=computed(()=>[...books.value,...comics.value].sort((a,b)=>
  b.stamp.localeCompare(a.stamp)||Number(b.started)-Number(a.started)||b.item.created_at.localeCompare(a.item.created_at)))
const actionButton=ref<HTMLButtonElement>(),spread=ref<HTMLElement>()
const focusSet=computed(()=>{
  const all=recent.value.filter(e=>!skipped.value.includes(e.key))
  const fixed=desk.value.fixed.flatMap(key=>all.find(b=>b.key===key)??[])
  const list=[...new Set([all[0],...fixed,...all].filter(Boolean))].slice(0,7)
  const preview=all.find(e=>e.key===selected.value)
  if(preview&&!list.includes(preview))list.push(preview)
  return list
})
const lead=computed(()=>focusSet.value.find(e=>e.key===selected.value)||focusSet.value[0])
const leadTitle=computed(()=>lead.value?printedTitle(deskCover(lead.value.item)):'')
const leadIndex=computed(()=>focusSet.value.indexOf(lead.value))
function turnLead(step:number){
  const list=focusSet.value
  if(list.length<2)return
  const index=(leadIndex.value+step+list.length)%list.length
  selected.value=index?list[index].key:''
}
function leadKey(e:KeyboardEvent){
  if(e.altKey||e.ctrlKey||e.shiftKey||e.metaKey||e.isComposing||e.defaultPrevented||focusSet.value.length<2)return
  if(e.key!=='ArrowRight'&&e.key!=='ArrowLeft'&&e.key!=='Home')return
  e.preventDefault()
  if(e.key==='Home')selected.value=''
  else turnLead(e.key==='ArrowRight'?1:-1)
}
const reunion=computed(()=>lostKeys.value.flatMap(key=>recent.value.find(e=>e.key===key&&e!==lead.value)??[]).slice(0,4))
const queue=computed(()=>focusSet.value.filter(e=>e!==lead.value&&!reunion.value.includes(e)))
const flags=readShelfFlags()
const queueTitle=computed(()=>{
  const group=queue.value
  if(!group.some(e=>e.started))return '新入库'
  if(group.some(e=>!e.started))return '最近阅读与入库'
  return group.some(e=>e.kind==='comics'?e.item.status==='done':
    e.item.status==='read'||flags[e.item.id]?.includes('paused'))?'最近读过':'正在读'
})
// 每本只出现一次。最近使用按真实时间合排，余下卡片保留书架与漫画两个入口。
const strips=computed(()=>{
  const rows:{key:string;title:string;list:Entry[];target:'shelf'|'comics'}[]=[]
  if(reunion.value.length)rows.push({key:'reunion',title:'久别重逢',list:reunion.value,target:reunion.value.every(e=>e.kind==='comics')?'comics':'shelf'})
  if(queue.value.length)rows.push({key:'recent',title:queueTitle.value,list:queue.value,target:queue.value.every(e=>e.kind==='comics')?'comics':'shelf'})
  for(const items of [books.value,comics.value]){
    const list=items.filter(e=>!focusSet.value.includes(e)&&!reunion.value.includes(e)&&!skipped.value.includes(e.key)).slice(0,6)
    if(list.length)rows.push({key:list[0].kind,title:list[0].kind==='shelf'?'书架一角':'漫画',target:list[0].kind,list})
  }
  return rows
})
const stalePins=computed(()=>!props.incomplete&&desk.value.fixed.filter(id=>!recent.value.some(b=>b.key===id))||[])
const fixed=computed(()=>lead.value&&desk.value.fixed.includes(lead.value.key))
const highlight=ref<BookNote>()
const highlightBook=computed(()=>props.books.find(b=>b.id===highlight.value?.book_id&&mayExcerpt(b)))
const noteBooks=computed(()=>desk.value.quote?props.books.filter(b=>b.note_count&&mayExcerpt(b)&&!skipped.value.includes(deskKey(b))).slice(0,5000):[])
watch(noteBooks,async(list,_,cleanup)=>{
  highlight.value=undefined
  if(!list.length){emit('excerptReady');return}
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  const result=await api<{items:BookNote[]}>('/books/notes',{generation:props.generation,book_ids:list.map(b=>b.id),size:12},controller.signal).catch(()=>null)
  if(!controller.signal.aborted&&result?.items.length){
    const i=Math.floor(Date.now()/86400000)%result.items.length
    highlight.value=result.items[i]
  }
  if(!controller.signal.aborted)emit('excerptReady')
},{immediate:true})
function revisit(){
  const note=highlight.value
  if(note&&highlightBook.value)emit('jump',note.book_id,{page:note.chapter+1,offset:note.offset,chapterId:note.chapter_id,mark:note,mode:'review'})
}
const art=ref<HTMLElement>(),height=ref(262)
let measure:ResizeObserver|undefined
watch(art,el=>{
  measure?.disconnect()
  if(!el)return
  measure=new ResizeObserver(([box])=>{height.value=Math.floor(box.contentRect.height*.87)})
  measure.observe(el)
},{flush:'post'})
onBeforeUnmount(()=>measure?.disconnect())
function turnRow(event:MouseEvent,direction:1|-1){
  const row=(event.currentTarget as HTMLElement).closest('section')?.querySelector('.ink-row-books')
  if(!row)return
  const atEnd=row.scrollLeft+row.clientWidth>=row.scrollWidth-2
  const atStart=row.scrollLeft<2
  if(direction===1&&atEnd||direction===-1&&atStart)row.scrollLeft=atEnd?0:row.scrollWidth
  else row.scrollBy({left:direction*row.clientWidth*.85})
}
const book=computed(()=>lead.value?.kind==='shelf'?lead.value.item:undefined)
const away=computed(()=>lead.value&&lostKeys.value.includes(lead.value.key))
const returnIssue=ref(''),starting=ref(false)
let returnRequest:AbortController|undefined
watch(()=>lead.value?.key,()=>{returnRequest?.abort();returnIssue.value='';starting.value=false})
onBeforeUnmount(()=>returnRequest?.abort())
async function returnToBook(review:boolean){
  const entry=lead.value
  if(!entry||!away.value||starting.value)return
  returnIssue.value=''
  if(entry.kind==='shelf'){
    const b=entry.item,previous=b.format==='pdf'?b.state.page-1:b.state.chapter
    if(review&&previous<1){returnIssue.value='上次读到开篇，可以从原位置继续。';return}
    if(!review&&!quietReading.value&&b.state.updated_at){
      emit('jump',b.id,{page:0,mode:'reread'})
    }else emit('jump',b.id,{page:review?previous:1,offset:0,mode:review?'review':undefined})
    return
  }
  const controller=new AbortController()
  returnRequest=controller;starting.value=true
  try{
    const result=await api<{chapters:Chapter[];progress?:{chapter_id?:string}}>('/comics/detail/'+encodeURIComponent(entry.item.id),undefined,controller.signal)
    if(controller.signal.aborted||entry.key!==lead.value?.key||!away.value)return
    const at=review?result.chapters.findIndex(c=>c.id===result.progress?.chapter_id)-1:0
    const target=result.chapters[at]
    if(!target||!canReadPage(target)){returnIssue.value='未找到可读的'+(review?'上一话':'第一话')+'，可以从详情查看目录。';return}
    emit('frame',entry.item.id,{chapter:target.id,page:0,review})
  }catch{if(!controller.signal.aborted)returnIssue.value='目录暂时无法读取，原位置已保留。'}
  finally{if(!controller.signal.aborted)starting.value=false}
}
const chapter=ref(''),excerpt=ref(''),failed=ref(false)
const place=computed(()=>{
  const e=lead.value
  if(!e?.started)return e?.kind==='comics'?e.place:e?.item.format==='pdf'?'共 '+e.item.chapter_count+' 页':e?.item.chapter_count?e.item.chapter_count+' 个章节':'尚未开始'
  if(e.kind==='comics')return e.place
  return chapter.value||e.place
})
const action=computed(()=>{
  const e=lead.value
  if(e?.kind==='comics')return e.started?'继续看漫画':'打开漫画'
  return e?.started?'继续阅读':'开始阅读'
})
const leadNote=computed(()=>{
  const entry=lead.value
  if(!entry)return ''
  const b=entry.item
  if('format' in b){
    if(b.format==='web'){
      const offline=b.downloaded?'离线 '+b.downloaded+' 章':b.allow_download?'尚未下载':'仅在线阅读'
      return [b.fresh?'更新 '+b.fresh+' 章':'',offline,b.source_enabled===false?'来源未启用':''].filter(Boolean).join('　·　')
    }
    if(b.format==='pdf'&&entry.started){
      return [b.chapter_count?'全书 '+b.chapter_count+' 页':'',b.state.zoom?'缩放 '+Math.round(b.state.zoom*100)+'%':''].filter(Boolean).join('　·　')
    }
    return ''
  }
  const update=b.new_count?'更新 '+b.new_count+' 话':b.status==='done'?comicCompletion(b):''
  return [entry.started?'已读 '+b.read_count+' / '+b.count+' 话':'',update,b.downloads?'离线 '+b.downloads+' 话':''].filter(Boolean).join('　·　')
})
function open(entry:Entry){emit('open',entry.kind,entry.item.id)}
function preview(entry:Entry){
  // 预览只更新首页，不打开正文，不产生阅读记录。
  const keyboard=document.activeElement?.matches(':focus-visible')
  selected.value=entry.key
  void nextTick(()=>{
    if(spread.value&&spread.value.getBoundingClientRect().top<45)spread.value.scrollIntoView({block:'start'})
    if(keyboard)actionButton.value?.focus({preventScroll:true})
  })
}
watch(book,async(b,_,onCleanup)=>{
  chapter.value='';excerpt.value='';failed.value=false
  if(!b||!lead.value.started||b.format==='pdf'||!mayExcerpt(b))return
  const controller=new AbortController()
  onCleanup(()=>controller.abort())
  const text=await api<ChapterContent>('/books/'+encodeURIComponent(b.id)+'/chapters/'+b.state.chapter,undefined,controller.signal).catch(()=>null)
  if(controller.signal.aborted)return
  if(!text){failed.value=true;return}
  if(text.title!==b.title)chapter.value=text.title
  // 只取保存位置之前的文字，章首、插图和无进度的书不补任何未读内容。
  const end=Math.min(text.text.length,Math.max(0,b.state.offset))
  const lines=previewLines(text.text.slice(Math.max(0,end-320),end).replace(/^[\udc00-\udfff]|[\ud800-\udbff]$/g,''),text.title)
  const chars=Array.from(lines)
  if(chars.length<8)return
  const tail=chars.slice(-53).join('')
  const clean=chars.length>53?tail.replace(/^.{0,19}?[。！？!?][”」]?\s*/u,''):tail
  const stop=lines&&end<text.text.length&&!/[。！？!?…][”’」』]?$/.test(lines)?'…':''
  excerpt.value=(chars.length>53&&clean===tail?'…':'')+clean+stop
},{immediate:true})
</script>

<template>
  <div v-if="!lead&&!projects.length" class="first-book" :class="{dragged}" @dragenter.prevent="drag" @dragover.prevent="drag"
    @dragleave="leave" @drop.prevent="drop" @pointermove="dragged=false" @focusin="dragged=false">
    <div v-if="room!==undefined" class="desk-art empty-art" aria-hidden="true"><DeskPrint v-if="engraved"/></div>
    <img v-else :src="emptyPrint" alt="" class="empty-print" width="510" height="166" draggable="false">
    <div class="welcome-copy">
      <h1>{{dragged?'松开以导入书籍':incomplete?'从本机导入书籍':'从第一本书开始'}}</h1>
      <p>书库保存在这台电脑上。拖入 TXT、EPUB 或 PDF，<br>也可以导入漫画，或挑选自己信任的在线来源。</p>
      <div class="first-links">
        <button :disabled="!canImport" @click="emit('phone')"><Smartphone/>手机传书</button>
        <button class="primary" :disabled="!canImport" @click="emit('import','file')"><BookOpen/>导入本地书籍</button>
        <button @click="emit('importComic')"><PanelsTopLeft/>导入漫画</button>
        <button @click="emit('sources')"><LibraryBig/>看看来源</button>
      </div>
      <button class="link first-create" @click="emit('create')"><PenLine/>新建作品</button>
    </div>
  </div>
  <section v-else-if="!lead" class="manuscript-home" aria-label="最近的手稿" :class="{dragged}"
    @dragenter.prevent="drag" @dragover.prevent="drag" @dragleave="leave" @drop.prevent="drop"
    @pointermove="dragged=false" @focusin="dragged=false">
    <div class="manuscript-stage">
      <div class="manuscript-art" aria-hidden="true">
        <div class="desk-art"><DeskPrint/></div>
        <div class="manuscript-page">
          <span>手稿</span>
          <b dir="auto">{{projects[0].title}}</b>
          <small>光猫阅读</small>
        </div>
      </div>
      <div class="manuscript-copy">
        <span>最近修改</span>
        <h1 dir="auto" :title="projects[0].title">{{projects[0].title}}</h1>
        <p>{{projects[0].chapter_count}} 章　<time :datetime="projects[0].updated_at">{{shortDate(projects[0].updated_at)}}</time></p>
        <button class="primary" @click="emit('open','writing',projects[0].id)"><PenLine/>继续写作</button>
      </div>
    </div>
    <div class="manuscript-foot">
      <div class="manuscript-links">
        <h2>其他手稿</h2>
        <button v-for="project in projects.slice(1,3)" :key="project.id" class="plain" @click="emit('open','writing',project.id)">
          <span class="clip" dir="auto" :title="project.title">{{project.title}}</span><ChevronRight/>
        </button>
        <button class="plain" @click="emit('create')"><Plus/>新建作品</button>
        <button class="plain" @click="emit('open','writing')">全部作品<ArrowRight/></button>
      </div>
      <div class="manuscript-links">
        <h2>{{dragged?'松开以导入':'开始阅读'}}</h2>
        <button class="plain" :disabled="!canImport" @click="emit('import','file')"><BookOpen/>导入本地书籍</button>
        <button class="plain" @click="emit('importComic')"><PanelsTopLeft/>导入漫画</button>
        <button class="plain" :disabled="!canImport" @click="emit('phone')"><Smartphone/>手机传书</button>
      </div>
    </div>
  </section>
  <div v-else class="ink-home-body">
    <article ref="spread" class="ink-lead" aria-label="最近的书" @keydown="leadKey"
      :class="{'one-book':!strips.length&&!projects.length}">
      <div class="lead-binding" ref="art">
        <div class="desk-art" aria-hidden="true"><DeskPrint v-if="engraved"/></div>
        <button class="lead-cover" :aria-label="lead.item.title" @click="open(lead)">
          <BoundVolume :key="lead.key" :book="deskCover(lead.item)" :height="height" :width="height*.185" :turn="32" :tilt="-3"/>
        </button>
        <div v-if="focusSet.length>1" class="lead-turns">
          <button class="plain" aria-label="预览上一本" title="上一本　←" @click="turnLead(-1)"><ChevronLeft/></button>
          <button class="plain lead-reset" :class="{preview:leadIndex>0}" aria-label="回到最近一本" aria-keyshortcuts="Home" title="回到最近一本　Home" @click="selected=''">
            <template v-if="leadIndex>0">回到最近</template>
            <template v-else>01 <span>/</span> {{String(focusSet.length).padStart(2,'0')}}</template>
          </button>
          <button class="plain" aria-label="预览下一本" title="下一本　→" @click="turnLead(1)"><ChevronRight/></button>
        </div>
      </div>
      <div class="lead-copy">
        <header class="resume-line">
          <h2>{{leadIndex>0?'书桌预览 '+(leadIndex+1)+' / '+focusSet.length:'今天的书桌'}}</h2>
          <button v-if="stalePins.length&&desk.fixed.length>=4" class="plain" title="仅取消当前书桌无法显示的固定项"
            @click="saveDesk({fixed:desk.fixed.filter(id=>!stalePins.includes(id))})">清理空位</button>
          <button class="plain" :aria-label="fixed?'取消固定':'固定在书桌'" :aria-pressed="fixed"
            :title="fixed?'取消固定':desk.fixed.length<4?'固定在书桌':'已固定四本，请先取消一本'"
            :disabled="!fixed&&desk.fixed.length>=4" @click="toggleFixed(lead.item)"><PinOff v-if="fixed"/><Pin v-else/></button>
        </header>
        <h1 aria-live="polite" :title="lead.item.title" :class="{'long-name':Array.from(leadTitle).length>13}">{{leadTitle}}</h1>
        <button class="plain ink-byline" :data-inspect="lead.key" :title="lead.credit+' · 查看详情'" @click="emit('inspect',lead.kind,lead.item.id)"><span class="clip">{{lead.credit}}</span><Info/></button>
        <div class="lead-place">
          <span class="clip" :title="place">{{place}}</span>
          <span v-if="lead.started">{{lead.progress}}</span>
        </div>
        <time v-if="lead.stamp" :datetime="lead.stamp">{{shortDate(lead.stamp)}}　{{new Date(lead.stamp).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})}}</time>
        <small v-if="away" class="lead-note">久别重逢 · 已有 {{Math.floor((Date.now()-Date.parse(lead.stamp))/86400000)}} 天没翻开</small>
        <small v-if="leadNote" class="lead-note">{{leadNote}}</small>
        <small v-else-if="failed" role="status">本章暂时无法预览</small>
        <footer>
          <button ref="actionButton" class="primary" :data-resume="lead.key" @click="open(lead)">{{action}}</button>
          <template v-if="away">
            <button v-if="!book||(book.format==='pdf'?book.state.page>1:book.state.chapter>0)" class="plain" :disabled="starting" title="本次回顾不改变阅读进度" @click="returnToBook(true)">回顾上{{book?(book.format==='pdf'?'一页':'一章'):'一话'}}</button>
            <button class="plain" :disabled="starting" title="从开篇开始，后续进度从这里接着记录" @click="returnToBook(false)">从头重读</button>
          </template>
          <button v-else class="plain desk-blind" :disabled="!canImport" @click="emit('blind')">盲读一页</button>
        </footer>
        <small v-if="returnIssue" class="lead-note" role="alert">{{returnIssue}}</small>
      </div>
      <aside class="desk-letter">
        <div class="window-print" aria-hidden="true"><DeskPrint scroll/></div>
        <div v-if="highlight&&highlightBook" class="saved-line">
          <button class="plain note-link" :data-excerpt="highlight.id" :title="'《'+highlightBook.title+'》 · 回到原文，不改进度'" @click="revisit">
            <span>{{highlight.quote}}</span>
            <small class="clip">回到原文 · 《{{highlightBook.title}}》</small>
          </button>
          <button class="plain little-x" aria-label="关闭书桌摘录" @click="saveDesk({quote:false})"><X/></button>
        </div>
        <p v-else-if="excerpt" class="ink-sample" :title="'上次读到 · '+place">{{excerpt}}</p>
        <button v-if="!desk.quote" class="plain show-note" @click="saveDesk({quote:true})"><Quote/>显示旧摘录</button>
      </aside>
    </article>

    <div class="desk-actions">
      <button v-if="lead" class="plain desk-journal" aria-label="阅读回顾" title="阅读回顾" @click="showHistory=true"><CalendarDays/><span>阅读回顾</span></button>
      <button class="plain desk-notebook" @click="emit('notebook')"><Quote/>笔记中心</button>
      <button class="plain desk-phone" :disabled="!canImport" title="手机传书" @click="emit('phone')"><Smartphone/><span>手机传书</span></button>
      <button class="plain desk-import" :disabled="!canImport" title="导入书籍" @click="emit('import','file')"><Plus/>导入</button>
    </div>
    <p v-if="skipped.length" role="status" class="desk-snooze">本次浏览已收起 {{skipped.length}} 本，离开最近页后恢复。<button class="plain" @click="skipped.pop()">撤销上一次</button></p>
    <section v-for="row in strips"  :key="row.key" class="home-shelf" :class="{'reading-queue':row.key==='recent'}">
      <header>
        <h2>{{row.title}}</h2>
        <div class="shelf-turns">
          <button class="compact" aria-label="向前浏览" @click="turnRow($event,-1)"><ChevronLeft/></button>
          <button class="compact" aria-label="向后浏览" @click="turnRow($event,1)"><ChevronRight/></button>
        </div>
        <button class="plain" @click="emit('open',row.target)">{{row.target==='shelf'?'全部藏书':'全部漫画'}}<ArrowRight/></button>
      </header>
      <div class="ink-row-books">
        <div v-for="entry in row.list" :key="entry.key" class="home-book" :class="{'recent-line':row.key==='recent'}">
          <button class="ink-return" :data-resume="entry.key" :title="[entry.item.title,entry.credit,entry.place].join(' · ')" @click="open(entry)">
            <RecentCover :item="entry.item" local-only/>
            <strong class="clip">{{entry.item.title}}</strong>
            <span class="reading-label">
              <span class="clip">{{row.key==='reunion'?shortDate(entry.stamp)+' 读过':entry.kind==='comics'&&entry.started?entry.place:entry.credit}}</span>
              <span>{{entry.progress}}</span>
            </span>
            <span v-if="entry.started&&(entry.kind==='comics'||entry.item.status!=='read')" class="ink-meter" aria-hidden="true"><i :style="{width:meter(entry)}"></i></span>
          </button>
          <div class="home-actions">
            <button class="preview" :aria-label="'预览 '+entry.item.title" title="在上方预览" @click="preview(entry)"><Eye/>预览</button>
            <button v-if="row.key==='reunion'" class="peek" title="本次浏览暂时收起，离开最近页后恢复" :aria-label="'这次跳过 '+entry.item.title" @click="skipped.push(entry.key)">稍后</button>
            <button v-else class="peek" :aria-label="'查看详情 '+entry.item.title" :data-inspect="entry.key" title="查看详情" @click="emit('inspect',entry.kind,entry.item.id)"><Info/>详情</button>
          </div>
        </div>
      </div>
    </section>
    <section v-if="projects.length" class="recent-drafts">
      <header><h2>最近修改的文稿</h2><button class="plain" @click="emit('open','writing')">全部作品<ArrowRight/></button></header>
      <div class="draft-lines">
        <button v-for="project in projects.slice(0,3)" :key="project.id" class="ink-return" @click="emit('open','writing',project.id)">
          <PenLine/><span class="clip grow" :title="project.title">{{project.title}}</span><small>{{shortDate(project.updated_at)}}</small><ChevronRight/>
        </button>
      </div>
    </section>
  </div>
  <ReadingAlmanac v-if="showHistory" :initial="review" :books="props.books" :comics="props.comics" :generation="generation"
    @open="(tab,id,place)=>{review=quietReading?undefined:place;showHistory=false;emit('open',tab,id)}" @close="review=undefined;showHistory=false"/>
</template>

<style src="../recent.css"></style>
