<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {BookOpen,Check,Download,RefreshCw,X} from 'lucide-vue-next'
import {api} from '../api'
import type {ChapterContent} from '../book_types'
import {friendlyError,locatePassage,novelPath,passage,type NetworkDetail,type NovelResult} from '../online'
import {normalize} from '../book_shelf'
const props=defineProps<{generation:string;target:NovelResult|string;from?:string}>()
const emit=defineEmits<{close:[];changed:[addedId?:string];read:[id:string,page?:number,offset?:number,chapterId?:string];switch:[book:NetworkDetail];downloads:[]}>()
const box=ref<HTMLDialogElement>(),book=ref<NetworkDetail>(),busy=ref(false),error=ref(''),message=ref('')
const query=ref(''),selected=ref<string[]>([]),selection=ref(false),queued=ref(false)
const filtered=computed(()=>book.value?.chapters.filter(c=>normalize(c.title).includes(normalize(query.value)))||[])
const canDownload=computed(()=>book.value?.source_enabled&&book.value.allow_download)
const post=(url:string,data:object={})=>api(url,{generation:props.generation,...data})
const target=typeof props.target==='string'?props.target:props.target.book_id
const item=typeof props.target==='string'?undefined:props.target
const path=()=>novelPath(book.value!.id)
let timer=0,closed=false
function followQueue(current?:NetworkDetail){
  window.clearTimeout(timer)
  if(closed||!current?.downloading)return
  timer=window.setTimeout(async()=>{
    if(busy.value){followQueue(current);return}
    try{
      const fresh=await api<NetworkDetail>(novelPath(current.id))
      if(closed||book.value!==current)return
      if(busy.value){followQueue(current);return}
      book.value=fresh
      if(fresh.downloaded!==current.downloaded){
        const done=new Set(fresh.chapters.filter(ch=>ch.downloaded).map(ch=>ch.id))
        selected.value=selected.value.filter(id=>!done.has(id))
      }
      if(!fresh.downloading){
        if(queued.value)message.value='本书已下载 '+fresh.downloaded+' 章。'
        emit('changed')
      }
    }catch(e){
      if(!closed&&book.value===current&&!busy.value)error.value='进度刷新失败，请在下载管理中查看。'+friendlyError(e)
    }
  },2500)
}
watch(book,followQueue)
onBeforeUnmount(()=>{closed=true;window.clearTimeout(timer)})
async function load(){
  book.value=target?await api<NetworkDetail>(novelPath(target)):await post('/novel-sources/detail',{source:item!.source,item})
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;queued.value=false;error.value=message.value=''
  try{await action()}catch(e){error.value=friendlyError(e)}finally{busy.value=false}
}
async function add(){
  if(!book.value?.id){
    book.value=await post('/online-books/add',{source:item!.source,item})
    message.value='已加入我的书架。';emit('changed',book.value!.id)
  }
  return book.value!
}
async function read(index?:number){
  const requested=index===undefined?undefined:book.value?.chapters[index]?.id
  const current=await add()
  if(current.removed){error.value='此书已在回收站，请先恢复。';return}
  if(index!==undefined){
    const target=current.chapters.find(c=>c.id===requested)
    if(!target){message.value='目录已经变化，请重新选择章节。';return}
    emit('read',current.id,target.index+1,0,target.id);return
  }
  if(!props.from||props.from===current.id||current.state.updated_at){emit('read',current.id);return}
  const original=await api<NetworkDetail>(novelPath(props.from))
  const previous=original.chapters[original.state.chapter]
  const title=normalize(previous?.title||'')
  const matches=current.chapters.filter(c=>normalize(c.title)===title)
  if(!original.author||normalize(original.author)!==normalize(current.author)||normalize(original.title)!==normalize(current.title)||
     !title||matches.length!==1||original.chapters.filter(c=>normalize(c.title)===title).length!==1){
    message.value='未找到唯一匹配的书名、作者和章节。请从下方目录选择，原书进度和笔记已保留。';return
  }
  const next=matches[0]
  let offset=0
  if(original.state.offset>0){
    try{
      const anchor=original.state.anchor||passage((await api<ChapterContent>(
        novelPath(original.id)+'/chapters/'+previous.index+'?chapter_id='+previous.id)).text,original.state.offset)
      if(!anchor)throw Error()
      const after=await api<ChapterContent>(path()+'/chapters/'+next.index+'?chapter_id='+next.id)
      const match=locatePassage(after.text,anchor)
      if(match===undefined)throw Error()
      offset=match
    }catch{
      query.value=next.title
      message.value='找到了同名章节，无法确认正文位置。请点击目录从章首开始，原书进度不变。'
      return
    }
  }
  emit('read',current.id,next.index+1,offset,next.id)
}
async function update(kind:'check'|'follow'|'restore'){
  const current=book.value!
  if(kind==='check'){
    const result=await post('/online-books/updates/check',{book_id:current.id})
    message.value=result.errors.join(' · ')||'更新检查完成，新增 '+result.added+' 章。'
  }else if(kind==='follow')await post(path()+'/follow',{enabled:!current.follow})
  else await post(path()+'/visibility',{enabled:true})
  book.value=await api(path());emit('changed')
}
async function queue(scope:string){
  const result=await post('/online-books/downloads/queue',{book_id:book.value!.id,scope,ids:selected.value})
  queued.value=result.queued>0
  message.value=result.queued?'已加入下载队列，共 '+result.queued+' 章。':'没有需要下载的新章节。'
  selected.value=[];selection.value=false
  const current=await api<NetworkDetail>(path())
  book.value=current
  if(queued.value&&!current.downloading)message.value='本书已下载 '+current.downloaded+' 章。'
  emit('changed')
}
onMounted(()=>{box.value?.showModal();void run(load)})
</script>
<template>
  <dialog class="ui new-work online-dialog novel-detail" ref="box" @cancel.prevent="!busy&&emit('close')" @click.self="!busy&&emit('close')">
    <section class="sheet">
      <header class="sheet-top"><h2>{{book?.title||item?.title||'网络小说'}}</h2>
        <button class="icon" aria-label="关闭书籍详情" :disabled="busy" @click="emit('close')"><X/></button>
      </header>
      <div class="sheet-body">
        <p v-if="busy&&!book" role="status">正在读取作品与目录…</p>
        <p v-if="error" role="alert" class="online-warning">{{error}}</p>
        <template v-if="book">
          <div class="novel-about">
            <img v-if="book.id&&book.cover_url" :src="book.cover_url" alt="" @error="($event.target as HTMLImageElement).hidden=true">
            <div><p>{{book.author&&book.author!==book.source_name?book.author+' · ':''}}{{book.source_name}} · {{book.chapter_count}} 章</p>
              <p v-if="book.description">{{book.description}}</p>
              <small v-if="book.id">上次位置 · {{book.current_title}}　已下载 {{book.downloaded}} 章</small>
            </div>
          </div>
          <template v-if="book.removed">
            <p>这本书已在回收站中。</p><button @click="run(()=>update('restore'))" :disabled="busy">恢复到书架</button>
          </template>
          <template v-else>
            <div class="online-actions">
              <button class="primary" :disabled="busy" @click="run(()=>read())"><BookOpen/>{{from?'换源续读':book.id?'继续阅读':'加入并阅读'}}</button>
              <button v-if="!book.id" :disabled="busy" @click="run(async()=>{await add()})">加入书架</button>
              <template v-else>
                <button :disabled="busy||!book.source_enabled" @click="run(()=>update('follow'))">{{book.follow?'取消追更':'加入追更'}}</button>
                <button :disabled="busy||!book.source_enabled" @click="run(()=>update('check'))"><RefreshCw/>检查更新</button>
                <button :disabled="busy" @click="emit('switch',book)">查看其他来源</button>
                <button v-if="canDownload" :disabled="busy" @click="selection=!selection"><Download/>{{selection?'收起下载':'离线下载'}}</button>
              </template>
            </div>
            <small v-if="book.id&&!canDownload">{{book.source_enabled?'该来源尚未开启离线授权，可在书源管理中核对。':'来源已停用，已下载的章节仍可阅读。'}}</small>
            <div class="online-actions" v-if="selection&&canDownload">
              <button :disabled="busy" @click="run(()=>queue('current'))">当前章</button>
              <button :disabled="busy||!selected.length" @click="run(()=>queue('selected'))">下载所选 {{selected.length}} 章</button>
              <button :disabled="busy" @click="run(()=>queue('unread'))">未读章节</button>
              <button :disabled="busy" @click="run(()=>queue('all'))">整本下载</button>
              <button class="online-link" @click="emit('downloads')">下载管理</button>
            </div>
            <p class="online-message" v-if="message||book.downloading" role="status">
              {{message||'正在下载章节…'}}
              <button v-if="!selection&&(book.downloading||queued)" class="online-link" @click="emit('downloads')">下载管理</button>
            </p>
            <div class="online-head"><h3>章节目录</h3><small>{{filtered.length}} 章</small><input type="search" placeholder="查找章节" aria-label="查找章节" v-model="query"></div>
            <div class="novel-toc">
              <div v-for="ch in filtered" :key="ch.id">
                <input v-if="selection" type="checkbox" :value="ch.id" :disabled="ch.downloaded||ch.missing" :aria-label="'选择 '+ch.title" v-model="selected">
                <button :class="{here:book.state?.chapter===ch.index}" :disabled="busy||!!book.id&&!book.source_enabled&&!ch.downloaded" @click="run(()=>read(ch.index))">
                  <span>{{ch.title}}</span><small v-if="ch.downloaded"><Check/> 已下载</small><small v-else-if="ch.missing">原站已移除</small><small v-else-if="ch.fresh">新</small>
                </button>
              </div>
            </div>
          </template>
        </template>
      </div>
    </section>
  </dialog>
</template>
<style scoped>
.ui.novel-detail,.novel-detail .sheet{width:min(790px,calc(100vw - 56px))}
.novel-detail .sheet-body{gap:14px;max-height:78vh}
.novel-detail .sheet-top h2{max-width:calc(100% - 50px);overflow-wrap:anywhere}
.novel-about{display:flex;align-items:start;gap:18px}
.novel-about img{width:76px;max-height:115px;object-fit:contain}
.novel-about p{line-height:1.7;max-height:104px;overflow:auto;overflow-wrap:anywhere;margin-bottom:6px}
.novel-detail .online-head{margin:0}
.novel-detail .online-head input{width:min(190px,48%)}
.novel-toc{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:20px;overflow:auto;min-height:120px}
.novel-toc>div{display:flex;align-items:center;gap:6px;border-bottom:1px solid var(--ui-line)}
.novel-toc button{border:none;justify-content:space-between;padding:10px 4px;text-align:left;flex:1}
.novel-toc button span{overflow:hidden;text-overflow:ellipsis}
.novel-toc small{white-space:nowrap;display:flex;align-items:center}
.novel-toc .here{color:var(--ui-accent);font-weight:600}
</style>
