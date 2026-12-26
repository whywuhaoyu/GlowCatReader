<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {BookOpen,Check,ChevronDown,Download,RefreshCw,Search,X} from 'lucide-vue-next'
import {api} from '../api'
import type {ChapterContent} from '../book_types'
import {dateLabel,friendlyError,locatePassage,novelPath,passage,type NetworkDetail,type NovelResult,type Source} from '../online'
import {bookProgressText,normalize} from '../book_shelf'
import Cover from './Cover.vue'
import type {Hit} from '../discovery'
import NovelAlternatives from './NovelAlternatives.vue'
import NovelTrial from './NovelTrial.vue'
const props=defineProps<{generation:string;variants:Hit[];target:NovelResult|string;from?:string;sourceNames?:ReadonlyMap<string,string>;previewSource?:Source;markLater:(book:NetworkDetail)=>boolean}>()
const emit=defineEmits<{close:[];choose:[row:Hit];changed:[addedId?:string];read:[id:string,page?:number,offset?:number,chapterId?:string];switch:[book:NetworkDetail];downloads:[]}>()
const box=ref<HTMLDialogElement>(),book=ref<NetworkDetail>(),busy=ref(false),error=ref(''),message=ref('')
const query=ref(''),selected=ref<string[]>([]),selection=ref(false),queued=ref(false)
const toc=ref<HTMLElement>(),errorPanel=ref<HTMLElement>(),chapterSearch=ref<HTMLInputElement>()
const term=computed(()=>normalize(query.value))
const matched=computed(()=>book.value?.chapters.filter(c=>!term.value||normalize(c.title).includes(term.value))||[])
const filtered=computed(()=>matched.value.filter(c=>!c.missing))
const historical=computed(()=>matched.value.filter(c=>c.missing))
const currentChapter=computed(()=>book.value?.state?book.value.chapters[book.value.state.chapter]:undefined)
// 目录完整序号在过滤后也保持不变，重名章节不能仅凭标题选取。
const repeated=computed(()=>{
  const seen=new Set<string>(),duplicates=new Set<string>()
  for(const ch of book.value?.chapters||[]){
    if(ch.missing)continue
    const title=normalize(ch.title)
    if(seen.has(title))duplicates.add(title)
    seen.add(title)
  }
  return duplicates
})
const firstFresh=computed(()=>book.value?.chapters.find(c=>!c.missing&&c.fresh))
const canResume=computed(()=>!book.value?.id||currentChapter.value?.downloaded||
  book.value.source_enabled&&!book.value.current_missing)
async function locate(index:number){
  query.value=''
  await nextTick()
  const row=toc.value?.querySelector<HTMLElement>('[data-ordinal="'+index+'"]')
  row?.scrollIntoView({block:'nearest'})
  const button=row?.querySelector<HTMLButtonElement>('button:enabled')
  ;(button||row)?.focus({preventScroll:true})
}
function findChapter(event:KeyboardEvent){
  if(!chapterSearch.value||event.isComposing||event.altKey||event.shiftKey||!(event.ctrlKey||event.metaKey)||event.key.toLowerCase()!=='f')return
  event.preventDefault()
  chapterSearch.value.focus()
  chapterSearch.value.select()
}
watch(term,()=>{if(toc.value)toc.value.scrollTop=0})
watch(error,value=>{if(value)void nextTick(()=>errorPanel.value?.scrollIntoView({block:'nearest'}))})
const originalBook=ref<NetworkDetail>(),choice=ref<'position'|'manual'>(),choicePanel=ref<HTMLElement>()
const candidateIds=ref<string[]>([])
const sourceLabel=(b:NetworkDetail)=>props.sourceNames?.get(b.source_id)||b.source_name
function positionLabel(b:NetworkDetail){
  const sameTitle=b.chapters.filter(c=>!c.missing&&normalize(c.title)===normalize(b.current_title||''))
  const order=sameTitle.length>1?'（目录第 '+(b.state.chapter+1)+' 项）':''
  return sourceLabel(b)+' · '+b.current_title+order+' · '+(b.state.offset?'章内第 '+(b.state.offset+1)+' 字':b.state.scroll?'章内 '+Math.round(b.state.scroll*100)+'%':'章首')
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
const accessLabel=computed(()=>{
  const b=book.value
  if(!b?.id){
    const offline=props.previewSource?.allow_download
    return offline===undefined?'离线权限待核对':offline?'此书源支持离线':'此书源仅在线'
  }
  if(!b.source_enabled)return '来源已停用'
  return canDownload.value?'支持离线下载':b.downloaded?'暂不能新增下载':'仅在线阅读'
})
const post=(url:string,data:object={})=>api(url,{generation:props.generation,...data})
const trial=ref<number>()
async function transfer(id:string,offset:number,text:string){
  const saved=await add()
  const found=saved.chapters.find(c=>!c.missing&&c.id===id)
  if(!found||saved.removed){
    trial.value=undefined
    error.value='入架时目录已变化，请在目录中手动选择章节。'
    return
  }
  if(saved.state?.updated_at){
    trial.value=undefined;message.value='已有进度已保留，点击继续阅读可回到原来的位置。'
    return
  }
  if(offset>0){
    const current=await api<ChapterContent>(novelPath(saved.id)+'/chapters/'+found.index+'?chapter_id='+id)
    if(current.text!==text){
      const anchor=passage(text,offset)
      const aligned=anchor&&locatePassage(current.text,anchor,offset)
      if(aligned===undefined){
        trial.value=undefined;message.value='已加入书架。试读内容有变动，未覆盖进度，请从目录手选。'
        return
      }
      offset=aligned
    }
  }
  trial.value=undefined
  emit('read',saved.id,found.index+1,offset,id)
}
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
      if(!fresh.downloading){
        if(queued.value)message.value='本书已下载 '+fresh.downloaded+' 章。'
        emit('changed')
      }
    }catch(e){
      if(!closed&&book.value===current&&!busy.value)error.value='进度刷新失败，请在下载管理中查看。'+friendlyError(e)
    }
  },2500)
}
watch(book,fresh=>{
  followQueue(fresh)
  if(!fresh?.source_enabled||!fresh.allow_download){
    selection.value=false;selected.value=[]
  }else if(selected.value.length){
    const eligible=new Set(fresh.chapters.filter(ch=>!ch.downloaded&&!ch.missing).map(ch=>ch.id))
    selected.value=selected.value.filter(id=>eligible.has(id))
  }
})
onBeforeUnmount(()=>{closed=true;window.clearTimeout(timer);box.value?.close()})
async function load(){
  const key=book.value?.id||target
  book.value=key?await api<NetworkDetail>(novelPath(key)):await post('/novel-sources/detail',{source:item!.source,item})
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;laterFailed.value=false;queued.value=false;error.value=message.value=''
  try{await action()}catch(e){error.value=friendlyError(e)}finally{busy.value=false}
}
async function add(){
  if(!book.value?.id){
    book.value=await post('/online-books/add',{source:item!.source,item})
    message.value='已加入我的书架。';emit('changed',book.value!.id)
  }
  return book.value!
}
const laterFailed=ref(false)
async function keep(later=false){
  const saved=await add()
  trial.value=undefined
  if(saved.removed){message.value='这本书已在回收站，请先恢复。';return}
  if(later){
    laterFailed.value=!props.markLater(saved)
    if(laterFailed.value){
      message.value=''
      error.value='已入架，待读标记保存失败。请检查本机存储。'
    }else message.value='已加入稍后读，可在书架的待读里找到。'
  }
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
     previous?.missing||!title||matches.length!==1||original.chapters.filter(c=>!c.missing&&normalize(c.title)===title).length!==1){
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
  }else if(kind==='follow'){
    const enabled=!current.follow
    await post(path()+'/follow',{enabled})
    book.value={...current,follow:enabled}
    message.value=enabled?'已加入追更，可在「我的追更」检查新章节。':'已取消追更。'
  }else{
    await post(path()+'/visibility',{enabled:true})
    book.value={...current,removed:false,removed_at:null,follow:false}
    message.value='已恢复到书架。'
  }
  emit('changed',kind==='restore'?current.id:undefined)
  // 写入已成功。详情读取失败时保留新状态，重试按钮只重读本书。
  try{book.value=await api(path())}
  catch(e){error.value='操作已完成，详情刷新失败。'+friendlyError(e)}
}
async function queue(scope:string){
  const result=await post('/online-books/downloads/queue',{book_id:book.value!.id,scope,ids:selected.value})
  queued.value=result.queued>0
  message.value=result.queued?'已加入下载队列，共 '+result.queued+' 章。':'没有需要下载的新章节。'
  selected.value=[];selection.value=false
  emit('changed')
  const current=await api<NetworkDetail>(path())
  book.value=current
  if(queued.value&&!current.downloading)message.value='本书已下载 '+current.downloaded+' 章。'
}
onMounted(()=>{box.value?.showModal();void run(load)})
</script>
<template>
  <dialog class="ui new-work online-dialog novel-detail" ref="box" aria-labelledby="novel-detail-title" @keydown="findChapter"
    @cancel.prevent="!busy&&emit('close')" @click.self="!busy&&emit('close')">
    <section class="sheet">
      <header class="sheet-top">
        <h2 id="novel-detail-title" tabindex="-1" autofocus>书籍详情</h2>
        <button class="compact" aria-label="关闭书籍详情" :disabled="busy" @click="emit('close')"><X/></button>
      </header>
      <div class="sheet-body">
        <p v-if="busy&&!book" role="status">正在读取作品与目录…</p>
        <div v-if="error" role="alert" ref="errorPanel" class="online-message online-warning">
          <span>{{error}}</span>
          <button v-if="laterFailed" :disabled="busy" @click="run(()=>keep(true))">重试保存待读</button>
          <button v-else-if="!book||book.id" :disabled="busy" @click="run(load)"><RefreshCw/>{{book?'仅刷新详情':'重新加载'}}</button>
        </div>
        <template v-if="book">
          <div class="novel-about">
            <Cover class="novel-portrait" :book="{title:book.title,author:book.author||'',format:'web',id:book.id,source_id:book.source_id,rating:book.rating||item?.rating,source_name:book.source_name,cover_url:book.id?book.cover_url:null,tags:item?.genres}"/>
            <div>
              <h3 :title="book.title">{{book.title}}</h3>
              <p class="novel-credit"><span v-if="book.author&&!book.source_name?.split(' · ').includes(book.author)">{{book.author}}</span><span>{{sourceLabel(book)}}</span><span>{{book.chapter_count}} 章</span></p>
              <p class="novel-access">
                <span>{{accessLabel}}</span>
                <span v-if="book.follow">追更中</span>
                <span v-if="book.downloaded">已下载 {{book.downloaded}} 章</span>
                <strong v-if="book.damaged">{{book.damaged}} 章待修复</strong>
                <strong v-if="book.fresh">{{book.fresh}} 章新内容</strong>
              </p>
              <p v-if="book.description||item?.description" class="novel-synopsis" tabindex="0">{{book.description||item?.description}}</p>
              <div v-if="book.id&&book.state?.updated_at" class="novel-position">
                <span class="clip" :title="book.current_title">上次位置 · {{book.current_title}}</span>
                <template v-if="!book.current_missing&&Number.isFinite(book.progress)&&(book.progress>0||book.state.chapter===0)">
                  <progress max="100" :value="book.progress" aria-label="阅读进度" :aria-valuetext="bookProgressText(book,true)"/>
                  <span>{{bookProgressText(book)}}</span>
                </template>
                <span v-else-if="book.current_missing">原站已移除</span>
              </div>
              <small v-else-if="!book.id">点选章节可临时试读，加入书架后才会保存进度。</small>
            </div>
          </div>
          <NovelAlternatives v-if="item&&!from" :options="variants" :current="item" :busy="busy" @choose="emit('choose',$event)"/>
          <template v-if="book.removed">
            <div class="online-message novel-restore"><span>这本书已在回收站中。</span><button class="primary" @click="run(()=>update('restore'))" :disabled="busy">恢复到书架</button></div>
          </template>
          <template v-else>
            <div class="online-actions novel-commands" v-if="!choice">
              <button class="primary" :disabled="busy||(!from&&!canResume)" @click="run(()=>read())"><BookOpen/>{{from?'换源续读':book.id?'继续阅读':'加入并阅读'}}</button>
              <button v-if="!book.id&&item&&filtered.length" :disabled="busy" @click="trial=filtered[0].index">试读首章</button>
              <button v-if="!book.id&&!from" :disabled="busy" @click="run(()=>keep(true))">稍后读</button>
              <button v-if="!book.id" :disabled="busy" @click="run(()=>keep())">加入书架</button>
              <template v-else>
                <button :disabled="busy||!book.source_enabled&&!book.follow" @click="run(()=>update('follow'))">{{book.follow?'取消追更':'加入追更'}}</button>
                <button :disabled="busy" @click="emit('switch',book)">查看其他来源</button>
                <button v-if="canDownload" :disabled="busy" :aria-expanded="selection" @click="selection=!selection"><Download/>{{selection?'收起下载':'离线下载'}}</button>
                <button class="online-link" :disabled="busy||!book.source_enabled" @click="run(()=>update('check'))"><RefreshCw/>检查更新</button>
              </template>
            </div>
            <small v-if="book.id&&!canDownload" class="novel-license">{{book.downloaded?'已下载的章节仍可阅读，新章节暂不支持下载。':!book.source_enabled?'来源已停用，可在书源管理中核对。':book.source_builtin?'此内置书源仅支持在线阅读。':'该来源尚未开启离线授权，可在书源管理中核对。'}}</small>
            <small v-if="book.current_missing&&!canResume">原站已移除上次阅读的章节，请从目录选择其他章节。</small>
            <div class="novel-downloads" v-if="selection&&canDownload&&!choice">
              <small>勾选下方章节，或直接选择下载范围。已下载的章节会自动跳过。</small>
              <div class="online-actions">
                <button :disabled="busy||book.current_missing||currentChapter?.downloaded" @click="run(()=>queue('current'))">当前章</button>
                <button :class="{primary:selected.length}" :disabled="busy||!selected.length" @click="run(()=>queue('selected'))">下载所选 {{selected.length}} 章</button>
                <button :disabled="busy" title="包括在原进度之前补发的新章节" @click="run(()=>queue('unread'))">未读章节（含前插新章）</button>
                <button :disabled="busy" @click="run(()=>queue('all'))">整本下载</button>
                <button class="online-link" :disabled="busy" @click="emit('downloads')">下载管理</button>
              </div>
            </div>
            <div v-if="choice&&originalBook" ref="choicePanel" tabindex="-1" class="online-message novel-choice" aria-label="核对换源位置">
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
              <button v-if="!selection&&(book.downloading||queued)" class="online-link" :disabled="busy" @click="emit('downloads')">下载管理</button>
            </p>

            <div class="online-head">
              <h3>章节目录</h3><small>{{filtered.length}} 章</small>
              <button class="online-link" v-if="currentChapter&&!choice" @click="locate(currentChapter.index)">定位当前章</button>
              <button class="online-link" v-if="firstFresh&&!choice" @click="locate(firstFresh.index)">定位新章</button>
              <label class="novel-find"><Search aria-hidden="true"/><input ref="chapterSearch" type="search" placeholder="查找章节" aria-label="查找章节" aria-keyshortcuts="Control+f" v-model="query"></label>
            </div>
            <div class="novel-directory" ref="toc">
              <p v-if="!matched.length" class="novel-miss">{{term?'没有找到匹配的章节。':'暂无可读章节。'}}<button v-if="term" class="online-link" @click="query='';chapterSearch?.focus()">显示全部章节</button></p>
              <div class="novel-toc">
                <div v-for="ch in filtered" :key="ch.id" :data-ordinal="ch.index" tabindex="-1">
                  <input v-if="selection&&canDownload&&!choice" type="checkbox" :value="ch.id" :disabled="busy||ch.downloaded||ch.missing" :aria-label="'选择 '+ch.title" v-model="selected">
                  <button :class="{here:book.state?.chapter===ch.index}" :aria-current="book.state?.chapter===ch.index?'location':undefined"
                    :title="ch.title" :disabled="busy||!!book.id&&!book.source_enabled&&!ch.downloaded" @click="!book.id&&item&&!from?trial=ch.index:run(()=>read(ch.index))">
                    <span class="novel-chapter-name">{{ch.title}}<span v-if="candidateIds.includes(ch.id!)||repeated.has(normalize(ch.title))" class="candidate">{{candidateLabel(ch.index)}}</span></span>
                    <small v-if="book.state?.updated_at&&book.state.chapter===ch.index">读至此处</small>
                    <small class="fresh" v-if="ch.fresh">新</small>
                    <small class="online-warning" v-if="ch.damaged">待修复</small><small v-else-if="ch.downloaded"><Check/>已下载</small>
                  </button>
                </div>
              </div>
              <section v-if="historical.length" class="novel-history">
                <h3>历史章节 · {{historical.length}} 章</h3>
                <p>原站已移除，不计入当前目录或全书进度。已有书签和笔记仍可查看。</p>
                <div v-for="ch in historical" :key="ch.id" :data-ordinal="ch.index" tabindex="-1">
                  <button :disabled="busy||!ch.downloaded" @click="run(()=>read(ch.index))">{{ch.title}} · {{ch.downloaded?'阅读离线正文':ch.damaged?'缓存损坏，可从备份恢复':'无离线正文'}}</button>
                  <p v-for="m in book.bookmarks.filter(m=>m.chapter===ch.index)" :key="m.id">书签 · {{m.title}} {{m.quote}}</p>
                  <p v-for="m in book.annotations.filter(m=>m.chapter===ch.index)" :key="m.id">摘录 · {{m.quote}} {{m.body}}</p>
                </div>
              </section>
            </div>
            <p class="harbor-muted" v-if="!book.id&&book.source_note">{{book.source_note}}</p>
            <details class="novel-connection" v-if="book.id">
              <summary>书源诊断与连接信息<span v-if="book.error" class="online-warning">上次检查失败</span><ChevronDown/></summary>
              <p>{{sourceLabel(book)}} · {{book.source_enabled?'已启用':'已停用'}} · {{book.checked?dateLabel(book.checked)+' 检查':'尚未检查'}}</p>
              <p v-if="book.source_note">{{book.source_note}}</p>
              <p v-if="book.error" class="online-warning">{{book.error}}</p>
            </details>
          </template>
        </template>
      </div>
    </section>
    <NovelTrial v-if="trial!=null&&item&&book" :generation="generation" :book="book" :variants="from?[]:variants"
      @add="run(()=>keep())" @later="run(()=>keep(true))" @choose="emit('choose',$event)" :item="item" :start="trial" :chapters="book.chapters" :busy="busy" :error="error"
      @save="(id,offset,text)=>run(()=>transfer(id,offset,text))" @close="trial=undefined;error=''"/>
  </dialog>
</template>
<style scoped>
.ui.novel-detail{
  width:min(clamp(620px,67vw,980px),100vw);max-width:100vw;height:100dvh;max-height:100dvh;overflow:hidden;
  margin:0 0 0 auto;border-radius:0;background:var(--ui-page);box-shadow:-1px 0 var(--ui-line);--gutter:clamp(24px,2.7vw,44px)
}
.ui.novel-detail::backdrop{background:color-mix(in srgb,var(--ui-page) 76%,transparent);backdrop-filter:blur(1.5px)}
.novel-detail .sheet{height:100%;width:100%;max-height:none;background:var(--ui-page);border:0;border-radius:0;box-shadow:none}
.novel-detail .sheet>.sheet-top{padding:0 var(--gutter);height:var(--folio-bar);color:var(--ui-muted)}
.novel-detail .sheet-top h2{font-size:14px;color:var(--ui-ink);letter-spacing:.03em}
.novel-detail .sheet>.sheet-body{flex:1;gap:16px;padding:clamp(17px,3vh,34px) var(--gutter) 12px;overscroll-behavior:contain}
.novel-detail .sheet-body>:not(.novel-directory){flex:none}
.novel-detail .online-message{margin:0}
.novel-detail .online-message:is(.online-warning,.novel-restore){display:flex;align-items:center;gap:15px;justify-content:space-between}
.novel-detail .online-warning button{color:var(--ui-ink)}
.novel-detail .novel-about{display:flex;align-items:center;gap:clamp(21px,2.5vw,46px)}
.novel-detail .novel-portrait{width:clamp(102px,17.5vh,185px);flex:none}
.novel-detail .novel-about>div{min-width:0;flex:1;user-select:text;overflow-wrap:anywhere}
.novel-detail .novel-about h3{
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;
  font:700 clamp(25px,2.2vw,36px)/1.36 var(--ink-serif);letter-spacing:.025em;text-wrap:balance
}
.novel-detail .novel-about p,.novel-detail .novel-about small{display:block;margin-top:7px;color:var(--ui-muted)}
.novel-detail .novel-about :is(.novel-credit,.novel-access){display:flex;flex-wrap:wrap;align-items:center;gap:3px 0}
.novel-detail .novel-credit span+span::before{content:'·';margin-inline:9px}
.novel-detail .novel-about .novel-access{gap:5px 13px;font-size:13px}
.novel-detail .novel-access span:first-child{color:var(--ui-accent);background:var(--chosen);border-radius:3px;padding:2px 8px}
.novel-detail .novel-about strong,.novel-detail .novel-toc .fresh{color:var(--folio-rust);font-size:13px;font-weight:600}
.novel-detail .novel-about .novel-synopsis{font:400 15px/1.8 var(--ink-serif);color:var(--ui-ink);max-height:5.4em;overflow:auto;white-space:pre-line}
.novel-detail .novel-position{display:flex;gap:10px;align-items:center;color:var(--ui-muted);font-size:13px;margin-top:10px}
.novel-detail .novel-position span:last-child{flex:none;font-variant-numeric:tabular-nums;color:var(--ui-accent)}
.novel-detail .novel-position progress{appearance:none;height:4px;min-width:52px;flex:1;max-width:162px}
.novel-detail .novel-position progress::-webkit-progress-bar{background:var(--ui-line);border-radius:3px}
.novel-detail .novel-position progress::-webkit-progress-value{background:var(--ui-accent);border-radius:3px}
.novel-detail .novel-commands{gap:9px}
.novel-detail .novel-commands button{font-size:14px;padding:7px 12px}
.novel-detail .novel-commands .primary{padding-inline:18px}
.novel-detail .novel-commands .online-link{padding-inline:4px}
.novel-detail .novel-license{margin-top:-8px}
.novel-detail .novel-downloads,.novel-detail .novel-choice{padding:12px 15px;border-radius:4px;background:var(--folio-paper)}
.novel-detail :is(.novel-downloads,.novel-choice) .online-actions{margin-top:8px;gap:8px}
.novel-detail .novel-downloads .online-link{margin-left:auto}
.novel-detail .online-head{margin:0;padding-top:15px;border-top:1px solid var(--ui-line);gap:8px 12px}
.novel-detail .online-head h3,.novel-detail .novel-history h3{font:600 17px/1.5 var(--ink-serif)}
.novel-detail .online-head .online-link{font-size:13px}
.novel-detail .online-head label.novel-find{display:flex;align-items:center;position:relative;width:clamp(136px,14vw,201px)}
.novel-detail .novel-find svg{position:absolute;top:50%;transform:translateY(-50%);left:1px;width:15px;height:15px;color:var(--ui-muted);pointer-events:none}
.novel-detail .sheet .novel-find input{background:transparent;border:0;border-bottom:1px solid var(--ui-line);border-radius:0;padding:6px 4px 6px 24px;font-size:14px}
.novel-detail .sheet .novel-find input:focus{border-color:var(--ui-accent);box-shadow:0 1px var(--ui-accent)}
.novel-detail .novel-directory{margin-top:-8px;min-height:132px;flex:1 0 132px;overflow:auto;scrollbar-gutter:stable;scroll-padding-block:4px}
.novel-detail .novel-toc>div{display:flex;align-items:center;gap:7px;border-bottom:1px solid var(--ui-line);padding:2px 0;min-width:0}
.novel-detail .novel-directory :is([data-ordinal],button):focus-visible,.novel-detail summary:focus-visible{outline:2px solid var(--ui-accent);outline-offset:-2px}
.novel-detail .novel-toc input[type=checkbox]{width:16px;margin-left:4px}
.novel-detail .novel-toc button{border:none;justify-content:flex-start;padding:10px 12px;text-align:left;flex:1;background:none;gap:12px}
.novel-detail .novel-chapter-name{flex:1;white-space:normal;overflow-wrap:anywhere}
.novel-detail .novel-toc small{white-space:nowrap;display:flex;align-items:center;gap:3px;font-size:12px}
.novel-detail .novel-toc small svg{width:14px;height:14px}
.novel-detail .novel-history{padding:20px 0 4px}
.novel-detail .novel-history>div{padding:6px 0;border-bottom:1px solid var(--ui-line)}
.novel-detail .novel-history button{white-space:normal;text-align:left;overflow-wrap:anywhere;border:0;background:none;padding:7px 0}
.novel-detail .novel-history p,.novel-toc .candidate,.novel-detail .novel-miss{
  display:block;font:400 13px/1.7 var(--font-ui);color:var(--ui-muted);white-space:normal;overflow-wrap:anywhere
}
.novel-detail .novel-toc button.here{color:var(--ui-accent);font-weight:600;background:var(--chosen)}
.novel-detail .novel-miss{padding-block:18px}
.novel-detail .novel-connection{padding-top:8px;border-top:1px solid var(--ui-line);color:var(--ui-muted);font-size:13px;overflow-wrap:anywhere}
.novel-detail .novel-connection summary{display:flex;align-items:center;gap:12px;cursor:pointer;padding:7px 0}
.novel-detail .novel-connection summary svg{width:15px;height:15px;margin-left:auto}
.novel-detail .novel-connection[open] summary svg{transform:rotate(180deg)}
.novel-detail .novel-connection p{padding-block:3px;user-select:text}
@media(max-width:1050px){
  .novel-detail .novel-about{gap:18px}
  .novel-detail .novel-portrait{width:114px}
  .novel-detail .novel-commands{gap:6px}
  .novel-detail .novel-commands button{padding-inline:9px}
}
@media(max-height:700px){
  .novel-detail .sheet>.sheet-body{gap:11px;padding-block:12px 8px}
  .novel-detail .novel-portrait{width:91px}
  .novel-detail .novel-about h3{font-size:21px}
  .novel-detail .novel-about :is(p,small,.novel-position){margin-top:4px}
  .novel-detail .novel-about .novel-synopsis{max-height:3.6em}
  .novel-detail .online-head{padding-top:8px}
  .novel-detail .novel-connection{padding-top:3px}
  .novel-detail .novel-toc button{padding-block:7px}
}
</style>
