<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref} from 'vue'
import {ArrowRight, Check, CircleAlert, RefreshCw, Smartphone, X} from 'lucide-vue-next'
import qrcode from 'qrcode-generator'
import {api} from '../api'
import AppSelect from './AppSelect.vue'
import {privacy} from '../privacy'

type Received={name:string;status:string;id:string;comic:boolean;message:string}
type State={active:boolean;paired:boolean;remaining:number;current?:{name:string;received:number;size:number};history:Received[]}
type Started=State&{url:string;invite:string;code:string}
const props=defineProps<{generation:string}>()
const emit=defineEmits<{settings:[];close:[books:string[],comics:string[],target?:'shelf'|'comics']}>()
const sheet=ref<HTMLDialogElement>(),addresses=ref<string[]>([]),address=ref('')
const state=ref<State>(),url=ref(''),code=ref(''),qr=ref(''),busy=ref(false),error=ref(''),stopPrompt=ref(false)
const contact=ref(false),started=ref(false)
let timer=0,disposed=false,pollId=0
const networks=computed(()=>addresses.value.map(ip=>({value:ip,label:ip})))
const history=computed(()=>state.value?.history.slice().reverse()||[])
const ids=(comic:boolean)=>history.value.filter(x=>x.comic===comic&&x.status==='added').map(x=>x.id)
const books=computed(()=>ids(false)),comics=computed(()=>ids(true))
const remaining=computed(()=>{
  const s=state.value?.remaining||0
  return Math.floor(s/60)+' 分 '+String(s%60).padStart(2,'0')+' 秒'
})
function forget(){qr.value=url.value=code.value=''}
function update(s:State){
  if(!s.active&&!s.history.length&&state.value?.history.length)s.history=state.value.history
  state.value=s
  if(s.paired||!s.active)forget()
  started.value=s.active||!!s.current
}
async function refresh(){
  busy.value=true;error.value=''
  try{
    addresses.value=(await api<{addresses:string[]}>('/phone/interfaces')).addresses
    if(!addresses.value.includes(address.value))address.value=addresses.value[0]||''
  }catch{
    // 地址查询失败后不能继续按上次的地址开启监听。
    addresses.value=[]
    address.value=''
    error.value='未能刷新电脑地址，请检查网络后重试。'
  }
  finally{busy.value=false}
}
async function poll(){
  if(disposed||!started.value||busy.value)return
  const id=++pollId
  try{
    const status=await api<State>('/phone/status',{})
    if(disposed||busy.value||id!==pollId)return
    update(status)
    contact.value=false
  }catch{
    if(disposed||busy.value||id!==pollId)return
    contact.value=true
  }
  if(started.value&&!disposed&&!busy.value)timer=window.setTimeout(poll,state.value?.current?450:1200)
}
async function start(){
  if(busy.value||started.value||!address.value||privacy.value.localOnly)return
  busy.value=true;error.value='';contact.value=false
  try{
    const result=await api<Started>('/phone/start',{generation:props.generation,address:address.value})
    if(disposed){void api('/phone/stop',{}).catch(()=>{});return}
    started.value=true
    update(result)
    url.value=result.url;code.value=result.code
    const matrix=qrcode(0,'M')
    matrix.addData(result.url+'/#'+result.invite)
    matrix.make()
    qr.value=matrix.createDataURL(6,24)
    timer=window.setTimeout(poll,800)
  }catch(e){
    // 开启的响应可能丢失。拿不到配对信息就主动停止，不能把监听留在窗口外。
    try{
      const final=await stopReceiver()
      if(final.history.length)update(final)
      error.value=(e as Error).message
    }catch{
      started.value=true
      error.value='未能确认接收状态，请先停止接收。关闭电脑端后，连接会自动结束。'
    }
  }finally{busy.value=false}
}
async function stopReceiver(){
  try{return await api<State>('/phone/stop',{})}
  catch(e){
    const last=await api<State>('/phone/status',{})
    if(last.active||last.current)throw e
    return last
  }
}
let exitAfterStop:(()=>void)|undefined
function cancelStop(){
  stopPrompt.value=false
  exitAfterStop=undefined
}
function requestExit(exit:()=>void){
  if(busy.value||stopPrompt.value)return
  exitAfterStop=exit
  void close()
}
defineExpose({requestExit})
async function close(target?:'shelf'|'comics',force=false){
  if(busy.value)return
  busy.value=true
  ++pollId
  window.clearTimeout(timer)
  try{
    if(started.value&&!force){
      // 关闭窗口前重新核对，避免在两次轮询之间打断刚开始的上传。
      const s=await api<State>('/phone/status',{}).catch(()=>null)
      if(s)update(s)
      if(!s||s.current){stopPrompt.value=true;return}
    }
    if(started.value)update(await stopReceiver())
    forget()
    sheet.value?.close()
    emit('close',books.value,comics.value,target)
    if(exitAfterStop)void nextTick(exitAfterStop)
  }catch{
    exitAfterStop=undefined
    error.value='暂时无法确认接收已停止，请重试。未收到电脑心跳时，接收会自动结束。'
  }finally{
    busy.value=false
    if(started.value&&!disposed&&state.value)timer=window.setTimeout(poll,600)
  }
}
function pageLeaving(){
  if(started.value||busy.value)void fetch('/api/phone/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',keepalive:true}).catch(()=>{})
}
onMounted(async()=>{
  window.addEventListener('pagehide',pageLeaving)
  sheet.value?.showModal()
  if(!privacy.value.localOnly){
    busy.value=true
    try{
      const old=await api<State>('/phone/status',{})
      if(old.active||old.current){
        if(old.paired){update(old);timer=window.setTimeout(poll,500)}
        else await stopReceiver()
      }
    }catch{error.value='暂时无法确认接收状态，请稍后重新打开。'}
    finally{busy.value=false}
    if(!disposed&&!started.value&&!error.value)await refresh()
  }
  await nextTick()
  sheet.value?.querySelector<HTMLElement>('.primary')?.focus()
})
onBeforeUnmount(()=>{
  disposed=true;window.clearTimeout(timer)
  window.removeEventListener('pagehide',pageLeaving)
  pageLeaving()
  forget()
})
</script>

<template>
  <dialog ref="sheet" class="ui transfer-sheet" aria-labelledby="receive-title" @cancel.prevent="stopPrompt?cancelStop():close()" @keydown.stop>
    <header>
      <h2 id="receive-title">手机传书</h2>
      <span>手机和电脑连到同一局域网</span>
      <button class="icon" aria-label="关闭手机传书" :disabled="busy" @click="close()"><X/></button>
    </header>
    <section v-if="!state" class="transfer-start">
      <div class="transfer-pictogram"><Smartphone/></div>
      <div>
        <h3>{{privacy.localOnly?'已开启仅本地阅读':'用手机浏览器扫码选书'}}</h3>
        <p v-if="privacy.localOnly">如需接收，请到「设置 → 来源与网络」关闭「仅本地阅读」。也可以直接从电脑拖入文件。</p>
        <template v-else>
          <p>图书自动加入书架，CBZ、ZIP 漫画自动加入漫画架。PDF 可在手机上选择去向。</p>
          <div v-if="addresses.length" class="network-select">
            <span>电脑地址</span>
            <AppSelect v-model="address" :options="networks" :disabled="busy" label="接收网络"/>
            <button class="icon" title="刷新地址" aria-label="刷新地址" :disabled="busy" @click="refresh"><RefreshCw/></button>
          </div>
          <p v-else-if="!error">{{busy?'正在查找可用网络…':'未找到局域网地址。请连接 Wi-Fi 或网线后刷新。'}}</p>
          <small v-if="addresses.length>1" class="network-tip">有多个地址时，优先选与手机 Wi-Fi 地址同一网段的那一个。</small>
          <small>局域网明文传输，仅在可信网络开启。一次连接一部手机，15 分钟后或关闭时停止接收。</small>
        </template>
      </div>
    </section>
    <section v-else-if="state.active&&!state.paired" class="transfer-scan">
      <div class="code-paper"><img v-if="qr" :src="qr" draggable="false" alt="手机传书一次性配对二维码"></div>
      <div>
        <ol>
          <li>用手机相机扫码，在浏览器打开</li>
          <li>选择手机中的图书或漫画</li>
          <li>传完自动入架，重复文件会跳过</li>
        </ol>
        <details>
          <summary>无法扫码？手动连接</summary>
          <p>在手机浏览器输入</p>
          <code>{{url}}</code>
          <p>配对码　<b>{{code.slice(0,4)}} {{code.slice(4)}}</b></p>
        </details>
        <small>连不上时请检查是否同一网络，或关闭后换一个电脑地址。</small>
      </div>
    </section>
    <section v-else class="transfer-record">
      <div v-if="state.current" class="phone-progress">
        <span>{{state.current.name}}</span>
        <small>{{state.current.received===state.current.size?'正在入架':Math.floor(100*state.current.received/state.current.size)+'%'}}</small>
        <progress :value="state.current.received" :max="state.current.size"/>
      </div>
      <div v-else-if="!history.length" class="phone-wait">
        <Smartphone/><h3>{{state.active?'手机已连接':'接收已结束'}}</h3>
        <p>{{state.active?'在手机上点「选择文件」，传书时请保持页面打开。':'这次没有收到文件。'}}</p>
      </div>
      <ul v-if="history.length" aria-label="接收记录">
        <li v-for="(item,i) in history" :key="history.length-i">
          <Check v-if="item.status==='added'||item.status==='duplicate'"/><CircleAlert v-else class="receive-error"/>
          <span>{{item.name}}</span><small>{{item.comic?'漫画':'书架'}} · {{item.message}}</small>
        </li>
      </ul>
      <div v-if="(books.length||comics.length)&&!state.current" class="transfer-links">
        <button v-if="books.length" :disabled="busy" @click="close('shelf')">结束并查看 {{books.length}} 本新书<ArrowRight/></button>
        <button v-if="comics.length" :disabled="busy" @click="close('comics')">结束并查看 {{comics.length}} 部漫画<ArrowRight/></button>
      </div>
    </section>
    <p v-if="error||contact" role="alert">{{error||'与电脑服务的连接暂时中断，正在重新确认。'}}</p>
    <footer v-if="stopPrompt">
      <span role="alert">{{exitAfterStop?'退出光猫':'停止接收'}}会中断尚未传完的文件。</span>
      <button :disabled="busy" @click="cancelStop">继续接收</button>
      <button :disabled="busy" @click="close(undefined,true)">{{exitAfterStop?'停止并退出':'确认停止'}}</button>
    </footer>
    <footer v-else-if="started&&!state"><button :disabled="busy" @click="close(undefined,true)">停止接收</button></footer>
    <footer v-else-if="state">
      <span role="status" :class="{online:state.active}">
        {{state.active?(state.paired?'已连接':'等待手机连接')+' · '+remaining:state.current?'正在处理最后一份文件':'接收已结束'}}
      </span>
      <button :disabled="busy" @click="close()">{{state.active?'停止接收':'完成'}}</button>
    </footer>
    <footer v-else>
      <button :disabled="busy" @click="close()">{{privacy.localOnly?'知道了':'取消'}}</button>
      <button v-if="privacy.localOnly" class="primary" :disabled="busy" @click="emit('settings')">前往来源与网络</button>
      <button v-else class="primary" :disabled="busy" @click="address?start():refresh()">
        {{address?'开启接收':'刷新网络'}}
      </button>
    </footer>
  </dialog>
</template>

<style scoped>
dialog.transfer-sheet{width:min(568px,calc(100vw - 40px));padding:0;max-height:calc(100dvh - 32px);overflow:auto;border:1px solid var(--ui-line);border-radius:7px;background:var(--ui-control);color:var(--ui-ink);box-shadow:0 20px 64px #11291e28}
.transfer-sheet::backdrop{background:var(--folio-scrim)}
header,footer,.transfer-links,ul li,.phone-progress{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header{padding:22px 24px 0}
h2,h3,p{margin:0}
h2{font:600 calc(22px * var(--font-scale,1))/1.5 'Songti SC',SimSun,serif}
h3{font-size:calc(16px * var(--font-scale,1));font-weight:600}
header span,p,small{color:var(--ui-muted);line-height:1.75}
header button{margin-left:auto}
section{padding:24px}
.transfer-scan,.transfer-start{display:grid;grid-template-columns:204px 1fr;align-items:center;gap:24px}
.transfer-start{grid-template-columns:62px 1fr;align-items:start;gap:18px}
.transfer-pictogram{display:grid;place-items:center;aspect-ratio:1;background:var(--chosen);border-radius:6px;color:var(--ui-accent)}
.transfer-pictogram svg,.phone-wait>svg{width:32px;height:32px;stroke-width:1.5}
.transfer-start p,.phone-wait p{margin:6px 0}
.network-select{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:8px;margin:14px 0;font-variant-numeric:tabular-nums}
.network-tip{display:block;margin:-6px 0 10px}
.network-select :deep(.app-select-trigger),.network-select button.icon{height:var(--network-height);min-height:var(--network-height)}
.network-select{--network-height:calc(36px * var(--font-scale,1))}
.network-select button.icon{width:var(--network-height);min-width:var(--network-height);padding:0}
.code-paper{display:grid;place-items:center;aspect-ratio:1;background:white;border:1px solid #ccd6cf;border-radius:5px;overflow:hidden}
.code-paper img{width:100%;image-rendering:pixelated}
ol,ul{list-style:none;counter-reset:steps;margin:0;padding:0}
ol li{counter-increment:steps;display:flex;align-items:center;gap:10px;margin-bottom:12px}
ol li::before{content:counter(steps);font-size:13px;line-height:24px;text-align:center;width:24px;flex:none;border-radius:4px;color:var(--ui-accent);background:var(--ui-surface)}
details{border-top:1px solid var(--ui-line);padding:13px 0 6px}
summary{cursor:pointer;color:var(--ui-accent)}
details b,code{user-select:all;font-size:var(--desk-size);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
small{display:block;font-size:var(--desk-small)}
.phone-wait{text-align:center;padding:22px 0}
.phone-wait>svg,ul svg,.transfer-links button{color:var(--ui-accent)}
ul .receive-error,ul .receive-error~small{color:var(--danger)}
ul{max-height:34vh;overflow:auto}
ul li,.phone-progress{padding:10px 0;gap:8px}
ul li+li{border-top:1px solid var(--ui-line)}
ul li span,.phone-progress span{flex:1;min-width:120px;overflow-wrap:anywhere}
progress{width:100%;accent-color:var(--ui-accent);height:6px}
.transfer-links{margin-top:14px}
footer{padding:14px 24px;justify-content:flex-end;background:var(--ui-page);border-top:1px solid var(--ui-line)}
footer span{margin-right:auto;font-size:var(--desk-small);font-variant-numeric:tabular-nums}
.online::before{content:'';display:inline-block;width:8px;height:8px;background:var(--ui-accent);border-radius:50%;margin-right:8px}
p[role=alert]{padding:0 24px 12px;color:var(--danger)}
@media(max-width:550px){.transfer-start,.transfer-scan{grid-template-columns:1fr}.code-paper{width:184px;justify-self:center}.transfer-pictogram{display:none}}
</style>
