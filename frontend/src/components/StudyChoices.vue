<script setup lang="ts">
import {computed,nextTick,ref,shallowRef} from 'vue'
import {cycleDialogFocus} from '../shelf_layout'
import {Check,ChevronDown,Library,RotateCcw,Settings2,Undo2} from 'lucide-vue-next'
import StudyMiniature from './StudyMiniature.vue'
import ShelfRoom from './ShelfRoom.vue'
import AppSelect from './AppSelect.vue'
import {catalogue} from '../catalogue'
import type {Family} from '../privacy'
import {arrangements,directions,roomDetails,roomMatch,roomIdeas,woodNames,study,studyFor,reviseStudy,
  studyStyles,studyEdges,studyLight,studyFronts,
  shareStudy,commitStudy,rooms,themeNames,roomPalettes,studyIssue,type Study,type StudySettings} from '../study'

// 窄窗按中文词界折行，如「胡桃木 / 私人藏书馆」，避免拆开「私人」。
const roomBreak=[2,3,3,2,2,2,2]
const props=defineProps<{family:Family;settings?:boolean}>()
const emit=defineEmits<{choose:[];settings:[]}>()
const draft=shallowRef<StudySettings>(),recent=shallowRef<{before:StudySettings;after:StudySettings}>()
const status=ref(''),confirm=ref<HTMLDialogElement>()
const roomGroup=ref<HTMLElement>(),receipt=ref<HTMLElement>()
let proceed:(()=>void)|undefined
const state=computed(()=>draft.value??study.value)
const current=computed(()=>studyFor(props.family,state.value))
const dirty=computed(()=>!!draft.value&&JSON.stringify(draft.value)!==JSON.stringify(study.value))
function lookOf(s:StudySettings){
 const {selected,sort,...look}=studyFor(props.family,s)
 return JSON.stringify([look,!!s.shared,s.extend])
}
const canUndo=computed(()=>recent.value&&lookOf(recent.value.after)===lookOf(study.value))
const display=computed(()=>catalogue.value[props.family].manual&&current.value.poses&&Object.keys(catalogue.value[props.family].pose).length?'手动摆放':
  current.value.style==='C'?'主书展台':current.value.layout==='auto'?roomIdeas[current.value.room]:arrangements[current.value.layout])
const palette=computed(()=>current.value.palette??current.value.room)
const paletteStyle=computed(()=>{
 if(!state.value.extend)return {}
 const [page,,,muted,accent,onAccent,chosen]=roomPalettes[palette.value]
 return {'--ui-page':page,'--ui-ink':roomPalettes[palette.value][2],'--ui-muted':muted,'--ui-accent':accent,'--ui-on-accent':onAccent,'--chosen':chosen}
})
const samples=['雾港来信','山林手记','月下航行','花影','潮痕','空山','长日短笺','寄往南方的信笺','石阶旁的花园','旧船票','风过南岭','栖岛'].map((title,i)=>({
 id:'room-sample-'+i,title,author:'林屿',format:'txt' as const,cover_url:null
}))
const switches=[
 ['remember','记住上次视图'],['decorate','书房装饰'],['trace','进度书签'],['plaque','显示收藏铭牌']
] as const
const layouts=Object.entries(arrangements).map(([value,label])=>({value:value as Study['layout'],label}))
const woods=Object.entries(woodNames).map(([value,label])=>({value:value as Study['wood'],label}))
function requestExit(next:()=>void){
 if(!dirty.value){next();return}
 proceed=next
 if(!confirm.value?.open)confirm.value?.showModal()
}
function discard(){
 draft.value=undefined;status.value=''
 confirm.value?.close()
 const next=proceed
 proceed=undefined
 next?.()
}
defineExpose({requestExit})
// 提交和取消都会禁用操作按钮。把键盘留在结果旁，避免滚动到页首。
function finishTrial(message:string){
 draft.value=undefined
 status.value=message
 void nextTick(()=>receipt.value?.focus({preventScroll:true}))
}
function save(){
 if(!dirty.value||!draft.value)return
 if(!commitStudy(draft.value)){status.value='保存失败，试调已保留，请重试。';return}
 finishTrial('已应用')
 emit('choose')
}
function nameChanged(event:Event){
 const input=event.target as HTMLInputElement
 if(!(event as InputEvent).isComposing)change({name:input.value})
}
function change(patch:Partial<Study>){
 status.value=''
 draft.value=reviseStudy(state.value,props.family,patch,true)
}
function match(room:number,style?:Study['style'],reset=false){
 const same=current.value.room===room&&!style&&!reset
 if(same&&current.value.physical)return
 const look=roomMatch(room)
 const patch=same?{physical:true}:{...look,style:style??look.style,physical:true,...(style?{poses:false}:{})}
 if(props.settings){change(patch);return}
 const before=study.value
 if(!commitStudy(reviseStudy(before,props.family,patch,true))){status.value='切换失败，请检查书库偏好。';return}
 recent.value={before,after:study.value}
 status.value='已切换'
}
function undo(){
 if(!recent.value||!canUndo.value)return
 const {before}=recent.value,live=study.value
 const {selected,sort}=live[props.family]
 const next={...live,shared:before.shared,extend:before.extend,last:before.last,[props.family]:{...before[props.family],selected,sort}}
 if(!commitStudy(next)){status.value='撤销失败，请重试。';return}
 recent.value=undefined
 status.value='已撤销'
 // 撤销按钮此时会禁用，方向键和 Esc 应继续作用于书房面板。
 void nextTick(()=>roomGroup.value?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')?.focus())
}
function setShared(){
 status.value=''
 draft.value=shareStudy(state.value,!state.value.shared,props.family)
}
function follow(){
 status.value=''
 draft.value={...state.value,extend:!state.value.extend,last:props.family}
}
function browseRooms(event:KeyboardEvent){
 if(event.altKey||event.ctrlKey||event.metaKey||event.isComposing||event.keyCode===229)return
 const choices=(event.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>('button')
 const current=Array.from(choices).indexOf(event.target as HTMLButtonElement)
 if(current<0)return
 const index=({ArrowLeft:current-1,ArrowRight:current+1,Home:0,End:choices.length-1} as Record<string,number>)[event.key]
 if(index===undefined)return
 event.preventDefault()
 event.stopPropagation()
 choices[(index+choices.length)%choices.length].focus()
}
</script>
<template>
 <div class="study-choices" :class="{full:settings}">
  <div class="study-line summary">
   <h3 v-if="settings">书房场景</h3>
   <h3 v-else :title="current.name||undefined">{{current.name||rooms[current.room]}}</h3>
   <small v-if="settings">{{rooms[current.room]}} · {{display}}</small>
   <small v-else>{{display}} · {{state.extend?themeNames[palette]:'软件配色'}}</small>
  </div>
  <div ref="roomGroup" class="study-rooms" role="group" aria-label="切换书房" @keydown="browseRooms">
   <button v-for="(name,i) in rooms" :key="i" class="scene-card" :data-study="i===current.room?'room':undefined" :data-room-id="i"
     :aria-label="name" :aria-pressed="current.room===i" :title="roomIdeas[i]+' · '+themeNames[i]" @click="match(i)">
    <StudyMiniature :room="i"/>
    <span class="scene-name">{{name.slice(0,roomBreak[i])}}<wbr>{{name.slice(roomBreak[i])}}</span><Check v-if="current.room===i"/>
   </button>
  </div>
  <p v-if="studyIssue" role="alert">{{studyIssue}}</p>
  <div v-if="!settings" class="study-line quick-actions">
   <button :disabled="!canUndo" @click="undo"><Undo2/>撤销</button>
   <small role="status">{{status||(current.physical?'点选即应用':'点选进入实体书架')}}</small>
   <button @click="emit('settings')"><Settings2/>详细设置</button>
  </div>
  <template v-else>
   <div class="study-worktop">
    <div class="study-inspector">
     <div class="study-line">
      <h3>样架预览</h3>
      <button @click="match(current.room,undefined,true)"><RotateCcw/>恢复本间推荐</button>
     </div>
     <div class="study-proof" :style="paletteStyle">
      <div class="proof-caption"><strong :title="current.name||undefined">{{current.name||rooms[current.room]}}</strong><span>{{state.extend?themeNames[palette]:'软件配色'}}</span></div>
      <div class="study-replica" inert aria-hidden="true">
       <ShelfRoom :items="samples" :initial="samples[0].id" :family="family" :paused="true" :busy="false" :filtered="false"
        :preview-study="current" :cover="b=>b" :describe="b=>({line:family==='novel'?'第 7 章':'第 7 话',amount:'35%',progress:b.id===samples[0].id?35:0,action:'继续阅读'})"/>
      </div>
     </div>
     <h3>整窗搭配</h3>
     <div class="study-sets">
      <button v-for="opt in directions" :key="opt.style" :data-study-set="opt.style" type="button" :aria-label="opt.style+' '+opt.name"
        :aria-pressed="opt.style===current.style&&opt.room===current.room&&current.layout==='auto'&&current.palette===undefined&&display!=='手动摆放'"
        @click="match(opt.room,opt.style)"><strong>{{opt.name}}</strong><small>{{opt.detail}}</small></button>
     </div>
    </div>
    <div class="study-editor">
     <h3>名称与布局</h3>
     <div class="study-fields identity">
      <label>书房名称<input :value="current.name" data-study="name" aria-label="书房名称" maxlength="24" :placeholder="rooms[current.room]" @input="nameChanged" @compositionend="nameChanged"></label>
      <div>书房布局<AppSelect :model-value="current.style" :options="studyStyles" label="书房布局" data-study="style" @update:model-value="v=>change({style:v})"/></div>
      <div>书架陈列<AppSelect :model-value="current.layout" :options="layouts" label="书架陈列" data-study="layout" @update:model-value="v=>change({layout:v})"/></div>
     </div>
     <small v-if="display==='手动摆放'">选择其他陈列会暂停本架的手动姿态。已保存的顺序和固定位置不变。</small>
     <small v-else-if="current.style==='C'">主书展台使用固定陈列。另选陈列将切为底部题录。</small>
     <small v-else-if="current.layout!=='auto'">改用主书展台时，陈列会切回「随书房」。</small>
     <div class="study-line"><h3>整窗配色</h3><small>{{state.extend?'阅读纸色不变':'选择配色会开启全局跟随'}}</small></div>
     <div class="study-inks" role="group" aria-label="整窗配色">
      <button type="button" :data-study="current.palette===undefined?'palette':undefined" :aria-pressed="!!state.extend&&current.palette===undefined" @click="change({palette:undefined})"><Library aria-hidden="true" class="auto-ink"/>随书房<Check v-if="state.extend&&current.palette===undefined"/></button>
      <button v-for="(name,i) in themeNames" :key="name" :data-ink-id="i" :data-study="current.palette===i?'palette':undefined" :aria-label="name" :aria-pressed="!!state.extend&&current.palette===i"
        :style="{'--leaf':roomPalettes[i][0],'--pen':roomPalettes[i][4]}" @click="change({palette:i})">
       <i/>{{name}}<Check v-if="state.extend&&current.palette===i"/>
      </button>
     </div>
     <h3>外观与装饰</h3>
     <div class="study-switches">
      <label>小说和漫画共用搭配<input type="checkbox" role="switch" data-study="shared" :checked="!!state.shared" @change="setShared"></label>
      <label>全局跟随书房配色<input type="checkbox" role="switch" data-study="extend" :checked="state.extend" @change="follow"></label>
      <label v-for="[k,name] in switches" :key="k">{{name}}<input type="checkbox" role="switch" :data-study="k" :checked="current[k]" @change="change({[k]:!current[k]})"></label>
     </div>
     <small>关闭共用后恢复各自的搭配。书房名称、摆放和排序始终分别保留。</small>
     <details class="study-detail">
      <summary>材质、光线与陈列<ChevronDown aria-hidden="true"/></summary>
      <div class="study-fields">
       <div>层板材质<AppSelect :model-value="current.wood" label="层板材质" data-study="wood" :options="woods" @update:model-value="v=>change({wood:v})"/></div>
       <div>层板收边<AppSelect :model-value="current.edge" label="层板收边" data-study="edge" :options="studyEdges" @update:model-value="v=>change({edge:v})"/></div>
       <div>环境光<AppSelect :model-value="current.warmth" label="环境光" data-study="warmth" :options="studyLight" @update:model-value="v=>change({warmth:v})"/></div>
       <div>混排正封比例<AppSelect :model-value="current.fronts" label="混排正封比例" data-study="fronts" :options="studyFronts" @update:model-value="v=>change({fronts:v})"/></div>
       <div>环境亮度 · {{current.light}}%<input type="range" data-study="light" aria-label="环境亮度" min="74" max="120" step="2" :value="current.light" @input="change({light:Number(($event.target as HTMLInputElement).value)})"></div>
       <div>书籍倾斜 · {{current.lean}}%<input type="range" data-study="lean" aria-label="书籍倾斜" min="0" max="130" step="10" :value="current.lean" @input="change({lean:Number(($event.target as HTMLInputElement).value)})"></div>
      </div>
      <button @click="change(roomDetails())">恢复材质与光线</button>
     </details>
    </div>
   </div>
   <div class="study-line commit">
    <small ref="receipt" tabindex="-1" role="status">{{status||(dirty?'正在试调，尚未应用':'当前搭配')}}<span v-if="dirty">{{state.shared?' · 共用外观':family==='comic'?' · 漫画书房':' · 小说书房'}}</span></small>
    <button :disabled="!dirty" @click="finishTrial('已取消试调')">取消试调</button>
    <button class="primary" :disabled="!dirty||!!studyIssue" @click="save">应用搭配</button>
   </div>
   <dialog ref="confirm" aria-label="放弃书房试调" @cancel.stop="proceed=undefined" @keydown.tab="cycleDialogFocus">
    <h3>放弃这次试调？</h3>
    <p>尚未应用的搭配不会保存。</p>
    <div class="study-line"><button autofocus @click="confirm?.close();proceed=undefined">继续试调</button><button @click="discard">放弃试调</button></div>
   </dialog>
  </template>
 </div>
</template>
<style scoped>
.study-choices{display:grid;grid-template-columns:minmax(0,1fr);min-width:0;gap:12px;container-type:inline-size;font:400 var(--desk-size)/1.5 var(--font-ui);color:var(--ui-ink)}
.study-choices.full{gap:16px}
.study-choices h3,.study-choices p{margin:0}
.study-choices h3{font:600 var(--desk-subtitle)/1.5 var(--ink-serif);overflow-wrap:anywhere}
.study-choices small{font:400 var(--desk-small)/1.5 var(--font-ui);color:var(--ui-muted)}
.study-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.study-line>:first-child{margin-right:auto}
.study-choices button{display:inline-flex;gap:6px;align-items:center;justify-content:center;min-height:36px;padding:6px 10px;font:inherit;color:inherit;cursor:pointer;background:transparent;border:1px solid transparent;border-radius:var(--radius-control)}
.study-choices button:disabled{color:var(--ui-muted);cursor:not-allowed}
.study-choices button:enabled:hover{background:var(--ui-hover);color:var(--ui-accent)}
.study-choices button[aria-pressed=true]{background:var(--chosen);border-color:var(--ui-accent);color:var(--ui-accent)}
.study-choices button:focus-visible{outline:2px solid var(--ui-focus);outline-offset:2px}
.study-choices button svg{width:16px;height:16px;flex:none}
.study-rooms,.study-inks,.study-sets,.study-switches,.study-fields{display:grid;gap:8px;min-width:0}
.study-choices:not(.full){grid-template-columns:minmax(0,1fr) auto;gap:7px 12px}
.study-choices:not(.full) .summary{min-width:0;flex-wrap:nowrap;gap:14px}
.study-choices:not(.full) .summary h3{overflow:hidden;white-space:nowrap;text-overflow:ellipsis;margin-right:0;font-size:var(--desk-book)}
.study-choices:not(.full) .summary small{white-space:nowrap;flex:none}
.study-choices:not(.full) .study-rooms{grid-row:2;grid-column:1/-1;grid-template-columns:repeat(7,minmax(0,1fr));gap:clamp(6px,1.2cqw,14px)}
.study-choices:not(.full)>p{grid-column:1/-1}
.study-choices .quick-actions{grid-column:2;grid-row:1;gap:12px}
.study-choices .quick-actions button{padding:3px 6px;min-height:30px;white-space:nowrap;font-size:var(--desk-small)}
.study-choices .quick-actions small{color:var(--folio-rust)}
.study-choices .quick-actions button:last-child{margin-left:auto;color:var(--ui-accent)}
.study-choices .scene-card{
 display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:auto 1fr;min-width:0;
 padding:0;gap:0;border:1px solid var(--ui-line);border-radius:5px;position:relative;white-space:normal;text-align:center
}
.study-choices .scene-card[aria-pressed=true]{border-color:var(--ui-accent);box-shadow:0 0 0 1px var(--ui-accent)}
.study-choices .scene-card .room-thumb{display:flex;width:100%;aspect-ratio:1.85;border-radius:4px 4px 0 0}
.study-choices .scene-card .scene-name{font:500 var(--desk-small)/1.45 var(--font-ui);padding:7px 3px;justify-self:center;word-break:keep-all;overflow-wrap:anywhere}
.study-choices .scene-card svg{position:absolute;top:5px;right:5px;border-radius:50%;padding:3px;background:var(--ui-accent);color:var(--ui-on-accent);width:20px;height:20px}
.study-choices:not(.full) .scene-card .room-thumb{height:clamp(38px,6.8vh,68px);aspect-ratio:auto}
.study-choices:not(.full) .scene-card .scene-name{padding:5px 2px}
@container(max-width:51em){
 .study-choices:not(.full) .summary small{display:none}
 .study-choices:not(.full) .scene-card .scene-name{font-size:calc(12px * var(--font-scale));line-height:1.32}
 .study-choices:not(.full) .study-rooms{gap:6px;grid-template-columns:1fr 1.13fr 1fr 1fr 1fr 1fr 1fr}
}
@media(max-height:650px){
 .study-choices:not(.full){row-gap:4px}
 .study-choices:not(.full) .scene-card .room-thumb{height:29px}
 .study-choices:not(.full) .scene-card .scene-name{padding-block:3px}
 .study-choices:not(.full) .scene-card svg{width:16px;height:16px;top:3px;right:3px;padding:2px}
}
@container(max-width:34em){
 .study-choices:not(.full) .study-rooms{grid-template-columns:repeat(4,minmax(0,1fr))}
 .study-choices:not(.full) .summary h3{font-size:var(--desk-size)}
 .study-choices:not(.full) .quick-actions{gap:4px}
}
@container(max-width:24em){
 .study-choices:not(.full) .quick-actions{grid-column:1/-1;grid-row:3;justify-content:space-between}
 .study-choices:not(.full) .study-rooms{grid-template-columns:repeat(2,minmax(0,1fr))}
}
/* 书房与书架。选择场景时显示整套缩略图，调光时让样架随当前表单留在视野内。 */
.full .study-rooms{grid-template-columns:repeat(7,minmax(0,1fr));gap:clamp(6px,1.05cqw,12px)}
.full .scene-card .room-thumb{height:clamp(54px,7.3cqw,92px);aspect-ratio:auto}
.full .summary{align-items:baseline}
.full .summary small{font-variant-numeric:tabular-nums}
.study-worktop{
 display:grid;grid-template-columns:minmax(0,43fr) minmax(0,57fr);gap:clamp(24px,3.6cqw,44px);
 align-items:start;padding-top:6px
}
.study-inspector,.study-editor{display:grid;grid-template-columns:minmax(0,1fr);min-width:0;gap:12px}
.study-inspector{grid-column:2;grid-row:1;position:sticky;top:16px}
.study-editor{grid-column:1;grid-row:1}
.study-worktop h3{display:flex;align-items:center;min-height:36px}
.study-worktop :is(.study-inks,.study-proof)+h3,.identity~.study-line{
 border-top:1px solid var(--ui-line);padding-top:13px;margin-top:4px
}
.study-inspector .study-line button,.study-detail>button{font-size:var(--desk-small);color:var(--ui-accent)}
.study-sets{grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.study-choices .study-sets button{
 display:grid;gap:4px;border-color:var(--ui-line);white-space:normal;text-align:left;justify-content:start;
 align-content:start;padding:12px;word-break:keep-all;overflow-wrap:anywhere
}
.study-choices .study-sets button[aria-pressed=true]{box-shadow:inset 0 -2px var(--ui-accent);border-color:var(--ui-accent)}
.study-sets strong{font-weight:600}
.study-sets button:is([aria-pressed=true],:enabled:hover) small{color:var(--ui-ink)}
.study-fields{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 16px}
.study-fields>div,.study-fields>label{
 display:grid;grid-template-columns:minmax(0,1fr);min-width:0;align-items:center;gap:6px;color:var(--ui-ink);font-variant-numeric:tabular-nums
}
.study-fields.identity{grid-template-columns:minmax(0,1fr)}
.study-fields.identity>*{grid-template-columns:minmax(6em,1fr) minmax(0,58%)}
.study-fields .app-select,.study-fields input{width:100%;min-width:0;font:inherit;color:var(--ui-ink)}
.study-fields :deep(.app-select-trigger){width:100%;justify-content:space-between}
.study-fields input{min-height:36px;padding:4px 10px}
.study-fields input[type=range]{accent-color:var(--ui-accent);padding:0;margin:0;cursor:pointer;background:transparent}
.study-inks{grid-template-columns:repeat(2,minmax(0,1fr))}
.study-choices .study-inks button{
 padding:5px 9px;border-color:var(--ui-line);justify-content:start;gap:8px;white-space:nowrap;min-width:0
}
.study-choices .study-inks button[aria-pressed=true]{border-color:var(--ui-accent)}
.study-inks button i{
 flex:none;width:24px;height:20px;border:1px solid color-mix(in srgb,var(--ui-ink) 18%,transparent);
 border-radius:3px;background:linear-gradient(122deg,var(--leaf) 53%,var(--pen) 54%)
}
.study-inks button svg{margin-left:auto}
.study-choices .study-inks .auto-ink{margin:0;width:24px;height:18px}
.study-switches{grid-template-columns:repeat(2,minmax(0,1fr));gap:0 24px}
.study-switches label{
 display:flex;flex-direction:row;min-width:0;gap:8px;align-items:center;justify-content:space-between;
 cursor:pointer;padding:10px 0
}
.study-switches label:nth-child(-n+2){grid-column:1/-1;border-bottom:1px solid var(--ui-line)}
.study-switches label:nth-child(n+5){border-top:1px solid var(--ui-line)}
.study-switches input[role=switch]{flex:none}
.study-detail{border-top:1px solid var(--ui-line);margin-top:6px}
.study-detail summary{display:flex;justify-content:space-between;align-items:center;list-style:none;font-weight:600;cursor:pointer;padding-block:14px}
.study-detail summary:hover{color:var(--ui-accent)}
.study-detail summary svg{width:17px;height:17px}
.study-detail[open] summary svg{transform:rotate(180deg)}
.study-detail>button{margin-block:8px 0}
.study-proof{
 display:grid;grid-template-rows:minmax(0,1fr) auto;height:clamp(220px,34vh,366px);
 background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:6px;overflow:hidden
}
/* 让真实书架按桌面可用尺寸排版。直接传入缩略框尺寸会触发单排书和窄窗题录。 */
.study-replica{container:replica / size;display:grid;min-height:0;min-width:0;overflow:hidden}
.study-replica .study-room{zoom:.5}
@container replica (max-height:244px){.study-replica .study-room{zoom:.4}}
@container replica (max-height:195px){.study-replica .study-room{zoom:.32}}
.proof-caption{
 grid-row:2;display:flex;align-items:center;justify-content:space-between;gap:12px;
 padding:9px 14px;background:color-mix(in srgb,var(--ui-ink) 4%,var(--ui-page));border-top:1px solid var(--ui-line);
 font-size:var(--desk-small);color:var(--ui-muted)
}
.proof-caption strong{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--ui-ink)}
.proof-caption span{white-space:nowrap}
.study-choices .commit{
 position:sticky;bottom:0;z-index:3;padding-block:12px;border-top:1px solid var(--ui-line);background:var(--ui-page)
}
.study-choices .commit button{min-height:40px;min-width:6.8em;white-space:nowrap}
@container(max-width:65em){
 .study-choices .study-sets button{padding:10px 8px}
 .study-sets{gap:7px}
 .study-sets small{word-break:normal}
 .study-choices .study-inks button{padding-inline:6px;gap:5px}
 .study-inks button i{width:19px;height:18px}
}
@container(max-width:53em){
 .study-worktop{grid-template-columns:minmax(0,1fr);gap:20px}
 .study-inspector,.study-editor{grid-column:1;grid-row:auto;position:static}
 .study-proof{height:clamp(204px,30vh,270px)}
 .study-fields.identity{grid-template-columns:repeat(2,minmax(0,1fr))}
 .study-fields.identity>*{grid-template-columns:minmax(0,1fr)}
 .study-fields.identity>label{grid-column:1/-1}
 .study-switches label:nth-child(-n+2){grid-column:auto}
 .study-sets button{align-content:start}
}
@container(min-width:550px) and (max-width:910px){
 .full .study-rooms{grid-template-columns:1fr 1.18fr 1.04fr 1fr 1fr 1fr 1fr;gap:6px}
 .full .scene-card .room-thumb{height:clamp(44px,6.6cqw,60px)}
 .full .scene-card .scene-name{font-size:calc(12px * var(--font-scale));line-height:1.35;padding:4px 2px}
 .full .scene-card svg{width:16px;height:16px;top:3px;right:3px;padding:2px}
}
@container(max-width:549px){
 .full .study-rooms{grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
 .full .scene-card .room-thumb{height:48px}
 .full .scene-card .scene-name{padding-block:4px}
}
@container(max-width:30em){
 .full .study-rooms{grid-template-columns:repeat(3,minmax(0,1fr))}
 .study-switches,.study-sets{grid-template-columns:minmax(0,1fr)}
 .study-choices .study-sets button{display:flex;justify-content:space-between;gap:12px}
 .study-switches label{border-bottom:1px solid var(--ui-line);border-top:0}
 .study-choices .commit small span{display:none}
}
@container(max-width:22em){
 .study-inks,.study-fields.identity,.study-fields{grid-template-columns:minmax(0,1fr)}
 .study-choices .commit small{flex-basis:100%}
}
@media(max-height:740px){
 .study-choices.full{gap:10px}
 .study-worktop{padding-top:0}
 .study-choices .commit{padding-block:8px}
}
@media(max-height:710px){
 .study-inspector{top:8px;gap:8px}
 .study-proof{height:clamp(206px,30vh,232px)}
 .study-choices .study-sets button{padding-block:7px}
 .proof-caption{padding-block:6px}
 .study-worktop .study-proof+h3{padding-top:9px;margin-top:3px}
}
/* 窄窗口把整窗搭配沿样架右边竖排，便于在同一屏内来回试选。 */
@container (min-width:550px) and (max-width:53em){
 .study-inspector{grid-template-columns:minmax(0,1fr) minmax(12em,32%);column-gap:clamp(14px,3cqw,24px)}
 .study-inspector .study-proof{grid-area:2/1;min-height:clamp(204px,30vh,270px);height:auto}
 .study-worktop .study-inspector .study-proof+h3{grid-area:1/2;border:0;margin:0;padding:0}
 .study-inspector .study-sets{grid-area:2/2;grid-template-columns:minmax(0,1fr);grid-auto-rows:1fr}
 .study-choices .study-inspector .study-sets button{align-content:center;padding:6px 12px;gap:2px}
}
.study-choices .commit button.primary:enabled{background:var(--ui-accent);color:var(--ui-on-accent)}
.study-choices .commit button.primary:enabled:hover{background:color-mix(in srgb,var(--ui-accent) 88%,var(--ui-ink))}
.study-choices .commit button:disabled{border:1px solid var(--ui-line);background:var(--ui-surface);color:var(--ui-muted)}
.study-choices dialog{background:var(--ui-page);color:var(--ui-ink);padding:24px;border-radius:var(--radius-control);border:1px solid var(--ui-line);width:min(390px,90vw)}
.study-choices dialog p{margin:8px 0 20px}
.study-choices dialog::backdrop{background:var(--folio-scrim)}
@media(forced-colors:active){
 .study-choices .study-switches input[type=checkbox]{appearance:auto}
 .study-switches input:after{content:none}
 .study-choices button[aria-pressed=true]{outline:2px solid Highlight;outline-offset:-2px}
 .study-choices button:focus-visible{outline:3px double Highlight;outline-offset:2px}
}
</style>
