<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {X} from 'lucide-vue-next'

const props=defineProps<{
  kind:'分类'|'分组'
  original?:string
  hint:string
  removal?:string
  busy:boolean
  error:string
  saveLabel:string
  comic?:boolean
}>()
const name=defineModel<string>({required:true})
const emit=defineEmits<{close:[];save:[];remove:[]}>()
const modal=ref<HTMLDialogElement>()
const input=ref<HTMLInputElement>()
const back=ref<HTMLButtonElement>()
const confirm=ref(false)
const heading=computed(()=>(confirm.value?'删除':props.original?'管理':'新建')+props.kind)

function close(){
  if(!props.busy)emit('close')
}
async function changeStep(remove:boolean){
  confirm.value=remove
  await nextTick()
  if(remove)back.value?.focus()
  else input.value?.select()
}
function save(){
  if(!props.busy&&!confirm.value&&name.value.trim())emit('save')
}
function keepFocus(e:KeyboardEvent){
  if(e.defaultPrevented||!modal.value)return
  const items=Array.from(modal.value.querySelectorAll<HTMLElement>('button:enabled,input:enabled'))
    .filter(n=>n.tabIndex>=0&&n.getClientRects().length)
  const first=items[0],last=items[items.length-1]
  if(!first||(e.shiftKey?first:last)!==document.activeElement)return
  e.preventDefault()
  const target=e.shiftKey?last:first
  target.focus()
}
onMounted(()=>{
  modal.value?.showModal()
  input.value?.select()
})
onBeforeUnmount(()=>modal.value?.close())
</script>

<template>
  <dialog ref="modal" class="folder-editor" :aria-label="heading" aria-modal="true"
    @cancel.prevent="close" @keydown.tab="keepFocus">
    <header>
      <h2>{{heading}}</h2>
      <button type="button" class="icon" :aria-label="'关闭'+kind+'编辑'" :disabled="busy" @click="close"><X/></button>
    </header>
    <form @submit.prevent="save">
      <div v-if="!confirm" class="folder-fields">
        <label>{{kind}}名称
          <input ref="input" v-model="name" :aria-label="comic?'名称':kind+'名称'"
            :maxlength="comic?60:100" autocomplete="off" :disabled="busy" autofocus/>
        </label>
        <slot/>
        <p class="folder-hint">{{hint}}</p>
      </div>
      <div v-else class="folder-fields">
        <strong>确认删除「{{original}}」？</strong>
        <p class="folder-hint">{{removal}}</p>
      </div>
      <p v-if="error" role="alert" class="folder-error">{{error}}</p>
      <footer v-if="!confirm">
        <button v-if="original" type="button" class="folder-remove" :disabled="busy" @click="changeStep(true)">删除{{kind}}</button>
        <button type="button" :disabled="busy" @click="close">取消</button>
        <button type="submit" class="primary" :disabled="busy||!name.trim()">{{saveLabel}}</button>
      </footer>
      <footer v-else>
        <button ref="back" type="button" :disabled="busy" @click="changeStep(false)">返回</button>
        <button type="button" class="danger" :disabled="busy" @click="emit('remove')">确认删除{{kind}}</button>
      </footer>
    </form>
  </dialog>
</template>
