<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {ChevronDown,Library,Undo2,X} from 'lucide-vue-next'
import type {Book} from '../book_types'
import type {Comic} from '../comic_pages'
import {asComicCover,commitCovers,coverDesign,coverDrafts,coverProblem,defaultChoices,defaultFor,defaultScope,printedTitle,
  type CoverChoice,type WorkshopBook} from '../cover_design'
import {bindingLabel,representative} from '../edition_art'
import {curtainOpen,shield,type Family} from '../privacy'
import {cycleDialogFocus} from '../shelf_layout'
import BindingPicker from './BindingPicker.vue'
import Cover from './Cover.vue'
import ShelfRoom from './ShelfRoom.vue'

const props=defineProps<{books?:Book[];comics?:Comic[];busy?:boolean;incomplete?:boolean;initialFamily?:Family}>()
const emit=defineEmits<{busy:[value:boolean]}>()
const family=ref<Family>(props.initialFamily||'novel')
watch(()=>props.initialFamily,f=>{if(f)family.value=f})
const scopeName=computed(()=>family.value==='comic'?'漫画':'小说')
const saving=ref(false),error=ref(''),notice=ref(''),changed=ref(false)
const blocked=computed(()=>saving.value||props.busy||!!coverProblem.value||shield.value||curtainOpen.value)
const current=computed(()=>defaultChoices(family.value))
const previous=computed(()=>coverDesign.value.defaultUndo?.[family.value])
const pool=ref<CoverChoice[]>([]),active=ref<CoverChoice>({}),multiple=ref(false)
const same=(a:CoverChoice,b:CoverChoice)=>a.series?a.series===b.series:a.edition===b.edition&&(a.print||0)===(b.print||0)
const dirty=computed(()=>JSON.stringify(pool.value)!==JSON.stringify(current.value))
const summary=(list:CoverChoice[])=>!list.length?'自动搭配':list.length===1?bindingLabel(list[0]):'混搭 '+list.length+' 款'
const footer=ref<HTMLElement>()
const restoring=ref(false),applyButton=ref<HTMLButtonElement>(),previousButton=ref<HTMLButtonElement>()
function previewPrevious(){
  if(!previous.value||blocked.value)return
  reset(previous.value,'',true)
  void nextTick(()=>applyButton.value?.focus({preventScroll:true}))
}
const picker=ref<InstanceType<typeof BindingPicker>>()
const selectedStyles=ref<HTMLElement>()
function inspectMix(){
  const el=selectedStyles.value
  const current=el?.querySelector<HTMLButtonElement>('button[aria-pressed=true]')||el?.querySelector('button')
  current?.focus({preventScroll:true})
  current?.scrollIntoView({block:'center'})
}
function inspectStyle(item:CoverChoice){
  active.value=item
  picker.value?.reveal(true)
}
const shelf=ref<HTMLDialogElement>(),index=ref(0),viewing=ref(false)
const demos=computed<WorkshopBook[]>(()=>[
  ['雾港来信','林屿'],['潮痕','方白'],['最后一趟南行列车','顾和'],['松林深处','沈遥'],
  ['从春日一直写到第一场落雪的信','顾川'],['长日短笺','云灯'],['山林手记','青石'],['纸上山河','阿辞'],
].map(([title,author],i)=>({id:'demo-binding-'+i,title,author,format:family.value==='comic'?'漫画':'txt',cover_url:null})))
const scope=computed(()=>{
  const eligible:WorkshopBook[]=[]
  const counts={locked:0,personal:0,online:0,picture:0}
  const items=family.value==='comic'?(props.comics||[]).map(c=>asComicCover(c)):props.books||[]
  for(const item of items){
    const reason=defaultScope(item)
    if(reason==='private')continue
    if(reason!=='eligible'){counts[reason]++;continue}
    eligible.push(item)
  }
  return {eligible,counts}
})
const impact=computed(()=>{
  const {eligible,counts}=scope.value
  let sameCount=0
  for(const item of eligible){
    if(JSON.stringify(defaultFor(item,current.value))===JSON.stringify(defaultFor(item,pool.value)))sameCount++
  }
  const reasons=[['图片',counts.picture],['锁定',counts.locked],['单本定制',counts.personal],['来源展示',counts.online],['样式不变',sameCount]]
    .filter(([,n])=>n).map(([label,n])=>label+' '+n).join('、')
  const keep=Object.values(counts).reduce((sum,v)=>sum+v,sameCount)
  return {eligible,reasons,keep,modify:eligible.length-sameCount}
})
const preview=computed(()=>impact.value.eligible.length?impact.value.eligible:demos.value)
const previewTitle=computed(()=>{
  const book=preview.value[index.value]
  return book?printedTitle(book):''
})
const prevBook=ref<HTMLButtonElement>(),nextBook=ref<HTMLButtonElement>()
async function stepBook(step:-1|1){
  const next=index.value+step
  if(next<0||next>=preview.value.length)return
  index.value=next
  // 到达端点时刚按下的按钮会禁用，焦点跟到可用的翻书操作。
  if(next===0||next===preview.value.length-1){
    await nextTick()
    if(shelf.value?.open)(step>0?prevBook:nextBook).value?.focus({preventScroll:true})
  }
}
const proof=(book:WorkshopBook)=>defaultFor(book,pool.value)
function reset(list:CoverChoice[],hint='',restore=false){
  pool.value=list.map(c=>({...c}))
  multiple.value=list.length>1
  active.value=pool.value[0]||representative(1)
  error.value=''
  restoring.value=restore
  notice.value=hint
  changed.value=false
  index.value=0
}
watch(family,f=>{
  const draft=coverDrafts[f]
  reset(draft?.pool||current.value,'',draft?.restore)
  if(draft&&dirty.value&&!draft.restore)notice.value='已找回上次预览，尚未应用。'
  if(draft){
    multiple.value=draft.multiple
    active.value={...draft.active}
  }
},{immediate:true})
watch([pool,active,multiple,restoring],([list,choice,mix,restore])=>{
  if(dirty.value||(mix&&list.length<2))coverDrafts[family.value]={pool:list.map(c=>({...c})),active:{...choice},multiple:mix,restore}
  else delete coverDrafts[family.value]
},{flush:'sync'})
watch([family,()=>scope.value.eligible.map(item=>[item.id,item.title,item.author,item.cover_sha256])],([scope,next],[oldScope,old])=>{
  if(scope!==oldScope||saving.value||JSON.stringify(next)===JSON.stringify(old))return
  index.value=0
  if(dirty.value)changed.value=true
})
watch([shield,curtainOpen],([a,b])=>{if(a||b)shelf.value?.close()})
function browse(id:number){
  const existing=pool.value.find(c=>(c.edition||1)===id)
  active.value=existing||representative(id)
  if(!multiple.value)pool.value=[active.value]
  restoring.value=false
  notice.value=error.value=''
}
function choose(value:CoverChoice){
  const i=pool.value.findIndex(c=>same(value,c))
  if(!multiple.value){
    const {tone,material,paper,ink}=active.value
    active.value={...value,...(value.series?{tone}:{paper,ink}),material}
    pool.value=[active.value]
  }else if(i>=0){
    pool.value=pool.value.filter((_,j)=>i!==j)
    active.value=pool.value.find(c=>(c.edition||1)===(value.edition||1))||value
  }else{
    active.value=value
    pool.value=[...pool.value,value]
  }
  restoring.value=false
  notice.value=error.value=''
}
function edit(value:CoverChoice){
  const old=active.value
  active.value={...old,...value}
  pool.value=multiple.value?pool.value.map(c=>same(old,c)?active.value:c):[active.value]
  restoring.value=false
  notice.value=error.value=''
}
function mix(){
  if(multiple.value)return
  multiple.value=true
  restoring.value=false
  notice.value=error.value=''
}
function revealFocus(event:FocusEvent){
  const target=event.target
  if(!(target instanceof HTMLElement)||!target.matches(':focus-visible')||target.closest('footer,dialog'))return
  // 浏览器默认滚动没有为底部操作区留空。只处理实际被遮住的键盘焦点。
  if(footer.value&&target.getBoundingClientRect().bottom+6>footer.value.getBoundingClientRect().top)
    target.scrollIntoView({block:'center'})
}
function single(){
  if(!multiple.value&&pool.value.length)return
  multiple.value=false
  pool.value=[active.value]
  restoring.value=false
  notice.value=error.value=''
}
function discard(){
  delete coverDrafts[family.value]
  reset(current.value,'已放弃预览，恢复当前默认方案。')
}
async function apply(){
  if(blocked.value||!dirty.value||props.incomplete||multiple.value&&pool.value.length<2)return
  if(changed.value){changed.value=false;notice.value='书目已变化，请核对新的影响范围后再次应用。';return}
  // 用提交前核对过的计数，避免切换现用方案后把本次结果重算成零。
  const {modify,keep}=impact.value
  const action=restoring.value?'已恢复上次方案。':''
  saving.value=true;emit('busy',true);error.value=''
  try{
    const synced=await commitCovers({family:family.value,defaults:pool.value})
    delete coverDrafts[family.value]
    const result=modify||keep?'本次改变 '+modify+' 本，保留 '+keep+' 本。':'今后导入的适用作品将使用此方案。'
    reset(current.value,action+scopeName.value+'默认装帧已保存在本机。'+result+(synced?'':'书库同步待重试。'))
    void nextTick(()=>previousButton.value?.focus({preventScroll:true}))
  }catch(e){error.value=(e as Error).message}
  finally{saving.value=false;emit('busy',false)}
}
async function openShelf(){
  viewing.value=true
  index.value=0
  await nextTick()
  shelf.value?.showModal()
}
</script>

<template>
  <section class="cover-preferences" aria-label="默认封面设计" @focusin="revealFocus">
    <header>
      <h2>默认装帧</h2>
      <div class="choice-switch" role="group" aria-label="应用对象">
        <button v-for="f in (['novel','comic'] as const)" :key="f" :disabled="blocked" :aria-pressed="family===f" @click="family=f">{{f==='novel'?'小说':'漫画'}}</button>
      </div>
      <p :title="scopeName+'现用方案 · '+summary(current)">{{scopeName}}现用方案 · {{summary(current)}}</p>
      <div class="choice-switch" role="group" aria-label="搭配方式">
        <button :disabled="blocked" :aria-pressed="!pool.length&&!multiple" @click="reset([])">自动搭配</button>
        <button :disabled="blocked" :aria-pressed="!!pool.length&&!multiple" @click="single">指定一款</button>
        <button :disabled="blocked" :aria-pressed="multiple" @click="mix">混搭多款</button>
      </div>
    </header>
    <div class="scope-line">
      <details class="scope-explainer">
        <summary>适用范围<ChevronDown aria-hidden="true"/></summary>
        <p class="scope-hint">
        <template v-if="family==='novel'">用于在架和新导入的本地缺图小说，网络书沿用来源封面。</template>
        <template v-else>只为缺图漫画配图，首图、上传图和指定内页均保留。</template>
          原图、锁定和单本定制保持原样，回收站和隐私保护作品不参与预览。
          <span v-if="!incomplete&&dirty&&impact.reasons">本次保留的作品中，{{impact.reasons}}。</span>
          未应用的预览会在关闭程序或切换书库时清除。
        </p>
      </details>
      <p v-if="!incomplete">{{family==='novel'?'本地缺图小说':'缺图漫画'}} · {{impact.eligible.length}} 本适用，今后导入也按此规则</p>
      <strong v-else>正在载入书目</strong>
    </div>
    <fieldset :disabled="blocked" aria-label="默认样书">
      <BindingPicker ref="picker" gallery :book="demos[0]" :choice="active" :art="!!pool.length||multiple" :mix="multiple?pool:undefined"
        @browse="browse" @apply="choose" @set="edit"/>
    </fieldset>
    <section v-if="multiple" ref="selectedStyles" class="binding-mix" aria-label="已选混搭方案">
      <h3>已选 {{pool.length}} 款</h3>
      <p>同一作品固定使用同一款。点击已选方案调整套色或材质。</p>
      <div class="binding-tools">
        <button v-for="(item,i) in pool" :key="i" :disabled="blocked" :aria-pressed="same(item,active)" @click="inspectStyle(item)">{{bindingLabel(item)}}</button>
      </div>
    </section>
    <section v-if="!incomplete" class="binding-results">
      <header>
        <h3>{{impact.eligible.length?'适用作品预览':'示例预览 · 暂无可调整的作品'}}</h3>
        <small v-if="impact.eligible.length>6">先看前 6 本，其余可在书架中预览。</small>
      </header>
      <div><Cover v-for="b in preview.slice(0,6)" :key="b.id" :book="b" :preview="proof(b)"/></div>
    </section>
    <footer ref="footer">
      <div>
        <strong>{{multiple&&pool.length<2?'混搭 · 已选 '+pool.length+' 款':(dirty?(restoring?'恢复预览 · ':'预览 · '):'')+summary(pool)}}</strong>
        <button v-if="multiple&&pool.length" type="button" class="link inspect-mix" :disabled="blocked" @click="inspectMix">查看已选</button>
        <p v-if="incomplete">书目尚未完整载入，暂不能核对影响范围。</p>
        <p v-else-if="dirty" class="estimate">预计改变 {{impact.modify}} 本，保留 {{impact.keep}} 本</p>
        <p v-if="error||coverProblem" role="alert">{{error||coverProblem}}</p>
        <p v-else role="status" :class="{'normal-hint':!saving&&!notice&&!restoring&&(!multiple||pool.length>=2)}">{{saving?'正在保存…':notice||(restoring?'尚未恢复。确认后才会替换现用方案。':multiple&&pool.length<2?'至少选两款，或切回「指定一款」。':dirty?'尚未应用，预览仅保留到关闭或切换书库。':'正在使用此方案。')}}</p>
      </div>
      <div class="binding-tools">
        <button v-if="dirty||multiple&&pool.length<2" :disabled="blocked" @click="discard">放弃预览</button>
        <button v-else-if="previous" ref="previousButton" :disabled="blocked" title="先预览，再确认是否撤销上次应用" @click="previewPrevious"><Undo2/>预览上次方案</button>
        <button v-if="!incomplete" :disabled="blocked" @click="openShelf"><Library/>在书架中预览</button>
        <button ref="applyButton" class="primary" :disabled="blocked||!dirty||incomplete||multiple&&pool.length<2" @click="apply">{{restoring?'确认恢复':'应用默认装帧'}}</button>
      </div>
    </footer>
    <dialog ref="shelf" @close="viewing=false" aria-label="默认装帧书架预览" @keydown.tab="cycleDialogFocus">
      <header>
        <h3>{{scopeName}} · {{impact.eligible.length?'适用作品':'示例书架'}}</h3>
        <span class="preview-title" dir="auto" role="status" :title="previewTitle">{{previewTitle}}</span>
        <button ref="prevBook" :disabled="!index" @click="stepBook(-1)">上一本</button>
        <span class="preview-index" :style="{minWidth:(String(preview.length).length*2+2)+'ch'}">{{index+1}} / {{preview.length}}</span>
        <button ref="nextBook" :disabled="index+1>=preview.length" @click="stepBook(1)">下一本</button>
        <button @click="shelf?.close()"><X/>返回设置</button>
      </header>
      <div v-if="viewing" class="ink-window binding-room" inert>
        <ShelfRoom :items="preview" :initial="preview[index]?.id||''" :family="family" :paused="true" :busy="false" :filtered="false"
          :cover="item=>item" :proof="proof" :describe="()=>({line:'',amount:'',action:'',progress:0})"/>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.cover-preferences{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;font-size:var(--desk-size);container-type:inline-size}
.cover-preferences header,.cover-preferences footer,.binding-tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.cover-preferences header,.cover-preferences footer,.binding-tools{justify-content:space-between}
.cover-preferences p{margin:0;color:var(--ui-muted);font-size:var(--desk-small);line-height:1.55;text-wrap:pretty}
.cover-preferences h2{font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.cover-preferences>header{justify-content:flex-start;gap:12px 20px}
.cover-preferences>header p{margin:0;flex:1;min-width:10em;color:var(--ui-muted)}
.cover-preferences .scope-line{display:flex;align-items:center;gap:0 14px;flex-wrap:wrap}
.scope-line strong{color:var(--ui-accent);font-size:var(--desk-small);white-space:nowrap;font-variant-numeric:tabular-nums}
.cover-preferences .scope-hint{margin:4px 0;line-height:1.7;max-width:60em}
.scope-line>p{margin:0;margin-right:auto}
.scope-explainer[open]{flex:1 1 100%}
.scope-explainer summary{
 list-style:none;display:inline-flex;align-items:center;gap:6px;color:var(--ui-accent);min-height:30px;
 font:500 var(--desk-small)/1.5 var(--font-ui);cursor:pointer
}
.scope-explainer summary:hover{text-decoration:underline}
.scope-explainer summary svg{width:14px;height:14px}
.scope-explainer[open] summary svg{transform:rotate(180deg)}
.estimate{font-variant-numeric:tabular-nums}
.cover-preferences footer strong{overflow-wrap:anywhere}
.cover-preferences .binding-results small{font-size:var(--desk-small);color:var(--ui-muted)}
.cover-preferences .binding-results h3,.cover-preferences .binding-mix h3{font:600 var(--desk-subtitle)/1.45 var(--ink-serif)}
.cover-preferences .binding-results>div{max-width:none;padding:8px 0 12px;gap:clamp(12px,3cqw,40px)}
.binding-results>div>.ink-book-cover{width:min(100%,130px);justify-self:center;box-shadow:2px 4px 10px #241f161f}
/* 新出现的撤销操作只在左面增加，不能占据刚才的预览点击位置。 */
.cover-preferences footer .binding-tools{justify-content:flex-end;flex:none;align-self:flex-end}
.cover-preferences footer .binding-tools .primary{min-width:8.45em}
.cover-preferences footer .binding-tools button{min-height:40px;white-space:nowrap}
.cover-preferences footer .binding-tools svg{width:16px;height:16px}
.cover-preferences footer button:disabled{border:1px solid var(--ui-line);background:var(--ui-surface);color:var(--ui-muted)}
.cover-preferences p[role=alert]{color:var(--danger)}
.cover-preferences p[role=status]{color:var(--ui-accent);min-height:1.55em}
.cover-preferences fieldset{margin:0;padding:0;border:0;min-width:0}
.cover-preferences button{min-height:36px;font-size:var(--desk-size);padding:6px 12px}
.binding-mix button[aria-pressed=true]{color:var(--ui-accent);background:var(--ui-control);border-color:var(--ui-accent)}
.binding-mix,.binding-results{border-top:1px solid var(--ui-line);padding:16px 0}
.binding-mix .binding-tools{justify-content:flex-start;margin-top:8px}
.binding-mix button{white-space:normal;overflow-wrap:anywhere}
.cover-preferences footer .inspect-mix{font-size:var(--desk-small);min-height:32px;margin-inline-start:8px;padding:3px 6px}
.binding-results div{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:16px;margin-top:12px}
.cover-preferences footer{position:sticky;bottom:0;z-index:3;gap:12px;border-top:1px solid var(--ui-line);background:var(--ui-page);padding:12px 0}
.cover-preferences footer>div:first-child{flex:1 1 14em}
.cover-preferences dialog{width:92vw;height:84dvh;max-height:94dvh;max-width:96vw;background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:8px;padding:0}
.cover-preferences dialog::backdrop{background:var(--folio-scrim)}
.cover-preferences dialog[open]{display:grid;grid-template-rows:auto minmax(0,1fr)}
.cover-preferences dialog header{padding:12px 20px;justify-content:flex-start;flex-wrap:nowrap;font-variant-numeric:tabular-nums;white-space:nowrap}
.cover-preferences dialog h3{flex:none;font-size:var(--desk-small);font-weight:500;line-height:1.6;color:var(--ui-muted);border-right:1px solid var(--ui-line);padding-right:12px;margin-right:4px}
.preview-title{min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.preview-index{flex:none;text-align:center}
.cover-preferences dialog header button{flex:none}
.cover-preferences .binding-room{display:flex;position:relative;min-height:0;min-width:0;width:100%;height:100%}
@container(max-width:54em){
  .cover-preferences>header{gap:8px 14px}
  .cover-preferences>header p{order:4;flex-basis:100%}
  .cover-preferences>header .choice-switch:last-child{margin-left:auto}
  .cover-preferences footer{gap:6px;padding:8px 0}
  .cover-preferences footer .binding-tools{margin-left:auto;gap:6px}
  .cover-preferences footer .binding-tools button{padding:4px 9px;min-height:36px}
  .cover-preferences>header p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:var(--desk-small)}
  .cover-preferences footer .normal-hint{display:none}
  .cover-preferences footer>div:first-child{min-width:0;flex:1 0 100%;display:flex;align-items:baseline;flex-wrap:wrap;gap:3px 9px}
  .cover-preferences footer strong{font-size:var(--desk-small)}
  .cover-preferences footer .estimate{margin-left:auto;white-space:nowrap}
  .cover-preferences footer .inspect-mix{min-height:25px;padding:0;margin:0}
}
@media(max-height:761px){
  .cover-preferences{row-gap:8px}
  .cover-preferences footer{padding-block:8px}
  .cover-preferences footer .normal-hint{display:none}
  .cover-preferences footer p[role=status]:not(.normal-hint){min-height:0}
}
@container(max-width:36em){
  .binding-results div{grid-template-columns:repeat(3,minmax(0,1fr))}
}
</style>
