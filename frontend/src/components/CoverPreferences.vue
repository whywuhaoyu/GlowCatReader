<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {Library,Undo2,X} from 'lucide-vue-next'
import type {Book} from '../book_types'
import type {Comic} from '../comic_pages'
import {asComicCover,commitCovers,coverDesign,coverDrafts,coverProblem,defaultChoices,defaultFor,defaultScope,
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
const impact=computed(()=>{
  const eligible:WorkshopBook[]=[]
  const counts={locked:0,personal:0,online:0,picture:0}
  let sameCount=0
  const items=family.value==='comic'?(props.comics||[]).map(c=>asComicCover(c)):props.books||[]
  for(const item of items){
    const reason=defaultScope(item)
    if(reason==='private')continue
    if(reason!=='eligible'){counts[reason]++;continue}
    eligible.push(item)
    if(JSON.stringify(defaultFor(item,current.value))===JSON.stringify(defaultFor(item,pool.value)))sameCount++
  }
  const reasons=[['图片',counts.picture],['锁定',counts.locked],['单本定制',counts.personal],['来源展示',counts.online],['样式不变',sameCount]]
    .filter(([,n])=>n).map(([label,n])=>label+' '+n).join('、')
  const keep=Object.values(counts).reduce((sum,v)=>sum+v,sameCount)
  return {eligible,reasons,keep,modify:eligible.length-sameCount}
})
const preview=computed(()=>impact.value.eligible.length?impact.value.eligible:demos.value)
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
  reset(draft?.pool||current.value,draft&&!draft.restore?'已找回上次预览，尚未应用。':'',draft?.restore)
  if(draft){
    multiple.value=draft.multiple
    active.value={...draft.active}
  }
},{immediate:true})
watch([pool,active,multiple,restoring],([list,choice,mix,restore])=>{
  if(dirty.value)coverDrafts[family.value]={pool:list.map(c=>({...c})),active:{...choice},multiple:mix,restore}
  else delete coverDrafts[family.value]
},{flush:'sync'})
watch([family,()=>impact.value.eligible.map(item=>[item.id,item.title,item.author,item.cover_sha256])],([scope,next],[oldScope,old])=>{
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
  if(blocked.value||!dirty.value||props.incomplete||multiple.value&&!pool.value.length)return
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
      <div><h2>默认装帧</h2><p>{{scopeName}}现用方案 · {{summary(current)}}</p></div>
      <div class="choice-switch" role="group" aria-label="应用对象">
        <button v-for="f in (['novel','comic'] as const)" :key="f" :disabled="blocked" :aria-pressed="family===f" @click="family=f">{{f==='novel'?'小说':'漫画'}}</button>
      </div>
    </header>
    <p v-if="family==='novel'">用于在架和今后导入的本地缺图小说。网络书沿用来源展示。</p>
    <p v-else>用于无原页封面的漫画。保留首图、上传图和指定内页，原图暂时打不开也不会被替换。</p>
    <p>仅统计可见作品。回收站及受隐私保护的作品不参与预览或调整。</p>
    <div class="binding-tools">
      <div class="choice-switch" role="group" aria-label="搭配方式">
        <button :disabled="blocked" :aria-pressed="!pool.length&&!multiple" @click="reset([])">自动搭配</button>
        <button :disabled="blocked" :aria-pressed="!!pool.length&&!multiple" @click="single">指定一款</button>
        <button :disabled="blocked" :aria-pressed="multiple" @click="mix">混搭多款</button>
      </div>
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
        <button :disabled="blocked" @click="openShelf"><Library/>在书架中预览</button>
      </header>
      <div><Cover v-for="b in preview.slice(0,6)" :key="b.id" :book="b" :preview="proof(b)"/></div>
    </section>
    <footer ref="footer">
      <div>
        <strong>{{multiple&&!pool.length?'混搭 · 尚未选款':(dirty?(restoring?'恢复预览 · ':'预览 · '):'')+summary(pool)}}</strong>
        <button v-if="multiple&&pool.length" type="button" class="link inspect-mix" :disabled="blocked" @click="inspectMix">查看已选</button>
        <p v-if="incomplete">书目尚未完整载入，暂不能核对影响范围。</p>
        <p v-else-if="dirty">预计改变 {{impact.modify}} 本，保留 {{impact.keep}} 本{{impact.reasons?'（'+impact.reasons+'）':''}}。</p>
        <p v-if="error||coverProblem" role="alert">{{error||coverProblem}}</p>
        <p v-else role="status">{{saving?'正在保存…':notice||(restoring?'尚未恢复。确认后才会替换现用方案。':multiple&&!pool.length?'请选择要混搭的版式。':dirty?'尚未应用，预览仅保留到关闭或切换书库。':'正在使用此方案。')}}</p>
      </div>
      <div class="binding-tools">
        <button v-if="dirty" :disabled="blocked" @click="discard">放弃预览</button>
        <button v-else-if="previous" ref="previousButton" :disabled="blocked" title="先预览，再确认是否撤销上次应用" @click="previewPrevious"><Undo2/>预览上次方案</button>
        <button ref="applyButton" class="primary" :disabled="blocked||!dirty||incomplete||multiple&&!pool.length" @click="apply">{{restoring?'确认恢复':'应用默认装帧'}}</button>
      </div>
    </footer>
    <dialog ref="shelf" @close="viewing=false" aria-label="默认装帧书架预览" @keydown.tab="cycleDialogFocus">
      <header>
        <h3>{{scopeName}} · {{impact.eligible.length?'适用作品':'示例书架'}}</h3>
        <button :disabled="!index" @click="index--">上一本</button>
        <span>{{index+1}} / {{preview.length}}</span>
        <button :disabled="index+1>=preview.length" @click="index++">下一本</button>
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
.cover-preferences p{color:var(--ui-muted);font-size:var(--desk-small);line-height:1.55;text-wrap:pretty}
.cover-preferences h2{font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.cover-preferences header p{margin-top:4px}
.cover-preferences p[role=alert]{color:var(--danger)}
.cover-preferences p[role=status]{color:var(--ui-accent);min-height:1.55em}
.cover-preferences fieldset{margin:0;padding:0;border:0;min-width:0}
.cover-preferences button{min-height:36px;font-size:var(--desk-size);padding:6px 12px}
.binding-mix button[aria-pressed=true]{color:var(--ui-accent);background:var(--ui-control);border-color:var(--ui-accent)}
.binding-mix,.binding-results{border-top:1px solid var(--ui-line);padding:16px 0}
.binding-mix .binding-tools{justify-content:flex-start;margin-top:8px}
.binding-mix button{white-space:normal;overflow-wrap:anywhere}
.cover-preferences footer .inspect-mix{font-size:var(--desk-small);min-height:32px;margin-inline-start:8px;padding:3px 6px}
.binding-results div{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:16px;margin-top:12px;max-width:740px}
.cover-preferences footer{position:sticky;bottom:0;z-index:3;gap:12px;border-top:1px solid var(--ui-line);background:var(--ui-page);padding:12px 0}
.cover-preferences footer>div:first-child{flex:1 1 14em}
.cover-preferences dialog{width:92vw;height:84dvh;max-height:94dvh;max-width:96vw;background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:8px;padding:0}
.cover-preferences dialog::backdrop{background:var(--folio-scrim)}
.cover-preferences dialog[open]{display:grid;grid-template-rows:auto minmax(0,1fr)}
.cover-preferences dialog header{padding:12px 20px;justify-content:flex-start;font-variant-numeric:tabular-nums}
.cover-preferences dialog h3{margin-right:auto}
.cover-preferences .binding-room{display:flex;position:relative;min-height:0;min-width:0;width:100%;height:100%}
@container(max-width:36em){
  .binding-results div{grid-template-columns:repeat(3,minmax(0,1fr))}
  .cover-preferences footer{gap:6px;padding:8px 0}
  .cover-preferences footer .binding-tools{margin-left:auto}
}
</style>
