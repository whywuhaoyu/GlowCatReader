<script setup lang="ts">
import {computed,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {checkFiles} from '../library_health'
import {profile,saveProfile,workFormat,workKey,type Work} from '../catalogue'
const props=defineProps<{works:Work[];ready:boolean;generation:string}>()
const emit=defineEmits<{select:[w:Work];visit:[w:Work,detail?:boolean]}>()
const busy=ref(false),progress=ref(''),showIgnored=ref(false),limit=ref(80)
const finished=ref(false)
const checked=shallowRef(new Map<string,string[]>())
let request:AbortController|undefined
onBeforeUnmount(()=>request?.abort())
watch([()=>props.generation,()=>props.works],()=>{
 request?.abort()
 checked.value=new Map()
 finished.value=false
 progress.value=''
 limit.value=80
})
watch(showIgnored,()=>limit.value=80)
const issues=computed(()=>{
 const seen=new Map<string,number>()
 function labels(w:Work){
  const p=profile(w)
  return [!p.group&&w.title&&'作品 '+w.title.trim().normalize('NFKC')+' '+w.author?.trim(),
   p.series&&p.volume&&'系列 '+JSON.stringify([p.series,p.volume,p.kind||'正传',p.part||''])].filter(Boolean) as string[]
 }
 for(const w of props.works)for(const k of labels(w))seen.set(k,(seen.get(k)||0)+1)
 return props.works.flatMap(w=>{
  const result=checked.value.get(workKey(w))
  const flags=[...(result||[])]
  if(!result&&finished.value)flags.push('文件检查未完成，请重试')
  if(!w.title?.trim()||!w.author?.trim())flags.push('书名或作者未补全')
  if(w.current_missing)flags.push('上次阅读的章节不可用')
  if('format' in w){
   if(!w.chapter_count)flags.push('没有可用目录')
   if(w.source_enabled===false)flags.push('来源已停用')
   if(!result&&w.downloaded&&w.downloaded<w.chapter_count)flags.push('部分章节尚未离线')
  }else{
   if(!w.count)flags.push('漫画没有可用章节')
   if(w.withdrawn)flags.push('有章节已撤下')
   if(!result&&w.downloads&&w.downloads<w.count)flags.push('部分漫画尚未离线')
  }
  for(const k of labels(w))if((seen.get(k)||0)>1)flags.push(k.startsWith('系列')?'同系列卷号重复':'疑似同一作品')
  return [...new Set(flags)].flatMap(flag=>{
   const ignored=profile(w).ignore?.includes(flag)||false
   return ignored===showIgnored.value?[{w,flag,ignored}]:[]
  })
 })
})
function ignore(w:Work,flag:string){
 const p=profile(w),list=p.ignore||[]
 if(!saveProfile(w,{...p,ignore:list.includes(flag)?list.filter(k=>k!==flag):[...list,flag]}))progress.value='暂时不能保存忽略记录。'
 else progress.value=list.includes(flag)?'已恢复提醒。':'已忽略这一项，可在「查看已忽略」中恢复提醒。'
}
async function inspect(){
 if(busy.value||!props.ready)return
 const control=new AbortController(),signal=control.signal
 request=control;busy.value=true
 const total=props.works.length
 try{
  const found=await checkFiles(props.works,props.generation,signal,n=>progress.value='已检查 '+n+' / '+total)
  const failed=total-found.size
  if(signal.aborted){progress.value='检查已取消，保留上次结果。';return}
  checked.value=found;finished.value=true
  progress.value='检查结束 · '+found.size+' 部已核对'+(failed?'，'+failed+' 部未完成':'')
 }catch{progress.value=signal.aborted?'检查已取消，保留上次结果。':'检查未完成，保留上次结果。请检查本机文件后重试。'}finally{busy.value=false}
}
</script>
<template>
 <section class="cat-scroll">
  <h3>藏书检查</h3>
  <p>先核对书目信息。进一步检查会在本机读取原件、封面、离线正文和漫画页，不会下载章节、改写文件或移除作品。</p>
  <div class="cat-actions">
   <button v-if="!busy" :disabled="!ready||!works.length" class="cat-main" @click="inspect">检查本地文件与目录</button>
   <button v-else @click="request?.abort()">取消检查</button>
   <label><input type="checkbox" v-model="showIgnored">查看已忽略</label>
   <span role="status">{{progress}}</span>
  </div>
  <p v-if="ready&&!works.length">当前没有可检查的作品。</p>
  <p v-else-if="!issues.length">{{showIgnored?'没有已忽略的项目。':ready?'当前检查范围内未发现问题。':'部分书目尚未载入。'}}</p>
  <div v-for="{w,flag,ignored} in issues.slice(0,limit)" :key="workKey(w)+flag" class="cat-line">
   <span :title="w.title">{{w.title}}<small>{{workFormat(w)}} · {{flag}}</small></span>
   <button @click="emit('select',w)">藏书卡</button><button @click="emit('visit',w,true)">查看详情</button>
   <button :disabled="!ready" @click="ignore(w,flag)">{{ignored?'恢复提醒':'忽略'}}</button>
  </div>
  <button v-if="issues.length>limit" @click="limit+=80">继续查看 · 还有 {{issues.length-limit}} 项</button>
 </section>
</template>
