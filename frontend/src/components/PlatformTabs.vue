<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {ArrowLeft,ArrowRight,ChevronLeft,ExternalLink,Plus,RotateCw,X} from 'lucide-vue-next'
import {native} from '../api'
import {activePlatform,currentPlatform as current,homeUrl,openExternal,openPlatform,platformHints,platformTabs,mayOpenSite} from '../platforms'
const props=defineProps<{visible:boolean;comic:boolean;returnLabel?:string}>()
const emit=defineEmits<{conceal:[]}>()
const pane=ref<HTMLElement>(),strip=ref<HTMLElement>()
const error=ref(''),hideError=ref('')
const broken=computed(()=>platformTabs.value.filter(t=>t.status==='layout_failed'&&t!==current.value))
const tabTitles=computed(()=>{
  const counts=new Map<string,number>()
  for(const {site} of platformTabs.value)counts.set(site.id,(counts.get(site.id)||0)+1)
  // 同一网站允许并列打开多个标签，编号沿用窗口标识，关闭旁边的标签时不会串号。
  return platformTabs.value.map(tab=>tab.site.name+((counts.get(tab.site.id)||0)>1?' · '+tab.id:''))
})
function moveFocus(event:KeyboardEvent){
  if(event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||event.isComposing)return
  const items=Array.from(strip.value?.querySelectorAll<HTMLButtonElement>('[data-tab]')||[])
  const pos=items.indexOf(event.target as HTMLButtonElement)
  if(pos<0)return
  if(event.key==='Delete'&&pos>0){
    event.preventDefault()
    const tab=platformTabs.value[pos-1]
    if(tab)close(tab.id,event)
    return
  }
  const index=event.key==='ArrowRight'?(pos+1)%items.length:
    event.key==='ArrowLeft'?(pos+items.length-1)%items.length:
    event.key==='Home'?0:event.key==='End'?items.length-1:-1
  if(index<0)return
  event.preventDefault()
  items[index].focus()
}
const labels:Record<string,string>={
  loading:'正在加载…',failed:'网页未能打开，请刷新或使用浏览器。',blocked:'已阻止站外跳转或弹窗，可在浏览器继续。',
  layout_failed:'标签窗口已失效，请重新打开或使用浏览器。',unavailable:'当前 WebView2 无法打开独立登录窗口，请使用浏览器。',download:'下载请在浏览器中完成。'
}
const live=computed(()=>props.visible&&!!current.value&&mayOpenSite(current.value.site))
// 入口被停用或分级收紧时，已打开的子窗口和标签也需要立即退出。
watch(()=>platformTabs.value.filter(tab=>!mayOpenSite(tab.site)).map(tab=>tab.id),ids=>{
  for(const id of ids)close(id)
},{flush:'pre'})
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
watch([activePlatform,live,()=>props.visible],async([id],[previous])=>{
  error.value=''
  await nextTick()
  position()
  const selected=strip.value?.querySelector<HTMLButtonElement>('[aria-current=page]')
  selected?.scrollIntoView({block:'nearest',inline:'nearest'})
  if(id&&id!==previous&&document.activeElement===document.body&&!document.querySelector('dialog[open]'))
    selected?.focus({preventScroll:true})
},{flush:'post'})
function close(id:number,event?:MouseEvent|KeyboardEvent){
  const i=platformTabs.value.findIndex(t=>t.id===id)
  if(i===-1)return
  platformTabs.value.splice(i,1)
  if(activePlatform.value===id)activePlatform.value=(platformTabs.value[i]||platformTabs.value.at(-1))?.id||0
  void command('close',id)
  if(event?.detail===0)void nextTick(()=>{
    const selected=strip.value?.querySelector<HTMLButtonElement>('[aria-current=page]')
    const neighbor=strip.value?.querySelectorAll<HTMLButtonElement>('div>[data-tab]')
    const target=event instanceof KeyboardEvent&&neighbor?.length?neighbor[Math.min(i,neighbor.length-1)]:selected
    target?.focus()
  })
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
    if(payload.status==='conceal'){emit('conceal');return}
    if(payload.status==='return'){
      if(tab.id===activePlatform.value){
        activePlatform.value=0
        void nextTick(()=>strip.value?.querySelector<HTMLButtonElement>('.return-local')?.focus())
      }
      return
    }
    if(payload.status==='host')tab.host=payload.host
    if(payload.status!=='host')tab.status=payload.status
    if(tab.id===activePlatform.value&&payload.status==='ready')position()
  })
})
onUnmounted(()=>{cancelAnimationFrame(frame);observer.disconnect();off?.();window.removeEventListener('resize',position)})
</script>
<template>
  <div v-if="hideError||broken.length" class="ui platform-strip platform-alert" role="alert">
    <span v-if="hideError">{{hideError}}</span>
    <span v-for="t in broken" :key="t.id">{{t.site.name}}（标签 {{t.id}}）已收起，窗口失效，可重新打开。
      <button :aria-label="'关闭失效标签 '+t.id" @click="close(t.id,$event)">关闭</button>
    </span>
  </div>
  <div v-if="visible&&platformTabs.length" class="ui platform-strip" ref="strip" role="navigation" aria-label="官网标签"
    aria-description="左右方向键移动，回车切换，Delete 关闭所选官网标签" @keydown="moveFocus">
    <button data-tab class="return-local" :aria-current="!current?'page':undefined" @click="activePlatform=0"><ChevronLeft/>{{returnLabel||(comic?'返回漫画架':'返回书架')}}</button>
    <div v-for="(t,i) in platformTabs" :key="t.id" :class="{selected:t===current,warn:t.status==='layout_failed'||t.status==='failed'||t.status==='unavailable'}">
      <button data-tab :aria-current="t===current?'page':undefined" :title="t.host||t.site.host" :aria-description="labels[t.status]" aria-keyshortcuts="Delete" @click="activePlatform=t.id">
        <span>{{tabTitles[i]}}{{t.status==='layout_failed'?' · 已失效':t.status==='unavailable'?' · 不可用':''}}</span>
      </button>
      <button class="close-tab" :aria-label="'关闭 '+tabTitles[i]" title="关闭标签（Delete）" @click="close(t.id,$event)"><X/></button>
    </div>
    <button v-if="current" title="再打开一个同站标签" aria-label="新建同站标签" @click="openPlatform(current.site)"><Plus/></button>
  </div>
  <section v-if="live&&current" class="ui platform-window">
    <div class="platform-toolbar" role="group" aria-label="官网浏览操作">
      <button title="后退" aria-label="后退" :disabled="!pane" @click="command('back')"><ArrowLeft/></button>
      <button title="前进" aria-label="前进" :disabled="!pane" @click="command('forward')"><ArrowRight/></button>
      <button title="刷新" aria-label="刷新" :disabled="!pane" @click="command('reload')"><RotateCw/></button>
      <strong>{{current.site.name}}</strong>
      <span :title="current.host||current.site.host">{{current.host||current.site.host}}</span>
      <small role="status" :class="{warn:error||current.status==='failed'||current.status==='blocked'}">{{error||labels[current.status]||platformHints[current.site.id]}}</small>
      <button title="在系统浏览器中打开官网首页，登录状态独立。" @click="external"><ExternalLink/>浏览器打开官网</button>
    </div>
    <div v-if="current.status==='layout_failed'" class="blank"><h2>此标签的窗口已失效</h2><button @click="reopen">重新打开标签</button><button @click="external">前往官网</button></div>
    <div v-else-if="current.status==='unavailable'" class="blank"><h2>无法内嵌此平台</h2><button @click="external">前往官网</button></div>
    <div v-else ref="pane" class="platform-pane"/>
  </section>
</template>
<style scoped>
.platform-strip,.platform-toolbar,.platform-strip>div{display:flex;align-items:center;gap:4px;flex:none}
.platform-strip,.platform-toolbar{padding:5px clamp(12px,2vw,36px);border-bottom:1px solid var(--ui-line);min-width:0}
.platform-strip{background:var(--ui-surface);overflow-x:auto;scrollbar-width:thin;scroll-padding-inline:124px 10px;padding-block:0}
.platform-strip .return-local{position:sticky;left:0;background:var(--ui-surface);gap:4px;z-index:1}
.platform-strip .return-local::after{content:"";position:absolute;inset:9px -4px 9px auto;border-right:1px solid var(--ui-line)}
.platform-strip button,.platform-toolbar button{background:none;border-color:transparent;padding:5px 8px;font-size:13px;min-height:32px}
.platform-strip>div,.platform-strip .return-local{min-height:42px;border-radius:0}
.platform-strip>div{gap:0;color:var(--ui-muted)}
.platform-strip>div:hover{background:var(--ui-hover)}
.platform-strip .selected,.platform-strip>button[aria-current]{background:var(--ui-page);color:var(--ui-accent);box-shadow:inset 0 -2px var(--ui-accent)}
.platform-strip .selected [data-tab]{font-weight:600}
.platform-strip [data-tab] span{max-width:clamp(118px,15vw,185px);overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.platform-strip .close-tab{color:var(--ui-muted);padding:5px 7px}
.platform-strip button:focus-visible{outline-offset:-2px}
.platform-strip .warn,.platform-toolbar .warn{color:var(--folio-rust)}
.platform-strip .close-tab:hover{color:var(--danger)}
.platform-strip .close-tab svg{width:14px;height:14px}
.platform-alert{color:var(--danger);flex-wrap:wrap;max-height:20vh;overflow:auto;padding-block:5px}
.platform-window{display:flex;flex-direction:column;min-height:0;flex:1}
.platform-pane{flex:1;min-height:0}
.platform-toolbar{background:var(--ui-control);flex-wrap:wrap;gap:3px}
.platform-toolbar strong{margin-left:8px;font:600 15px/1.45 var(--ink-serif);white-space:nowrap}
.platform-toolbar span,.platform-toolbar small{font-size:13px;color:var(--ui-muted);margin-left:7px}
.platform-toolbar span{max-width:28vw;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.platform-toolbar small{flex:1 1 165px;line-height:1.5;overflow-wrap:anywhere}
.platform-toolbar small:empty{display:none}
.platform-toolbar button:last-child{margin-left:auto;color:var(--ui-accent)}
@media(max-width:940px){
  .platform-toolbar button,.platform-strip button{padding-inline:6px}
  .platform-toolbar small:not(:empty){order:1;flex-basis:100%;margin-block:0 2px}
}
</style>
