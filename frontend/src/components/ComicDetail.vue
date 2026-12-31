<script setup lang="ts">
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {Palette,ArrowLeft, ArrowLeftRight, ArrowUpDown, Shield, BookOpen, Cloud, Check, CheckSquare, ChevronLeft, ChevronRight, Crosshair, Download, FolderSearch, Heart, Pencil, RefreshCw, Search, Square, Trash2, X} from 'lucide-vue-next'
import Cover from './Cover.vue'
import {asComicCover,usePicture,savedChoice} from '../cover_design'
import {coverMode} from '../privacy'
import {api} from '../api'
import {canReadPage,canReadChapter,chapterMatcher,chapterNotice,comicCompletion,comicPosition,type Chapter as ReaderChapter,type Comic} from '../comic_pages'
import AppSelect from './AppSelect.vue'
import ComicNetwork from './ComicNetwork.vue'

type Chapter=ReaderChapter&{position:number;is_new:boolean;source:string}
const props=defineProps<{comic:any;generation:string;compareFrom?:Comic;fromHome?:boolean;canRemove?:boolean}>()
const emit=defineEmits<{workshop:[];back:[];original:[id:string];downloads:[];switchSource:[];privacy:[];read:[chapter?:string,page?:number,offset?:number,half?:'left'|'right',review?:boolean];edit:[];remove:[];rescan:[];relink:[];refresh:[];notice:[text:string]}>()
const tabs=['章节目录','书签','阅读记录','文件信息']
const chapterList=computed<Chapter[]>(()=>props.comic.chapters||[])
// 来源保留的历史条目仍可查阅书签，但不计入现行目录、更新和完成进度。
const activeChapters=computed(()=>chapterList.value.filter(c=>!c.missing))
const archived=computed(()=>chapterList.value.filter(c=>c.missing))
const retained=computed(()=>archived.value.filter(canReadChapter).length)
const chapterIndex=computed(()=>new Map(chapterList.value.map((c,i)=>{
  // 有话号和副标题时也不重复编号。番外和未标话号的条目保留可用 # 查找的原序号。
  const number=c.title.normalize('NFKC').replace(/\s+/g,'').match(/^(?:第?\d+[卷册])?第?(\d+)(?:话|話|集|回|章|$)/)?.[1]
  const order=Number(number)===i+1?'':String(i+1).padStart(2,'0')
  return [c.id,{chapter:c,order}] as const
})))
const current=computed(()=>chapterList.value.find(c=>c.id===props.comic.progress?.chapter_id))
const firstReadable=computed(()=>activeChapters.value.find(canReadChapter))
const canResume=computed(()=>current.value?canReadPage(current.value,props.comic.progress?.page):!!firstReadable.value)
const readLabel=computed(()=>{
  if(current.value?.missing)return canResume.value?'继续离线阅读':'上次章节已撤下'
  if(current.value?.revised)return canResume.value?'继续读本机旧版':'上次章节待核对'
  if(current.value)return '继续阅读'
  return firstReadable.value?'开始阅读':'暂无可读章节'
})
// 主按钮只放真实话号，完整标题和页码在悬停提示及当前目录行展示。
const resumePosition=computed(()=>{
  const entry=current.value
  if(!entry||entry.missing||entry.revised)return ''
  const episode=entry.title.match(/第\s*[零〇一二三四五六七八九十百千\d０-９]+\s*[话話集回章]/u)
  return episode?episode[0].replace(/\s+/g,''):'第 '+((props.comic.progress?.page??0)+1)+' 页'
})
const chapterSummary=computed(()=>{
  if(!archived.value.length)return '共 '+activeChapters.value.length+' 话'
  return activeChapters.value.length?'现有 '+activeChapters.value.length+' 话':'全部章节已撤下'
})
const active=ref('章节目录'),status=ref(!navigator.onLine&&props.comic.source==='network'&&chapterList.value.some(c=>c.downloaded)?'已下载':'全部'),query=ref(''),descending=ref(false)
const selecting=ref(false),selected=ref(new Set<string>()),busy=ref(false),coverError=ref(false)
const chapterSearch=ref<HTMLInputElement>(),backButton=ref<HTMLButtonElement>()
const chaptersElement=ref<HTMLElement>(),coverDialog=ref<HTMLDialogElement>(),previewCover=ref(false)
const coverReady=ref(false)
const bound=computed(()=>asComicCover(props.comic,!coverError.value&&!props.comic.requires_relink))
const originalPicture=computed(()=>usePicture(bound.value,savedChoice(bound.value)))
const coverUrl=computed(()=>asComicCover(props.comic).cover_url!)
const coverVisibility=computed(()=>coverMode(props.comic,'comic'))
watch(coverVisibility,value=>{if(value!=='show')coverDialog.value?.close()})
watch([coverUrl,coverVisibility,()=>props.comic.requires_relink],()=>{coverReady.value=coverError.value=false})
const offline=computed(()=>props.comic.source!=='network')
const hasLinks=computed(()=>chapterList.value.some(c=>c.source==='local'))
const mixed=computed(()=>offline.value&&chapterList.value.some(c=>c.source!==props.comic.source))
const source=computed(()=>mixed.value?'混合来源':!offline.value?props.comic.source_name||'网络漫画':
  props.comic.source==='local'?'原位置引用':props.comic.source==='copy'?'已复制入库':'本地漫画')
const edition=computed(()=>[props.comic.language,props.comic.version].filter(v=>typeof v==='string'&&v.trim()).join(' · '))
const countRead=computed(()=>activeChapters.value.filter(c=>c.is_read).length)
const percent=computed(()=>Math.round(countRead.value*1000/Math.max(activeChapters.value.length,1))/10)
const downloaded=computed(()=>activeChapters.value.filter(c=>c.downloaded).length)
const nextUnread=computed(()=>{
  const index=current.value?.position??-1
  return activeChapters.value.find(c=>!c.is_read&&canReadChapter(c)&&c.position>index)??activeChapters.value.find(c=>!c.is_read&&canReadChapter(c))
})
const latest=computed(()=>activeChapters.value.at(-1))
const tags=computed(()=>[props.comic.category,props.comic.group_name,...(props.comic.tags||'').split(/[，,、\s]+/)].filter(Boolean))
const statusOptions=computed(()=>{
  const names=offline.value?['全部','未读','已读','有更新']:['全部','未读','已读','已下载','有更新']
  if(archived.value.length)names.push('已撤下')
  return names.map(label=>({value:label,label}))
})
const updates=computed(()=>activeChapters.value.filter(c=>c.is_new).length)
// 只用目录里明确出现的卷名分组。没有卷信息的话数不根据固定条数猜测卷号。
const volume=ref('')
const byVolume=computed(()=>{
  const byChapter=new Map<string,string>(),counts=new Map<string,number>()
  const marker=/(?:^|[\s·【\[(（/—-])((?:第\s*)?[零〇一二三四五六七八九十百千\d]+\s*[卷册]|[卷册]\s*[零〇一二三四五六七八九十百千\d]+|Vol(?:ume)?\.?\s*\d+)/iu
  let section=''
  for(const entry of chapterList.value){
    const title=entry.title.trim().normalize('NFKC')
    const match=title.match(marker)
    const key=match?.[1].replace(/\s+/g,'').replace(/^Vol(?:ume)?\.?/i,'Vol. ')||''
    if(key)section=title.replace(match![0],'').replace(/[【\[\]】()：:\s]/g,'')?'':key
    const group=key||section
    byChapter.set(entry.id,group)
    counts.set(group,(counts.get(group)||0)+1)
  }
  return {byChapter,counts}
})
const volumeOptions=computed(()=>{
  const groups=byVolume.value.counts
  if(![...groups.keys()].some(Boolean))return []
  return [{value:'',label:'全部卷'},...[...groups].map(([name,count])=>({
    value:name||'other',label:name||'未标卷号',description:count+' 话'
  }))]
})
const filtering=computed(()=>!!volume.value||!!query.value.trim()||status.value!=='全部')
const visible=computed(()=>{
  const matches=chapterMatcher(query.value)
  const chapters=chapterList.value.filter((c,index)=>matches(c,index)
    &&(!volume.value||volume.value===(byVolume.value.byChapter.get(c.id)||'other'))
    &&(status.value==='全部'||(status.value==='已下载'&&c.downloaded)||(status.value==='已撤下'&&c.missing)
      ||(!c.missing&&(status.value==='已读'&&c.is_read||status.value==='未读'&&!c.is_read||status.value==='有更新'&&c.is_new))))
  if(!descending.value)return chapters
  return [...chapters.filter(c=>!c.missing).reverse(),...chapters.filter(c=>c.missing)]
})
const CHUNK_SIZE=100
const chapterChunk=ref(0)
const chapterChunks=computed(()=>{
  const length=visible.value.length
  if(length<=CHUNK_SIZE)return []
  return Array.from({length:Math.ceil(length/CHUNK_SIZE)},(_,index)=>{
    const start=index*CHUNK_SIZE,end=Math.min(start+CHUNK_SIZE,length)
    const label=descending.value?(length-start)+'–'+(length-end+1):(start+1)+'–'+end
    return {value:index,label}
  })
})
const renderedChapters=computed(()=>visible.value.slice(chapterChunk.value*CHUNK_SIZE,(chapterChunk.value+1)*CHUNK_SIZE))
const showOrder=computed(()=>renderedChapters.value.some(c=>chapterIndex.value.get(c.id)?.order))
function showChunk(index:number,center=false,reveal=false){
  chapterChunk.value=index
  void nextTick(()=>{
    const list=chaptersElement.value
    if(!list)return
    const entry=center&&list.querySelector<HTMLElement>('[aria-current=true]')
    if(entry){
      const step=entry.offsetHeight+parseFloat(getComputedStyle(list).rowGap)
      const above=Math.max(0,Math.floor((list.clientHeight-entry.offsetHeight)/(2*step)))
      list.scrollTop+=entry.getBoundingClientRect().top-list.getBoundingClientRect().top-above*step-2
      if(reveal){
        entry.focus({preventScroll:true})
        entry.scrollIntoView({block:'nearest',inline:'nearest'})
      }
    }else list.scrollTop=0
  })
}
function positionCurrent(reveal=false){
  const index=visible.value.findIndex(c=>c.id===current.value?.id)
  showChunk(index<0?0:Math.floor(index/CHUNK_SIZE),index>=0,reveal)
}
function clearFilters(){status.value='全部';query.value='';volume.value=''}
function locate(){
  if(filtering.value&&!visible.value.some(c=>c.id===current.value?.id))clearFilters()
  positionCurrent(true)
}
const throughDialog=ref<HTMLDialogElement>()
const throughRange=computed(()=>{
  if(selected.value.size!==1)return
  const last=chapterList.value.find(c=>selected.value.has(c.id))
  if(!last||last.missing)return
  // 读到此处按原始顺序生效，倒序、分段和筛选都不能缩小后端实际修改的范围。
  const affected=activeChapters.value.filter(c=>c.position<=last.position&&(!c.is_read||c.is_new))
  const matches=new Set(visible.value.map(c=>c.id))
  return {title:last.title,count:affected.length,outside:affected.filter(c=>!matches.has(c.id)).length}
})
let anchor=''
function clearSelection(){selected.value.clear();anchor=''}
function cancelSelection(){clearSelection();selecting.value=false}
function toggleAll(){
  anchor=''
  selected.value=selected.value.size===visible.value.length?new Set():new Set(visible.value.map(c=>c.id))
}
function readChapter(c:Chapter){
  if(!canReadChapter(c)){emit('notice',chapterNotice(c)||'当前章节暂时不可用。');return}
  if(c.id===current.value?.id)emit('read')
  else emit('read',c.id,0,0)
}
function searchKey(e:KeyboardEvent){
  if(e.isComposing||e.keyCode===229||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey)return
  if(e.key==='Enter'&&query.value.trim()&&visible.value.length===1&&!selecting.value){
    e.preventDefault()
    readChapter(visible.value[0])
  }else if(e.key==='ArrowDown'||e.key==='Enter'){
    e.preventDefault()
    chaptersElement.value?.querySelector<HTMLButtonElement>('button')?.focus()
  }
}
// 目录只渲染当前的一百话。跨段移动焦点时先切换分段，再滚动真实的目标行。
async function moveInList(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey||!(e.target instanceof HTMLButtonElement))return
  const row=e.target
  if(!['ArrowUp','ArrowDown','Home','End'].includes(e.key)||!chaptersElement.value)return
  const start=chapterChunk.value*CHUNK_SIZE
  const index=start+Array.prototype.indexOf.call(chaptersElement.value.children,row)
  const next=e.key==='Home'?0:e.key==='End'?visible.value.length-1:index+(e.key==='ArrowDown'?1:-1)
  e.preventDefault()
  if(next===index||next<0||next>=visible.value.length)return
  await focusChapter(next)
}
function cycleMatch(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||e.keyCode===229||e.altKey||e.ctrlKey||e.metaKey||
    !query.value.trim()||!chaptersElement.value||!visible.value.length)return
  const rows=chaptersElement.value.children
  const row=Array.prototype.indexOf.call(rows,e.target)
  if(row<0&&e.target!==chapterSearch.value)return
  e.preventDefault()
  const length=visible.value.length
  const from=row<0?(e.shiftKey?0:-1):chapterChunk.value*CHUNK_SIZE+row
  void focusChapter((from+(e.shiftKey?-1:1)+length)%length)
}
async function focusChapter(next:number){
  if(Math.floor(next/CHUNK_SIZE)!==chapterChunk.value){
    chapterChunk.value=Math.floor(next/CHUNK_SIZE)
    await nextTick()
  }
  const item=chaptersElement.value?.children[next%CHUNK_SIZE]
  if(item instanceof HTMLButtonElement){
    item.focus({preventScroll:true})
    item.scrollIntoView({block:'nearest',inline:'nearest'})
  }
}
function selectChapter(c:Chapter,e:MouseEvent){
  if(!selecting.value&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey){
    readChapter(c)
    return
  }
  selecting.value=true
  const from=e.shiftKey?visible.value.findIndex(item=>item.id===anchor):-1
  if(from>=0){
    const to=visible.value.indexOf(c)
    for(const item of visible.value.slice(Math.min(from,to),Math.max(from,to)+1))selected.value.add(item.id)
  }else if(selected.value.has(c.id))selected.value.delete(c.id)
  else selected.value.add(c.id)
  anchor=c.id
}
function changeTab(name:string){
  if(name===active.value)return
  active.value=name;cancelSelection()
  if(name==='章节目录')positionCurrent()
}
function shortcuts(e:KeyboardEvent){
  if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==='f'){
    e.preventDefault()
    changeTab('章节目录')
    void nextTick(()=>{chapterSearch.value?.focus();chapterSearch.value?.select()})
    return
  }
  if(active.value!=='章节目录')return
  if(e.key==='Escape'){
    if(e.target instanceof HTMLInputElement&&query.value)query.value=''
    else if(selecting.value)cancelSelection()
    else if(filtering.value)clearFilters()
    else if(e.target===chapterSearch.value)backButton.value?.focus()
    else return
    e.preventDefault()
  }else if(selecting.value&&(e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==='a'
    &&!(e.target as Element)?.closest('input,textarea,.app-select')){
    e.preventDefault()
    anchor=''
    selected.value=new Set(visible.value.map(c=>c.id))
  }
}
defineExpose({shortcuts})
async function post(path:string,body:unknown,success:string){
  if(busy.value)return
  busy.value=true
  try{
    await api('/comics/'+path,body)
    if(path==='chapters/mark')cancelSelection()
    emit('refresh');emit('notice',success)
  }
  catch(e){emit('notice',e instanceof Error?e.message:'操作失败，请重试')}
  finally{busy.value=false}
}
function favorite(){void post('edit',{ids:[props.comic.id],favorite:!props.comic.favorite},props.comic.favorite?'已取消收藏':'已加入收藏')}
function mark(read:boolean,through=false){
  const chapters=[...selected.value]
  if(!chapters.length||through&&!throughRange.value?.count)return
  void post('chapters/mark',{generation:props.generation,id:props.comic.id,chapters,read,through},through?'已将本话及之前章节标为已读':read?'已标为已读':'已标为未读')
}
function date(value:string){return value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'暂无'}
watch(volumeOptions,options=>{if(volume.value&&!options.some(row=>row.value===volume.value))volume.value=''})
watch(statusOptions,options=>{if(!options.some(row=>row.value===status.value))status.value='全部'})
watch([query,status,volume],()=>{
  clearSelection()
  if(filtering.value)showChunk(0)
  else positionCurrent()
})
watch([descending,()=>current.value?.id],()=>positionCurrent())
watch(()=>visible.value.length,n=>{
  if(chapterChunk.value*CHUNK_SIZE>=n)showChunk(Math.max(0,Math.ceil(n/CHUNK_SIZE)-1))
})
watch(()=>props.comic.id,()=>{cancelSelection();clearFilters();changeTab('章节目录');positionCurrent()})
onMounted(()=>{
  positionCurrent()
  if(document.activeElement===document.body)backButton.value?.focus({preventScroll:true})
})
</script>

<template>
  <section class="comic-detail" aria-label="漫画详情">
    <div class="cd-heading">
      <button ref="backButton" @click="emit('back')"><ArrowLeft/>{{fromHome?'返回最近':compareFrom?'返回换源列表':'返回漫画空间'}}</button>
      <div class="cd-tools">
        <button v-if="offline" @click="emit('rescan')"><RefreshCw/>补充章节</button>
        <button v-if="hasLinks" @click="emit('relink')"><FolderSearch/>重新定位</button>
        <button v-if="!offline" :disabled="busy" title="保留原版本，选择另一图源" @click="emit('switchSource')"><ArrowLeftRight/>换源</button>
        <button v-if="coverVisibility==='show'" :disabled="busy" aria-label="封面工坊" title="封面工坊" @click="emit('workshop')"><Palette/><span class="cd-tool-label">封面工坊</span></button>
        <button @click="emit('edit')"><Pencil/>编辑资料</button>
        <button :disabled="busy" title="本作的内容分级与隐私设置" aria-label="隐私设置" @click="emit('privacy')"><Shield/><span class="cd-tool-label">隐私</span></button>
        <button v-if="canRemove" class="cd-remove" :disabled="busy" aria-label="移出漫画" title="移入回收站，可恢复" @click="emit('remove')"><Trash2/>移出漫画</button>
      </div>
    </div>
    <div class="cd-content">
    <aside class="cd-hero" aria-label="作品与阅读进度">
      <div class="cd-dossier">
        <button v-if="coverVisibility==='show'&&originalPicture" class="cd-cover"
          :class="{'cd-waiting':!coverReady}" :aria-busy="!coverReady" :disabled="!coverReady"
          aria-label="预览封面" :title="coverReady?'放大封面':'正在读取原封面'" @click="previewCover=true;coverDialog?.showModal()">
          <Cover v-if="!coverReady" :book="{...comic,format:'漫画',cover_url:null}"/>
          <img :key="coverUrl" :src="coverUrl" :alt="comic.title+' 封面'" @load="coverReady=true" @error="coverError=true"/>
        </button>
        <Cover v-else class="cd-cover" :book="bound"/>
        <dialog ref="coverDialog" class="cd-cover-dialog" aria-label="漫画封面预览" @click.self="coverDialog?.close()" @close="previewCover=false">
          <img v-if="previewCover&&coverVisibility==='show'" :src="coverUrl" :alt="comic.title+' 封面'"/>
          <button @click="coverDialog?.close()">关闭预览</button>
        </dialog>
        <div class="cd-info">
          <h2 :title="comic.title">{{comic.title}}</h2>
          <div class="cd-meta">
            <span v-if="comic.author" class="cd-by" :title="comic.author">作者　{{comic.author}}</span>
            <span :title="source">{{source}}{{!offline&&comic.source_enabled===false?' · 已停用':''}}{{edition?' · '+edition:''}}</span>
          </div>
          <div v-if="comic.completed!=null||tags.length||!offline&&latest||retained" class="cd-tags">
            <span v-if="comic.completed!=null" class="cd-state">{{comic.completed?'已完结':'连载中'}}</span>
            <span v-for="(tag,i) in tags" :key="i" :title="tag">{{tag}}</span>
            <span v-if="!offline&&latest">{{downloaded===activeChapters.length?'全部已下载':'离线 '+downloaded+' / '+activeChapters.length+' 话'}}</span>
            <span v-if="retained">保留 {{retained}} 话离线副本</span>
          </div>
          <strong v-if="comic.requires_relink" role="status">原位置需要重新确认，请重新定位漫画目录</strong>
        </div>
      </div>
      <div class="cd-resume">
        <div class="cd-primary">
          <button class="primary cd-read" :aria-label="readLabel" :title="current?current.title+' · 第 '+((comic.progress?.page??0)+1)+' 页':undefined"
            :disabled="!canResume" @click="emit('read')">
            <BookOpen/>{{readLabel}}<span v-if="canResume&&resumePosition">{{resumePosition}}</span>
          </button>
          <button class="cd-favorite" :aria-label="comic.favorite?'已收藏':'收藏'" :title="comic.favorite?'取消收藏':'收藏漫画'" :aria-pressed="!!comic.favorite" :disabled="busy" @click="favorite">
            <Heart :fill="comic.favorite?'currentColor':'none'"/><span>{{comic.favorite?'已收藏':'收藏'}}</span>
          </button>
        </div>
        <div v-if="current||nextUnread&&countRead" class="cd-tools">
          <button v-if="nextUnread&&nextUnread.id!==current?.id" class="cd-next" :title="nextUnread.title" @click="emit('read',nextUnread.id,0,0)">下一未读话<ChevronRight/></button>
          <button v-if="current&&firstReadable" @click="emit('read',firstReadable.id,0,0)">从头阅读</button>
        </div>
      </div>
      <ComicNetwork v-if="comic.source==='network'" tab="detail" :comic="comic" @refresh="emit('refresh')"/>
    </aside>
    <div class="cd-directory" @keydown.f3="cycleMatch">
    <section v-if="compareFrom&&compareFrom.id!==comic.id" class="cd-overview cd-compare" aria-label="换源进度对照">
      <div v-for="work in [compareFrom,comic]" :key="work.id">
        <strong>{{work.id===compareFrom.id?'原作':'此版本'}} · {{comicPosition(work)}}</strong>
        <span>《{{work.title}}》{{[work.author,work.source_name,work.version].filter(Boolean).join(' · ')}}</span>
      </div>
      <div class="cd-tools">
        <span>请按话名和页序选择，两个版本的进度分别保存。</span>
        <button :disabled="busy" @click="emit('original',compareFrom.id)">返回原作</button>
      </div>
    </section>
    <div v-if="active==='章节目录'&&(latest||comic.description)" class="cd-overview">
      <button v-if="latest" class="cd-latest" :disabled="!canReadChapter(latest)" :title="chapterNotice(latest)||'阅读 '+latest.title" @click="readChapter(latest)">
        <b>最新</b><span>{{latest.title}}</span><ChevronRight/>
      </button>
      <p v-if="comic.description" tabindex="0">{{comic.description}}</p>
      <div v-if="latest" class="cd-reading-state">
        <span class="cd-count">已读 <b>{{countRead}}</b> / {{activeChapters.length}} 话 · {{percent}}%</span>
        <span>{{countRead<activeChapters.length?'还有 '+(activeChapters.length-countRead)+' 话未读':comic.status==='reading'?'在看 · 各话均有已读标记':comicCompletion(comic)}}</span>
        <button v-if="updates" class="cd-update" :aria-pressed="status==='有更新'" @click="status=status==='有更新'?'全部':'有更新'">更新 {{updates}} 话</button>
        <progress :value="countRead" :max="activeChapters.length" aria-label="已读话数"/>
      </div>
    </div>
    <nav class="cd-tabs" aria-label="漫画详情标签">
      <button v-for="tab in tabs" :key="tab" :aria-label="tab" :aria-pressed="active===tab" @click="changeTab(tab)">
        {{tab}}<small v-if="tab==='书签'">{{comic.bookmarks?.length||0}}</small>
        <small v-if="tab==='章节目录'">{{chapterSummary}}</small>
      </button>
      <div v-if="active==='章节目录'" class="cd-tools cd-catalog-actions">
        <button v-if="chapterList.length" :aria-label="selecting?'取消选择':'批量选择'" :title="selecting?'取消选择':'批量选择'" :aria-pressed="selecting" @click="selecting?cancelSelection():selecting=true">
          <component :is="selecting?X:CheckSquare"/><span class="cd-label">{{selecting?'取消选择':'批量选择'}}</span>
        </button>
        <button v-if="!offline" aria-label="下载管理" title="下载管理" @click="emit('downloads')"><Download/><span class="cd-label">下载管理</span></button>
        <button class="cd-sort" :title="descending?'切换为正序':'切换为倒序'" @click="descending=!descending"><ArrowUpDown/>{{descending?'倒序':'正序'}}</button>
      </div>
    </nav>
    <template v-if="active==='章节目录'">
      <div v-if="archived.length" class="cd-archive-note">
        <button :aria-pressed="status==='已撤下'" @click="status=status==='已撤下'?'全部':'已撤下'">已撤下 {{archived.length}} 话</button>
        <span>{{retained?'保留离线副本与书签，连读会跳过这些章节。':'已保留书签，暂无可读的离线副本。'}}</span>
      </div>
      <div class="cd-tools cd-filters">
        <label class="cd-search">
          <Search/><input ref="chapterSearch" v-model="query" aria-label="搜索章节" type="search" aria-keyshortcuts="F3 Shift+F3" placeholder="输入话数或章名" title="输入话数或章名，输入 # 加序号定位原目录。F3 切换匹配项，回车阅读" @keydown="searchKey"/>
          <button v-if="query" aria-label="清空章节搜索" title="清空章节搜索" @click="query='';chapterSearch?.focus()"><X/></button>
        </label>
        <AppSelect v-if="volumeOptions.length" v-model="volume" class="cd-volume" label="按卷筛选" :options="volumeOptions" :searchable="volumeOptions.length>9"/>
        <AppSelect v-model="status" label="筛选章节" :options="statusOptions"/>
        <button v-if="!offline&&(downloaded||retained)" :aria-pressed="status==='已下载'" @click="status=status==='已下载'?'全部':'已下载'">仅看离线</button>
        <button v-if="current" :title="'定位到 '+current.title" aria-label="定位本话" @click="locate"><Crosshair/><span class="cd-label">定位本话</span></button>
      </div>
      <div v-if="selecting" class="cd-tools cd-batch">
        <strong role="status">已选 {{selected.size}} 话</strong>
        <button :disabled="!visible.length" @click="toggleAll">{{selected.size&&selected.size===visible.length?'取消全选':'全选 '+visible.length+' 话'}}</button>
        <button :disabled="busy||!selected.size" @click="mark(true)">标为已读</button>
        <button :disabled="busy||!selected.size" @click="mark(false)">标为未读</button>
        <button :disabled="busy||!throughRange?.count" title="将选中的一话和之前的章节标为已读" @click="throughDialog?.showModal()">读到此处</button>
        <dialog ref="throughDialog" aria-labelledby="cd-confirm-title" class="cd-confirm">
          <template v-if="throughRange">
            <h3 id="cd-confirm-title">将本话及之前的章节标为已读？</h3>
            <p>截至「{{throughRange.title}}」，共更新 {{throughRange.count}} 话。<strong v-if="throughRange.outside">其中 {{throughRange.outside}} 话不在当前筛选结果中。</strong></p>
            <p>上次阅读的位置保持不变。</p>
            <div class="cd-tools">
              <button autofocus @click="throughDialog?.close()">取消</button>
              <button class="primary" :disabled="busy" @click="throughDialog?.close();mark(true,true)">确认标为已读</button>
            </div>
          </template>
        </dialog>
      </div>
      <div v-if="chapterChunks.length||filtering" class="cd-ranges">
        <span v-if="filtering" role="status">找到 {{visible.length}} 话</span>
        <span v-if="query.trim()&&visible.length===1&&!selecting&&canReadChapter(visible[0])" class="cd-jump-hint">回车阅读</span>
        <span v-else-if="query.trim()&&visible.length>1" class="cd-jump-hint">F3 下一处</span>
        <div v-if="chapterChunks.length>5" class="cd-pager">
          <button :disabled="!chapterChunk" aria-label="上一段" title="上一段" @click="showChunk(chapterChunk-1)"><ChevronLeft/></button>
          <AppSelect :model-value="chapterChunk" :options="chapterChunks" label="章节分段" @update:model-value="showChunk($event)"/>
          <button :disabled="chapterChunk===chapterChunks.length-1" aria-label="下一段" title="下一段" @click="showChunk(chapterChunk+1)"><ChevronRight/></button>
          <span>共 {{chapterChunks.length}} 段</span>
        </div>
        <div v-else-if="chapterChunks.length" class="cd-chunks" role="group" aria-label="章节分段">
          <button v-for="chunk in chapterChunks" :key="chunk.value" :aria-pressed="chapterChunk===chunk.value" @click="showChunk(chunk.value)">{{chunk.label}}</button>
        </div>
        <button v-if="filtering" @click="clearFilters">查看全部章节</button>
      </div>
      <div ref="chaptersElement" class="cd-body cd-chapters" :style="{'--order-width':String(chapterList.length).length+'ch'}" @keydown="moveInList">
        <button v-for="c in renderedChapters" :key="c.id" :class="{read:!!c.is_read}" :aria-current="current?.id===c.id"
          :aria-pressed="selecting?selected.has(c.id):undefined" :aria-disabled="!selecting&&!canReadChapter(c)"
          :title="chapterNotice(c)?c.title+' · '+chapterNotice(c):c.title" @click="selectChapter(c,$event)">
          <component v-if="selecting" :is="selected.has(c.id)?CheckSquare:Square" aria-hidden="true"/>
          <small v-if="current?.id===c.id" class="cd-cue">上次读到</small>
          <small v-else-if="c.is_new&&!c.missing" class="cd-new">新</small>
          <span v-else-if="!selecting&&showOrder&&chapterIndex.get(c.id)?.order" class="cd-number" aria-hidden="true">{{chapterIndex.get(c.id)?.order}}</span>
          <span class="cd-chapter-title">{{c.title}}</span>
          <small v-if="nextUnread?.id===c.id&&current&&current.id!==c.id" class="cd-upcoming">下一未读</small>
          <span class="cd-flags">
            <small v-if="chapterNotice(c)" class="cd-archived">{{chapterNotice(c)}}</small>
            <template v-else>
              <small v-if="c.is_new&&current?.id===c.id" class="cd-new">新</small>
              <small v-if="current?.id===c.id">第 {{(comic.progress?.page??0)+1}}{{c.page_count>0?' / '+c.page_count:''}} 页</small>
              <small v-else-if="c.page_count>0">{{c.page_count}} 页</small>
            </template>
            <small v-if="mixed">{{c.source==='local'?'引用':'入库'}}</small>
            <Download v-if="c.downloaded" aria-label="已下载"/>
            <Cloud v-else-if="!offline&&!c.missing&&!c.revised" aria-label="未下载"/>
            <Check v-if="!selecting&&c.is_read" aria-label="已读"/>
          </span>
        </button>
        <div v-if="!visible.length" class="cd-empty">{{chapterList.length?'没有符合条件的章节':'暂无可阅读的章节'}}</div>
      </div>
    </template>
    <div v-else-if="active==='书签'||active==='阅读记录'" class="cd-body">
      <div v-if="!(active==='书签'?comic.bookmarks:comic.history)?.length" class="cd-empty">还没有{{active}}</div>
      <button v-for="item in (active==='书签'?comic.bookmarks:comic.history)" :key="item.id||item.chapter_id" class="cd-record"
        :disabled="!canReadPage(chapterIndex.get(item.chapter_id)?.chapter,item.page)" title="回看此页，不改进度" @click="emit('read',item.chapter_id,item.page,item.offset||0,item.half,true)">
        <span>{{chapterIndex.get(item.chapter_id)?.chapter.title}} · 第 {{item.page+1}} 页
          <small v-if="chapterNotice(chapterIndex.get(item.chapter_id)?.chapter)" class="cd-archived">{{chapterNotice(chapterIndex.get(item.chapter_id)?.chapter)}}</small>
          <small v-if="item.note">{{item.note}}</small></span>
        <small>{{item.half==='left'?'左半页 · ':item.half==='right'?'右半页 · ':''}}{{item.offset?'图内 '+Math.round(item.offset*100)+'% · ':''}}{{date(item.created_at||item.last_read)}}</small><ChevronRight/>
      </button>
    </div>
    <div v-else class="cd-body cd-files">
      <dl>
        <dt>来源</dt><dd>{{source}}</dd>
        <template v-if="!offline&&activeChapters.length"><dt>离线状态</dt><dd>已下载 {{downloaded}} / {{activeChapters.length}} 话，未下载章节需联网阅读。</dd></template>
        <template v-if="archived.length"><dt>撤下章节</dt><dd>共 {{archived.length}} 话，保留 {{retained}} 话离线副本，不计入阅读进度。</dd></template>
        <dt>导入时间</dt><dd>{{date(comic.created_at)}}</dd>
        <dt>累计阅读</dt><dd>{{Math.floor((comic.seconds||0)/60)}} 分钟</dd>
      </dl>
      <p v-if="hasLinks">{{mixed?'部分章节':'本漫画'}}依赖原位置文件。如目录已移动，请点击「重新定位」。</p>
      <p v-for="path in comic.locations" :key="path" class="cd-path">{{path}}</p>
    </div>
    </div>
    </div>
  </section>
</template>
<style scoped>
.comic-detail{
  --gutter:var(--cm-inset);
  --tint:color-mix(in srgb,var(--ui-accent) 8%,var(--ui-page));
  display:flex;flex-direction:column;min-height:0;min-width:0;flex:1;overflow:hidden;
  color:var(--ui-ink);font-size:calc(14px * var(--font-scale,1));line-height:1.5;
  container:detail / inline-size
}
.cd-heading,.cd-tools,.cd-tabs,.cd-tags,.cd-flags,.cd-search,.cd-ranges{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.cd-heading{flex:none;justify-content:space-between;padding:7px var(--gutter);min-height:var(--folio-bar)}
.cd-content{
  display:grid;grid-template-columns:min(31%,380px) minmax(0,1fr);column-gap:clamp(20px,3.12vw,50px);
  padding-inline:var(--gutter);min-height:0;flex:1
}
.cd-hero,.cd-directory,.cd-dossier{min-width:0;min-height:0}
.cd-hero,.cd-dossier,.cd-directory{overflow:auto;scrollbar-width:thin;overscroll-behavior:contain;display:flex;flex-direction:column}
.cd-hero{padding:0 0 16px}
.cd-dossier{align-items:flex-start;gap:clamp(13px,2.25vh,22px);padding:0 0 16px}
.cd-hero :deep(.cn-detail){flex:none;font-size:.93em}
.cd-directory{gap:14px;padding:0 0 16px}
.cd-directory>*{min-width:0;flex-shrink:0}
.comic-detail button{
  display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:34px;
  padding:5px 10px;border:1px solid transparent;border-radius:4px;color:var(--ui-ink);background:transparent;
  font:inherit;cursor:pointer
}
.comic-detail button:hover:not(:disabled){background:var(--ui-hover)}
.comic-detail button[aria-pressed=true]{background:var(--tint);color:var(--ui-accent)}
.comic-detail button.primary,.comic-detail button.primary:hover:not(:disabled){color:var(--ui-on-accent);background:var(--ui-accent);padding-inline:16px;font-weight:600}
.comic-detail button.primary:hover:not(:disabled){filter:brightness(1.14)}
.comic-detail button:disabled{color:var(--ui-muted);cursor:not-allowed}
.comic-detail svg{width:16px;height:16px;flex:none}
.cd-heading>button{margin-left:-10px;font-weight:500;color:var(--ui-muted)}
.cd-heading .cd-tools{margin-right:-10px}
.cd-heading .cd-tools button{font-size:.94em;color:var(--ui-muted)}
.cd-heading .cd-tools button[aria-pressed=true]{color:var(--ui-accent)}
.cd-heading .cd-tools button.cd-remove:hover{color:var(--danger)}
.cd-cover{
  flex:none;width:min(100%,32.5vh);aspect-ratio:172/248;display:grid;place-items:center;overflow:hidden;
  background:var(--ui-surface);border-radius:4px;box-shadow:0 2px 4px #16291b13,0 9px 24px #16291b0f
}
.comic-detail button.cd-cover{
  width:auto;max-width:100%;aspect-ratio:auto;min-height:0;padding:0;cursor:zoom-in;border:none
}
/* 原图尚在路上时先显示本书的装帧，避免一块空白和标题突然下移。 */
.comic-detail button.cd-cover.cd-waiting{
  position:relative;width:min(100%,32.5vh);aspect-ratio:172/248;cursor:progress;opacity:1
}
.comic-detail button.cd-waiting>img{position:absolute;inset:0;opacity:0}
.cd-cover-dialog{max-width:90vw;max-height:90vh;border:none;border-radius:8px;background:var(--ui-surface);padding:12px}
.cd-cover-dialog::backdrop{background:rgb(0 0 0 / .55)}
.cd-cover-dialog[open]{display:grid;gap:12px;justify-items:center}
.cd-cover-dialog img{max-width:80vw;max-height:72vh;object-fit:contain}
.cd-cover img{display:block;width:auto;height:auto;max-width:100%;max-height:min(47vh,530px);min-width:0;object-fit:contain}
.cd-info{flex:none;min-width:0;width:100%;display:flex;flex-direction:column;gap:9px;overflow-wrap:anywhere}
.cd-info h2{font:700 1.62em/1.4 var(--ink-serif);letter-spacing:.025em;overflow-wrap:anywhere}
.cd-meta,.cd-record small,.cd-files,.cd-overview{color:var(--ui-muted);font-size:.93em}
.cd-meta{display:flex;flex-direction:column;align-items:flex-start;gap:5px}
.cd-meta .cd-by{font-size:1.07em;color:var(--ui-ink)}
.cd-meta span,.cd-tags span{max-width:100%;overflow-wrap:anywhere}
.cd-info strong[role=status]{color:var(--danger);font-weight:500;font-size:.94em}
.cd-count b{color:var(--ui-ink);font-weight:600}
.cd-tags{gap:5px 7px;margin-top:5px}
.cd-tags span{font-size:.87em;color:var(--ui-muted);padding:3px 8px;border-radius:3px;background:var(--ui-surface)}
.cd-tags .cd-state{background:var(--chosen);color:var(--ui-accent)}
.cd-resume{flex:none;min-width:0}
.cd-primary{display:flex;gap:8px;min-width:0}
.cd-primary .cd-favorite{border:1px solid color-mix(in srgb,var(--ui-accent) 26%,var(--ui-line));white-space:nowrap;flex:none}
.comic-detail button.cd-read{
  min-height:41px;flex:1;min-width:0;overflow:hidden;white-space:nowrap;
  padding-inline:9px;gap:6px;font-size:14px
}
.cd-read span{min-width:0;text-overflow:ellipsis;overflow:hidden;font-weight:400}
.cd-resume>.cd-tools{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,105px),1fr));gap:2px 5px;margin-top:5px}
.cd-resume>.cd-tools button{padding-inline:2px;font-size:.92em;color:var(--ui-muted);white-space:nowrap}
.cd-resume>.cd-tools button:hover{color:var(--ui-accent)}
.cd-tabs{gap:4px clamp(10px,1.2vw,20px);font-size:.93em}
.cd-tabs small{font-family:var(--font-ui);font-size:12px;font-variant-numeric:tabular-nums;font-weight:400}
.cd-overview{
  display:flex;align-items:flex-start;flex-direction:column;gap:8px;padding:clamp(14px,2vh,23px) clamp(14px,1.9vw,28px);
  border-radius:5px;background:var(--ui-surface);font-variant-numeric:tabular-nums
}
.cd-overview button{min-height:25px;padding:0;max-width:100%;color:var(--ui-accent);font-size:inherit}
.cd-compare{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr));gap:8px 16px;overflow-wrap:anywhere}
.cd-compare strong{display:block;color:var(--ui-ink);margin-bottom:3px}
.cd-compare .cd-tools{grid-column:1/-1;justify-content:space-between}
.cd-overview .cd-latest{min-width:0;gap:9px;color:var(--ui-ink);font:600 1.24em/1.45 var(--ink-serif)}
.cd-latest span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cd-latest b,.cd-chapters .cd-new{
  flex:none;font:500 11px/1.5 var(--font-ui);letter-spacing:.03em;white-space:nowrap;
  color:var(--ui-on-accent);background:var(--ui-accent);padding:1px 7px;border-radius:2px
}
.cd-latest svg{color:var(--ui-muted);width:14px;height:14px}
.cd-overview p{
  white-space:pre-wrap;line-height:1.75;font-size:1.07em;user-select:text;max-width:100%;max-height:5.25em;
  color:color-mix(in srgb,var(--ui-ink) 72%,var(--ui-muted));overflow:auto;overflow-wrap:anywhere;scrollbar-width:thin
}
.cd-reading-state{display:flex;flex-wrap:wrap;align-items:center;width:100%;font-size:.94em;gap:4px 12px}
.cd-overview .cd-update{padding-inline:7px;font-weight:600}
.cd-overview progress{flex:1;min-width:52px;max-width:146px;height:2px;margin-inline-start:auto}
.cd-archive-note{display:flex;align-items:center;flex-wrap:wrap;gap:4px 9px;color:var(--ui-muted);font-size:.92em}
.cd-archive-note button,.cd-flags .cd-archived,.cd-record .cd-archived{color:var(--folio-rust)}
.cd-archive-note button{min-height:27px;padding:3px 7px;background:var(--ui-hover)}
.cd-chapters [aria-disabled=true],.comic-detail .cd-record:disabled{color:var(--ui-muted);cursor:default;opacity:1}
.cd-record:disabled>svg{visibility:hidden}
.cd-tabs>button,.cd-tabs>button[aria-pressed=true],.cd-tabs>button:hover:not(:disabled){
  border:0;border-bottom:2px solid transparent;background:transparent;border-radius:0!important;padding:4px 0;color:var(--ui-muted)
}
.cd-tabs>button[aria-pressed=true],.cd-tabs>button:hover:not(:disabled){color:var(--ui-ink);border-color:var(--ui-accent)}
.cd-tabs>button[aria-pressed=true]{font-weight:600;color:var(--ui-accent)}
.cd-tabs>button:first-child[aria-pressed=true]{font:700 1.33em/1.35 var(--ink-serif);color:var(--ui-ink);border-color:transparent;gap:12px}
.cd-catalog-actions{margin-inline-start:auto}
.cd-tabs .cd-catalog-actions button{font-size:.94em;border-color:var(--ui-line);min-height:31px;padding:4px 10px;color:var(--ui-muted)}
.cd-tabs .cd-catalog-actions .cd-sort{background:var(--ui-surface);border-color:transparent;color:var(--ui-ink)}
.cd-filters{font-size:.94em}
.cd-tools{gap:5px}
.cd-filters>.app-select{width:auto;min-width:94px}
.cd-filters>.cd-volume{max-width:12em}
.cd-filters>.app-select :deep(.app-select-trigger){min-height:34px;height:34px;font-size:inherit}
.cd-search{position:relative;flex:1 1 166px;max-width:335px;min-width:142px;flex-direction:row;border-bottom:1px solid var(--ui-line);padding:0 4px;gap:7px;background:transparent;color:var(--ui-muted);flex-wrap:nowrap}
.cd-search:focus-within{border-color:var(--ui-focus)}
.cd-search input{background:transparent!important;padding:0 23px 0 0!important;height:32px;flex:1;width:100%;min-width:0;border:0!important;box-shadow:none!important;outline:none!important;font-size:inherit}
.cd-search input::-webkit-search-cancel-button{display:none}
.cd-search button{position:absolute;right:3px;min-height:26px;padding:4px}
.cd-batch{padding:4px 10px;border-radius:6px;background:var(--cm-tint)}
.cd-confirm{width:min(408px,90vw);border:1px solid var(--ui-line);border-radius:10px;background:var(--ui-page);color:var(--ui-ink);padding:22px}
.cd-confirm::backdrop{background:rgb(0 0 0 / .34)}
.cd-confirm p{overflow-wrap:anywhere;margin-top:10px;color:var(--ui-muted)}
.cd-confirm p strong{color:var(--ui-ink)}
.cd-confirm .cd-tools{justify-content:flex-end;margin-top:18px}
.cd-batch>strong{font-variant-numeric:tabular-nums;margin-right:8px}
.cd-ranges{font-size:.93em;color:var(--ui-muted)}
.cd-jump-hint{color:var(--ui-accent)}
.cd-pager{display:flex;align-items:center;gap:4px}
.cd-pager .app-select{width:auto;min-width:124px;font-variant-numeric:tabular-nums}
.cd-pager :deep(.app-select-trigger){min-height:30px;height:30px}
.cd-ranges .cd-pager button{padding:4px}
.cd-chunks{display:flex;gap:6px;overflow:auto;min-width:0;scrollbar-width:thin}
.cd-ranges button{min-height:28px;padding:3px 10px;font-variant-numeric:tabular-nums;flex:none}
.cd-ranges button:focus-visible,.cd-body button:focus-visible{outline-offset:-2px}
.cd-ranges button[aria-pressed=true]{background:var(--ui-accent);color:var(--ui-on-accent);font-weight:600}
.cd-ranges button[aria-pressed=true]:hover:not(:disabled){background:var(--ui-accent);color:var(--ui-on-accent)}
.cd-chunks,.cd-pager{margin-left:auto}
.cd-ranges button{border-radius:3px}
.cd-ranges>button{color:var(--ui-accent)}
.cd-ranges>span{flex:none}
.cd-body{min-height:142px;flex:1;overflow:auto;padding:2px 5px 4px 0;overscroll-behavior-x:contain;scrollbar-width:thin}
.cd-chapters{display:grid;gap:3px;grid-template-columns:minmax(0,1fr);align-content:start;grid-auto-rows:minmax(clamp(41px,5.4vh,49px),auto);scroll-padding-block:2px}
.cd-chapters button{
  gap:12px;min-width:0;text-align:left;justify-content:start;border:0;border-radius:3px;
  padding:7px 15px;font-variant-numeric:tabular-nums;background:transparent
}
.cd-number{flex:none;color:var(--ui-muted);font-size:.91em;min-width:max(2.3em,var(--order-width));font-weight:400}
.cd-chapter-title{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;min-width:0;font-size:1.02em}
.cd-chapters .read{color:var(--ui-muted)}
.cd-chapters button[aria-current=true]{color:var(--ui-accent);background:var(--chosen);font-weight:600;box-shadow:inset 2px 0 var(--ui-accent)}
.cd-chapters .cd-cue,.cd-chapters .cd-upcoming{font-weight:500;font-size:.84em;color:var(--ui-accent);white-space:nowrap;flex:none}
.cd-chapters .cd-cue{padding:2px 7px;background:color-mix(in srgb,var(--ui-accent) 11%,transparent);border-radius:2px}
.cd-chapters .cd-upcoming{color:var(--folio-rust)}
.cd-chapters button[aria-pressed=true]{background:var(--chosen);color:var(--ui-accent)}
.cd-flags{flex:none;gap:9px;max-width:46%;justify-content:flex-end;margin-left:auto}
.cd-flags small:not(.cd-new){font-size:.87em;font-weight:400;font-variant-numeric:tabular-nums;white-space:nowrap}
.cd-flags .cd-archived{background:color-mix(in srgb,var(--folio-rust) 8%,transparent);border-radius:2px;padding:2px 7px}
[aria-current=true] :is(.cd-flags small:not(.cd-archived,.cd-new),.cd-number){color:inherit}
.cd-flags svg{width:15px;height:15px;color:var(--ui-muted)}
.cd-flags svg:is([aria-label="已下载"],[aria-label="已读"]){color:var(--ui-accent)}
.cd-empty{grid-column:1/-1;color:var(--ui-muted);padding:24px 0;text-align:center}
@container detail (max-width:1040px){
  .cd-content{grid-template-columns:clamp(193px,28%,268px) minmax(0,1fr);column-gap:21px}
  .cd-dossier{padding-bottom:12px}
  .cd-primary .cd-favorite span{display:none}
  .cd-info{gap:6px}
  .cd-info h2{font-size:1.5em}
  .cd-tools{gap:4px}
  .cd-tools button{padding-inline:7px}
  .cd-directory{gap:10px}
  .cd-chapters button{gap:9px;padding-inline:9px}
  .cd-tabs{gap:5px 12px}
  .cd-overview{gap:5px;padding:12px 15px}
  .cd-catalog-actions .cd-label{display:none}
  .cd-resume>.cd-tools{grid-template-columns:repeat(auto-fit,minmax(min(100%,89px),1fr))}
  .cd-resume>.cd-tools button{gap:2px}
  .cd-read:has(span) svg{display:none}
}
@container detail (max-width:920px){
  .cd-filters .cd-label,.cd-tool-label{display:none}
  .cd-filters>.app-select{min-width:81px}
  .cd-filters>button{font-size:.93em}
  .cd-number{min-width:max(1.8em,var(--order-width))}
  .cd-tabs>button:first-child[aria-pressed=true]{font-size:1.18em;gap:6px}
  .cd-tabs .cd-catalog-actions button{padding-inline:6px}
  .cd-chapters button{gap:7px}
  .cd-chapters .cd-upcoming{display:none}
  .cd-heading .cd-tools{gap:1px}
  .cd-heading .cd-tools button{padding-inline:6px}
}
@container detail (max-width:705px){
  .cd-content{display:block;overflow:auto}
  .cd-hero{display:grid;grid-template-columns:auto minmax(0,1fr);gap:10px 18px;overflow:visible;padding:0 0 17px}
  .cd-dossier{display:contents}
  .cd-cover,.comic-detail button.cd-cover{width:auto;max-width:min(28vw,135px);grid-column:1;grid-row:1/4;align-self:start}
  .cd-hero .cd-cover.ink-book-cover,.comic-detail button.cd-cover.cd-waiting{width:min(24vw,112px)}
  .cd-cover img{max-height:min(29vh,202px)}
  .cd-info,.cd-resume,.cd-hero :deep(.cn-detail){grid-column:2}
  .cd-primary .cd-favorite span{display:inline}
  .cd-directory{min-height:75%;overflow:visible}
  .cd-body{max-height:68vh}
  .cd-tabs{gap:10px}
}
@media(max-height:660px){
  .cd-heading{padding-block:5px}
  .cd-dossier{gap:11px;padding-bottom:11px}
  .cd-cover{max-width:min(100%,28vh)}
  .cd-info{gap:4px}
  .cd-overview{padding-block:9px;gap:3px}
  .cd-overview p{max-height:3.5em}
  .cd-directory{padding-block:0 8px;gap:8px}
  .cd-tabs>button{padding-block:3px}
  .cd-chapters{grid-auto-rows:minmax(38px,auto)}
}
@media(prefers-reduced-motion:no-preference){
  .cd-chapters button,.cd-record,.cd-tabs button{transition:color var(--folio-tap),background-color var(--folio-tap),border-color var(--folio-tap)}
}
.comic-detail .cd-record{display:flex;width:100%;border:0;border-bottom:1px solid var(--ui-line);border-radius:0;padding:13px 6px;text-align:left;background:transparent;gap:12px}
.cd-record span{flex:1;min-width:0;overflow-wrap:anywhere;white-space:normal}
.cd-record small{display:block}
.cd-files dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:15px 25px;margin:8px 0 18px}
.cd-files dd{margin:0;color:var(--ui-ink);overflow-wrap:anywhere;user-select:text}
.cd-files p{margin:0 0 8px}
.cd-path{overflow-wrap:anywhere;user-select:text}
</style>
