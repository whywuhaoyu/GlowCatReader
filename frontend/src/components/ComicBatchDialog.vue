<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {Plus,X} from 'lucide-vue-next'
import {cycleDialogFocus} from '../shelf_layout'

type Target='category'|'group_name'|'status'|'trashed'
type Comic={id:string;title:string;category:string;group_name:string;status:string;count:number;read_count:number;new_count:number}
const props=defineProps<{
  field:Target
  items:Comic[]
  folders:string[]
  busy:boolean
  error:string
}>()
const emit=defineEmits<{close:[];create:[];save:[ids:string[],value:string|boolean]}>()
const dialog=ref<HTMLDialogElement>()
const search=ref<HTMLInputElement>()
const cancel=ref<HTMLButtonElement>()
const labels={category:'移动到分类',group_name:'移至分组',status:'修改阅读状态',trashed:'移入回收站'}
const heading=computed(()=>labels[props.field])
const folder=computed(()=>props.field==='category'?'分类':props.field==='group_name'?'分组':'')
const query=ref('')
const trash=props.field==='trashed'
const counts=computed(()=>{
  const totals=new Map<string,number>()
  const field=props.field
  if(field!=='trashed')for(const item of props.items)totals.set(item[field],(totals.get(item[field])||0)+1)
  return totals
})
const target=ref<string|null>(counts.value.size===1?[...counts.value.keys()][0]:null)
const choices=computed(()=>{
  if(!folder.value)return [{value:'want',label:'想看'},{value:'reading',label:'在看'},{value:'done',label:'已看完'}]
  const needle=query.value.trim().toLocaleLowerCase()
  return [...props.folders,''].map(value=>({value,label:value||'未'+folder.value})).filter(item=>item.label.toLocaleLowerCase().includes(needle))
})
const changed=computed(()=>{
  const field=props.field
  if(field==='trashed')return props.items
  if(!choices.value.some(option=>option.value===target.value))return []
  return props.items.filter(item=>item[field]!==target.value)
})
const summary=computed(()=>{
  if(props.field==='trashed')return '可从回收站恢复。漫画文件和阅读记录都会保留。'
  if(!changed.value.length&&target.value!==null&&!query.value)return folder.value?'选择其他'+folder.value+'，或新建'+folder.value+'。':'选择要改成的状态。'
  if(folder.value)return '每部漫画只能属于一个'+folder.value+'，移动后会离开原'+folder.value+'。'
  if(target.value==='want'){
    const total=changed.value.reduce((n,c)=>n+c.read_count,0)
    return total?total+' 话将改为未读，保留上次阅读位置。':'保留上次阅读位置，所有章节标为未读。'
  }
  if(target.value==='done'){
    const unread=changed.value.reduce((n,c)=>n+c.count-c.read_count,0)
    const fresh=changed.value.reduce((n,c)=>n+c.new_count,0)
    return unread+' 话将标为已读'+(fresh?'，同时清除 '+fresh+' 话的更新标记':'')+'。'
  }
  return target.value==='reading'?'保留每一话的已读标记。':'选择状态后可核对章节标记的变化。'
})
function close(){if(!props.busy)emit('close')}
function submit(){
  const value=trash?true:target.value
  if(!props.busy&&value!==null&&changed.value.length)emit('save',changed.value.map(c=>c.id),value)
}
async function reveal(name?:string){
  if(name!==undefined){query.value='';target.value=name;await nextTick()}
  const row=dialog.value?.querySelector<HTMLInputElement>('input:checked')
  row?.closest('label')?.scrollIntoView({block:'center'})
  const first=dialog.value?.querySelector<HTMLElement>('input:enabled, .cm-create')
  const start=trash?cancel.value:name===undefined&&search.value?search.value:row||first
  start?.focus({preventScroll:true})
}
watch(()=>props.error,error=>{
  if(error)cancel.value?.focus()
},{flush:'post'})
onMounted(()=>{dialog.value?.showModal();void reveal()})
onBeforeUnmount(()=>dialog.value?.close())
defineExpose({reveal})
</script>

<template>
  <dialog ref="dialog" class="folder-editor cm-assignment" :aria-label="heading" aria-modal="true"
    @cancel.prevent="close" @keydown.tab="cycleDialogFocus">
    <header>
      <h2>{{heading}}</h2>
      <button type="button" class="icon" aria-label="关闭漫画整理" :disabled="busy" @click="close"><X/></button>
    </header>
    <div class="folder-fields">
      <p class="cm-summary" :title="items.length===1?items[0].title:''">{{items.length===1?items[0].title:'已选择 '+items.length+' 部漫画'}}</p>
      <ul v-if="trash&&items.length>1" class="cm-targets">
        <li v-for="c in items" :key="c.id">{{c.title}}</li>
      </ul>
      <template v-if="!trash">
        <input v-if="folder&&folders.length>6" ref="search" v-model="query" type="search" class="cm-target-search"
          :placeholder="'查找'+folder" :aria-label="'查找漫画'+folder" @keydown.enter.prevent>
        <div class="cm-targets" role="radiogroup" :aria-label="heading">
          <label v-for="item in choices" :key="item.value">
            <input v-model="target" type="radio" name="comic-target" :value="item.value" :aria-label="item.label" :disabled="busy">
            <span>{{item.label}}</span>
            <small v-if="counts.get(item.value)">{{counts.get(item.value)===items.length?'当前':counts.get(item.value)+' 部'}}</small>
          </label>
          <p v-if="!choices.length" class="cm-muted">未找到匹配的{{folder}}</p>
        </div>
        <button v-if="folder" class="cm-create" :disabled="busy" @click="emit('create')"><Plus/>新建{{folder}}</button>
      </template>
      <p class="cm-impact" aria-live="polite">{{summary}}</p>
      <p v-if="error" class="cm-error" role="alert">{{error}}</p>
    </div>
    <footer>
      <small v-if="changed.length&&!trash">将修改 {{changed.length}} 部</small>
      <button ref="cancel" :disabled="busy" @click="close">取消</button>
      <button class="primary" :disabled="busy||!changed.length" @click="submit">{{busy?'正在保存…':trash?'确认移入回收站':folder?'确认移动':'确认修改'}}</button>
    </footer>
  </dialog>
</template>
