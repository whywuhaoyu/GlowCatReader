<script setup lang="ts">
import {computed,ref} from 'vue'
import {Bookmark,Copy,Download,FileInput} from 'lucide-vue-next'
import {commitCovers,coverDesign,styleOnly,validChoice,type CoverChoice,type CoverTemplate} from '../cover_design'
import {editionNames,editionPrints} from '../edition_art'
const props=defineProps<{choice:CoverChoice;busy:boolean}>()
const emit=defineEmits<{use:[choice:CoverChoice];busy:[value:boolean]}>()
const templates=computed(()=>coverDesign.value.templates||[])
const recent=computed(()=>coverDesign.value.recent||[])
const name=ref(''),selected=ref(''),hint=ref(''),input=ref<HTMLInputElement>()
const current=computed(()=>templates.value.find(v=>v.name===selected.value))
function pick(row?:CoverTemplate){
  if(!row)return
  emit('use',{...row.choice})
  name.value=selected.value=row.name
  hint.value=''
}
function description(c:CoverChoice){
  return [editionNames[c.edition||1],c.edition&&c.edition!==1?editionPrints[c.edition][c.print||0]:''].filter(Boolean).join(' · ')
}
async function write(rows:CoverTemplate[],target:string){
  if(props.busy)return
  emit('busy',true)
  try{
    const saved=await commitCovers({templates:rows})
    selected.value=name.value=target
    hint.value=saved?'模板已保存。':'模板已保存在本机，书库同步待重试。'
  }catch(e){hint.value=(e as Error).message}
  finally{emit('busy',false)}
}
function save(replace:boolean){
  const title=name.value.trim()
  if(!title){hint.value='请为模板取个名字。';return}
  const row={name:title,choice:styleOnly(props.choice)}
  const index=templates.value.findIndex(t=>t.name===selected.value)
  const list=[...templates.value]
  if(index>=0&&replace)list.splice(index,1,row)
  else list.push(row)
  void write(list,title)
}
function duplicate(){
  if(!current.value)return
  const row={name:current.value.name.slice(0,31)+' 副本',choice:{...current.value.choice}}
  void write([...templates.value,row],row.name)
}
function exportOne(){
  if(!current.value)return
  const item={name:current.value.name,choice:styleOnly(current.value.choice)}
  const href=URL.createObjectURL(new Blob([JSON.stringify({version:1,...item},null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=href;link.download='光猫装帧.json';link.click()
  window.setTimeout(()=>URL.revokeObjectURL(href),30000)
}
async function readFile(){
  const file=input.value?.files?.[0]
  if(!file)return
  try{
    if(file.size>16384)throw Error()
    const data=JSON.parse(await file.text())
    if(data?.version!==1||!validChoice(data.choice)||typeof data.name!=='string'||!data.name.trim()||data.name.length>36)throw Error()
    name.value=data.name;selected.value=''
    emit('use',styleOnly(data.choice));hint.value='已导入预览。确认后另存模板。'
  }catch{hint.value='无法读取模板，请选择光猫导出的 JSON 文件。'}
  finally{if(input.value)input.value.value=''}
}
</script>
<template>
  <details class="press-presets">
    <summary>我的装帧方案</summary>
    <div v-if="recent.length" class="press-row">
      <span>最近使用</span><button v-for="(c,i) in recent" :key="i" @click="emit('use',c)">{{description(c)}}</button>
    </div>
    <label v-if="templates.length">个人模板
      <select v-model="selected" @change="pick(current)">
        <option value="">新建模板</option><option v-for="t in templates" :key="t.name" :value="t.name">{{t.name}}</option>
      </select>
    </label>
    <input v-model="name" maxlength="36" aria-label="模板名称" placeholder="模板名称">
    <div class="press-row">
      <button :disabled="busy" @click="save(false)"><Bookmark/>{{current?'另存':'收藏当前样式'}}</button>
      <button v-if="current" :disabled="busy" @click="save(true)">更新名称和样式</button>
      <button v-if="current" :disabled="busy" @click="duplicate"><Copy/>复制</button>
      <button v-if="current" :disabled="busy" @click="exportOne"><Download/>导出</button>
      <button :disabled="busy" @click="input?.click()"><FileInput/>导入</button>
      <input ref="input" hidden type="file" accept=".json,application/json" @change="readFile">
    </div>
    <small>仅保存版式与材质。书名、作者、卷号、照片和私人题字留在原书。</small>
    <p v-if="hint" role="status">{{hint}}</p>
  </details>
</template>
