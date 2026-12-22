<script setup lang="ts">
import {computed,ref} from 'vue'
import {api} from '../api'

type Candidate={store:string;generation?:string;stamp?:string;updated?:string;books?:number;bookmarks?:number;projects?:number;comics?:number;error?:string}
export type Recovery={candidates:Candidate[];selected:string}
const props=defineProps<{recovery:Recovery;busy:boolean}>()
const emit=defineEmits<{retry:[];close:[]}>()
const selection=ref(''),saving=ref(false),message=ref(''),saved=ref(props.recovery.selected)
const chosen=computed(()=>props.recovery.candidates.find(row=>row.store===selection.value&&!row.error))
async function confirm(){
  const row=chosen.value
  if(saving.value||props.busy||!row||message.value)return
  saving.value=true
  try{
    const result=await api<{selected:string}>('/recovery/select',{store:row.store,generation:row.generation,stamp:row.stamp})
    if(result.selected!==row.store)throw Error('未能核实选择结果。')
    saved.value=result.selected
  }catch{
    message.value='未能确认选择结果。请重新核对书库，或关闭后重新打开光猫阅读。'
  }finally{saving.value=false}
}
</script>

<template>
  <main class="ui panel library-recovery">
    <section v-if="saved" class="blank" role="status">
      <h1>已选定书库</h1>
      <p>关闭并重新打开光猫阅读，即可使用所选书库。其他书库仍保留在原位置。</p>
      <small>{{saved}}</small>
      <button class="primary" :disabled="busy" @click="emit('close')">关闭光猫阅读</button>
    </section>
    <section v-else class="recovery-content stack">
      <h1>请选择要继续使用的书库</h1>
      <p>找不到上次使用的书库记录。已有目录均保留，尚未创建新书库。请对照数量和目录编号选择，文件修改时间仅供参考。</p>
      <fieldset :disabled="busy||saving||!!message">
        <legend>本机书库</legend>
        <label v-for="row in recovery.candidates" :key="row.store" :class="{selected:selection===row.store}">
          <input v-model="selection" type="radio" name="library" :value="row.store" :disabled="!!row.error">
          <span>
            <strong v-if="row.error">{{row.error}}</strong>
            <strong v-else>本地图书 {{row.books}} 本 · 书签 {{row.bookmarks}} 个 · 漫画 {{row.comics}} 部 · 作品 {{row.projects}} 部</strong>
            <small v-if="row.updated">文件修改于 {{new Date(row.updated).toLocaleString('zh-CN',{hour12:false})}}</small>
            <small>目录编号 {{row.store}}</small>
          </span>
        </label>
      </fieldset>
      <p v-if="message" role="alert">{{message}}</p>
      <p v-else-if="!recovery.candidates.some(row=>!row.error)">没有可用的候选书库。请先保留原始目录，核对书库文件后重试。</p>
      <p v-else>确认后需要重新启动。如不确定，可直接关闭，不会更改书库。</p>
      <div class="row wrap">
        <button class="primary" :disabled="!chosen||busy||saving||!!message" @click="confirm">确认使用所选书库</button>
        <button :disabled="busy||saving" @click="emit('retry')">重新核对</button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.recovery-content{max-width:700px;margin:clamp(0px,4vh,48px) auto;line-height:1.65}
fieldset{border:0;padding:0;min-width:0;margin:0}
legend{padding:0;font-weight:600}
.library-recovery fieldset label{display:flex;flex-direction:row;align-items:center;gap:14px;text-align:left;padding:12px 16px;border:1px solid var(--ui-line);border-radius:var(--radius-card);margin-top:10px}
label:has(:enabled){cursor:pointer}
label.selected,label:focus-within{border-color:var(--ui-accent);background:var(--chosen)}
small{display:block;color:var(--ui-muted);overflow-wrap:anywhere}
@media(max-height:700px){
  .library-recovery{padding-block:16px}
  .recovery-content{margin-block:0;gap:10px;line-height:1.45}
  .library-recovery fieldset label{padding:8px 12px;margin-top:6px}
}
</style>
