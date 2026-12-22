<script setup lang="ts">
import {computed, nextTick, onMounted, ref, watch} from 'vue'
import {ArrowLeft, ArrowUpDown, BookOpen, Check, CheckSquare, ChevronLeft, ChevronRight, Crosshair, Download, FileImage, FolderSearch, Heart, Pencil, RefreshCw, Search, Square, X} from 'lucide-vue-next'
import {api} from '../api'
import AppSelect from './AppSelect.vue'
import ComicNetwork from './ComicNetwork.vue'

type Chapter={id:string;title:string;position:number;page_count:number;is_read:boolean;downloaded:boolean;is_new:boolean;source:string}
const props=defineProps<{comic:any;generation:string}>()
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
const statusOptions=computed(()=>(offline.value?['全部','未读','已读','有更新']:['全部','未读','已读','已下载','有更新']).map(label=>({value:label,label})))
const normalize=(text:string)=>text.toLowerCase().replace(/\s+/g,'')
const filtering=computed(()=>!!query.value.trim()||status.value!=='全部')
const visible=computed(()=>{
  const term=normalize(query.value)
  const chapters=chapterList.value.filter(c=>(!term||normalize(c.title).includes(term))
    &&(status.value==='全部'||(status.value==='已读'&&c.is_read)||(status.value==='未读'&&!c.is_read)
      ||(status.value==='已下载'&&c.downloaded)||(status.value==='有更新'&&c.is_new)))
  return descending.value?chapters.reverse():chapters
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
      if(reveal)entry.scrollIntoView({block:'nearest',inline:'nearest'})
    }else list.scrollTop=0
  })
}
function positionCurrent(reveal=false){
  const index=visible.value.findIndex(c=>c.id===current.value?.id)
  showChunk(index<0?0:Math.floor(index/CHUNK_SIZE),index>=0,reveal)
}
function clearFilters(){status.value='全部';query.value=''}
function locate(){
  if(filtering.value&&!visible.value.some(c=>c.id===current.value?.id))clearFilters()
  positionCurrent(true)
}
const throughDialog=ref<HTMLDialogElement>()
const throughRange=computed(()=>{
  if(selected.value.size!==1)return
  const last=chapterList.value.find(c=>selected.value.has(c.id))
  if(!last)return
  // 读到此处按原始顺序生效，倒序、分段和筛选都不能缩小后端实际修改的范围。
  const affected=chapterList.value.filter(c=>c.position<=last.position&&(!c.is_read||c.is_new))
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
function selectChapter(c:Chapter,e:MouseEvent){
  if(!selecting.value&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey){
    if(c.id===current.value?.id)emit('read')
    else emit('read',c.id,0,0)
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
  if(active.value!=='章节目录')return
  if(e.key==='Escape'){
    if(e.target instanceof HTMLInputElement&&query.value)query.value=''
    else if(selecting.value)cancelSelection()
    else if(filtering.value)clearFilters()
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
  if(!chapters.length||through&&chapters.length!==1)return
  void post('chapters/mark',{generation:props.generation,id:props.comic.id,chapters,read,through},through?'已将本话及之前章节标为已读':read?'已标为已读':'已标为未读')
}
function date(value:string){return value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'暂无'}
watch([query,status],()=>{
  clearSelection()
  if(filtering.value)showChunk(0)
  else positionCurrent()
})
watch([descending,()=>current.value?.id],()=>positionCurrent())
watch(()=>visible.value.length,n=>{
  if(chapterChunk.value*CHUNK_SIZE>=n)showChunk(Math.max(0,Math.ceil(n/CHUNK_SIZE)-1))
})
watch([()=>props.comic,()=>props.comic.updated_at,()=>props.comic.requires_relink],()=>{coverError.value=false})
watch(()=>props.comic.id,()=>{cancelSelection();clearFilters();changeTab('章节目录');positionCurrent()})
onMounted(positionCurrent)
</script>

<template>
  <section class="comic-detail" aria-label="漫画详情">
    <div class="cd-heading">
      <button @click="emit('back')"><ArrowLeft/>返回漫画空间</button>
      <div class="cd-tools">
        <button :aria-pressed="!!comic.favorite" :disabled="busy" @click="favorite"><Heart :fill="comic.favorite?'currentColor':'none'"/>{{comic.favorite?'已收藏':'收藏'}}</button>
        <button @click="emit('edit')"><Pencil/>编辑资料</button>
      </div>
    </div>
    <div class="cd-hero">
      <button v-if="!coverError&&!comic.requires_relink" class="cd-cover" aria-label="预览封面" title="放大封面" @click="previewCover=true;coverDialog?.showModal()">
        <img :src="coverUrl" :alt="comic.title+' 封面'" @error="coverError=true"/>
      </button>
      <div v-else class="cd-cover"><span><FileImage/><b>{{comic.title}}</b></span></div>
      <dialog ref="coverDialog" class="cd-cover-dialog" aria-label="漫画封面预览" @click.self="coverDialog?.close()" @close="previewCover=false">
        <img v-if="previewCover" :src="coverUrl" :alt="comic.title+' 封面'"/>
        <button @click="coverDialog?.close()">关闭预览</button>
      </dialog>
      <div class="cd-info">
        <h2 :title="comic.title">{{comic.title}}</h2>
        <div class="cd-meta"><span :title="comic.author">{{comic.author||'作者未知'}}</span> · {{source}}{{comic.completed==null?'':comic.completed?' · 已完结':' · 连载中'}} · 已读 {{countRead}} / {{chapterList.length}} 话
          <template v-if="!offline"> · {{chapterList.length&&downloaded===chapterList.length?'全部已下载':'离线 '+downloaded+' / '+chapterList.length+' 话'}}</template>
        </div>
        <div v-if="tags.length" class="cd-tags"><span v-for="(tag,i) in tags" :key="i" :title="tag">{{tag}}</span></div>
        <p v-if="comic.description">{{comic.description}}</p>
        <div v-if="latest" class="cd-resume">
          <span v-if="current" :title="current.title">上次读到 <b>{{current.title}}</b></span>
          <small v-if="current">第 {{(comic.progress?.page??0)+1}} 页</small>
          <span v-if="latest.id!==current?.id" :title="latest.title">最新 {{latest.title}}</span>
          <small>{{nextUnread?'还有 '+(chapterList.length-countRead)+' 话未读':comic.status==='reading'?'在看 · 各话均有已读标记':comic.completed===1||comic.completed==null&&offline?'已看完':'已追平'}}</small>
        </div>
        <strong v-if="comic.requires_relink" role="status">原位置需要重新确认，请重新定位漫画目录</strong>
        <div class="cd-tools">
          <button class="primary" :disabled="!chapterList.length" @click="emit('read')"><BookOpen/>{{current?'继续阅读':'开始阅读'}}</button>
          <button v-if="nextUnread&&countRead&&nextUnread.id!==current?.id" class="cd-next" :title="nextUnread.title" @click="emit('read',nextUnread.id,0,0)">下一未读话<ChevronRight/></button>
          <button v-if="current" @click="emit('read',chapterList[0].id,0,0)">从头阅读</button>
          <button v-if="offline" @click="emit('rescan')"><RefreshCw/>补充章节</button>
          <button v-if="hasLinks" @click="emit('relink')"><FolderSearch/>重新定位</button>
        </div>
        <ComicNetwork v-if="comic.source==='network'" tab="detail" :comic="comic" @refresh="emit('refresh')"/>
      </div>
    </div>
    <nav class="cd-tabs" aria-label="漫画详情标签">
      <button v-for="tab in tabs" :key="tab" :aria-label="tab" :aria-pressed="active===tab" @click="changeTab(tab)">
        {{tab}}<small v-if="tab==='书签'">{{comic.bookmarks?.length||0}}</small>
      </button>
    </nav>
    <template v-if="active==='章节目录'">
      <div class="cd-tools cd-filters">
        <label class="cd-search">
          <Search/><input v-model="query" aria-label="搜索章节" type="search" placeholder="搜索章名或话数"/>
          <button v-if="query" aria-label="清空章节搜索" title="清空章节搜索" @click="query=''"><X/></button>
        </label>
        <AppSelect v-model="status" label="筛选章节" :options="statusOptions"/>
        <button :title="descending?'切换为正序':'切换为倒序'" @click="descending=!descending"><ArrowUpDown/>{{descending?'倒序':'正序'}}</button>
        <button v-if="!offline&&downloaded" :aria-pressed="status==='已下载'" @click="status=status==='已下载'?'全部':'已下载'">仅看离线</button>
        <button v-if="current" :title="'定位到 '+current.title" @click="locate"><Crosshair/>定位本话</button>
        <button v-if="chapterList.length" class="cd-end" :aria-pressed="selecting" @click="selecting?cancelSelection():selecting=true">
          <component :is="selecting?X:CheckSquare"/>{{selecting?'取消选择':'批量选择'}}
        </button>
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
      <div ref="chaptersElement" class="cd-body cd-chapters">
        <button v-for="c in renderedChapters" :key="c.id" :class="{read:!!c.is_read}" :aria-current="current?.id===c.id"
          :aria-pressed="selecting?selected.has(c.id):undefined" :title="c.title" @click="selectChapter(c,$event)">
          <component v-if="selecting" :is="selected.has(c.id)?CheckSquare:Square" aria-hidden="true"/>
          <span class="cd-chapter-title">{{c.title}}</span>
          <span class="cd-flags">
            <small v-if="current?.id===c.id">第 {{(comic.progress?.page??0)+1}} 页</small>
            <small v-else-if="c.is_new">新</small>
            <small v-if="mixed">{{c.source==='local'?'引用':'入库'}}</small>
            <Download v-if="c.downloaded" aria-label="已下载"/>
            <Check v-if="!selecting&&c.is_read" aria-label="已读"/>
          </span>
        </button>
        <div v-if="!visible.length" class="cd-empty">{{chapterList.length?'没有符合条件的章节':'暂无可阅读的章节'}}</div>
      </div>
    </template>
    <div v-else-if="active==='书签'||active==='阅读记录'" class="cd-body">
      <div v-if="!(active==='书签'?comic.bookmarks:comic.history)?.length" class="cd-empty">还没有{{active}}</div>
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
.comic-detail{
  --gutter:clamp(18px,2.4vw,42px);
  --tint:color-mix(in srgb,var(--ui-accent) 8%,var(--ui-page));
  display:flex;flex-direction:column;gap:12px;min-height:0;height:100%;min-width:0;flex:1;overflow:auto;
  color:var(--ui-ink);font-size:calc(14px * var(--font-scale,1));padding:0 var(--gutter) 12px;line-height:1.5;
  container:detail / inline-size
}
.comic-detail>*{flex-shrink:0;min-width:0}
.cd-heading,.cd-tools,.cd-tabs,.cd-tags,.cd-flags,.cd-search,.cd-ranges{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.cd-heading{position:sticky;top:0;z-index:1;background:var(--ui-page);justify-content:space-between;border-bottom:1px solid var(--ui-line);padding:9px var(--gutter);margin:0 calc(-1 * var(--gutter)) 6px}
.comic-detail button{
  display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:34px;
  padding:5px 10px;border:1px solid transparent;border-radius:6px;color:var(--ui-ink);background:transparent;
  font:inherit;cursor:pointer
}
.comic-detail button:hover:not(:disabled){background:var(--ui-hover)}
.comic-detail button[aria-pressed=true]{background:var(--tint);color:var(--ui-accent)}
.comic-detail button.primary,.comic-detail button.primary:hover:not(:disabled){color:var(--ui-on-accent);background:var(--ui-accent);padding-inline:16px;font-weight:600}
.comic-detail button.primary:hover:not(:disabled){filter:brightness(1.14)}
.comic-detail button:disabled{opacity:.5;cursor:default}
.comic-detail svg{width:16px;height:16px;flex:none}
.cd-heading>button{margin-left:-10px}
.cd-heading .cd-tools{margin-right:-10px}
.cd-hero{display:flex;gap:clamp(18px,2vw,30px);align-items:flex-start}
.cd-cover{flex:0 0 clamp(104px,16vh,148px);min-width:0;aspect-ratio:2/3;display:grid;place-items:center;overflow:hidden;background:var(--ui-surface);border-radius:6px;box-shadow:0 3px 8px #0001}
.comic-detail button.cd-cover{padding:0;cursor:zoom-in;border:none}
.cd-cover-dialog{max-width:90vw;max-height:90vh;border:none;border-radius:8px;background:var(--ui-surface);padding:12px}
.cd-cover-dialog::backdrop{background:rgb(0 0 0 / .55)}
.cd-cover-dialog[open]{display:grid;gap:12px;justify-items:center}
.cd-cover-dialog img{max-width:80vw;max-height:72vh;object-fit:contain}
.cd-cover img{display:block;width:100%;height:100%;object-fit:cover}
.cd-cover span{display:grid;justify-items:center;gap:10px;text-align:center;padding:12px;overflow-wrap:anywhere;max-height:100%;overflow:hidden}
.cd-cover b{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;font-weight:500}
.cd-info{min-width:0;flex:1;display:flex;flex-direction:column;gap:7px}
.cd-info h2{font-size:1.6em;line-height:1.35;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.cd-meta,.cd-record small,.cd-files,.cd-resume{color:var(--ui-muted);font-size:.93em}
.cd-meta span{display:inline-block;max-width:40%;vertical-align:bottom;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cd-info p{max-height:3.4em;overflow:auto;margin:0;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7;user-select:text}
.cd-resume{display:flex;align-items:baseline;gap:10px}
.cd-resume b{color:var(--ui-ink);font-weight:600}
.cd-resume small{font-size:inherit;flex:none}
.cd-tags{max-height:3.7em;overflow:auto;gap:5px}
.cd-tags span,.cd-resume span{max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cd-tags span{padding:2px 7px;border-radius:4px;background:var(--ui-surface);font-size:.86em}
.cd-info>.cd-tools{margin-top:4px}
.cd-info>.cd-tools .cd-next{border-color:var(--ui-line)}
.cd-tabs{border-bottom:1px solid var(--ui-line);gap:24px}
.cd-tabs button,.cd-tabs button[aria-pressed=true],.cd-tabs button:hover:not(:disabled){
  border:0;border-bottom:3px solid transparent;background:transparent;border-radius:0!important;padding:9px 2px;color:var(--ui-muted)
}
.cd-tabs button[aria-pressed=true],.cd-tabs button:hover:not(:disabled){color:var(--ui-ink);border-color:var(--ui-accent)}
.cd-tabs button[aria-pressed=true]{font-weight:600}
.cd-tools{gap:5px}
.cd-filters>.app-select{width:auto;min-width:94px}
.cd-filters>.app-select :deep(.app-select-trigger){min-height:34px;height:34px;font-size:inherit}
.cd-search{position:relative;flex-direction:row;border:1px solid var(--ui-line);padding:0 8px;gap:5px;border-radius:6px;background:var(--ui-control);color:var(--ui-muted);flex-wrap:nowrap}
.cd-search:focus-within{border-color:var(--ui-focus)}
.cd-search input{background:transparent!important;padding:0 23px 0 0!important;height:32px;width:clamp(138px,17vw,246px);border:0!important;box-shadow:none!important;outline:none!important;font-size:inherit}
.cd-search input::-webkit-search-cancel-button{display:none}
.cd-search button{position:absolute;right:3px;min-height:26px;padding:4px}
.cd-end{margin-left:auto}
.cd-batch{padding:4px 10px;border-radius:6px;background:var(--cm-tint)}
.cd-confirm{width:min(408px,90vw);border:1px solid var(--ui-line);border-radius:10px;background:var(--ui-page);color:var(--ui-ink);padding:22px}
.cd-confirm::backdrop{background:rgb(0 0 0 / .34)}
.cd-confirm p{overflow-wrap:anywhere;margin-top:10px;color:var(--ui-muted)}
.cd-confirm p strong{color:var(--ui-ink)}
.cd-confirm .cd-tools{justify-content:flex-end;margin-top:18px}
.cd-batch>strong{font-variant-numeric:tabular-nums;margin-right:8px}
.cd-ranges{flex-wrap:nowrap;font-size:.93em;color:var(--ui-muted)}
.cd-pager{display:flex;align-items:center;gap:4px}
.cd-pager .app-select{width:auto;min-width:124px;font-variant-numeric:tabular-nums}
.cd-pager :deep(.app-select-trigger){min-height:30px;height:30px}
.cd-ranges .cd-pager button{padding:4px}
.cd-chunks{display:flex;gap:6px;overflow:auto;min-width:0;scrollbar-width:thin}
.cd-ranges button{min-height:28px;padding:3px 10px;font-variant-numeric:tabular-nums;flex:none}
.cd-ranges button:focus-visible,.cd-body button:focus-visible{outline-offset:-2px}
.cd-ranges button[aria-pressed=true]{font-weight:600}
.cd-ranges>button{color:var(--ui-accent)}
.cd-ranges>span{flex:none}
.cd-body{min-height:142px;flex:1;overflow:auto;padding:2px 6px 4px 0;overscroll-behavior-x:contain}
.cd-chapters{display:grid;gap:8px 12px;grid-template-columns:repeat(auto-fill,minmax(min(100%,13em),1fr));align-content:start;grid-auto-rows:42px}
.cd-chapters button{gap:6px;min-width:0;text-align:left;background:var(--cm-tint)}
.cd-chapter-title{flex:1;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;min-width:0}
.cd-chapters .read{color:var(--ui-muted);background:transparent}
.cd-chapters button[aria-current=true]{color:var(--ui-accent);background:var(--tint);font-weight:600}
.cd-chapters button[aria-pressed=true]{border-color:currentColor}
.cd-flags{flex:none;gap:4px}
.cd-flags small{color:inherit;font-size:.86em;font-variant-numeric:tabular-nums}
.cd-flags svg{width:13px;height:13px}
.cd-empty{grid-column:1/-1;color:var(--ui-muted);padding:24px 0;text-align:center}
@container detail (max-width:760px){
  .cd-info{gap:5px}
  .cd-info h2{font-size:1.38em}
  .cd-tools{gap:4px}
  .cd-tools button{padding-inline:7px}
  .cd-chapters{gap:6px}
  .cd-resume{gap:7px}
  .cd-tabs{gap:18px}
}
@media(max-height:660px){
  .comic-detail{gap:8px;padding-bottom:6px}
  .cd-heading{margin-bottom:0;padding-block:5px}
  .cd-info{gap:4px}
  .cd-tabs button{padding-block:6px}
  .cd-chapters{grid-auto-rows:38px}
}
.comic-detail .cd-record{display:flex;width:100%;border:0;border-bottom:1px solid var(--ui-line);border-radius:0;padding:13px 6px;text-align:left;background:transparent;gap:12px}
.cd-record span{flex:1;min-width:0;overflow-wrap:anywhere;white-space:normal}
.cd-record small{display:block}
.cd-files p{margin:0 0 8px}
.cd-path{overflow-wrap:anywhere;user-select:text}
@media(max-width:760px){.cd-hero{gap:14px}.cd-cover{flex-basis:90px}.cd-tabs{gap:10px}.cd-end{margin-left:0}}
</style>
