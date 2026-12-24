<script setup lang="ts">
import {onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {X} from 'lucide-vue-next'
import {workbenchApi, workbenchError, type ReadingDetail} from '../workbench'
import {date} from '../types'

const props=defineProps<{id:string}>()
const emit=defineEmits<{close:[]}>()
const dialog=ref<HTMLDialogElement>()
const note=ref<ReadingDetail>(),problem=ref(''),retry=ref(0)

onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
watch([()=>props.id,retry],async ([id],_,cleanup)=>{
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  problem.value=''
  note.value=undefined
  try{
    const current=await workbenchApi<ReadingDetail>('/materials/'+encodeURIComponent(id)+'/reading',undefined,controller.signal)
    if(controller.signal.aborted)return
    if(current.material.kind!=='note'||current.material.id!==id)throw new Error('笔记已变化，请关闭后重新打开。')
    note.value=current
  }catch(error){
    if(!controller.signal.aborted)problem.value=workbenchError(error)
  }
},{immediate:true})
</script>

<template>
  <dialog ref="dialog" class="book-note-preview" aria-modal="true" aria-labelledby="book-note-title"
    @click.self="emit('close')" @cancel.prevent="emit('close')" @keydown.stop>
    <div>
      <header>
        <div>
          <h2 id="book-note-title" :title="note?.material.title">{{note?.material.title||'关联笔记'}}</h2>
          <small v-if="note">更新于 {{date(note.material.updated_at,'compact')}}</small>
        </div>
        <button aria-label="关闭关联笔记" @click="emit('close')"><X/></button>
      </header>
      <section v-if="note" tabindex="0" aria-label="笔记内容">{{note.body||'这篇笔记暂无正文。'}}</section>
      <section v-else-if="problem" role="alert">{{problem}}<button @click="dialog?.focus({preventScroll:true});retry++">重新读取</button></section>
      <section v-else role="status">正在打开笔记…</section>
    </div>
  </dialog>
</template>

<style scoped>
.book-note-preview{
  width:min(620px,calc(100vw - 56px));max-height:calc(100dvh - 64px);overflow:hidden;
  border:1px solid var(--ui-line);border-radius:12px;background:var(--ui-control);
  box-shadow:0 12px 56px #0002;color:var(--ui-ink);font:inherit;padding:0;overflow-wrap:anywhere
}
.book-note-preview::backdrop{background:rgb(12 20 18 / 28%)}
.book-note-preview>div{display:flex;flex-direction:column;max-height:calc(100dvh - 68px)}
header{padding:18px 20px 16px 24px;display:flex;align-items:flex-start;justify-content:space-between;gap:16px;border-bottom:1px solid var(--ui-line)}
header>div{min-width:0}
h2{color:inherit;font-size:18px;line-height:1.5;margin:0;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;user-select:text}
small{display:block;color:var(--ui-muted);font-size:12px;margin-top:4px}
header button{display:grid;place-items:center;flex:none;width:32px;height:32px;padding:0;border:0;background:transparent;color:var(--ui-muted)}
header button:hover{background:var(--ui-surface);color:var(--ui-ink)}
header svg{width:17px;height:17px}
section{padding:20px 26px 26px;min-height:96px;font-size:15px;line-height:1.95;overflow:auto;overscroll-behavior:contain;white-space:pre-wrap;user-select:text}
section button{display:block;margin-top:14px}
</style>
