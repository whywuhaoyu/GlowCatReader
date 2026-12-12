<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {X} from 'lucide-vue-next'
import {api} from '../api'
import type {Book,BookGroup} from '../book_types'
import type {Category} from '../material_types'

interface Suggestion {id:string;title:string;author:string;source:string;cover_url:string|null;error:string}
interface Row extends Suggestion {original:Book;selected:boolean;cover:boolean;coverMissing:boolean}
const props=defineProps<{books:Book[];generation:string;groups?:BookGroup[];categories?:Category[]}>()
const emit=defineEmits<{close:[];changed:[]}>()
const dialog=ref<HTMLDialogElement>(),rows=ref<Row[]>([]),pending=ref(true),saving=ref(false),error=ref(''),retry=ref(0)
defineExpose({saving})
const editable=computed(()=>rows.value.filter(row=>!row.error))
function modified(row:Row){
  return row.title.trim()!==row.original.title||row.author.trim()!==row.original.author||row.cover
}
const selected=computed(()=>editable.value.filter(row=>row.selected&&modified(row)))
const invalid=computed(()=>selected.value.some(row=>!row.title.trim()||row.title.trim().length>200||row.author.trim().length>200))
function close(){if(!saving.value)emit('close')}
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
watch([()=>props.generation,retry],async ([generation],_,onCleanup)=>{
  const controller=new AbortController()
  onCleanup(()=>controller.abort())
  pending.value=true
  error.value=''
  rows.value=[]
  try{
    const originals=new Map(props.books.map(book=>[book.id,book]))
    if(originals.size>2000)throw new Error('每次最多整理 2000 本，请缩小选书范围。')
    if(!originals.size)return
    const response=await api<{items:Suggestion[]}>('/books/metadata/preview',{generation,book_ids:[...originals.keys()]},controller.signal)
    if(controller.signal.aborted)return
    rows.value=response.items.map(item=>{
      const original=originals.get(item.id)!
      return {...item,original,selected:!item.error&&(item.title!==original.title||item.author!==original.author),cover:false,coverMissing:false}
    })
  }catch(e){
    if(!controller.signal.aborted)error.value=e instanceof Error?e.message:'无法读取书籍信息。'
  }finally{if(!controller.signal.aborted)pending.value=false}
},{immediate:true})
async function save(){
  if(saving.value||!selected.value.length||invalid.value)return
  saving.value=true
  error.value=''
  const items=selected.value.map(row=>({
    id:row.id,title:row.title.trim(),author:row.author.trim(),apply_cover:row.cover,
    expected_title:row.original.title,expected_author:row.original.author,expected_cover_sha256:row.original.cover_sha256
  }))
  try{
    await api('/books/metadata/apply',{generation:props.generation,items})
    emit('changed')
    emit('close')
  }catch(e){error.value=e instanceof Error?e.message:'本次修改未完成，请核对书籍信息。'}
  finally{saving.value=false}
}
</script>

<template>
  <dialog ref="dialog" class="shelf-metadata" aria-label="整理书名和作者" @cancel.prevent="close" @click.self="close">
    <section>
      <header>
        <div><h2>整理书名和作者</h2><p>仅从本机书籍提取建议。确认后只更新勾选的书籍，不改动原文件。</p></div>
        <button :disabled="saving" aria-label="关闭整理书名和作者" @click="close"><X/></button>
      </header>
      <p v-if="pending" class="meta-message" role="status">正在识别 {{books.length}} 本书…</p>
      <template v-else-if="rows.length">
        <div class="meta-tools">
          <label><input type="checkbox" :disabled="saving||!editable.length" :checked="!!editable.length&&editable.every(row=>row.selected)" :indeterminate="editable.some(row=>row.selected)&&!editable.every(row=>row.selected)" @change="editable.forEach(row=>row.selected=($event.target as HTMLInputElement).checked)">全选可编辑项</label>
          <span>共 {{rows.length}} 本 · {{rows.length-editable.length}} 本无法识别</span>
        </div>
        <div class="meta-list">
          <article v-for="row in rows" :key="row.id" :aria-label="row.original.title">
            <label class="meta-before">
              <input v-model="row.selected" type="checkbox" :aria-label="'选择 '+row.original.title" :disabled="!!row.error||saving">
              <span><strong>{{row.original.title}}</strong><small>{{row.original.author||'作者未知'}} · {{row.original.format.toUpperCase()}}</small></span>
            </label>
            <p v-if="row.error" role="alert">{{row.error}}</p>
            <div v-else class="meta-fields">
              <label>书名<input v-model="row.title" maxlength="200" :disabled="saving" :aria-invalid="!row.title.trim()" @input="row.selected=true"></label>
              <label>作者<input v-model="row.author" maxlength="200" placeholder="作者未知" :disabled="saving" @input="row.selected=true"></label>
              <small>{{row.source}}<template v-if="!modified(row)"> · 信息未变</template></small>
              <label v-if="row.cover_url" class="meta-cover">
                <input v-model="row.cover" type="checkbox" :disabled="saving||row.coverMissing" @change="row.selected=true">
                <img v-if="!row.coverMissing" :src="row.cover_url" alt="书内封面预览" loading="lazy" @error="row.coverMissing=true;row.cover=false">
                {{row.coverMissing?'封面无法预览':row.original.cover_url?'用书内封面替换当前封面':'使用书内封面'}}
              </label>
            </div>
          </article>
        </div>
      </template>
      <p v-else-if="!error" class="meta-message">当前没有可整理的书籍。</p>
      <p v-if="error" role="alert" class="meta-message">{{error}} <button v-if="!rows.length" @click="retry++">重试</button></p>
      <footer>
        <span v-if="invalid" role="alert">书名不能为空，书名和作者各限 200 字。</span>
        <span v-else aria-live="polite">已选 {{selected.length}} 本有改动的书籍</span>
        <button :disabled="saving" @click="close">取消</button>
        <button class="primary" :disabled="saving||!selected.length||invalid" @click="save">{{saving?'正在保存…':'确认应用'}}</button>
      </footer>
    </section>
  </dialog>
</template>

<style scoped>
.shelf-metadata {
  font:inherit;background:var(--ui-control);color:var(--ui-ink);width:min(840px,94vw);
  margin:auto;padding:0;overflow:hidden;overflow-wrap:anywhere;
  border:1px solid var(--ui-line);border-radius:var(--radius-control);box-shadow:0 12px 44px #0002
}
.shelf-metadata::backdrop {background:rgb(0 0 0 / 28%)}
section {display:flex;flex-direction:column;max-height:min(86vh,820px)}
header,footer,.meta-tools,label {display:flex;flex-direction:row;align-items:center;gap:10px}
header,footer,.meta-tools,.meta-message {justify-content:space-between;padding:14px 20px;flex:none}
header button {border:none;background:transparent}
h2,p {margin:0}
h2 {font-size:1.3em;margin-bottom:5px}
p,small,.meta-tools,footer span {color:var(--ui-muted);line-height:1.6}
.meta-tools {background:var(--ui-surface);padding-block:8px}
.meta-list {min-height:0;overflow:auto;padding-inline:20px;overscroll-behavior:contain}
article {display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr);gap:20px;padding-block:18px;align-items:flex-start}
article+article,footer {border-top:1px solid var(--ui-line)}
.meta-before {align-items:flex-start;line-height:1.6}
.meta-before input {margin-top:3px}
small {display:block;font-size:.92em}
.meta-fields {display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:8px}
.meta-fields label:not(.meta-cover) {display:grid;gap:4px}
.meta-fields input:not([type=checkbox]) {width:100%;min-width:0}
.meta-fields small,.meta-cover {grid-column:1/-1}
.meta-cover img {width:40px;height:54px;object-fit:contain}
input[type=checkbox] {flex:none;width:16px;height:16px;accent-color:var(--ui-accent)}
footer span {margin-right:auto}
footer button {flex:none}
@media(max-width:720px){article,.meta-fields {grid-template-columns:1fr;gap:8px}}
</style>
