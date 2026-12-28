<script setup lang="ts">
import {computed,ref} from 'vue'
import {Pin,RotateCcw} from 'lucide-vue-next'
import {catalogue,canUndo,placeWorks,undoLayout,workKey,profile,type Work,type Pose} from '../catalogue'
import type {Family} from '../privacy'
import {study,updateStudy} from '../study'
import RecentCover from './RecentCover.vue'
const props=defineProps<{works:Work[];family:Family;current?:Work;ready:boolean}>()
const emit=defineEmits<{apply:[id:string]}>()
const plan=computed(()=>catalogue.value[props.family])
const ordered=computed(()=>{
 const rank=new Map(plan.value.order.map((key,i)=>[key,i]))
 return props.works.slice().sort((a,b)=>(rank.get(workKey(a))??Infinity)-(rank.get(workKey(b))??Infinity))
})
const picked=ref<string[]>(props.current&&props.works.includes(props.current)?[workKey(props.current)]:[])
const dragging=ref(false),over=ref(''),at=ref(1),page=ref(1),message=ref(''),query=ref('')
const poseNames={front:'正面',spine:'书脊',stack:'横放'}
const entries=computed(()=>ordered.value.map((work,i)=>({work,id:workKey(work),slot:i+1}))
 .filter(row=>row.work.title.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
const slice=48,last=computed(()=>Math.max(1,Math.ceil(entries.value.length/slice)))
const pins=computed(()=>new Set(plan.value.fixed))
const isFixed=computed(()=>picked.value.length>0&&picked.value.every(k=>pins.value.has(k)))
const series=computed(()=>{
 const first=ordered.value.find(w=>workKey(w)===picked.value[0])
 return first&&profile(first).series
})
function chooseSeries(){picked.value=ordered.value.filter(w=>profile(w).series===series.value).map(workKey)}
function change(patch:{at?:number;fixed?:boolean;pose?:Pose;auto?:boolean}){
 if(!props.ready)return
 if(patch.at!==undefined&&picked.value.some(k=>pins.value.has(k))){message.value='所选作品已固定，请先解除固定。';return}
 if(patch.at!==undefined&&(!Number.isInteger(patch.at)||patch.at<1||patch.at>ordered.value.length)){message.value='请输入有效位置。';return}
 if(!placeWorks(props.family,ordered.value,picked.value,patch)){message.value='本次整理未保存。';return}
 message.value=patch.auto?'已恢复自动排列':'摆放已保存'
 if(patch.at!==undefined&&!query.value)page.value=Math.ceil(patch.at/slice)
}
function drag(e:DragEvent,id:string){
 if(pins.value.has(id)||!props.ready){e.preventDefault();return}
 if(!picked.value.includes(id))picked.value=[id]
 if(e.dataTransfer){e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','光猫书架')}
 dragging.value=true
}
function drop(n:number){if(dragging.value)change({at:n});over.value='';dragging.value=false}
function view(){
 if(plan.value.manual)updateStudy(props.family,{physical:true,poses:true,selected:picked.value[0]?.replace(/^(book|comic)-/,'')||study.value[props.family].selected})
 emit('apply','')
}
</script>
<template>
 <section class="cat-placement">
  <div class="cat-actions">
   <h3>手动摆放</h3>
   <label>查找<input v-model="query" type="search" placeholder="作品名" @input="page=1"></label>
   <button :disabled="!ready||!canUndo(family)" @click="message=undoLayout(family)?'已撤销上次整理':'无法撤销'"><RotateCcw/>撤销</button>
   <button :disabled="!ready||!plan.manual" @click="change({auto:true})">恢复自动排列</button>
  </div>
  <p>拖到另一部作品上调整位置。也可选中多部，输入序号跨层移动。固定的作品保留原位。</p>
  <div class="cat-actions">
   <button v-for="(name,p) in poseNames" :key="p" :disabled="!ready||!picked.length" @click="change({pose:p})">{{name}}</button>
   <button :disabled="!ready||!picked.length" @click="change({fixed:!isFixed})"><Pin/>{{isFixed?'解除固定':'固定位置'}}</button>
   <button v-if="series" @click="chooseSeries">选中整套</button>
   <label>移到第 <input v-model.number="at" aria-label="指定位置" type="number" min="1" :max="ordered.length" @keydown.enter.prevent="picked.length&&change({at})"> 位</label>
   <button :disabled="!ready||!picked.length" @click="change({at})">移动</button>
   <button @click="picked=[]" :disabled="!picked.length">取消选择 {{picked.length}}</button>
  </div>
  <div class="cat-slots cat-scroll">
   <button v-for="{work,id,slot} in entries.slice((page-1)*slice,page*slice)" :key="id" :title="work.title" :draggable="ready&&!pins.has(id)" :class="{over:over===id}" :aria-pressed="picked.includes(id)"
    @dragstart.stop="drag($event,id)" @dragover.prevent.stop="dragging&&(over=id)" @dragend="over='';dragging=false" @drop.stop.prevent="drop(slot)"
    @click="picked=picked.includes(id)?picked.filter(k=>k!==id):[...picked,id]">
    <small>{{slot}} · {{poseNames[plan.pose[id]]||'随书房'}} <Pin v-if="pins.has(id)"/></small>
    <RecentCover :item="work" local-only/><span>{{work.title}}</span>
   </button>
   <p v-if="!entries.length">没有可摆放的作品。</p>
  </div>
  <footer>
   <span role="status">{{message}}</span>
   <button v-if="last>1" :disabled="page<=1" @click="page--">上一组</button>
   <small v-if="last>1">{{page}} / {{last}}</small>
   <button v-if="last>1" :disabled="page>=last" @click="page++">下一组</button>
   <button class="cat-main" @click="view">回书架查看</button>
  </footer>
 </section>
</template>
