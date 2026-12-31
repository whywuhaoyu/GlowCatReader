<script setup lang="ts">
import {computed,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {Check,Plus,X} from 'lucide-vue-next'
import {catalogue,updateCollection,workFormat,workKey,type Work} from '../catalogue'
import {checkFiles} from '../library_health'
import RecentCover from './RecentCover.vue'
const props=defineProps<{works:Work[];ready:boolean;generation:string}>()
const emit=defineEmits<{dirty:[value:boolean];visit:[w:Work,detail?:boolean]}>()
const limit=ref(3),chosen=ref<string[]>([]),query=ref(''),title=ref('旅途书单')
const message=ref(''),busy=ref(false),saved=ref(''),more=ref(30)
const results=shallowRef(new Map<string,string[]>())
const byId=computed(()=>new Map(props.works.map(w=>[workKey(w),w])))
const items=computed(()=>chosen.value.flatMap(k=>byId.value.get(k)||[]))
const valid=computed(()=>Number.isInteger(limit.value)&&limit.value>=items.value.length&&limit.value>0&&limit.value<=50)
const savedKey=computed(()=>JSON.stringify([chosen.value,title.value.trim()]))
const dirty=computed(()=>chosen.value.length>0&&savedKey.value!==saved.value)
watch(dirty,v=>emit('dirty',v))
watch(query,()=>more.value=30)
const options=computed(()=>{
 const text=query.value.trim().toLocaleLowerCase()
 return props.works.filter(w=>!chosen.value.includes(workKey(w))&&(!text||[w.title,w.author,workFormat(w)].some(s=>s?.toLocaleLowerCase().includes(text))))
})
function toggle(w:Work){
 if(busy.value)return
 const id=workKey(w)
 if(chosen.value.includes(id))chosen.value=chosen.value.filter(k=>k!==id)
 else if(valid.value&&items.value.length<limit.value)chosen.value.push(id)
 results.value=new Map()
 message.value=''
}
let controller:AbortController|undefined
onBeforeUnmount(()=>controller?.abort())
watch([()=>props.generation,byId],()=>{
 controller?.abort();results.value=new Map()
 chosen.value=chosen.value.filter(k=>byId.value.has(k))
})
async function inspect(){
 if(busy.value||!items.value.length)return
 controller=new AbortController()
 const signal=controller.signal
 busy.value=true
 try{
  const total=items.value.length
  const found=await checkFiles(items.value,props.generation,signal,n=>message.value='正在核对 '+n+' / '+total)
  if(signal.aborted){message.value='检查已取消。';return}
  for(const k of chosen.value)if(!found.has(k))found.set(k,['检查未完成，请重试'])
  results.value=found
  const ok=[...found.values()].filter(err=>!err.length).length
  message.value=ok+' / '+total+' 部已核对，可离线阅读'+(ok===total?'。':'，其余请查看下方说明。')
 }catch{message.value=signal.aborted?'检查已取消。':'检查未完成，请核对文件后重试。'}finally{busy.value=false}
}
function save(){
 const name=title.value.trim()
 if(!name||!items.value.length||busy.value)return
 if(catalogue.value.lists.some(c=>c.name===name)){message.value='名称已使用，换个名字另存一份。';return}
 if(!updateCollection({id:crypto.randomUUID(),name,items:[...chosen.value],note:'',rules:[],any:false})){
  message.value='书单未保存，请检查本机可用空间。';return
 }
 saved.value=savedKey.value
 emit('dirty',false);message.value='已保存到「收藏与清单」。出发前可以再核对一次。'
}
</script>

<template>
 <section class="cat-scroll trip">
  <h3>如果只带{{limit===3?'三':valid?limit:'几'}}本书</h3>
  <p>挑几本准备在路上读的书，先检查本机原件和离线内容。只保存清单，不会代你下载。</p>
  <div class="cat-actions">
   <label>最多带 <input type="number" v-model.number="limit" :disabled="busy" min="1" max="50" aria-label="携带数量"> 本</label>
   <span v-if="!valid">请填写 {{Math.max(1,items.length)}} 到 50 之间的整数</span>
   <button v-if="busy" @click="controller?.abort()">取消检查</button>
   <button v-else class="cat-main" :disabled="!valid||!items.length||!ready" @click="inspect">检查离线可读性</button>
   <span role="status">{{message}}</span>
  </div>
  <div class="travel-bag">
   <div class="cat-line" v-for="w in items" :key="workKey(w)">
    <RecentCover :item="w" local-only/>
    <span>{{w.title}}<small>{{workFormat(w)}} · {{w.author||'未署名'}}</small></span>
    <div class="travel-state" :data-ok="results.get(workKey(w))?.length===0">
     {{results.get(workKey(w))?.join('，')??'尚未检查'}}
     <template v-if="results.get(workKey(w))?.length===0"><Check/>可以离线读</template>
     <small v-else-if="'format' in w&&w.format==='web'&&w.allow_download===false">来源未开放离线下载</small>
    </div>
    <button :disabled="busy" @click="emit('visit',w,true)">详情</button>
    <button :disabled="busy" :aria-label="'移出书单 '+w.title" @click="toggle(w)"><X/></button>
   </div>
   <p v-if="!items.length">书单还是空的，从下面挑选作品。</p>
  </div>
  <div class="cat-actions">
   <label>书单名称<input v-model="title" maxlength="60" aria-label="旅途书单名称"></label>
   <button @click="save" :disabled="!dirty||busy||!ready||!valid||!title.trim()">保存为清单</button>
  </div>
  <div class="cat-actions">
   <h4>{{items.length}} / {{limit||'—'}} 本</h4>
   <input type="search" v-model="query" placeholder="书名、作者或类型" aria-label="挑选旅途读物">
  </div>
  <div class="cat-suggestions">
   <button v-for="w in options.slice(0,more)" :key="workKey(w)" :title="w.title" :disabled="busy||!valid||items.length>=limit" @click="toggle(w)">
    <Plus/><span>{{w.title}}<small>{{workFormat(w)}}</small></span>
   </button>
   <button v-if="options.length>more" @click="more+=30">查看更多</button>
   <p v-if="!options.length">没有匹配的其他作品。</p>
  </div>
 </section>
</template>
<style scoped>
.trip{padding-bottom:20px}
.trip .cat-actions label{white-space:nowrap;flex-wrap:nowrap;overflow-wrap:normal}
.trip .cat-actions input[type=number]{width:68px}
.trip .cat-suggestions{max-height:none;border:0}
.trip .cat-suggestions span small{display:block;margin-top:4px}
.travel-bag{border-block:1px solid var(--ui-line);padding:8px 0}
.travel-bag>.cat-line:last-child{border:0}
.travel-bag p{font-family:var(--ink-serif);font-size:17px;text-align:center;padding:32px 0;background:color-mix(in srgb,var(--nav-bg) 50%,transparent)}
.travel-state{max-width:38%;overflow-wrap:anywhere;color:var(--folio-rust)}
.travel-state[data-ok=true]{color:var(--ui-accent);display:flex;gap:6px;align-items:center}
.travel-state svg{width:16px}
</style>
