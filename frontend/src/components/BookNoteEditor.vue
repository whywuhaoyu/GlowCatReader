<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {X} from 'lucide-vue-next'
import {ApiError} from '../api'
import type {BookDetail} from '../book_types'
import type {MaterialItem} from '../material_types'
import {date} from '../types'
import {requestId,workbenchApi,workbenchError,type ReadingDetail} from '../workbench'
import AppSelect from './AppSelect.vue'

const props=defineProps<{generation:string;book:BookDetail;questionId:string;answer:string}>()
const emit=defineEmits<{cancel:[];saved:[]}>()
const editor=ref<HTMLDialogElement>(),discard=ref<HTMLDialogElement>()
const field=ref<HTMLInputElement>()
const appendMode=ref<HTMLButtonElement>()
const mode=ref<'new'|'append'>('new')
const suffix=' · 阅读整理'
const initialTitle=Array.from(props.book.title).slice(0,200-suffix.length).join('')+suffix
const title=ref(initialTitle),body=ref(props.answer)
const notes=ref<MaterialItem[]>([]),target=ref(''),revision=ref<number|null>(null),ending=ref('')
const pending=ref(false),retry=ref(0),readError=ref(''),saveError=ref('')
const saving=ref(false),unconfirmed=ref(false)
const locked=computed(()=>saving.value||unconfirmed.value)
const submissionId=requestId()
const bookPath='/books/'+encodeURIComponent(props.book.id)+'/notes'
const options=computed(()=>[{value:'',label:'选择本书的笔记'},...notes.value.map(item=>({
  value:item.id,label:item.title,description:date(item.updated_at,'compact')
}))])
const targetNote=computed(()=>notes.value.find(item=>item.id===target.value))
const problem=computed(()=>{
  if(mode.value==='new'){
    if(!title.value.trim())return '请填写笔记名称。'
    if(Array.from(title.value.trim()).length>200)return '笔记名称最多 200 个字，请缩短后保存。'
  }
  if(!body.value.trim())return '请填写笔记内容。'
  return ''
})
const ready=computed(()=>!saving.value&&!problem.value&&(mode.value==='new'||
  (!pending.value&&targetNote.value&&revision.value!==null&&!readError.value)))

onMounted(()=>{editor.value?.showModal();field.value?.select()})
onBeforeUnmount(()=>{discard.value?.close();editor.value?.close()})

// 只列出本书关联的笔记。换了目标后，上一份笔记的修订号不能用于本次追加。
watch([mode,target,retry],async ([action,key],_,cleanup)=>{
  saveError.value=readError.value=ending.value=''
  revision.value=null
  pending.value=false
  if(action!=='append')return
  const controller=new AbortController()
  const {signal}=controller
  cleanup(()=>controller.abort())
  pending.value=true
  try{
    if(!key){
      const list=await workbenchApi<MaterialItem[]>(bookPath,undefined,signal)
      if(!signal.aborted)notes.value=list
    }else{
      const current=await workbenchApi<ReadingDetail>('/materials/'+encodeURIComponent(key)+'/reading',undefined,signal)
      if(signal.aborted)return
      if(current.material.id!==key||current.material.kind!=='note'||current.note_revision==null)
        throw new Error('目标笔记不可用，请重新选择。')
      revision.value=current.note_revision
      const tail=Array.from(current.body.trimEnd().slice(-160).replace(/\s+/g,' '))
      ending.value=(tail.length>48?'…':'')+tail.slice(-48).join('')
    }
  }catch(error){
    if(!signal.aborted)readError.value=workbenchError(error)
  }finally{
    if(!signal.aborted)pending.value=false
  }
})

async function save(){
  if(!ready.value)return
  const append=mode.value==='append'?targetNote.value:undefined
  saving.value=true
  saveError.value=''
  try{
    await workbenchApi(bookPath,{
      generation:props.generation,version:props.book.sha256,request_id:submissionId,question_id:props.questionId,
      title:append?.title??title.value.trim(),body:body.value,
      ...(append?{target_note_id:append.id,expected_revision:revision.value}:{})
    })
    emit('saved')
  }catch(error){
    if(error instanceof ApiError&&!error.responseComplete){
      unconfirmed.value=true
      saveError.value='尚未收到完整结果。点「核对保存」会用同一份内容核对，不会重复写入。'
    }else if(append&&error instanceof ApiError&&error.status===409){
      unconfirmed.value=false
      revision.value=null
      readError.value=workbenchError(error)
    }else{
      saveError.value=workbenchError(error)
    }
  }finally{
    saving.value=false
  }
}
function close(){
  if(saving.value)return
  if(unconfirmed.value||body.value!==props.answer||title.value!==initialTitle)discard.value?.showModal()
  else emit('cancel')
}
</script>

<template>
  <dialog ref="editor" class="note-editor" aria-labelledby="edit-note-title" aria-modal="true" @keydown.stop @cancel.prevent="close">
    <header>
      <h2 id="edit-note-title">整理笔记</h2>
      <button aria-label="关闭笔记编辑" :disabled="saving" @click="close"><X/></button>
    </header>
    <main>
      <div role="group" class="note-mode" aria-label="保存方式">
        <button :aria-pressed="mode==='new'" :disabled="locked" @click="mode='new'">新建笔记</button>
        <button ref="appendMode" :aria-pressed="mode==='append'" :disabled="locked" @click="mode='append'">追加到已有笔记</button>
      </div>
      <label v-if="mode==='new'">笔记名称
        <input ref="field" v-model="title" :readonly="locked" autocomplete="off" @input="saveError=''"/>
      </label>
      <div v-else class="note-target">
        <template v-if="notes.length">
          <span>选择笔记</span>
          <AppSelect v-model="target" :disabled="locked" :options="options" label="选择笔记" searchable/>
        </template>
        <div v-if="readError" class="note-problem" role="alert">
          <span>{{readError}}</span>
          <button :disabled="saving" @click="appendMode?.focus({preventScroll:true});retry++">重新读取</button>
        </div>
        <p v-else-if="pending" role="status">{{target?'正在核对笔记…':'正在查找本书的笔记…'}}</p>
        <p v-else-if="!notes.length">本书还没有关联笔记。切回「新建笔记」就能保存，编辑的内容会保留。</p>
        <p v-else-if="targetNote" class="note-ending" :title="ending">原文末尾　{{ending||'暂无正文'}}</p>
      </div>
      <label class="note-body">{{mode==='new'?'笔记内容':'追加内容'}}
        <textarea v-model="body" :readonly="locked" rows="6" spellcheck="false" @input="saveError=''"/>
      </label>
    </main>
    <footer>
      <p v-if="saveError||problem" role="alert">{{saveError||problem}}</p>
      <button @click="close" :disabled="saving">取消</button>
      <button class="primary" :disabled="!ready" @click="save">{{saving?'正在保存…':unconfirmed?'核对保存':mode==='new'?'保存笔记':'确认追加'}}</button>
    </footer>
  </dialog>
  <dialog ref="discard" class="note-discard" aria-labelledby="discard-note-title" aria-modal="true" @keydown.stop>
    <h2 id="discard-note-title">{{unconfirmed?'保存结果还未核对':'放弃笔记草稿？'}}</h2>
    <p>{{unconfirmed?'上次保存可能已经成功。关闭后请先查看本书的关联笔记，避免重复追加。':'关闭后，刚才对笔记的修改将丢失。原来的回答仍会保留。'}}</p>
    <footer>
      <button autofocus @click="discard?.close()">继续保留</button>
      <button @click="emit('cancel')">{{unconfirmed?'仍然关闭':'确认放弃'}}</button>
    </footer>
  </dialog>
</template>

<style scoped>
dialog {
  margin:auto;padding:0;border:1px solid var(--ui-line);border-radius:12px;background:var(--ui-control);
  box-shadow:0 14px 60px #0002;color:var(--ui-ink);font:14px/1.5 "Segoe UI","Microsoft YaHei UI",sans-serif;
  width:min(552px,calc(100vw - 48px));max-height:calc(100dvh - 48px);overflow-wrap:anywhere
}
dialog::backdrop {background:rgb(12 20 18 / 27%)}
.note-editor[open]{display:flex;flex-direction:column;height:min(560px,calc(100dvh - 48px));overflow:hidden}
header,footer,.note-mode,.note-problem {display:flex;align-items:center;gap:10px;flex:none}
header{justify-content:space-between;padding:13px 18px 13px 24px;border-bottom:1px solid var(--ui-line)}
h2,p {margin:0}
h2{font-size:17px}
header button{width:32px;height:32px;padding:0;display:grid;place-items:center;background:none;border:0;color:var(--ui-muted)}
header svg{width:17px;height:17px}
main{flex:1;min-height:0;display:flex;flex-direction:column;padding:16px 24px;gap:15px;overflow:auto;overscroll-behavior:contain}
.note-mode{background:var(--ui-surface);padding:3px;gap:3px;align-self:flex-start;border-radius:7px}
.note-mode button{height:30px;border:0;padding:0 12px;color:var(--ui-muted);background:transparent;font-size:13px}
.note-mode button[aria-pressed=true]{color:var(--ui-accent);background:var(--ui-control);font-weight:600;box-shadow:0 1px 3px #0001}
label,.note-target{display:flex;flex-direction:column;align-items:stretch;flex:none;min-width:0;gap:7px;font-size:13px}
.note-target :deep(.app-select){width:100%;min-width:0}
.note-target p{color:var(--ui-muted);line-height:1.55}
.note-ending{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
input,textarea{box-sizing:border-box;min-width:0;width:100%;padding:8px 11px;color:var(--ui-ink);border:1px solid var(--ui-line);background:var(--ui-control);font:inherit;font-size:14px;border-radius:6px}
input:focus,textarea:focus{border-color:var(--ui-accent);outline:none}
.note-body{flex:1;min-height:110px}
textarea{resize:none;flex:1;min-height:0;line-height:1.8}
footer{padding:13px 24px;border-top:1px solid var(--ui-line);justify-content:flex-end}
footer button,.note-problem button{flex:none}
footer p,.note-problem{font-size:13px;color:var(--danger,#af453b);margin-right:auto;max-height:5.8em;overflow:auto}
.note-problem{justify-content:space-between;margin:0}
.note-discard{width:min(420px,calc(100vw - 48px));padding:22px}
.note-discard p{margin:12px 0 20px;color:var(--ui-muted)}
.note-discard footer{padding:0;border:0}
@media(max-height:620px){
  .note-editor[open]{height:calc(100dvh - 30px);max-height:calc(100dvh - 30px)}
  main{gap:10px;padding-block:12px}
  header,footer{padding-block:9px}
}
</style>
