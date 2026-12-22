<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowLeft,ArrowRight,ExternalLink,Plus,RotateCw,X} from 'lucide-vue-next'
import {native} from '../api'
import {activePlatform,currentPlatform as current,homeUrl,openExternal,openPlatform,platformHints,platformTabs} from '../platforms'
const props=defineProps<{visible:boolean;comic:boolean}>()
const pane=ref<HTMLElement>(),strip=ref<HTMLElement>()
const error=ref(''),hideError=ref('')
const broken=computed(()=>platformTabs.value.filter(t=>t.status==='layout_failed'&&t!==current.value))
const labels:Record<string,string>={
  loading:'正在加载…',failed:'网页未能打开，请刷新或使用浏览器。',blocked:'已阻止站外跳转或弹窗，可在浏览器继续。',
  layout_failed:'标签窗口已失效，请重新打开或使用浏览器。',unavailable:'当前 WebView2 无法打开独立登录窗口，请使用浏览器。',download:'下载请在浏览器中完成。'
}
const live=computed(()=>props.visible&&!!current.value)
let off:(()=>void)|undefined
let frame=0
async function command(action:string,id=activePlatform.value,bounds?:number[]){
  if(!window.__TAURI__)return
  try{
    await native('platform_tab',{action,id,bounds})
    if(action==='show')hideError.value=''
  }catch{
    if(action==='show'&&!id)hideError.value='官网窗口未能收起，请关闭对应标签。'
    else if(id===activePlatform.value)error.value='窗口操作失败，请重新打开标签或使用浏览器。'
  }
}
function position(){
  cancelAnimationFrame(frame)
  if(!live.value||!pane.value){void command('show',0);return}
  frame=requestAnimationFrame(()=>{
    if(!live.value||!pane.value)return
    const {left,top,width,height}=pane.value.getBoundingClientRect()
    void command('show',activePlatform.value,[left,top,width,height].map(n=>Math.round(n*devicePixelRatio)))
  })
}
const observer=new ResizeObserver(position)
watch(pane,(el,old)=>{if(old)observer.unobserve(old);if(el)observer.observe(el)})
watch([activePlatform,live,()=>props.visible],async()=>{
  error.value=''
  await nextTick()
  position()
  strip.value?.querySelector('[aria-current=page]')?.scrollIntoView({block:'nearest',inline:'nearest'})
},{flush:'post'})
function close(id:number){
  const i=platformTabs.value.findIndex(t=>t.id===id)
  if(i===-1)return
  platformTabs.value.splice(i,1)
  if(activePlatform.value===id)activePlatform.value=(platformTabs.value[i]||platformTabs.value.at(-1))?.id||0
  void command('close',id)
}
function reopen(){
  if(!current.value)return
  const {site,id}=current.value
  close(id);void openPlatform(site)
}
async function external(){
  if(!current.value)return
  try{await openExternal(homeUrl(current.value.site))}catch{error.value='无法打开系统浏览器。'}
}
onMounted(async()=>{
  window.addEventListener('resize',position)
  off=await window.__TAURI__?.event.listen<{id:number;status:string;host:string}>('platform-status',({payload})=>{
    const tab=platformTabs.value.find(t=>t.id===payload.id)
    if(!tab||tab.status==='layout_failed')return
    if(payload.status==='host')tab.host=payload.host
    if(payload.status!=='host')tab.status=payload.status
    if(tab.id===activePlatform.value&&payload.status==='ready')position()
  })
})
onUnmounted(()=>{cancelAnimationFrame(frame);observer.disconnect();off?.();window.removeEventListener('resize',position)})
</script>
<template>
  <div v-if="hideError||broken.length" class="ui platform-strip" role="alert">
    <span v-if="hideError">{{hideError}}</span>
    <span v-for="t in broken" :key="t.id">{{t.site.name}}（标签 {{t.id}}）已收起，窗口失效，可重新打开。
      <button :aria-label="'关闭失效标签 '+t.id" @click="close(t.id)">关闭</button>
    </span>
  </div>
  <div v-if="visible&&platformTabs.length" class="ui platform-strip" ref="strip" role="navigation" aria-label="官网标签">
    <button :aria-current="!current?'page':undefined" @click="activePlatform=0">{{comic?'漫画空间':'书架'}}</button>
    <div v-for="t in platformTabs" :key="t.id" :class="{selected:t===current}">
      <button :aria-current="t===current?'page':undefined" :title="t.host" @click="activePlatform=t.id">{{t.site.name}}{{t.status==='layout_failed'?' · 已失效':''}}</button>
      <button :aria-label="'关闭 '+t.site.name" @click="close(t.id)"><X/></button>
    </div>
    <button v-if="current" title="再打开一个同站标签" aria-label="新建同站标签" @click="openPlatform(current.site)"><Plus/></button>
  </div>
  <section v-if="live&&current" class="ui platform-window">
    <div class="platform-toolbar">
      <button title="后退" aria-label="后退" @click="command('back')"><ArrowLeft/></button>
      <button title="前进" aria-label="前进" @click="command('forward')"><ArrowRight/></button>
      <button title="刷新" aria-label="刷新" @click="command('reload')"><RotateCw/></button>
      <strong>{{current.site.name}}</strong><span>{{current.host}}</span>
      <small role="status">{{error||labels[current.status]||platformHints[current.site.id]}}</small>
      <button title="使用系统浏览器打开官网首页。登录状态独立。" @click="external"><ExternalLink/>浏览器打开官网</button>
    </div>
    <div v-if="current.status==='layout_failed'" class="blank"><h2>此标签的窗口已失效</h2><button @click="reopen">重新打开标签</button><button @click="external">前往官网</button></div>
    <div v-else-if="current.status==='unavailable'" class="blank"><h2>无法内嵌此平台</h2><button @click="external">前往官网</button></div>
    <div v-else ref="pane" class="platform-pane"/>
  </section>
</template>
<style scoped>
.platform-strip,.platform-toolbar,.platform-strip>div{display:flex;align-items:center;gap:4px;flex:none}
.platform-strip,.platform-toolbar{padding:6px 18px;border-bottom:1px solid var(--ui-line);overflow-x:auto;scrollbar-width:thin}
.platform-strip{background:var(--ui-surface)}
.platform-window{display:flex;flex-direction:column;min-height:0;flex:1}
.platform-pane{flex:1}
.platform-strip>div{gap:0;border-radius:6px}
.platform-strip .selected,.platform-strip>button[aria-current]{background:var(--chosen);color:var(--ui-accent)}
.platform-strip button,.platform-toolbar button{background:none;border-color:transparent;padding:5px 8px;font-size:13px}
.platform-toolbar strong{margin:0 8px;white-space:nowrap}
.platform-toolbar span,.platform-toolbar small{font-size:13px;color:var(--ui-muted);margin-right:10px;overflow-wrap:anywhere}
.platform-toolbar button:last-child{margin-left:auto;color:var(--ui-accent)}
</style>
