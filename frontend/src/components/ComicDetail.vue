<script setup lang="ts">
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {ArrowLeft, ArrowUpDown, BookOpen, Check, ChevronRight, Crosshair, Download, FileImage, FolderSearch, Heart, Pencil, RefreshCw, Search} from 'lucide-vue-next'
import {api} from '../api'
import ComicNetwork from './ComicNetwork.vue'

type Chapter={id:string;title:string;position:number;page_count:number;is_read:boolean;downloaded:boolean;is_new:boolean;source:string}
const props=defineProps<{comic:any}>()
const emit=defineEmits<{back:[];read:[chapter?:string,page?:number,offset?:number];edit:[];rescan:[];relink:[];refresh:[];notice:[text:string]}>()
const tabs=['章节目录','书签','阅读记录','文件信息']
const chapterList=computed<Chapter[]>(()=>props.comic.chapters||[])
const chapterNames=computed(()=>new Map(chapterList.value.map(c=>[c.id,c.title])))
const current=computed(()=>chapterList.value.find(c=>c.id===props.comic.progress?.chapter_id))
const active=ref('章节目录'),status=ref(!navigator.onLine&&props.comic.source==='network'&&chapterList.value.some(c=>c.downloaded)?'已下载':'全部'),query=ref(''),descending=ref(false)
const selecting=ref(false),selected=ref(new Set<string>()),busy=ref(false),coverError=ref(false)
const chaptersElement=ref<HTMLElement>(),coverDialog=ref<HTMLDialogElement>(),previewCover=ref(false)
const coverUrl=computed(()=>'/api/comics/cover/'+encodeURIComponent(props.comic.id)+'?v='+encodeURIComponent(props.comic.updated_at||''))
const offline=computed(()=>props.comic.source!=='network')
const hasLinks=computed(()=>chapterList.value.some(c=>c.source==='local'))
const mixed=computed(()=>offline.value&&chapterList.value.some(c=>c.source!==props.comic.source))
const source=computed(()=>mixed.value?'混合来源':({local:'原位置引用',copy:'已复制入库',network:'网络漫画'}[String(props.comic.source)]||'本地漫画'))
const countRead=computed(()=>chapterList.value.filter(c=>c.is_read).length)
const downloaded=computed(()=>chapterList.value.filter(c=>c.downloaded).length)
const nextUnread=computed(()=>{
  const index=current.value?.position??-1
  return chapterList.value.find(c=>!c.is_read&&c.position>index)??chapterList.value.find(c=>!c.is_read)
})
const latest=computed(()=>chapterList.value.at(-1))
const tags=computed(()=>[props.comic.category,props.comic.group_name,...(props.comic.tags||'').split(/[，,、\s]+/)].filter(Boolean))
const visible=computed(()=>{
  const term=query.value.trim().toLowerCase()
  const chapters=chapterList.value.filter(c=>c.title.toLowerCase().includes(term)
    &&(status.value==='全部'||(status.value==='已读'&&c.is_read)||(status.value==='未读'&&!c.is_read)
      ||(status.value==='已下载'&&c.downloaded)||(status.value==='有更新'&&c.is_new)))
  return descending.value?chapters.reverse():chapters
})
const CHUNK_SIZE=100
const chapterChunk=ref(0)
const chapterChunks=computed(()=>{
  if(visible.value.length<=CHUNK_SIZE)return []
  const count=Math.ceil(visible.value.length/CHUNK_SIZE)
  return Array.from({length:count},(_,i)=>({index:i,label:`${i*CHUNK_SIZE+1}–${Math.min((i+1)*CHUNK_SIZE,visible.value.length)}`}))
})
const renderedChapters=computed(()=>chapterChunks.value.length?visible.value.slice(chapterChunk.value*CHUNK_SIZE,(chapterChunk.value+1)*CHUNK_SIZE):visible.value)
watch(visible,list=>{
  if(list.length<=CHUNK_SIZE){chapterChunk.value=0;return}
  const currentIdx=current.value?list.findIndex(c=>c.id===current.value?.id):-1
  if(currentIdx>=0)chapterChunk.value=Math.floor(currentIdx/CHUNK_SIZE)
  else if(chapterChunk.value*CHUNK_SIZE>=list.length)chapterChunk.value=0
},{immediate:true})
function positionCurrent(){
  void nextTick(()=>{
    const list=chaptersElement.value
    const entry=list?.querySelector<HTMLElement>('[aria-current=true]')
    if(!list||!entry)return
    list.scrollTop+=entry.getBoundingClientRect().top-list.getBoundingClientRect().top-(list.clientHeight-entry.offsetHeight)/2
  })
}
function locate(){
  status.value='全部';query.value='';active.value='章节目录'
  positionCurrent()
}
function cancelSelection(){selected.value.clear();selecting.value=false}
function selectChapter(c:Chapter){
  if(!selecting.value){emit('read',c.id,0,0);return}
  if(selected.value.has(c.id))selected.value.delete(c.id)
  else selected.value.add(c.id)
}
function changeTab(name:string){
  active.value=name;cancelSelection()
  if(name==='章节目录')locate()
}
async function post(path:string,body:unknown,success:string){
  if(busy.value)return
  busy.value=true
  try{await api('/comics/'+path,body);cancelSelection();emit('refresh');emit('notice',success)}
  catch(e){emit('notice',e instanceof Error?e.message:'操作失败，请重试')}
  finally{busy.value=false}
}
function favorite(){void post('edit',{ids:[props.comic.id],favorite:!props.comic.favorite},props.comic.favorite?'已取消收藏':'已加入收藏')}
function mark(read:boolean,through=false){
  const chapters=[...selected.value]
  if(!chapters.length||through&&chapters.length!==1)return
  void post('chapters/mark',{id:props.comic.id,chapters,read,through},through?'已将本话及之前章节标为已读':read?'已标为已读':'已标为未读')
}
function date(value:string){return value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'暂无'}
watch([query,status],()=>{selected.value.clear();if(chaptersElement.value)chaptersElement.value.scrollTop=0})
watch(descending,positionCurrent)
watch([()=>props.comic,()=>props.comic.updated_at,()=>props.comic.requires_relink],()=>{coverError.value=false})
watch(()=>props.comic.id,()=>{cancelSelection();locate()})
onMounted(positionCurrent)
</script>

<template>
  <section class="comic-detail" aria-label="漫画详情">
    <div class="cd-heading">
      <button @click="emit('back')"><ArrowLeft/>返回漫画空间</button>
      <button @click="emit('edit')"><Pencil/>编辑资料</button>
    </div>
    <div class="cd-hero">
      <button v-if="!coverError&&!comic.requires_relink" class="cd-cover" aria-label="预览封面" title="放大封面" @click="previewCover=true;coverDialog?.showModal()">
        <img :src="coverUrl" :alt="comic.title+' 封面'" @error="coverError=true"/>
      </button>
      <div v-else class="cd-cover"><span><FileImage/>{{comic.title}}</span></div>
      <dialog ref="coverDialog" class="cd-cover-dialog" aria-label="漫画封面预览" @click.self="coverDialog?.close()" @close="previewCover=false">
        <img v-if="previewCover" :src="coverUrl" :alt="comic.title+' 封面'"/>
        <button @click="coverDialog?.close()">关闭预览</button>
      </dialog>
      <div class="cd-info">
        <h2>{{comic.title}}</h2>
        <div class="cd-meta">{{comic.author||'作者未知'}} · {{source}}{{comic.completed==null?'':comic.completed?' · 已完结':' · 连载中'}} · 已读 {{countRead}} / {{chapterList.length}} 话
          <template v-if="!offline"> · {{downloaded===chapterList.length?'全部已下载':'离线 '+downloaded+' / '+chapterList.length+' 话'}}</template>
        </div>
        <div v-if="tags.length" class="cd-tags"><span v-for="(tag,i) in tags" :key="i">{{tag}}</span></div>
        <p v-if="comic.description">{{comic.description}}</p>
        <div v-if="latest" class="cd-resume"><span v-if="current">上次读到 {{current.title}} · 第 {{(comic.progress?.page??0)+1}} 页　</span>最新 {{latest.title}} · {{nextUnread?'还有 '+(chapterList.length-countRead)+' 话未读':comic.completed===1||comic.completed==null&&offline?'已看完':'已追平'}}</div>
        <strong v-if="comic.requires_relink" role="status">原位置需要重新确认，请重新定位漫画目录</strong>
        <div class="cd-tools">
          <button class="primary" :disabled="!chapterList.length" @click="emit('read')"><BookOpen/>{{current?'继续阅读':'开始阅读'}}</button>
          <button v-if="nextUnread&&countRead&&nextUnread.id!==current?.id" :title="nextUnread.title" @click="emit('read',nextUnread.id,0,0)">阅读下一未读话</button>
          <button v-if="current" @click="emit('read',chapterList[0].id,0,0)">从头阅读</button>
          <button :aria-pressed="!!comic.favorite" :disabled="busy" @click="favorite"><Heart :fill="comic.favorite?'currentColor':'none'"/>{{comic.favorite?'已收藏':'收藏'}}</button>
          <button v-if="offline" @click="emit('rescan')"><RefreshCw/>补充章节</button>
          <button v-if="hasLinks" @click="emit('relink')"><FolderSearch/>重新定位</button>
        </div>
        <ComicNetwork v-if="comic.source==='network'" tab="detail" :comic="comic" @refresh="emit('refresh')"/>
      </div>
    </div>
    <nav class="cd-tabs" aria-label="漫画详情标签">
      <button v-for="tab in tabs" :key="tab" :aria-pressed="active===tab" @click="changeTab(tab)">{{tab}}<small v-if="tab==='书签'">{{comic.bookmarks?.length||0}}</small></button>
    </nav>
    <template v-if="active==='章节目录'">
      <div class="cd-tools cd-filters">
        <label class="cd-search"><Search/><input v-model="query" aria-label="搜索章节" type="search" placeholder="搜索章节"/></label>
        <select aria-label="筛选章节" v-model="status"><option v-for="option in offline?['全部','未读','已读','有更新']:['全部','未读','已读','已下载','有更新']" :key="option">{{option}}</option></select>
        <button @click="descending=!descending"><ArrowUpDown/>{{descending?'倒序':'正序'}}</button>
        <button v-if="!offline&&downloaded" :aria-pressed="status==='已下载'" @click="status=status==='已下载'?'全部':'已下载'">仅看离线</button>
        <button v-if="current" @click="locate"><Crosshair/>定位本话</button>
        <button class="cd-end" :aria-pressed="selecting" @click="selecting?cancelSelection():selecting=true">{{selecting?'取消选择':'批量选择'}}</button>
      </div>
      <div v-if="selecting" class="cd-tools cd-batch">
        已选 {{selected.size}} 话
        <button :disabled="!visible.length" @click="selected=selected.size===visible.length?new Set():new Set(visible.map(c=>c.id))">{{selected.size===visible.length?'取消全选':'全选当前结果'}}</button>
        <button :disabled="busy||!selected.size" @click="mark(true)">标为已读</button>
        <button :disabled="busy||!selected.size" @click="mark(false)">标为未读</button>
        <button :disabled="busy||selected.size!==1" title="选择一话，将这一话和之前的章节标记为已读" @click="mark(true,true)">读到此处</button>
      </div>
      <div v-if="chapterChunks.length" class="cd-chunks" role="tablist" aria-label="章节分段">
        <button v-for="chunk in chapterChunks" :key="chunk.index" :aria-pressed="chapterChunk===chunk.index" @click="chapterChunk=chunk.index">{{chunk.label}}</button>
      </div>
      <div ref="chaptersElement" class="cd-body cd-chapters">
        <button v-for="c in renderedChapters" :key="c.id" :aria-current="current?.id===c.id" :aria-pressed="selecting?selected.has(c.id):undefined" :title="c.title" @click="selectChapter(c)">
          <span>{{c.title}}</span>
          <span class="cd-flags">
            <small v-if="current?.id===c.id">上次</small>
            <small v-else-if="c.is_new">新</small>
            <small v-if="mixed">{{c.source==='local'?'引用':'入库'}}</small>
            <Download v-if="c.downloaded" aria-label="已下载"/>
            <Check v-if="selecting?selected.has(c.id):c.is_read" :aria-label="selecting?'已选择':'已读'"/>
          </span>
        </button>
        <div v-if="!visible.length" class="cd-meta">没有符合条件的章节</div>
      </div>
    </template>
    <div v-else-if="active==='书签'||active==='阅读记录'" class="cd-body">
      <div v-if="!(active==='书签'?comic.bookmarks:comic.history)?.length" class="cd-meta">还没有{{active}}</div>
      <button v-for="item in (active==='书签'?comic.bookmarks:comic.history)" :key="item.id||item.chapter_id" class="cd-record" @click="emit('read',item.chapter_id,item.page,item.offset||0)">
        <span>{{chapterNames.get(item.chapter_id)}} · 第 {{item.page+1}} 页<small v-if="item.note">{{item.note}}</small></span>
        <small>{{item.offset?'图内 '+Math.round(item.offset*100)+'% · ':''}}{{date(item.created_at||item.last_read)}}</small><ChevronRight/>
      </button>
    </div>
    <div v-else class="cd-body cd-files">
      <p>来源 · {{source}}</p>
      <p v-if="!offline">已下载 {{downloaded}} / {{chapterList.length}} 话，未下载章节需联网阅读。</p>
      <p v-if="hasLinks">{{mixed?'部分章节':'本漫画'}}依赖原位置文件。如目录已移动，请点击「重新定位」。</p>
      <p>导入时间 · {{date(comic.created_at)}}</p>
      <p>累计阅读 · {{Math.floor((comic.seconds||0)/60)}} 分钟</p>
      <p v-for="path in comic.locations" :key="path" class="cd-path">{{path}}</p>
    </div>
  </section>
</template>
<style scoped>
.comic-detail {
  display:flex;flex-direction:column;gap:14px;min-height:0;height:100%;min-width:0;flex:1;overflow:auto;
  color:var(--ui-ink);font-size:calc(13px * var(--font-scale,1));padding:0 2px 6px;line-height:1.5;
}
.cd-heading,.cd-tools,.cd-tabs,.cd-tags,.cd-flags,.cd-search{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.cd-heading{justify-content:space-between}
.comic-detail button,.comic-detail select{
  display:inline-flex;align-items:center;justify-content:center;gap:6px;height:auto;min-height:34px;
  padding:6px 12px;border:1px solid var(--ui-line);border-radius:6px;color:var(--ui-ink);background:var(--ui-control);
  font:inherit;cursor:pointer;
}
.comic-detail button:hover:not(:disabled),.comic-detail button[aria-pressed=true]{background:var(--ui-hover);border-color:var(--ui-muted)}
.comic-detail button.primary,.comic-detail button.primary:hover:not(:disabled){color:var(--ui-on-accent);border-color:var(--ui-accent);background:var(--ui-accent)}
.comic-detail button:disabled{opacity:.5;cursor:default}
.comic-detail svg{width:16px;height:16px;flex:none}
.cd-hero{display:flex;gap:24px;align-items:flex-start}
.cd-cover{flex:0 0 clamp(110px,12vw,162px);aspect-ratio:2/3;display:grid;place-items:center;overflow:hidden;background:var(--ui-surface);border:1px solid var(--ui-line);border-radius:6px;box-shadow:0 3px 8px #0001}
.comic-detail button.cd-cover{padding:0;cursor:zoom-in}
.cd-cover-dialog{max-width:90vw;max-height:90vh;border:none;border-radius:8px;background:var(--ui-surface);padding:12px}
.cd-cover-dialog::backdrop{background:rgb(0 0 0 / .55)}
.cd-cover-dialog[open]{display:grid;gap:12px;justify-items:center}
.cd-cover-dialog img{max-width:80vw;max-height:72vh;object-fit:contain}
.cd-cover img{display:block;width:100%;height:100%;object-fit:cover}
.cd-cover span{display:grid;justify-items:center;gap:10px;text-align:center;padding:12px;overflow-wrap:anywhere}
.cd-info{min-width:0;flex:1;display:flex;flex-direction:column;gap:10px;align-items:stretch}
.cd-info h2{font-size:calc(22px * var(--font-scale,1));margin:0;overflow-wrap:anywhere;line-height:1.35}
.cd-meta,.cd-record small,.cd-files{color:var(--ui-muted)}
.cd-info p{max-height:5.1em;overflow:auto;margin:0;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7;user-select:text}
.cd-resume{font-size:12px}
.cd-tags span{padding:2px 7px;border-radius:4px;background:var(--ui-surface);font-size:12px}
.cd-tabs{border-bottom:1px solid var(--ui-line);gap:20px}
.cd-tabs button,.cd-tabs button[aria-pressed=true],.cd-tabs button:hover:not(:disabled){
  border:0;border-bottom:2px solid transparent;background:transparent;border-radius:0;padding:7px 0;color:var(--ui-muted)
}
.cd-tabs button[aria-pressed=true],.cd-tabs button:hover:not(:disabled){color:var(--ui-ink);border-color:currentColor}
.cd-tabs button[aria-pressed=true]{font-weight:600}
.cd-search{flex-direction:row;border:1px solid var(--ui-line);padding:0 8px;gap:5px;border-radius:6px;background:var(--ui-control);color:var(--ui-muted);flex-wrap:nowrap}
.cd-search input{background:transparent!important;padding:0!important;height:32px;width:clamp(115px,16vw,240px);border:0!important;box-shadow:none!important;outline:none!important}
.cd-chunks{display:flex;flex-wrap:wrap;gap:6px;padding:2px 0}
.cd-chunks button{min-height:28px;padding:3px 10px;font-size:12px}
.cd-end{margin-left:auto}
.cd-body{min-height:140px;flex:1;overflow:auto;padding:4px 6px 4px 0;overscroll-behavior:contain}
.cd-chapters{display:grid;gap:9px;grid-template-columns:repeat(auto-fill,minmax(165px,1fr));align-content:start;grid-auto-rows:44px}
.cd-chapters button{justify-content:space-between;min-width:0;text-align:left}
.cd-chapters button>span:first-child{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;min-width:0}
.cd-chapters button[aria-current=true]{border-color:var(--ui-accent);box-shadow:inset 3px 0 var(--ui-accent);font-weight:600}
.cd-flags{flex:none;gap:4px}
.cd-flags svg{width:13px;height:13px}
.comic-detail .cd-record{display:flex;width:100%;border:0;border-bottom:1px solid var(--ui-line);border-radius:0;padding:13px 6px;text-align:left;background:transparent;gap:12px}
.cd-record span{flex:1;min-width:0;overflow-wrap:anywhere;white-space:normal}
.cd-record small{display:block}
.cd-files p{margin:0 0 8px}
.cd-path{overflow-wrap:anywhere;user-select:text}
@media(max-width:760px){.cd-hero{gap:14px}.cd-cover{flex-basis:90px}.cd-tabs{gap:10px}.cd-end{margin-left:0}}
</style>
