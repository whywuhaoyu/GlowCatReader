<script setup lang="ts">
import {onBeforeUnmount,ref} from 'vue'
import {api} from '../api'
import {canShow} from '../privacy'
import type {NetworkBook} from '../online'

const dialog=ref<HTMLDialogElement>(),list=ref<HTMLTextAreaElement>()
const titles=ref(''),count=ref(0),copyResult=ref('')
let resolveChoice:((ok:boolean)=>void)|undefined,closed=false
function decide(ok:boolean){
  dialog.value?.close()
  resolveChoice?.(ok);resolveChoice=undefined
}
async function confirm(ids:string[]){
  const affected=new Set(ids)
  const {items}=await api<{items:NetworkBook[]}>('/online-books')
  if(closed)return false
  const books=items.filter(b=>affected.has(b.source_id)&&b.follow&&!b.removed)
  if(!books.length)return true
  count.value=books.length
  titles.value=books.map(b=>!canShow(b,'novel','notice')?'私密作品':b.source_name+' · 《'+b.title+'》'+(b.author?' · '+b.author:'')).join('\n')
  copyResult.value=''
  dialog.value?.showModal()
  return new Promise<boolean>(resolve=>{resolveChoice=resolve})
}
async function copy(){
  try{await navigator.clipboard.writeText(titles.value);copyResult.value='已复制书名清单。'}
  catch{list.value?.select();copyResult.value='已选中清单，按 Ctrl+C 复制。'}
}
onBeforeUnmount(()=>{closed=true;decide(false)})
defineExpose({confirm})
</script>

<template>
  <dialog class="ui new-work" ref="dialog" aria-label="核对受影响的追更" @cancel.prevent="decide(false)">
    <section class="sheet">
      <header class="sheet-top"><h2>将暂停 {{count}} 本书的更新检查</h2></header>
      <div class="sheet-body">
        <p>停用来源会暂停相关下载。已下载的章节仍可阅读，重新启用后仍保留逐书追更设置。</p>
        <textarea ref="list" readonly :value="titles" :rows="Math.min(8,count+1)" aria-label="将暂停追更的书名清单"/>
        <button @click="copy">复制书名清单</button><small role="status">{{copyResult}}</small>
      </div>
      <footer class="sheet-actions">
        <button autofocus @click="decide(false)">取消</button>
        <button class="primary" @click="decide(true)">确认停用并保留追更</button>
      </footer>
    </section>
  </dialog>
</template>
