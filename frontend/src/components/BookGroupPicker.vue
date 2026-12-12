<script setup lang="ts">
import {computed,nextTick,ref} from 'vue'
import {ChevronDown,Search} from 'lucide-vue-next'
import {normalize} from '../book_shelf'
import {cycleDialogFocus} from '../shelf_layout'
import type {BookGroup} from '../book_types'

const props=defineProps<{groups:BookGroup[];purpose:'导入'|'书籍';disabled?:boolean}>()
const selected=defineModel<string[]>({required:true})
const sheet=ref<HTMLDialogElement>(),choices=ref<HTMLElement>()
const draft=ref<string[]>([]),query=ref(''),onlySelected=ref(false)
const names=computed(()=>props.groups.filter(g=>selected.value.includes(g.id)).map(g=>g.name))
const visible=computed(()=>{
  const term=normalize(query.value)
  return props.groups.filter(g=>(!onlySelected.value||draft.value.includes(g.id))&&(!term||normalize(g.name).includes(term)))
})
async function open(){
  draft.value=[...selected.value]
  query.value=''
  onlySelected.value=false
  await nextTick()
  sheet.value?.showModal()
  choices.value?.scrollTo(0,0)
}
async function clear(){
  onlySelected.value=false
  draft.value=[]
  await nextTick()
  sheet.value?.querySelector<HTMLInputElement>('input:enabled')?.focus()
}
function hasDraft(){
  return !!sheet.value?.open&&(draft.value.length!==selected.value.length||
    draft.value.some(id=>!selected.value.includes(id)))
}
defineExpose({hasDraft})
function apply(){
  selected.value=[...draft.value]
  sheet.value?.close()
}
</script>

<template>
  <button type="button" class="pick-book-groups" :disabled="disabled" :aria-label="'选择'+purpose+'分组'" aria-haspopup="dialog"
    :title="names.join('、')" @click="open">
    <span>{{names.length>1?names.length+' 个分组':names[0]||'不加入分组'}}</span><ChevronDown/>
  </button>
  <dialog ref="sheet" class="book-groups" :class="{searchable:groups.length>6}" aria-modal="true"
    :aria-label="'选择'+purpose+'分组'" @keydown.tab.stop="cycleDialogFocus" @keydown.esc.stop>
    <header>
      <h2>加入分组</h2>
      <button class="quiet" :aria-pressed="onlySelected" :disabled="!onlySelected&&!draft.length"
        @click="onlySelected=!onlySelected;query='';choices?.scrollTo(0,0)">{{onlySelected?'查看全部':'查看已选 '+draft.length}}</button>
    </header>
    <label v-if="groups.length>6" class="find-group">
      <Search/><input v-model="query" type="search" autofocus :aria-label="'查找'+purpose+'分组'" placeholder="查找分组" @input="choices?.scrollTo(0,0)">
    </label>
    <div ref="choices" class="group-choices">
      <label v-for="g in visible" :key="g.id">
        <input v-model="draft" type="checkbox" :value="g.id" :disabled="draft.length>=200&&!draft.includes(g.id)">
        <span :title="g.name">{{g.name}}</span>
      </label>
      <p v-if="!visible.length">{{onlySelected&&!draft.length?'还没有选择分组':'没有匹配的分组'}}</p>
    </div>
    <p v-if="draft.length>=200" role="status">最多选择 200 个分组</p>
    <footer>
      <button class="quiet" :disabled="!draft.length" @click="clear">清空选择</button>
      <span class="books-grow"></span>
      <button @click="sheet?.close()">取消</button>
      <button class="primary" :disabled="disabled||draft.length>200" @click="apply">确认分组</button>
    </footer>
  </dialog>
</template>

<style scoped>
button.pick-book-groups{
  display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0;flex:1;
  background:var(--ui-control);color:var(--ui-ink);min-height:34px;height:34px;
  font-size:13px;border:1px solid var(--ui-line);border-radius:6px;padding:0 10px
}
.pick-book-groups svg{color:var(--ui-muted)}
.pick-book-groups span,.group-choices span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.book-groups{
  color:var(--ui-ink);background:var(--ui-control);padding:0;margin:auto;
  width:min(390px,92vw);max-height:min(530px,90dvh);overflow:hidden;font-size:14px;
  border:1px solid var(--ui-line);border-radius:12px;box-shadow:0 16px 52px #0002
}
.book-groups[open]{display:flex;flex-direction:column}
.book-groups.searchable{height:min(530px,90dvh)}
.book-groups::backdrop{background:#10181566}
.book-groups header,.book-groups footer{display:flex;align-items:center;gap:10px;flex:none;padding:13px 20px}
.book-groups header{justify-content:space-between}
.book-groups header h2{font-size:17px;margin:0}
.book-groups footer{border-top:1px solid var(--ui-line)}
.book-groups button{font-size:14px;min-height:34px}
.book-groups button.quiet{border:0;background:none;box-shadow:none;color:var(--ui-accent);font-size:13px;padding:4px 7px}
.book-groups button.quiet:enabled:hover{background:var(--ui-hover)}
.book-groups button.quiet[aria-pressed=true]{color:var(--ui-accent);background:var(--chosen)}
.book-groups label{display:flex;align-items:center;flex-direction:row;gap:9px;margin:0;font-size:14px}
.book-groups .find-group{margin:0 20px 8px;flex:none;border:1px solid var(--ui-line);border-radius:6px;color:var(--ui-muted);height:34px;padding:0 9px}
.book-groups .find-group:focus-within{border-color:var(--ui-accent)}
.book-groups input[type=search]{background:transparent;padding:0;border:0;outline:0;flex:1;width:100%;height:28px;min-height:0;min-width:0;box-shadow:none;font-size:14px}
.group-choices{flex:auto;overflow:auto;overscroll-behavior:contain;padding:0 10px 10px}
.group-choices label{padding:9px 10px;border-radius:5px;cursor:pointer}
.group-choices label:hover{background:var(--ui-surface)}
.group-choices input[type=checkbox]{width:15px;height:15px;padding:0;min-width:15px;min-height:15px;margin:0;accent-color:var(--ui-accent);cursor:pointer}
.book-groups p{color:var(--ui-muted);margin:14px 20px}
</style>
