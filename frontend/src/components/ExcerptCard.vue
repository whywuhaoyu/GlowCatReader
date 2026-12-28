<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {X} from 'lucide-vue-next'
import {native} from '../api'
import {cardNames,drawCard,papers} from '../card_art'
const props=defineProps<{title:string;author:string;quote:string;date:string;memo:string}>()
const emit=defineEmits<{close:[]}>()
const canvas=ref<HTMLCanvasElement>(),sheet=ref<HTMLDialogElement>()
const form=ref({title:props.title,author:props.author,quote:props.quote,date:props.date,memo:props.memo,paper:'',font:0})
const current=ref(1),valid=ref(false),status=ref(''),busy=ref(false),variants:HTMLCanvasElement[]=[]
const state=computed(()=>({...form.value,quote:form.value.quote.slice(0,600),title:form.value.title.slice(0,100),author:form.value.author.slice(0,80),memo:form.value.memo.slice(0,300)}))
let handle=0
function render(){
 if(!canvas.value)return
 valid.value=Object.entries(state.value).every(([k,v])=>form.value[k as keyof typeof form.value]===v)&&drawCard(canvas.value,current.value,state.value)
 variants.forEach((target,i)=>{if(target)drawCard(target,i,{...state.value,paper:''},true)})
}
watch([state,current],()=>{status.value='';cancelAnimationFrame(handle);handle=requestAnimationFrame(render)},{flush:'post'})
onMounted(()=>{sheet.value?.showModal();render()})
onBeforeUnmount(()=>{cancelAnimationFrame(handle);sheet.value?.close()})
async function save(){
 render()
 if(!canvas.value||!valid.value||busy.value)return
 busy.value=true;status.value=''
 try{
  const png=await new Promise<Blob>((resolve,reject)=>canvas.value!.toBlob(blob=>blob?resolve(blob):reject(),'image/png'))
  if(window.__TAURI__){
   const result=await native<boolean>('save_excerpt_image',{png:Array.from(new Uint8Array(await png.arrayBuffer()))})
   status.value=result?'摘录卡已保存到本机。':'已取消保存。'
  }else{
   const href=URL.createObjectURL(png),a=document.createElement('a')
   a.href=href;a.download='光猫阅读-'+cardNames[current.value]+'.png';a.click()
   setTimeout(()=>URL.revokeObjectURL(href),2000)
   status.value='已发起 PNG 下载。'
  }
 }catch{status.value='未能保存图片，请检查目录与可用空间。'}
 finally{busy.value=false}
}
</script>
<template>
 <dialog ref="sheet" class="card-dialog" aria-label="摘录卡片" @cancel.prevent.stop="!busy&&emit('close')" @keydown.stop>
  <div class="card-paper">
   <canvas ref="canvas" :aria-label="cardNames[current]"/>
   <div class="card-chooser">
    <button v-for="(name,i) in cardNames" :key="name" :aria-pressed="i===current" @click="current=i;form.paper=''">
     <canvas :ref="el=>{if(el)variants[i]=el as HTMLCanvasElement}"/>{{name}}
    </button>
   </div>
  </div>
  <form @submit.prevent="save" class="note-edit">
   <header><h2>摘录卡片</h2><button type="button" autofocus :disabled="busy" aria-label="关闭摘录卡" @click="emit('close')"><X/></button></header>
   <label>摘录文字<textarea rows="4" v-model="form.quote"/></label>
   <label>书名<input v-model="form.title"></label><label>作者<input v-model="form.author"></label>
   <label>日期<input v-model="form.date" type="date"></label>
   <label>感想<textarea v-model="form.memo" rows="2"/></label>
   <label>字体<select v-model="form.font"><option :value="0">宋体</option><option :value="1">黑体</option><option :value="2">楷体</option></select></label>
   <label>纸色<input type="color" :value="form.paper||papers[current]" @input="form.paper=($event.target as HTMLInputElement).value"></label>
   <p role="status">{{valid?(status||'只修改这张卡片，保留原笔记。'):'请填写摘录或缩短文字，确保完整放入卡片。'}}</p>
   <button class="ls-primary" :disabled="!valid||busy">保存 PNG 到本机</button>
  </form>
 </dialog>
</template>
<style scoped>
.card-dialog[open]{margin:auto;background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:8px;display:grid;grid-template-columns:minmax(0,1fr) clamp(260px,26vw,370px);width:min(96vw,1390px);height:min(94vh,900px);padding:0;overflow:hidden}
.card-dialog::backdrop{background:#11191988}
.card-paper{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3vh;min-height:0;overflow:auto;padding:18px 16px}
.card-paper>canvas{width:min(90%,70vh);height:auto;box-shadow:0 10px 20px #211a1426}
.card-chooser{width:100%;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.card-chooser button{padding:5px 7px;display:flex;flex-direction:column;align-items:center;font:14px var(--ink-serif)}
.card-chooser button canvas{width:min(100%,20vh);height:auto;box-shadow:2px 3px 6px #120c081f}
.card-dialog form{min-height:0;overflow:auto;padding:20px;border-left:1px solid var(--ui-line);gap:11px}
.card-dialog form header{position:sticky;z-index:2;top:-20px;background:var(--ui-page);padding:10px 0;display:flex;align-items:center;justify-content:space-between}
.card-dialog input[type=color]{height:36px}
.card-dialog form textarea{resize:vertical;min-height:68px}
.card-dialog p{font-size:13px;color:var(--ui-muted)}
@media(max-height:670px){.card-paper>canvas{width:min(90%,59vh)}.card-chooser button canvas{width:min(100%,18vh)}}
</style>
