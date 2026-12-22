<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {BookOpen,Check,Download,RefreshCw,X} from 'lucide-vue-next'
import {api} from '../api'
import type {ChapterContent} from '../book_types'
import {friendlyError,locatePassage,novelPath,passage,type NetworkDetail,type NovelResult} from '../online'
import {normalize} from '../book_shelf'
const props=defineProps<{generation:string;target:NovelResult|string;from?:string}>()
const emit=defineEmits<{close:[];changed:[addedId?:string];read:[id:string,page?:number,offset?:number,chapterId?:string];switch:[book:NetworkDetail];downloads:[]}>()
const box=ref<HTMLDialogElement>(),book=ref<NetworkDetail>(),busy=ref(false),error=ref(''),message=ref('')
const query=ref(''),selected=ref<string[]>([]),selection=ref(false),queued=ref(false)
const filtered=computed(()=>book.value?.chapters.filter(c=>!c.missing&&normalize(c.title).includes(normalize(query.value)))||[])
const historical=computed(()=>book.value?.chapters.filter(c=>c.missing&&normalize(c.title).includes(normalize(query.value)))||[])
const originalBook=ref<NetworkDetail>(),choice=ref<'position'|'manual'>(),choicePanel=ref<HTMLElement>()
const candidateIds=ref<string[]>([])
function positionLabel(b:NetworkDetail){
  return b.source_name+' · '+b.current_title+' · '+(b.state.offset?'章内第 '+(b.state.offset+1)+' 字':b.state.scroll?'章内 '+Math.round(b.state.scroll*100)+'%':'章首')
}
function clearChoice(){
  originalBook.value=choice.value=undefined
  candidateIds.value=[];message.value=''
}
function showChoice(kind:'position'|'manual',original:NetworkDetail,reason='',ids:string[]=[]){
  originalBook.value=original;choice.value=kind;candidateIds.value=ids
  message.value=reason;query.value=''
  void nextTick(()=>choicePanel.value?.focus())
}
function candidateLabel(index:number){
  const previous=book.value?.chapters[index-1]
  return '目录第 '+(index+1)+' 项'+(previous?'，前一章 '+previous.title:'，首章')
}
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
async function read(index?:number,position?:'original'|'target'){
  const requested=index===undefined?undefined:book.value?.chapters[index]
  let current=await add()
  if(props.from&&current.id!==props.from){
    current=await api<NetworkDetail>(path())
    book.value=current
  }
  if(current.removed){error.value='此书已在回收站，请先恢复。';return}
  if(index!==undefined){
    const target=current.chapters.find(c=>c.id===requested?.id)
    if(!target||target.missing&&(!requested?.missing||!target.downloaded)){
      clearChoice();message.value='目录已经变化，请重新选择章节。';return
    }
    emit('read',current.id,target.index+1,0,target.id);return
  }
  if(!props.from||props.from===current.id||position==='target'){emit('read',current.id);return}
  const original=originalBook.value||await api<NetworkDetail>(novelPath(props.from))
  if(!position&&current.state.updated_at){
    if(normalize(original.current_title)===normalize(current.current_title)&&original.state.offset===current.state.offset&&
       original.state.scroll===current.state.scroll&&!current.current_missing&&
       (!original.state.offset||original.state.anchor&&current.state.anchor&&
        original.state.anchor.before===current.state.anchor.before&&original.state.anchor.after===current.state.anchor.after)){
      emit('read',current.id);return
    }
    showChoice('position',original);return
  }
  const previous=original.chapters[original.state.chapter]
  const title=normalize(previous?.title||'')
  const matches=current.chapters.filter(c=>!c.missing&&normalize(c.title)===title)
  if(!original.author||normalize(original.author)!==normalize(current.author)||normalize(original.title)!==normalize(current.title)||
     !title||matches.length!==1||original.chapters.filter(c=>!c.missing&&normalize(c.title)===title).length!==1){
    const reason=matches.length>1?'新来源有 '+matches.length+' 个同名章节，请按目录位置选择。':
      !matches.length?'新来源没有同名章节，请从完整目录选择。':'无法唯一核对原书和目标章节，请从目录选择。'
    showChoice('manual',original,reason,matches.map(c=>c.id!));return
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
      showChoice('manual',original,'找到了同名章节，无法确认正文位置。请点击目录从章首开始，原书进度不变。',[next.id!])
      query.value=next.title
      return
    }
  }
  emit('read',current.id,next.index+1,offset,next.id)
}
async function update(kind:'check'|'follow'|'restore'){
  const current=book.value!
  clearChoice()
  if(kind==='check'){
    const result=await post('/online-books/updates/check',{book_id:current.id})
    message.value='更新检查完成，新增 '+result.added+' 章。'+result.errors.join(' · ')
  }else if(kind==='follow')await post(path()+'/follow',{enabled:!current.follow})
  else await post(path()+'/visibility',{enabled:true})
  book.value=await api(path());emit('changed',kind==='restore'?current.id:undefined)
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
              <small v-if="book.id">上次位置 · {{book.current_title}}{{book.current_missing?'（原站已移除）':''}}　已下载 {{book.downloaded}} 章{{book.damaged?'，另有 '+book.damaged+' 章待修复':''}}</small>
            </div>
          </div>
          <template v-if="book.removed">
            <p>这本书已在回收站中。</p><button @click="run(()=>update('restore'))" :disabled="busy">恢复到书架</button>
          </template>
          <template v-else>
            <div class="online-actions">
              <button v-if="!choice" class="primary" :disabled="busy" @click="run(()=>read())"><BookOpen/>{{from?'换源续读':book.id?'继续阅读':'加入并阅读'}}</button>
              <button v-if="!book.id" :disabled="busy" @click="run(async()=>{await add()})">加入书架</button>
              <template v-else>
                <button :disabled="busy||!book.source_enabled" @click="run(()=>update('follow'))">{{book.follow?'取消追更':'加入追更'}}</button>
                <button :disabled="busy||!book.source_enabled" @click="run(()=>update('check'))"><RefreshCw/>检查更新</button>
                <button :disabled="busy" @click="emit('switch',book)">查看其他来源</button>
                <button v-if="canDownload" :disabled="busy" @click="selection=!selection"><Download/>{{selection?'收起下载':'离线下载'}}</button>
              </template>
            </div>
            <small v-if="book.id&&!canDownload">{{!book.source_enabled?'来源已停用，已下载的章节仍可阅读。':book.source_builtin?'此内置书源仅支持在线阅读。':'该来源尚未开启离线授权，可在书源管理中核对。'}}</small>
            <div class="online-actions" v-if="selection&&canDownload">
              <button :disabled="busy||book.current_missing" @click="run(()=>queue('current'))">当前章</button>
              <button :disabled="busy||!selected.length" @click="run(()=>queue('selected'))">下载所选 {{selected.length}} 章</button>
              <button :disabled="busy" title="包括在原进度之前补发的新章节" @click="run(()=>queue('unread'))">未读章节（含前插新章）</button>
              <button :disabled="busy" @click="run(()=>queue('all'))">整本下载</button>
              <button class="online-link" @click="emit('downloads')">下载管理</button>
            </div>
            <div v-if="choice&&originalBook" ref="choicePanel" tabindex="-1" class="online-message" aria-label="核对换源位置">
              <strong>{{choice==='position'?'请选择续读位置':'请从目录手选章节'}}</strong>
              <p>原书 · {{positionLabel(originalBook)}}</p>
              <p v-if="choice==='position'">目标书 · {{positionLabel(book)}}</p>
              <p v-else>{{message}} 原书进度和笔记已保留。</p>
              <div class="online-actions">
                <template v-if="choice==='position'">
                  <button class="primary" :disabled="busy" @click="run(()=>read(undefined,'original'))">沿用原书位置</button>
                  <button :disabled="busy" @click="run(()=>read(undefined,'target'))">从目标书上次位置继续</button>
                </template>
                <button :disabled="busy" @click="clearChoice">取消选择</button>
              </div>
            </div>
            <p class="online-message" v-if="!choice&&(message||book.downloading)" role="status">
              {{message||'正在下载章节…'}}
              <button v-if="!selection&&(book.downloading||queued)" class="online-link" @click="emit('downloads')">下载管理</button>
            </p>
            <div class="online-head"><h3>章节目录</h3><small>{{filtered.length}} 章</small><input type="search" placeholder="查找章节" aria-label="查找章节" v-model="query"></div>
            <div class="novel-toc">
              <div v-for="ch in filtered" :key="ch.id">
                <input v-if="selection" type="checkbox" :value="ch.id" :disabled="ch.downloaded||ch.missing" :aria-label="'选择 '+ch.title" v-model="selected">
                <button :class="{here:book.state?.chapter===ch.index}" :disabled="busy||!!book.id&&!book.source_enabled&&!ch.downloaded" @click="run(()=>read(ch.index))">
                  <span>{{ch.title}}<span v-if="candidateIds.includes(ch.id!)" class="candidate">{{candidateLabel(ch.index)}}</span></span><small v-if="ch.damaged">待修复</small><small v-else-if="ch.downloaded"><Check/> 已下载</small> <small v-else-if="ch.fresh">新</small>
                </button>
              </div>
            </div>
            <section v-if="historical.length" class="novel-history">
              <h3>历史章节 · {{historical.length}} 章</h3>
              <p>原站已移除，不计入当前目录或全书进度。已有书签和笔记仍可查看。</p>
              <div v-for="ch in historical" :key="ch.id">
                <button :disabled="busy||!ch.downloaded" @click="run(()=>read(ch.index))">{{ch.title}} · {{ch.downloaded?'阅读离线正文':ch.damaged?'缓存损坏，可从备份恢复':'无离线正文'}}</button>
                <p v-for="m in book.bookmarks.filter(m=>m.chapter===ch.index)" :key="m.id">书签 · {{m.title}} {{m.quote}}</p>
                <p v-for="m in book.annotations.filter(m=>m.chapter===ch.index)" :key="m.id">摘录 · {{m.quote}} {{m.body}}</p>
              </div>
            </section>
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
.novel-history{max-height:185px;overflow:auto;flex:none}
.novel-history p,.candidate{display:block;font-size:13px;line-height:1.65;color:var(--ui-muted);white-space:normal;overflow-wrap:anywhere}
.novel-toc button:has(.candidate){white-space:normal;height:auto}
.novel-toc .here{color:var(--ui-accent);font-weight:600}
</style>
