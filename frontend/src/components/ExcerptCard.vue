<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {X} from 'lucide-vue-next'
import {native} from '../api'
import {cardNames,drawCard,paginateCard,papers,type CardCopy} from '../card_art'
import AppSelect from './AppSelect.vue'
const props=defineProps<{title:string;author:string;quote:string;date:string;memo:string;source:string}>()
const emit=defineEmits<{close:[]}>()
const canvas=ref<HTMLCanvasElement>(),sheet=ref<HTMLDialogElement>()
const initial:CardCopy={title:props.title,author:props.author,quote:props.quote,date:props.date,memo:props.memo,source:props.source,paper:'',font:0}
const form=ref({...initial}),discard=ref<HTMLDialogElement>()
const measure=document.createElement('canvas').getContext('2d')!
const page=ref(0),saved=ref(new Set<number>())
const fonts=['宋体','黑体','楷体'].map((label,value)=>({label,value}))
const current=ref(1),valid=ref(false),status=ref(''),busy=ref(false),variants:HTMLCanvasElement[]=[]
const pages=computed(()=>paginateCard(measure,current.value,form.value))
const state=computed(()=>pages.value[page.value])
function close(){
 if(busy.value)return
 const changed=current.value!==1||Object.keys(initial).some(k=>initial[k as keyof CardCopy]!==form.value[k as keyof CardCopy])
 if(changed&&(!pages.value.length||saved.value.size!==pages.value.length)){discard.value?.showModal();return}
 emit('close')
}
function savedPage(){
 saved.value.add(page.value)
 status.value=pages.value.length>1?'已保存第 '+(page.value+1)+' 张，共保存 '+saved.value.size+' / '+pages.value.length+' 张。':'摘录卡已保存到本机。'
}
let handle=0
function render(){
 if(!canvas.value)return
 const copy=state.value
 valid.value=!!copy&&drawCard(canvas.value,current.value,copy)
 if(!valid.value)canvas.value.getContext('2d')?.clearRect(0,0,canvas.value.width,canvas.value.height)
 const sample={...form.value,paper:'',quote:Array.from(form.value.quote.slice(0,200)).slice(0,64).join(''),memo:''}
 variants.forEach((target,i)=>{
  if(target)drawCard(target,i,paginateCard(measure,i,sample)[0]??{...sample,quote:'',source:''},true)
 })
}
watch([form,current],()=>{page.value=0;saved.value.clear()},{deep:true})
watch([form,current,page],()=>{status.value='';cancelAnimationFrame(handle);handle=requestAnimationFrame(render)},{deep:true,flush:'post'})
onMounted(()=>{sheet.value?.showModal();render()})
onBeforeUnmount(()=>{cancelAnimationFrame(handle);discard.value?.close();sheet.value?.close()})
async function save(){
 render()
 if(!canvas.value||!valid.value||busy.value)return
 busy.value=true;status.value=''
 try{
  const png=await new Promise<Blob>((resolve,reject)=>canvas.value!.toBlob(blob=>blob?resolve(blob):reject(),'image/png'))
  const name=Array.from(form.value.title.replace(/[<>:"/\\|?*\x00-\x1f]/g,'').trim()).slice(0,48).join('')
  const label=['摘录卡',name,form.value.date,pages.value.length>1?'第'+(page.value+1)+'张-共'+pages.value.length+'张':''].filter(Boolean).join('-')
  if(window.__TAURI__){
   const result=await native<boolean>('save_excerpt_image',{filename:label,png:Array.from(new Uint8Array(await png.arrayBuffer()))})
   if(result)savedPage()
   else status.value='已取消保存。'
  }else{
   const href=URL.createObjectURL(png),a=document.createElement('a')
   a.href=href;a.download='光猫阅读-'+label+'.png';a.click()
   setTimeout(()=>URL.revokeObjectURL(href),2000)
   saved.value.add(page.value)
   status.value='已发起第 '+(page.value+1)+' 张的 PNG 下载。'
  }
 }catch{status.value='未能保存图片，请检查目录与可用空间。'}
 finally{busy.value=false}
}
</script>
<template>
 <dialog ref="sheet" class="card-dialog" aria-label="摘录卡片" @cancel.prevent.stop="close" @keydown.stop @click.self="close">
  <div class="card-paper">
   <canvas ref="canvas" :aria-label="cardNames[current]+(state?.counter?' · '+state.counter:'')" v-show="valid"/>
   <p v-if="!valid">调整文字后将在这里预览。</p>
   <nav class="card-pages" aria-label="摘录卡分页" v-if="pages.length>1">
    <button :disabled="busy||page===0" @click="page--">上一张</button>
    <span aria-live="polite">{{page+1}} / {{pages.length}}{{saved.has(page)?' · 已保存':''}}</span>
    <button :disabled="busy||page+1>=pages.length" @click="page++">下一张</button>
   </nav>
   <div class="card-chooser">
    <button v-for="(name,i) in cardNames" :key="name" :disabled="busy" :aria-pressed="i===current" @click="current=i;form.paper=''">
     <canvas :ref="el=>{if(el)variants[i]=el as HTMLCanvasElement}"/>{{name}}
    </button>
   </div>
  </div>
  <form @submit.prevent="save" class="note-edit">
   <header><h2>摘录卡片</h2><button type="button" autofocus :disabled="busy" aria-label="关闭摘录卡" @click="close"><X/></button></header>
   <fieldset :disabled="busy"><label>摘录文字<textarea rows="4" v-model="form.quote"/></label>
   <label>书名<input v-model="form.title"></label><label>作者<input v-model="form.author"></label>
   <label>出处<input v-model="form.source"></label>
   <label>日期<input v-model="form.date" type="date"></label>
   <label>感想<textarea v-model="form.memo" rows="2"/></label>
   <label>字体<AppSelect label="摘录字体" v-model="form.font" :options="fonts" :disabled="busy"/></label>
   <label>纸色<input type="color" :value="form.paper||papers[current]" @input="form.paper=($event.target as HTMLInputElement).value"></label>
   </fieldset>
   <div class="card-save">
   <p role="status">{{valid?(status||(pages.length>1?'已按当前版式分页。每次保存一张，原笔记不变。':'只修改这张卡片，保留原笔记。')):!form.quote.trim()?'请填写摘录文字。':'书名、作者或出处太长，请缩短或切换版式。'}}</p>
   <button class="ls-primary" :disabled="!valid||busy">{{busy?'正在保存…':pages.length>1?'保存第 '+(page+1)+' 张 PNG':'保存 PNG 到本机'}}</button>
   </div>
  </form>
  <dialog ref="discard" aria-label="取消制作摘录卡" class="card-discard" @cancel.stop @keydown.stop>
   <h3>还有卡片更改没有保存</h3>
   <p>已导出的图片和原笔记会保留。</p>
   <button autofocus @click="discard?.close()">继续制作</button>
   <button @click="emit('close')">放弃卡片更改</button>
  </dialog>
 </dialog>
</template>
<style scoped>
.card-dialog[open]{margin:auto;background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:8px;display:grid;grid-template-columns:minmax(0,1fr) clamp(260px,26vw,370px);width:min(96vw,1390px);height:min(94vh,900px);padding:0;overflow:hidden}
.card-dialog::backdrop{background:#11191988}
.card-paper{display:flex;flex-direction:column;align-items:center;justify-content:safe center;gap:2vh;min-height:0;overflow:auto;overscroll-behavior:contain;padding:18px 16px}
.card-paper>canvas{flex:none;width:min(90%,64vh);height:auto;box-shadow:0 10px 20px #211a1426}
.card-pages{display:flex!important;align-items:center;justify-content:center;gap:12px;border:0!important;margin:0!important}
.card-pages span{font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--ui-muted)}
.card-pages button{border:1px solid var(--ui-line);min-height:32px}
.card-discard{margin:auto;max-width:min(420px,90vw);background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:var(--radius-control);padding:20px}
.card-discard::backdrop{background:#11191988}
.card-discard p{margin:10px 0 16px}
.card-discard button{border:1px solid var(--ui-line);margin-right:8px}
.card-dialog fieldset{min-width:0;display:grid;gap:12px;padding:0;margin:0;border:0}
.card-chooser{width:100%;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.card-chooser button{padding:5px 7px;display:flex;flex-direction:column;align-items:center;font:14px var(--ink-serif)}
.card-chooser button canvas{width:min(100%,20vh);height:auto;box-shadow:2px 3px 6px #120c081f}
.card-dialog form{min-height:0;overflow:hidden;padding:20px;border-left:1px solid var(--ui-line);gap:11px}
.card-dialog form fieldset{min-height:0;overflow:auto;overscroll-behavior:contain;padding:3px 5px 6px 3px;scrollbar-width:thin;scroll-padding-block:6px}
.card-dialog .card-save{display:grid;gap:9px;flex:none;border-top:1px solid var(--ui-line);padding-top:10px}
.card-dialog .card-save button{min-height:36px}
.card-dialog .card-save p{margin:0}
.card-dialog form header{flex:none;background:var(--ui-page);padding:0 0 6px;display:flex;align-items:center;justify-content:space-between}
.card-dialog input[type=color]{height:36px}
.card-dialog form textarea{resize:vertical;min-height:68px}
.card-dialog p{font-size:13px;color:var(--ui-muted)}
@media(max-height:670px){.card-paper>canvas{width:min(90%,59vh)}.card-chooser button canvas{width:min(100%,18vh)}}
</style>
