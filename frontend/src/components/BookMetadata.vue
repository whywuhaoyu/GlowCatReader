<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {ArrowLeft,Search,X} from 'lucide-vue-next'
import {normalize} from '../book_shelf'
import {adoptPicture,savedChoice} from '../cover_design'
import {coverMode} from '../privacy'
import {cycleDialogFocus} from '../shelf_layout'
import {api,ApiError} from '../api'
import type {Book,BookGroup} from '../book_types'
import type {Category} from '../material_types'

interface Suggestion {id:string;title:string;author:string;source:string;cover_url:string|null;cover_error?:string;error:string}
interface Row extends Suggestion {original:Book;suggestion:Suggestion;selected:boolean;cover:boolean;coverMissing:boolean}
const props=defineProps<{books:Book[];generation:string;groups?:BookGroup[];categories?:Category[]}>()
const emit=defineEmits<{close:[];changed:[message:string]}>()
const dialog=ref<HTMLDialogElement>(),rows=ref<Row[]>([]),pending=ref(true),saving=ref(false),error=ref(''),retry=ref(0)
defineExpose({saving,manualChanges:computed(()=>rows.value.filter(custom).length)})
type Scope='all'|'suggested'|'failed'
const scope=ref<Scope>('all'),query=ref(''),review=ref(false),confirmClose=ref(false)
const list=ref<HTMLElement>(),find=ref<HTMLInputElement>(),keep=ref<HTMLButtonElement>(),back=ref<HTMLButtonElement>()
let scroll=0
function modified(row:Row){
  return row.title.trim()!==row.original.title||row.author.trim()!==row.original.author||row.cover
}
function suggested(row:Row){
  return !row.error&&(row.suggestion.title!==row.original.title||row.suggestion.author!==row.original.author||!!row.cover_url)
}
function custom(row:Row){
  return row.title!==row.suggestion.title||row.author!==row.suggestion.author||row.cover
}
const lengthOf=(s:string)=>Array.from(s.trim()).length
function validation(row:Row){
  if(!row.title.trim())return '请填写书名'
  const title=lengthOf(row.title),author=lengthOf(row.author)
  if(title>200)return '书名超出 '+(title-200)+' 个字'
  if(author>200)return '作者超出 '+(author-200)+' 个字'
  return ''
}
const suggestedRows=computed(()=>rows.value.filter(suggested))
const failed=computed(()=>rows.value.filter(row=>row.error))
const selected=computed(()=>rows.value.filter(row=>!row.error&&row.selected&&modified(row)))
const changedElsewhere=ref(new Set<string>())
const stale=computed(()=>selected.value.filter(row=>changedElsewhere.value.has(row.id)))
const invalid=computed(()=>selected.value.filter(validation))
const shown=computed(()=>{
  const q=normalize(query.value)
  const source=scope.value==='all'?rows.value:scope.value==='suggested'?suggestedRows.value:failed.value
  // 使用固定的原信息和识别建议搜索。输入新书名时，正在编辑的行不会从结果中消失。
  return !q?source:source.filter(row=>[row.original.title,row.original.author,row.suggestion.title,row.suggestion.author]
    .some(value=>normalize(value).includes(q)))
})
const selectable=computed(()=>shown.value.filter(row=>!row.error&&modified(row)))
const checked=computed(()=>selectable.value.filter(row=>row.selected).length)
const needsReview=computed(()=>selected.value.length>1||checked.value<selected.value.length)
function show(next:Scope){
  scope.value=next
  list.value?.scrollTo(0,0)
}
function reset(row:Row){
  row.title=row.suggestion.title
  row.author=row.suggestion.author
  row.cover=false
  row.selected=modified(row)
}
function skipStale(){
  for(const row of stale.value)row.selected=false
  if(review.value&&!selected.value.length)void edit()
}
async function close(){
  if(saving.value)return
  if(confirmClose.value){confirmClose.value=false;return}
  if(review.value){await edit();return}
  if(!rows.value.some(custom)){emit('close');return}
  confirmClose.value=true
  await nextTick()
  keep.value?.focus()
}
async function inspect(){
  scroll=list.value?.scrollTop||0
  review.value=true
  await nextTick()
  back.value?.focus()
}
async function edit(row?:Row){
  review.value=false
  if(row){
    if(!shown.value.includes(row)){
      query.value=''
      scope.value='all'
    }
    await nextTick()
    const target=list.value?.querySelectorAll('article')[shown.value.indexOf(row)]
    target?.scrollIntoView({block:'center'})
    const input=target?.querySelector<HTMLInputElement>('input[aria-invalid=true]')||target?.querySelector<HTMLInputElement>('.meta-fields input')
    input?.focus({preventScroll:true})
  }else{
    await nextTick()
    list.value?.scrollTo(0,scroll)
    find.value?.focus({preventScroll:true})
  }
}
function shortcut(e:KeyboardEvent){
  if(e.isComposing||!find.value||confirmClose.value||(!e.ctrlKey&&!e.metaKey)||e.key.toLowerCase()!=='f')return
  e.preventDefault()
  find.value.focus()
  find.value.select()
}
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
watch([()=>props.generation,retry],async ([generation],_,onCleanup)=>{
  const controller=new AbortController()
  onCleanup(()=>controller.abort())
  pending.value=true
  error.value=''
  changedElsewhere.value.clear()
  rows.value=[];query.value='';scope.value='all';review.value=false;confirmClose.value=false
  try{
    const originals=new Map(props.books.map(book=>[book.id,book]))
    if(originals.size>2000)throw new Error('每次最多整理 2000 本，请缩小选书范围。')
    if(!originals.size)return
    const response=await api<{items:Suggestion[]}>('/books/metadata/preview',{generation,book_ids:[...originals.keys()]},controller.signal)
    if(controller.signal.aborted)return
    rows.value=response.items.map(item=>{
      const original=originals.get(item.id)!
      return {...item,original,suggestion:item,selected:!item.error&&(item.title!==original.title||item.author!==original.author),cover:false,coverMissing:false}
    })
    if(suggestedRows.value.length&&suggestedRows.value.length<rows.value.length)scope.value='suggested'
  }catch(e){
    if(!controller.signal.aborted)error.value=e instanceof Error?e.message:'无法读取书籍信息。'
  }finally{if(!controller.signal.aborted)pending.value=false}
},{immediate:true})
async function save(){
  if(saving.value||!selected.value.length||invalid.value.length||stale.value.length||confirmClose.value)return
  saving.value=true
  error.value=''
  const items=selected.value.map(row=>({
    id:row.id,title:row.title.trim(),author:row.author.trim(),apply_cover:row.cover&&!savedChoice(row.original).locked,
    expected_title:row.original.title,expected_author:row.original.author,expected_cover_sha256:row.original.cover_sha256
  }))
  try{
    const covers=selected.value.filter((_,i)=>items[i].apply_cover).map(row=>row.original)
    const result=await api<{changed:number}>('/books/metadata/apply',{generation:props.generation,items})
    const warning=covers.length?await adoptPicture(covers):''
    emit('changed',warning||(covers.length?'已保存 '+items.length+' 本书的资料，其中 '+covers.length+' 本采用书内封面。':result.changed+' 本书籍信息已更新'))
    emit('close')
  }catch(e){
    if(e instanceof ApiError&&e.status===400){
      // 书架发生变化时不覆盖手填内容。让用户选择跳过冲突项后单独提交其余修改。
      try{
        const current=await api<{items:Book[]}>('/books')
        const records=new Map(current.items.map(book=>[book.id,book]))
        changedElsewhere.value=new Set(selected.value.filter(row=>{
          const book=records.get(row.id)
          return !book||book.title!==row.original.title||book.author!==row.original.author||
            (row.cover&&book.cover_sha256!==row.original.cover_sha256)
        }).map(row=>row.id))
        if(stale.value.length)return
      }catch{ /* 保留保存操作返回的提示 */ }
    }
    error.value=e instanceof ApiError&&!e.responseComplete?'未收到完整的保存结果，请核对书架后再操作。':
      e instanceof Error?e.message:'本次修改未完成，请核对书籍信息。'
  }
  finally{saving.value=false}
}
</script>

<template>
  <dialog ref="dialog" class="shelf-metadata" aria-modal="true" aria-label="整理书名和作者"
    @cancel.prevent="close" @keydown.tab="cycleDialogFocus" @keydown="shortcut">
    <section :class="{batch:rows.length>4}">
      <header>
        <button v-if="review" ref="back" class="quiet" aria-label="返回整理" :disabled="saving" @click="edit()"><ArrowLeft/></button>
        <h2>{{review?'核对修改':'整理书名和作者'}}</h2>
        <span>{{review?'只更新以下书籍，原文件不变':'从本机文件识别，保留原件'}}</span>
        <button v-if="!review" class="quiet close" aria-label="关闭整理书名和作者" @click="close"><X/></button>
      </header>
      <p v-if="pending" class="meta-message" role="status">正在识别 {{books.length}} 本书…</p>
      <template v-else-if="review">
        <div class="review-list">
          <article v-for="row in selected" :key="row.id" :aria-label="row.original.title">
            <strong>{{row.original.title}}</strong>
            <div class="changes">
              <div v-if="changedElsewhere.has(row.id)" class="issue">书架信息已变化</div>
              <div v-if="row.title.trim()!==row.original.title"><span>书名</span>{{row.title.trim()}}</div>
              <div v-if="row.author.trim()!==row.original.author"><span>作者</span>{{row.original.author||'未填写'}} → {{row.author.trim()||'未填写'}}</div>
              <div v-if="row.cover"><span>封面</span>{{row.original.cover_url?'替换为书内封面':'使用书内封面'}}</div>
            </div>
            <button class="quiet link" :disabled="saving" @click="edit(row)">修改</button>
          </article>
        </div>
      </template>
      <template v-else-if="rows.length">
        <div v-if="rows.length>1" class="meta-tabs" :inert="confirmClose">
          <button class="quiet" :aria-pressed="scope==='all'" @click="show('all')">全部 {{rows.length}}</button>
          <button v-if="suggestedRows.length" class="quiet" :aria-pressed="scope==='suggested'" @click="show('suggested')">有建议 {{suggestedRows.length}}</button>
          <button v-if="failed.length" class="quiet" :aria-pressed="scope==='failed'" @click="show('failed')">无法识别 {{failed.length}}</button>
          <label v-if="rows.length>4" class="meta-search"><Search/><input ref="find" v-model="query" type="search" placeholder="搜索原书名、作者或建议" aria-label="查找书名或作者" @input="list?.scrollTo(0,0)"></label>
        </div>
        <div v-if="scope!=='failed'&&shown.length" class="meta-tools" :inert="confirmClose">
          <label>
            <input type="checkbox" aria-label="全选当前改动" :disabled="saving||!selectable.length" :checked="!!checked&&checked===selectable.length"
              :indeterminate="!!checked&&checked<selectable.length" @change="selectable.forEach(row=>row.selected=($event.target as HTMLInputElement).checked)">
            书架原信息
          </label>
          <span>书名</span><span>作者</span>
        </div>
        <div ref="list" class="meta-list" :inert="confirmClose">
          <p v-if="!shown.length" class="meta-message">没有匹配的书籍 <button @click="query='';show('all')">查看全部</button></p>
          <article v-for="row in shown" :key="row.id" :aria-label="row.original.title">
            <label class="meta-before">
              <input :checked="row.selected&&modified(row)" type="checkbox" @change="row.selected=($event.target as HTMLInputElement).checked" :aria-label="'选择 '+row.original.title" :disabled="!!row.error||saving||!modified(row)">
              <span><strong :title="row.original.title">{{row.original.title}}</strong><small :title="row.original.author">{{row.original.author||'作者未知'}} · {{row.original.format.toUpperCase()}}</small></span>
            </label>
            <p v-if="row.error" role="alert">{{row.error}}</p>
            <div v-else class="meta-fields">
              <input v-model="row.title" aria-label="书名" :disabled="saving" :aria-invalid="!row.title.trim()||lengthOf(row.title)>200" @input="row.selected=true">
              <input v-model="row.author" aria-label="作者" placeholder="作者未知" :disabled="saving" :aria-invalid="lengthOf(row.author)>200" @input="row.selected=true">
              <div class="source">
                <span v-if="changedElsewhere.has(row.id)" class="issue">书架信息已变化</span>
                <span v-else-if="validation(row)" class="issue">{{validation(row)}}</span>
                <span v-else>{{custom(row)?'手动修改':row.source}}{{!modified(row)?' · 信息未变':!row.selected?' · 暂不应用':''}}</span>
                <button v-if="custom(row)" class="quiet link" :disabled="saving" @click="reset(row)">还原建议</button>
              </div>
              <label v-if="row.cover_url&&coverMode(row.original,'novel')!=='hide'" class="meta-cover">
                <input v-model="row.cover" type="checkbox" :disabled="saving||row.coverMissing||savedChoice(row.original).locked" @change="row.selected=true">
                <img v-if="!row.coverMissing" :style="coverMode(row.original,'novel')==='blur'?{filter:'blur(9px)'}:undefined" :src="row.cover_url" alt="书内封面预览" loading="lazy" @error="row.coverMissing=true;row.cover=false">
                {{savedChoice(row.original).locked?'保留锁定的装帧':row.coverMissing?'封面无法预览':row.original.cover_url?'用书内封面替换当前封面':'使用书内封面'}}
              </label>
              <small v-else-if="row.cover_error" class="issue">{{row.cover_error}}</small>
            </div>
          </article>
        </div>
      </template>
      <p v-else-if="!error" class="meta-message">当前没有可整理的书籍。</p>
      <div v-if="stale.length&&!confirmClose" role="alert" class="meta-conflict">
        <span :title="stale.map(row=>row.original.title).join('、')">「{{stale[0].original.title}}」{{stale.length>1?'等 '+stale.length+' 本':''}}的书架信息已变化，本次未保存。</span>
        <button class="quiet link" @click="edit(stale[0])">定位变化</button>
        <button @click="skipStale">跳过 {{stale.length}} 本</button>
      </div>
      <p v-if="error" role="alert" class="meta-message issue">{{error}} <button v-if="!rows.length" @click="retry++">重试</button></p>
      <footer v-if="confirmClose">
        <span role="alert">放弃手动修改的内容？</span>
        <button @click="emit('close')">放弃修改</button>
        <button ref="keep" class="primary" @click="confirmClose=false">继续整理</button>
      </footer>
      <footer v-else>
        <span v-if="invalid.length" class="issue" role="alert">{{invalid.length}} 本需要修改
          <button class="quiet link" @click="edit(invalid[0])">定位问题</button>
        </span>
        <span v-else aria-live="polite">{{selected.length?'将修改 '+selected.length+' 本':'没有勾选需要修改的书籍'}}</span>
        <button :disabled="saving" @click="close">{{review?'返回修改':'取消'}}</button>
        <button v-if="!review&&needsReview" class="primary" :disabled="!!invalid.length||!!stale.length" @click="inspect">核对 {{selected.length}} 本</button>
        <button v-else class="primary" :disabled="saving||!selected.length||!!invalid.length||!!stale.length" @click="save">{{saving?'正在保存…':'确认应用'}}</button>
      </footer>
    </section>
  </dialog>
</template>
<style scoped>
.shelf-metadata{
  font:14px/1.5 var(--font-ui);background:var(--ui-control);color:var(--ui-ink);
  width:min(890px,calc(100vw - 36px));max-width:none;max-height:none;margin:auto;padding:0;overflow:hidden;
  border:1px solid var(--ui-line);border-radius:12px;box-shadow:0 16px 52px #0002;
  --columns:minmax(0,1.25fr) minmax(0,1.35fr) minmax(0,1fr)
}
.shelf-metadata::backdrop{background:#10181566}
section{display:flex;flex-direction:column;max-height:min(740px,calc(100dvh - 36px))}
section.batch{height:min(740px,calc(100dvh - 36px))}
header,footer,.meta-tabs,.shelf-metadata label,.source{display:flex;flex-direction:row;align-items:center;gap:10px}
header,footer{padding:14px 20px;flex:none}
header span,small,.meta-message,.meta-tools,.source,footer span{color:var(--ui-muted);font-size:13px}
h2,p{margin:0}
h2{font-size:18px}
.shelf-metadata .quiet{background:transparent;border:0;box-shadow:none;min-height:30px;display:inline-flex;align-items:center;justify-content:center;gap:6px;line-height:1.4;padding:4px 9px;color:var(--ui-muted);font-size:13px;border-radius:6px}
.shelf-metadata button.quiet:hover{background:var(--ui-hover)}
.shelf-metadata .close{margin-left:auto}
.shelf-metadata .link{color:var(--ui-accent);font-size:13px}
.meta-conflict{display:flex;align-items:center;gap:10px;padding:9px 20px;background:var(--ui-surface);font-size:13px}
.meta-conflict>span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.meta-message{padding:18px 20px;line-height:1.7;overflow:auto;max-height:110px;overflow-wrap:anywhere}
.meta-tabs{padding:0 20px 12px;gap:6px}
.meta-tabs button[aria-pressed=true]{background:color-mix(in srgb,var(--ui-accent) 10%,transparent);font-weight:600;color:var(--ui-accent)}
.shelf-metadata .meta-search{border:1px solid var(--ui-line);color:var(--ui-muted);padding:0 9px;min-width:0;margin-left:auto;width:240px;height:32px;border-radius:6px}
.shelf-metadata .meta-search:focus-within{border-color:var(--ui-accent)}
.meta-search input[type=search]{background:transparent;padding:0;border:0;outline:0;flex:1;width:100%;height:28px;min-height:0;min-width:0;box-shadow:none;font-size:13px}
.meta-tools,.meta-list article,.review-list article{display:grid;grid-template-columns:var(--columns);column-gap:14px;padding:10px 20px}
.meta-tools{padding-block:8px;background:var(--ui-surface);font-size:12px}
.meta-list,.review-list{flex:auto;min-height:0;overflow:auto;overscroll-behavior:contain}
article+article,footer{border-top:1px solid var(--ui-line)}
article{align-items:start;overflow-wrap:anywhere}
article:hover,article:focus-within{background:color-mix(in srgb,var(--ui-hover) 38%,transparent)}
.shelf-metadata .meta-before{align-items:flex-start;line-height:1.55;margin-top:3px}
.meta-before input{margin-top:4px}
.meta-before>span{min-width:0}
.meta-before strong{font-weight:550;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.meta-before small{display:block;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.meta-fields{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:4px 14px}
.meta-list article>p,.meta-fields{grid-column:2/-1}
.meta-list article>p{color:var(--ui-muted)}
.meta-fields>input{height:34px;min-height:34px;width:100%;min-width:0;font-size:14px;border-radius:6px;padding:0 9px}
.meta-fields>input[aria-invalid=true]{border-color:light-dark(#aa352b,#f69783)}
.shelf-metadata .issue{color:light-dark(#aa352b,#f69783)}
.meta-fields small,.meta-cover,.source{grid-column:1/-1}
.source{min-height:23px;justify-content:space-between;font-size:12px}
.source .link{min-height:23px;font-size:12px;padding:2px 6px}
.meta-cover img{width:40px;height:54px;object-fit:contain}
.shelf-metadata label:has(input[type=checkbox]:enabled){cursor:pointer}
.shelf-metadata input[type=checkbox]{flex:none;width:15px;height:15px;min-height:15px;min-width:15px;accent-color:var(--ui-accent);margin-inline:0;padding:0}
.review-list article{grid-template-columns:minmax(0,1fr) minmax(0,2fr) auto;align-items:center;padding-block:12px}
.review-list strong{font-weight:550}
.changes>div{display:flex;gap:12px}
.changes>div+div{margin-top:5px}
.changes span{color:var(--ui-muted);flex:none}
footer span{margin-right:auto}
footer button{flex:none;min-height:34px}
@media(max-height:600px){header,footer{padding-block:10px}}
@media(max-width:720px){
  .meta-tools span{display:none}
  .meta-list article,.meta-tools{grid-template-columns:1fr;row-gap:8px}
  .meta-list article>p,.meta-fields{grid-column:1/-1}
  .meta-tabs{flex-wrap:wrap}
  .shelf-metadata .meta-search{width:190px}
}
</style>
