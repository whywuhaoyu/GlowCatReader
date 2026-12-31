<script setup lang="ts">
import {computed,nextTick,onMounted,ref,watch} from 'vue'
import {ArrowLeft,ArrowRight,ChevronRight,Plus,RefreshCw,Rss,Unlink,X} from 'lucide-vue-next'
import {api} from '../api'
import {dateLabel,friendlyError} from '../online'
import {privacy,showRestricted} from '../privacy'
import {familyName,loadCenter,type CenterPlace} from '../source_center'
import ResultPager from './ResultPager.vue'

interface Feed{
  id:string;name:string;description:string;url:string;frequency:'manual'|'daily'|'weekly';paused:boolean
  count:number;linked:number;checked:string;updated:string;error:string
}
const actions={new:'新增',changed:'规则变化',removed:'上游移除',copy:'仅可另存',duplicate:'同址另存',same:'已是最新',edited:'本地有修改',rejected:'不兼容'}
interface Change{
  key:string;name:string;host:string;family:'novel'|'comic';rating?:string;previous_host?:string;changes:string[]
  status:keyof typeof actions;error?:string;target?:string
  comparison?:{label:string;before:string;after:string}[]
}
interface Report{revision:string;items:Change[]}
const props=defineProps<{generation:string;initial?:CenterPlace['feed']}>()
const base='/source-feeds'
const feeds=ref<Feed[]>([]),busy=ref(false),error=ref(''),message=ref(''),review=ref<Report>()
const editing=ref<Feed>(),pending=ref<Feed>(),selected=ref<Feed>(),chosen=ref<string[]>([])
const dialog=ref<HTMLDialogElement>(),confirm=ref<HTMLDialogElement>(),applyBox=ref<HTMLDialogElement>()
const frequency={manual:'手动检查',daily:'每天',weekly:'每周'}
const filter=ref(''),page=ref(1),size=ref(24)
const visible=computed(()=>review.value?.items.filter(r=>r.rating!=='adult'||showRestricted.value)||[])
const items=computed(()=>visible.value.filter(r=>!filter.value||filter.value===r.status))
const displayed=computed(()=>items.value.slice((page.value-1)*size.value,page.value*size.value))
const allowed=(row:Change)=>['new','copy','changed','duplicate'].includes(row.status)
const rollback=ref<HTMLButtonElement>(),feedCards=ref<HTMLElement>(),reviewPane=ref<HTMLElement>()
const sourceHost=(feed:Feed)=>{try{return new URL(feed.url).hostname}catch{return '地址待检查'}}
const chosenKeys=computed(()=>new Set(chosen.value))
const updates=computed(()=>visible.value.filter(r=>chosenKeys.value.has(r.key)&&allowed(r)))
const actionable=computed(()=>visible.value.filter(allowed))
const changes=computed(()=>visible.value.filter(r=>r.status==='changed'||r.status==='copy'))
const newCount=computed(()=>visible.value.filter(r=>r.status==='new').length)
function turn(n:number){
  page.value=n
  reviewPane.value?.scrollTo(0,0)
}
watch(filter,()=>turn(1))
watch(showRestricted,()=>{
  // 恢复隐私遮罩后，清除隐藏条目及已过期的修订标识。
  applyBox.value?.close()
  if(selected.value)back()
})
const selectedAll=computed(()=>items.value.filter(allowed).every(r=>chosenKeys.value.has(r.key)))
function toggleAll(){
  const next=new Set(chosen.value)
  for(const row of items.value.filter(allowed))if(selectedAll.value)next.delete(row.key);else next.add(row.key)
  chosen.value=[...next]
}
function post<T>(path:string,data:object){return api<T>(base+'/'+path,{...data,generation:props.generation})}
async function run(work:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;message.value=error.value=''
  try{await work()}catch(e){error.value=friendlyError(e)}
  finally{busy.value=false}
}
async function reload(){
  feeds.value=await api<Feed[]>(base)
  if(selected.value)selected.value=feeds.value.find(f=>f.id===selected.value?.id)
}
function edit(feed?:Feed){
  error.value=''
  editing.value=feed?{...feed}:{id:'',name:'',description:'',url:'',frequency:'manual',paused:false,count:0,linked:0,checked:'',updated:'',error:''}
  dialog.value?.showModal()
}
async function save(feed:Feed){
  const data=await post<{id:string}>('save',feed)
  dialog.value?.close()
  editing.value=undefined
  await reload()
  if(selected.value?.id===feed.id)back()
  const saved=feeds.value.find(f=>f.id===data.id)
  message.value=feed.id?'订阅设置已保存。':'已添加「'+saved?.name+'」。点检查更新，再选择要采用的来源。'
}
async function inspect(feed:Feed,check=false){
  if(check){
    try{await post('check',{id:feed.id})}finally{await reload()}
  }
  const report=await post<Report>('review',{id:feed.id})
  selected.value=feeds.value.find(f=>f.id===feed.id)
  turn(1);filter.value='';chosen.value=[];review.value=report
  await nextTick()
  rollback.value?.focus({preventScroll:true})
}
async function apply(){
  if(!review.value||!selected.value)return
  applyBox.value?.close()
  const result=await post<{saved:string[]}>('apply',{id:selected.value.id,revision:review.value.revision,keys:chosen.value})
  await Promise.all([reload(),loadCenter()])
  await inspect(selected.value)
  message.value='已采用 '+result.saved.length+' 项，均为停用状态。请在来源中心确认后逐个启用。'
}
async function unlink(){
  if(!pending.value)return
  confirm.value?.close()
  await post('unlink',{id:pending.value.id})
  if(pending.value.id===selected.value?.id)back()
  pending.value=undefined
  await Promise.all([reload(),loadCenter()])
  message.value='已解除订阅关联。原有来源、组合、书籍与记录均保留。'
}
function back(){
  const index=feeds.value.findIndex(f=>f.id===selected.value?.id)
  review.value=selected.value=undefined;chosen.value=[];message.value=error.value=''
  void nextTick(()=>feedCards.value?.querySelectorAll<HTMLButtonElement>('.feed-info .feed-open')[index]?.focus())
}
function place(){
  if(!selected.value||!review.value)return
  return {id:selected.value.id,revision:review.value.revision,filter:filter.value,chosen:[...chosen.value],
    page:page.value,size:size.value,top:reviewPane.value?.scrollTop??0}
}
onMounted(()=>void run(async()=>{
  await reload()
  const prior=props.initial
  if(!prior)return
  const feed=feeds.value.find(f=>f.id===prior.id)
  if(!feed){message.value='这份订阅已移除。';return}
  // 仅复读本机差异。修订已变化时，旧勾选不再代表同一批内容。
  await inspect(feed)
  if(review.value?.revision!==prior.revision){message.value='订阅内容已变化，请重新核对并选择。';return}
  filter.value=prior.filter
  size.value=prior.size
  const valid=new Set(actionable.value.map(row=>row.key))
  chosen.value=prior.chosen.filter(key=>valid.has(key))
  await nextTick()
  page.value=Math.min(prior.page,Math.max(1,Math.ceil(items.value.length/size.value)))
  await nextTick()
  reviewPane.value?.scrollTo(0,prior.top)
}))
defineExpose({busy,editing,place})
</script>

<template>
  <section class="feed-list" :class="{reviewing:!!selected}">
    <header>
      <div><h2>已订阅的来源</h2><small v-if="feeds.length">{{feeds.length}} 个订阅 · {{feeds.filter(f=>f.paused).length}} 个暂停</small></div>
      <button class="primary" :disabled="busy" @click="edit()"><Plus/>添加订阅</button>
    </header>
    <p v-if="error&&!editing" role="alert" class="harbor-error">{{error}}</p>
    <p v-else-if="busy||message" role="status">{{busy?'正在处理…':message}}</p>
    <div v-if="!feeds.length&&!busy&&!error" class="harbor-empty">
      <Rss/><h2>还没有订阅</h2><p>添加你信任的公开规则地址，可以手动检查，也可以在光猫运行时按天或按周检查。你确认后才会采用变化。</p>
    </div>
    <div v-else-if="feeds.length" class="feed-layout">
      <div ref="feedCards" class="feed-cards">
        <article v-for="feed in feeds" :key="feed.id" class="feed-info" :class="{current:selected?.id===feed.id}">
          <header>
            <h3>{{feed.name}}</h3>
            <button role="switch" class="source-toggle tile-toggle" :aria-checked="!feed.paused" :disabled="busy"
              :aria-label="feed.paused?'恢复订阅':'暂停订阅'" :title="feed.paused?'恢复订阅':'暂停订阅'" @click="run(()=>save({...feed,paused:!feed.paused}))"><span/></button>
          </header>
          <p>{{sourceHost(feed)}} · {{feed.paused?'已暂停':frequency[feed.frequency]}}</p>
          <p v-if="feed.description" class="feed-note">{{feed.description}}</p>
          <p>{{feed.count}} 条规则 · 已关联 {{feed.linked}} 条 · {{feed.updated?'上次更新 '+dateLabel(feed.updated):'尚未取得目录'}}</p>
          <p v-if="feed.error" class="harbor-error">{{dateLabel(feed.checked)}}　{{feed.error}}</p>
          <div class="harbor-actions">
            <button v-if="feed.updated" class="link feed-open" :disabled="busy" @click="run(()=>inspect(feed))">查看变化<ChevronRight/></button>
            <button class="link" :class="{'feed-open':!feed.updated}" :disabled="busy||feed.paused||privacy.localOnly" @click="run(()=>inspect(feed,true))">检查更新</button>
            <button class="link" :disabled="busy" @click="edit(feed)">设置</button>
            <button class="compact" :disabled="busy" aria-label="取消订阅关联" title="取消订阅关联" @click="pending=feed;confirm?.showModal()"><Unlink/></button>
          </div>
        </article>
      </div>
      <section v-if="review&&selected" class="feed-report" aria-label="订阅变化对照">
        <header>
          <button ref="rollback" class="compact" aria-label="返回订阅" :disabled="busy" @click="back"><ArrowLeft/></button>
          <div>
            <h3>{{selected.name}}</h3>
            <p>{{sourceHost(selected)}} · {{dateLabel(selected.updated)}}</p>
          </div>
          <button class="link" :disabled="busy||selected.paused||privacy.localOnly" @click="run(()=>inspect(selected!,true))"><RefreshCw/>重新检查</button>
        </header>
        <div class="feed-summary">
          <select aria-label="筛选订阅变化" v-model="filter">
            <option value="">全部变化 · {{visible.length}}</option>
            <option v-for="(label,type) in actions" :key="type" :value="type">{{label}} · {{visible.filter(r=>r.status===type).length}}</option>
          </select>
          <span>新增 {{newCount}}　变化 {{changes.length}}</span>
          <button class="link" @click="toggleAll" :disabled="busy||!items.some(allowed)">{{selectedAll?'取消本次勾选':'选择可采用项'}}</button>
        </div>
        <p v-if="selected.error" role="alert" class="harbor-error">最近检查失败。这里保留上次成功的结果，请重试后再采用。</p>
        <p v-else-if="selected.paused">订阅已暂停。恢复后可以检查与采用变化。</p>
        <div ref="reviewPane" class="feed-review">
          <p v-if="!items.length">这个范围没有可显示的条目。</p>
          <article class="diff-line" v-for="r in displayed" :key="r.key" :data-status="r.status" :class="{chosen:chosenKeys.has(r.key)}">
            <div class="diff-title">
              <input type="checkbox" v-model="chosen" :value="r.key" :disabled="busy||!allowed(r)" :aria-label="'选择 '+r.name">
              <div><h4>{{r.name}} <small>{{familyName[r.family]}}</small></h4>
                <p v-if="r.host"><template v-if="r.previous_host&&r.previous_host!==r.host">{{r.previous_host}} → </template>{{r.host}}</p>
              </div>
              <strong>{{actions[r.status]}}</strong>
            </div>
            <p v-if="r.error||r.changes.length">{{r.error||r.changes.join('、')}}</p>
            <p v-if="r.status==='edited'">本地配置有修改，保留当前版本。</p>
            <div class="diff-versions" v-if="r.comparison?.length">
              <div v-for="c in r.comparison" :key="c.label" class="diff-pair">
                <div><small>{{c.label}} · {{r.changes.includes('上次未采用')?'上次检查':'原版本'}}</small><span>{{c.before}}</span></div>
                <ArrowRight aria-hidden="true"/>
                <div><small>本次更新</small><span>{{c.after}}</span></div>
              </div>
            </div>
          </article>
          <ResultPager v-if="items.length>size||size!==24" :total="items.length" :size="size" :page="page" @page="turn" @size="size=$event;turn(1)"/>
        </div>
        <footer>
          <small>可采用 {{actionable.length}} 项 · 未选中的规则保持原状</small>
          <button :disabled="busy" @click="back">暂缓</button>
          <button class="primary" :disabled="busy||!updates.length||!!selected.error||selected.paused" @click="applyBox?.showModal()">采用所选 {{updates.length}} 项</button>
        </footer>
      </section>
    </div>
    <dialog ref="dialog" class="ui" aria-label="订阅设置" @cancel.prevent="!busy&&dialog?.close()" @close="editing=undefined">
      <form v-if="editing" class="sheet" @submit.prevent="run(()=>save(editing!))">
        <header class="sheet-top"><h2>{{editing.id?'订阅设置':'添加订阅'}}</h2><button type="button" class="compact" aria-label="关闭" :disabled="busy" @click="dialog?.close()"><X/></button></header>
        <div class="sheet-body">
          <label>名称<input required maxlength="80" v-model.trim="editing.name" autofocus></label>
          <label>公开 HTTPS 地址<input type="url" required :readonly="!!editing.id" maxlength="4096" v-model.trim="editing.url" placeholder="https://" autocomplete="off"></label>
          <label>说明<input v-model.trim="editing.description" maxlength="320"></label>
          <label>检查频率<select v-model="editing.frequency"><option v-for="(label,key) in frequency" :key="key" :value="key">{{label}}</option></select></label>
          <p>只接受公开 JSON。请勿填入登录链接、密钥或私人服务器地址。自动检查只在运行期间进行，更新规则需手动确认。</p>
          <p v-if="error" role="alert" class="harbor-error">{{error}}</p>
        </div>
        <footer class="sheet-actions"><button type="button" :disabled="busy" @click="dialog?.close()">取消</button><button class="primary" :disabled="busy">保存订阅</button></footer>
      </form>
    </dialog>
    <dialog ref="confirm" class="ui" aria-label="取消订阅关联">
      <section class="sheet"><header class="sheet-top"><h2>取消与「{{pending?.name}}」的关联</h2></header>
        <p class="sheet-body">停止检查并移除这条订阅。已经导入的来源、组合、书籍、进度与下载都会保留。</p>
        <footer class="sheet-actions"><button autofocus @click="confirm?.close()">保留订阅</button><button @click="run(unlink)">取消关联</button></footer>
      </section>
    </dialog>
    <dialog ref="applyBox" class="ui" aria-label="确认采用订阅">
      <section class="sheet"><header class="sheet-top"><h2>采用 {{updates.length}} 项规则</h2></header>
        <div class="sheet-body">
          <p>新增与另存项默认停用。原位更新会暂停对应来源和下载，需重新确认离线授权。逐书追更、进度和组合关系保留。</p>
          <p v-for="item in updates" :key="item.key">{{item.name}} · {{actions[item.status]}} {{item.changes.join('、')}}</p>
        </div>
        <footer class="sheet-actions"><button autofocus @click="applyBox?.close()">继续核对</button><button class="primary" @click="run(apply)">确认采用</button></footer>
      </section>
    </dialog>
  </section>
</template>

<style scoped>
.feed-list{
  display:flex;flex-direction:column;min-height:0;height:100%;padding:18px 0 0;gap:12px;
  --feed-tint:color-mix(in srgb,var(--ui-accent) 6%,var(--ui-control))
}
.feed-list>header,.feed-list>header>div,.feed-info header,.feed-report>header,.feed-report>footer,
.feed-summary,.diff-title{display:flex;align-items:center;gap:12px;min-width:0;flex-wrap:wrap}
.feed-list>header,.feed-info header{justify-content:space-between}
.feed-list>header h2{font:600 20px/1.5 var(--ink-serif)}
.feed-list p,.feed-list small,.feed-summary span{font:400 calc(13px * var(--font-scale))/1.65 var(--font-ui);color:var(--ui-muted);overflow-wrap:anywhere}
.feed-list .harbor-error{color:var(--danger)}
.feed-layout{min-height:0;flex:1}
.feed-cards,.feed-review{overflow:auto;overscroll-behavior:contain;scrollbar-width:thin}
.feed-cards{max-height:100%;padding-right:6px}
.feed-list:not(.reviewing) .feed-cards{
  display:grid;grid-template-columns:repeat(auto-fill,minmax(min(325px,100%),1fr));gap:16px 18px;
  padding:2px 5px 16px 0
}
.feed-info{
  display:flex;flex-direction:column;min-width:0;padding:18px;background:var(--ui-control);
  border:1px solid var(--ui-line);border-radius:6px;gap:4px
}
.feed-info :is(h3,p),.feed-report :is(h3,h4,p,span){overflow-wrap:anywhere;min-width:0}
.feed-list h3{font:600 calc(17px * var(--font-scale))/1.5 var(--ink-serif)}
.feed-list h4{font:600 calc(15px * var(--font-scale))/1.5 var(--font-ui)}
.feed-info header{flex-wrap:nowrap}
.feed-info .feed-note{color:var(--ui-ink);padding-bottom:5px}
.feed-info>p:last-of-type{margin-bottom:10px}
.feed-info .harbor-actions{border-top:1px solid var(--ui-line);margin-top:auto;padding-top:9px;gap:4px 12px;justify-content:flex-start;flex-wrap:wrap}
.feed-info .harbor-actions button{font-size:calc(13px * var(--font-scale));padding:4px 0}
.feed-info .harbor-actions button:not(.feed-open){color:var(--ui-muted)}
.feed-info .harbor-actions button:first-child{margin-right:auto}
.feed-info .harbor-actions .compact{min-width:26px}
.reviewing .feed-layout{display:grid;grid-template-columns:minmax(300px,.83fr) minmax(0,1.6fr);gap:18px}
.reviewing .feed-info{padding:15px;background:transparent;border-color:transparent;border-bottom-color:var(--ui-line);border-radius:0}
.reviewing .feed-info.current{border:1px solid color-mix(in srgb,var(--ui-accent) 50%,var(--ui-line));border-radius:5px;background:var(--ui-control)}
.feed-report{display:flex;flex-direction:column;min-height:0;min-width:0;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-control);overflow:hidden}
.feed-report>header,.feed-report>footer,.feed-summary{padding:12px 18px;border-bottom:1px solid var(--ui-line)}
.feed-report>header>div,.diff-title>div{min-width:0;flex:1}
.feed-report>header>button:first-child{padding:0;min-width:24px}
.feed-report>footer{background:var(--ui-page);border-bottom:none;border-top:1px solid var(--ui-line)}
.feed-report>footer small{margin-right:auto}
.feed-report>p{padding:9px 18px;border-bottom:1px solid var(--ui-line)}
.feed-summary{background:var(--ui-surface);padding-block:8px}
.feed-summary select{width:auto;padding:5px 9px}
.feed-summary .link{margin-left:auto}
.feed-review{min-height:0;flex:1;padding:0 16px 16px}
.feed-review>p{padding:50px 6px;text-align:center}
.diff-line{padding:12px 13px;border:1px solid transparent;border-bottom-color:var(--ui-line)}
.diff-line>.diff-title+p{margin-left:28px}
.diff-line[data-status=new]{margin-top:7px;border-radius:4px;background:var(--feed-tint)}
.diff-line.chosen{border-color:color-mix(in srgb,var(--ui-accent) 30%,transparent);border-radius:4px}
.diff-line strong{font-size:calc(13px * var(--font-scale));color:var(--ui-accent)}
.diff-line:is([data-status=rejected],[data-status=removed],[data-status=edited]) strong{color:var(--danger)}
.diff-line[data-status=same] strong{color:var(--ui-muted);font-weight:400}
.diff-versions{margin:10px 0 0 28px;display:grid;gap:8px}
.diff-pair{display:grid;grid-template-columns:minmax(0,1fr) 16px minmax(0,1fr);gap:10px}
.diff-pair svg{align-self:center;color:var(--ui-muted)}
.diff-pair>div{padding:9px 12px;background:var(--ui-surface);border-radius:4px;min-width:0}
.diff-pair>div:last-child{background:var(--feed-tint);color:var(--ui-accent)}
.diff-pair span{display:block;font-size:calc(14px * var(--font-scale));line-height:1.5}
.feed-list dialog .sheet-body{display:grid;gap:14px}
@container source-width (max-width:860px){
  .reviewing .feed-layout{display:flex}
  .reviewing .feed-layout>.feed-cards,.reviewing>header{display:none}
  .feed-report{width:100%}
}
@container source-width (max-width:550px){
  .feed-report>header,.feed-report>footer,.feed-summary{padding:7px 10px;gap:5px}
  .feed-summary span,.feed-report>footer small{display:none}
  .feed-report>footer{justify-content:flex-end}
  .feed-review{padding-inline:6px}
  .diff-versions{margin-left:0}
}
</style>
