<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {ArrowRight,ChevronLeft,ChevronRight,Eye,BookOpen,Info,LibraryBig,PanelsTopLeft,PenLine} from 'lucide-vue-next'
import {api} from '../api'
import type {Book,ChapterContent} from '../book_types'
import {bookProgressText,localEditionLabels,readShelfFlags,recentTime,sourceLabels} from '../book_shelf'
import {comicSource,comicCompletion,pageLabel,type Comic} from '../comic_pages'
import type {ProjectSummary} from '../writing'
import RecentCover from './RecentCover.vue'
import emptyPrint from '../harbor-cat.svg?inline'

const props=defineProps<{books:Book[];comics:Comic[];projects:ProjectSummary[];canImport:boolean;incomplete:boolean}>()
const selected=defineModel<string>('previewKey',{required:true})
const emit=defineEmits<{
  open:[tab:'shelf'|'comics'|'writing',id?:string]
  inspect:[kind:'shelf'|'comics',id:string]
  create:[]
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
  if(b.status==='read')return '已读完'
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
const books=computed(()=>props.books.slice(0,13).map(b=>({
  kind:'shelf' as const,key:'book-'+b.id,item:b,stamp:recentTime(b),started:!!recentTime(b)||b.progress>0,
  credit:[editions.value.get(b.id),b.author,sources.value.get(b.source_id||'')||b.source_name||b.format.toUpperCase()].filter(Boolean).join(' · '),
  place:b.current_missing?'原站已移除本章':b.format==='pdf'?'第 '+(b.state.page||1)+' 页':
    b.current_title||(b.chapter_count>1?'第 '+(b.state.chapter+1)+' / '+b.chapter_count+' 章':'正文'),
  progress:progress(b)
})))
const comics=computed(()=>props.comics.slice(0,13).map(c=>({
  kind:'comics' as const,key:'comic-'+c.id,item:c,stamp:c.last_read||'',started:!!c.last_read,
  credit:[c.author,comicSource(c)].filter(Boolean).join(' · '),
  place:c.current_title||'共 '+c.count+' 话',progress:pageLabel(c)||(c.last_read?'已看 '+c.read_count+' 话':'未读')
})))
type Entry=typeof books.value[number]|typeof comics.value[number]
// 小说沿用书架进度，漫画只表示已看完的话数，不用当前页号估算全书百分比。
function meter(entry:Entry){
  const value=entry.kind==='shelf'?entry.item.progress:
    entry.item.count?entry.item.read_count/entry.item.count*100:0
  return Math.max(0,Math.min(100,value))+'%'
}
// 两个列表都已按最近阅读排序。只合并首页可见部分，未打开的新书排在已有进度之后。
const recent=computed(()=>[...books.value,...comics.value].sort((a,b)=>
  b.stamp.localeCompare(a.stamp)||Number(b.started)-Number(a.started)||b.item.created_at.localeCompare(a.item.created_at)))
const actionButton=ref<HTMLButtonElement>(),spread=ref<HTMLElement>()
const focusSet=computed(()=>recent.value.slice(0,7))
const lead=computed(()=>focusSet.value.find(e=>e.key===selected.value)||focusSet.value[0])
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
const queue=computed(()=>focusSet.value.filter(e=>e!==lead.value))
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
  if(queue.value.length)rows.push({key:'recent',title:queueTitle.value,list:queue.value,target:queue.value.every(e=>e.kind==='comics')?'comics':'shelf'})
  for(const items of [books.value,comics.value]){
    const list=items.filter(e=>!focusSet.value.some(f=>f.key===e.key)).slice(0,6)
    if(list.length)rows.push({key:list[0].kind,title:list[0].kind==='shelf'?'书架一角':'漫画',target:list[0].kind,list})
  }
  return rows
})
function turnRow(event:MouseEvent,direction:1|-1){
  const row=(event.currentTarget as HTMLElement).closest('section')?.querySelector('.ink-row-books')
  if(!row)return
  const atEnd=row.scrollLeft+row.clientWidth>=row.scrollWidth-2
  const atStart=row.scrollLeft<2
  if(direction===1&&atEnd||direction===-1&&atStart)row.scrollLeft=atEnd?0:row.scrollWidth
  else row.scrollBy({left:direction*row.clientWidth*.85})
}
const book=computed(()=>lead.value?.kind==='shelf'?lead.value.item:undefined)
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
  if(!b||!lead.value.started||b.format==='pdf'||b.source_id||b.format==='web')return
  const controller=new AbortController()
  onCleanup(()=>controller.abort())
  const text=await api<ChapterContent>('/books/'+encodeURIComponent(b.id)+'/chapters/'+b.state.chapter,undefined,controller.signal).catch(()=>null)
  if(controller.signal.aborted)return
  if(!text){failed.value=true;return}
  if(text.title!==b.title)chapter.value=text.title
  // 只取保存位置之前的文字，章首、插图和无进度的书不补任何未读内容。
  const end=Math.min(text.text.length,Math.max(0,b.state.offset))
  const lines=text.text.slice(Math.max(0,end-256),end).replace(/^[\udc00-\udfff]|[\ud800-\udbff]$/g,'')
    .split(/[\r\n]+/).map(x=>x.trim()).filter(x=>x&&x!==text.title).join('　')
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
    <img :src="emptyPrint" alt="" class="empty-print" width="510" height="166" draggable="false">
    <div class="welcome-copy">
      <h1>{{dragged?'松开以导入书籍':incomplete?'从本机导入书籍':'从第一本书开始'}}</h1>
      <p>书库保存在这台电脑上。拖入 TXT、EPUB 或 PDF，<br>也可以导入漫画，或挑选自己信任的在线来源。</p>
      <div class="first-links">
        <button class="primary" :disabled="!canImport" @click="emit('import','file')"><BookOpen/>导入本地书籍</button>
        <button @click="emit('importComic')"><PanelsTopLeft/>导入漫画</button>
        <button @click="emit('sources')"><LibraryBig/>看看来源</button>
      </div>
      <button class="link first-create" @click="emit('create')"><PenLine/>新建作品</button>
    </div>
  </div>
  <div v-else class="ink-home-body">
    <article v-if="lead" ref="spread" class="ink-lead" aria-label="最近的书" @keydown="leadKey"
      :class="{'one-book':!strips.length&&!projects.length}">
      <div class="lead-binding">
        <button class="lead-cover" :aria-label="lead.item.title" @click="open(lead)">
          <RecentCover :item="lead.item" local-only/>
        </button>
        <div v-if="focusSet.length>1" class="lead-turns">
          <button class="plain" aria-label="预览上一本" title="上一本　←" @click="turnLead(-1)"><ChevronLeft/></button>
          <button class="plain" aria-label="回到最近一本" title="回到最近一本　Home" @click="selected=''">
            {{String(leadIndex+1).padStart(2,'0')}} <span>/</span> {{String(focusSet.length).padStart(2,'0')}}
          </button>
          <button class="plain" aria-label="预览下一本" title="下一本　→" @click="turnLead(1)"><ChevronRight/></button>
        </div>
      </div>
      <div class="lead-copy">
        <header class="resume-line">
          <h2>{{lead.started?'上次读到':'新入库'}}</h2>
          <time v-if="lead.stamp" :datetime="lead.stamp">{{shortDate(lead.stamp)}}</time>
        </header>
        <h1 aria-live="polite" :title="lead.item.title" :class="{'long-name':Array.from(lead.item.title).length>13}">{{lead.item.title}}</h1>
        <div class="ink-byline clip" :title="lead.credit">{{lead.credit}}</div>
        <div class="lead-place">
          <span class="clip" :title="place">{{place}}</span>
          <span v-if="lead.started">{{lead.progress}}</span>
        </div>
        <span v-if="lead.started" class="ink-meter" aria-hidden="true"><i :style="{width:meter(lead)}"></i></span>
        <p v-if="excerpt" class="ink-sample">{{excerpt}}</p>
        <small v-else-if="leadNote" class="lead-note">{{leadNote}}</small>
        <small v-else-if="failed" role="status">本章暂时无法预览</small>
        <footer>
          <button ref="actionButton" class="primary" @click="open(lead)">{{action}}<ArrowRight/></button>
          <button class="plain" :data-inspect="lead.key" @click="emit('inspect',lead.kind,lead.item.id)">查看详情</button>
        </footer>
      </div>
      <span class="window-print" aria-hidden="true"></span>
    </article>

    <section v-for="row in strips" :key="row.key" class="home-shelf" :class="{'reading-queue':row.key==='recent'}">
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
          <button class="ink-return" :title="[entry.item.title,entry.credit,entry.place].join(' · ')" @click="open(entry)">
            <RecentCover :item="entry.item" local-only/>
            <strong class="clip">{{entry.item.title}}</strong>
            <span class="reading-label">
              <span class="clip">{{entry.kind==='comics'&&entry.started?entry.place:entry.credit}}</span>
              <span>{{entry.progress}}</span>
            </span>
            <span v-if="entry.started" class="ink-meter" aria-hidden="true"><i :style="{width:meter(entry)}"></i></span>
          </button>
          <div class="home-actions">
            <button v-if="row.key==='recent'" class="preview" :aria-label="'预览 '+entry.item.title" title="在上方预览" @click="preview(entry)"><Eye/>预览</button>
            <button class="peek" :aria-label="'查看详情 '+entry.item.title" :data-inspect="entry.key" title="查看详情" @click="emit('inspect',entry.kind,entry.item.id)"><Info/>详情</button>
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
</template>

<style src="../recent.css"></style>
