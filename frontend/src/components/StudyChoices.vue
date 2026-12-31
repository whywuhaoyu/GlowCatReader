<script setup lang="ts">
import {computed,ref,shallowRef} from 'vue'
import {Check,RotateCcw,Settings2,Undo2} from 'lucide-vue-next'
import StudyMiniature from './StudyMiniature.vue'
import ShelfRoom from './ShelfRoom.vue'
import AppSelect from './AppSelect.vue'
import {catalogue} from '../catalogue'
import type {Family} from '../privacy'
import {arrangements,directions,roomDetails,roomMatch,roomIdeas,woodNames,study,studyFor,reviseStudy,
  shareStudy,commitStudy,rooms,themeNames,roomPalettes,studyIssue,type Study,type StudySettings} from '../study'

const props=defineProps<{family:Family;settings?:boolean}>()
const emit=defineEmits<{choose:[];settings:[]}>()
const draft=shallowRef<StudySettings>(),recent=shallowRef<{before:StudySettings;after:StudySettings}>()
const status=ref(''),confirm=ref<HTMLDialogElement>()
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
const samples=['雾港来信','山林手记','月下航行','花影','潮痕','空山','长日短笺','寄往南方的信笺'].map((title,i)=>({
 id:'room-sample-'+i,title,author:'林屿',format:'txt' as const,cover_url:null
}))
const switches=[
 ['remember','记住上次视图'],['decorate','书房装饰'],['trace','进度书签'],['plaque','显示收藏铭牌']
] as const
const styles=[{value:'A',label:'底部题录'},{value:'B',label:'右侧题录'},{value:'C',label:'主书展台'}] as const
const layouts=Object.entries(arrangements).map(([value,label])=>({value:value as Study['layout'],label}))
const woods=Object.entries(woodNames).map(([value,label])=>({value:value as Study['wood'],label}))
const edges=[{value:'plain',label:'原样'},{value:'thin',label:'薄边'},{value:'brass',label:'黄铜细线'}] as const
const light=[{value:-1,label:'冷调'},{value:0,label:'自然'},{value:1,label:'暖调'}]
const fronts=[-1,0,25,50,75,100].map(value=>({value,label:value===-1?'随书房':value+'%'}))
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
function save(){
 if(!dirty.value||!draft.value)return
 if(!commitStudy(draft.value)){status.value='保存失败，试调已保留，请重试。';return}
 draft.value=undefined
 status.value='已应用'
 emit('choose')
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
}
function setShared(){
 status.value=''
 draft.value=shareStudy(state.value,!state.value.shared,props.family)
}
function follow(){
 status.value=''
 draft.value={...state.value,extend:!state.value.extend,last:props.family}
}
</script>
<template>
 <div class="study-choices" :class="{full:settings}">
  <div class="study-line summary">
   <h3>{{current.name||rooms[current.room]}}</h3>
   <small>{{display}} · {{state.extend?themeNames[palette]:'软件配色'}}</small>
  </div>
  <div class="study-rooms" role="group" aria-label="切换书房">
   <button v-for="(name,i) in rooms" :key="i" class="scene-card" :data-study="i===current.room?'room':undefined" :data-room-id="i"
     :aria-label="name" :aria-pressed="current.room===i" :title="roomIdeas[i]+' · '+themeNames[i]" @click="match(i)">
    <StudyMiniature :room="i"/>
    <span>{{name}}</span><Check v-if="current.room===i"/>
   </button>
  </div>
  <p v-if="studyIssue" role="alert">{{studyIssue}}</p>
  <div v-if="!settings" class="study-line quick-actions">
   <button :disabled="!canUndo" @click="undo"><Undo2/>撤销</button>
   <small role="status">{{status||(current.physical?'点选即应用':'点选进入实体书架')}}</small>
   <button @click="emit('settings')"><Settings2/>详细设置</button>
  </div>
  <template v-else>
   <div class="study-line"><h3>整窗搭配</h3><button @click="match(current.room,undefined,true)"><RotateCcw/>恢复本间推荐</button></div>
   <div class="study-sets">
    <button v-for="opt in directions" :key="opt.style" type="button" :aria-label="opt.style+' '+opt.name"
      :aria-pressed="opt.style===current.style&&opt.room===current.room&&current.layout==='auto'&&current.palette===undefined&&display!=='手动摆放'"
      @click="match(opt.room,opt.style)"><strong>{{opt.name}}</strong><small>{{opt.detail}}</small></button>
   </div>
   <div class="study-fields">
    <div>书房布局<AppSelect :model-value="current.style" :options="styles" label="书房布局" data-study="style" @update:model-value="v=>change({style:v})"/></div>
    <div>书架陈列<AppSelect :model-value="current.layout" :options="layouts" label="书架陈列" data-study="layout" @update:model-value="v=>change({layout:v})"/></div>
    <div>书房名称<input :value="current.name" data-study="name" aria-label="书房名称" maxlength="24" :placeholder="rooms[current.room]" @input="change({name:($event.target as HTMLInputElement).value})"></div>
   </div>
   <small v-if="display==='手动摆放'">选择其他陈列会暂停本架的手动姿态。已保存的顺序和固定位置不变。</small>
   <small v-else-if="current.style==='C'">主书展台使用固定陈列。另选陈列将切为底部题录。</small>
   <small v-else-if="current.layout!=='auto'">改用主书展台时，陈列会切回「随书房」。</small>
   <div class="study-line"><h3>整窗配色</h3><small>{{state.extend?'阅读纸色不变':'选择配色会开启全局跟随'}}</small></div>
   <div class="study-inks" role="group" aria-label="整窗配色">
    <button type="button" data-study="palette" :aria-pressed="!!state.extend&&current.palette===undefined" @click="change({palette:undefined})">随书房<Check v-if="state.extend&&current.palette===undefined"/></button>
    <button v-for="(name,i) in themeNames" :key="name" :aria-label="name" :aria-pressed="!!state.extend&&current.palette===i"
      :style="{'--leaf':roomPalettes[i][0],'--pen':roomPalettes[i][4]}" @click="change({palette:i})">
     <i/>{{name}}<Check v-if="state.extend&&current.palette===i"/>
    </button>
   </div>
   <div class="study-switches">
    <label>小说和漫画共用搭配<input type="checkbox" role="switch" data-study="shared" :checked="!!state.shared" @change="setShared"></label>
    <label>全局跟随书房配色<input type="checkbox" role="switch" data-study="extend" :checked="state.extend" @change="follow"></label>
    <label v-for="[k,name] in switches" :key="k">{{name}}<input type="checkbox" role="switch" :data-study="k" :checked="current[k]" @change="change({[k]:!current[k]})"></label>
   </div>
   <small>共用仅影响外观。关闭后恢复各自搭配，书房名称、摆放、排序与当前作品分别保留。</small>
   <details class="study-detail">
    <summary>材质、光线与陈列</summary>
    <div class="study-fields">
     <div>层板材质<AppSelect :model-value="current.wood" label="层板材质" data-study="wood" :options="woods" @update:model-value="v=>change({wood:v})"/></div>
     <div>层板收边<AppSelect :model-value="current.edge" label="层板收边" data-study="edge" :options="edges" @update:model-value="v=>change({edge:v})"/></div>
     <div>环境光<AppSelect :model-value="current.warmth" label="环境光" data-study="warmth" :options="light" @update:model-value="v=>change({warmth:v})"/></div>
     <div>混排正封比例<AppSelect :model-value="current.fronts" label="混排正封比例" data-study="fronts" :options="fronts" @update:model-value="v=>change({fronts:v})"/></div>
     <div>环境亮度 · {{current.light}}%<input type="range" data-study="light" aria-label="环境亮度" min="74" max="120" step="2" :value="current.light" @input="change({light:Number(($event.target as HTMLInputElement).value)})"></div>
     <div>书籍倾斜 · {{current.lean}}%<input type="range" data-study="lean" aria-label="书籍倾斜" min="0" max="130" step="10" :value="current.lean" @input="change({lean:Number(($event.target as HTMLInputElement).value)})"></div>
    </div>
    <button @click="change(roomDetails())">恢复材质与光线</button>
   </details>
   <div class="study-proof" :style="paletteStyle">
    <div>示例预览 · {{rooms[current.room]}} · {{display}}</div>
    <ShelfRoom :items="samples" :initial="samples[0].id" :family="family" :paused="true" :busy="false" :filtered="false"
     :preview-study="current" :cover="b=>b" :proof="()=>undefined" :describe="()=>({line:'',amount:'',progress:35,action:''})" inert/>
   </div>
   <div class="study-line commit">
    <small role="status">{{status||(dirty?'正在试调，尚未应用':'当前搭配')}}</small>
    <button :disabled="!dirty" @click="draft=undefined;status=''">取消试调</button>
    <button class="primary" :disabled="!dirty||!!studyIssue" @click="save">应用搭配</button>
   </div>
   <dialog ref="confirm" aria-label="放弃书房试调" @cancel.stop="proceed=undefined">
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
.study-rooms{grid-template-columns:1fr}
.study-choices .scene-card{display:grid;grid-template-columns:72px minmax(0,1fr) 18px;gap:12px;min-width:0;justify-items:start;padding:5px 8px;white-space:normal;text-align:left}
.study-choices .scene-card .room-thumb{width:100%;aspect-ratio:2.1;display:flex;border-radius:3px}
.study-choices .scene-card[aria-pressed=true]{box-shadow:inset 2px 0 var(--ui-accent)}
.study-choices .quick-actions{padding-top:8px;border-top:1px solid var(--ui-line);gap:4px}
.study-choices .quick-actions button{padding-inline:6px}
.study-choices .quick-actions button:last-child{margin-left:auto;color:var(--ui-accent)}
.full .study-rooms{grid-template-columns:repeat(auto-fit,minmax(min(100%,9em),1fr));gap:12px}
@container(min-width:36em){.full .study-rooms{grid-template-columns:repeat(4,minmax(0,1fr))}}
@container(min-width:62em){.full .study-rooms{grid-template-columns:repeat(7,minmax(0,1fr))}}
.full .scene-card{grid-template-columns:minmax(0,1fr);padding:0;gap:0;border:1px solid var(--ui-line);border-radius:6px;position:relative}
.full .scene-card .room-thumb{aspect-ratio:1.85;border-radius:5px 5px 0 0}
.full .scene-card span:nth-child(2){font:500 var(--desk-small)/1.5 var(--font-ui);padding:8px 4px;justify-self:center}
.full .scene-card svg{position:absolute;top:6px;right:6px;border-radius:50%;padding:3px;background:var(--ui-accent);color:var(--ui-on-accent);width:21px;height:21px}
.study-sets{grid-template-columns:repeat(3,minmax(0,1fr))}
.study-choices .study-sets button{display:grid;gap:4px;border-color:var(--ui-line);white-space:normal;text-align:left;justify-content:start;padding:10px 12px}
.study-choices .study-sets button[aria-pressed=true]{box-shadow:inset 0 -2px var(--ui-accent);border-color:var(--ui-accent)}
.study-sets strong{font-weight:600}
.study-fields{grid-template-columns:minmax(0,1fr);gap:12px 16px}
@container(min-width:24em){
 .study-fields{grid-template-columns:repeat(2,minmax(0,1fr))}
 .study-choices>.study-fields>div:last-child{grid-column:1/-1}
}
@container(min-width:33em){
 .study-choices>.study-fields{grid-template-columns:repeat(3,minmax(0,1fr))}
 .study-choices>.study-fields>div:last-child{grid-column:auto}
}
/* 四个材质选项与两个滑块按组换行，避免亮度和倾斜隔行。 */
@container(min-width:48em){
 .study-detail .study-fields{grid-template-columns:repeat(4,minmax(0,1fr))}
 .study-detail .study-fields>div:has(input[type=range]){grid-column:span 2}
}
.study-fields>div{display:grid;grid-template-columns:minmax(0,1fr);align-items:center;gap:6px;color:var(--ui-muted);font-variant-numeric:tabular-nums}
.study-fields .app-select,.study-fields input{width:100%;font:inherit;color:var(--ui-ink)}
.study-fields input{min-height:36px;padding:4px 10px}
.study-fields input[type=range]{accent-color:var(--ui-accent);padding:0;margin:0;cursor:pointer;background:transparent}
.study-inks{grid-template-columns:repeat(4,minmax(0,1fr))}
@container(max-width:44em){.study-inks{grid-template-columns:repeat(2,minmax(0,1fr))}}
@container(max-width:21em){.study-inks{grid-template-columns:minmax(0,1fr)}}
.study-choices .study-inks button{padding-inline:8px;border-color:var(--ui-line);justify-content:start;gap:8px;white-space:nowrap}
.study-choices .study-inks button[aria-pressed=true]{border-color:var(--ui-accent)}
.study-inks button i{width:22px;height:20px;border:1px solid var(--ui-line);border-radius:3px;background:linear-gradient(125deg,var(--leaf) 55%,var(--pen) 56%)}
.study-inks button svg{margin-left:auto}
.study-switches{grid-template-columns:repeat(2,minmax(0,1fr));gap:0 24px}
.study-switches label{display:flex;flex-direction:row;min-width:0;gap:8px;align-items:center;justify-content:space-between;border-top:1px solid var(--ui-line);cursor:pointer;padding:12px 0}
/* 轨道和唯一的滑块由 harbor.css 的通用 switch 绘制。 */
.study-switches input[role=switch]{flex:none}
.study-detail{border-block:1px solid var(--ui-line)}
.study-detail summary{font-weight:600;cursor:pointer;padding-block:14px}
.study-detail>button{margin-block:12px}
.study-proof{display:grid;grid-template-rows:auto clamp(176px,26vh,260px);gap:8px;padding:12px;background:var(--ui-page);color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:6px}
.study-proof>div:first-child{font-size:var(--desk-small)}
.study-choices .commit{position:sticky;bottom:0;z-index:3;padding-block:12px;border-top:1px solid var(--ui-line);background:var(--ui-page)}
.study-choices .commit button.primary,.study-choices .commit button.primary:enabled:hover{background:var(--ui-accent);color:var(--ui-on-accent)}
.study-choices dialog{background:var(--ui-page);color:var(--ui-ink);padding:24px;border-radius:var(--radius-control);border:1px solid var(--ui-line);width:min(390px,90vw)}
.study-choices dialog p{margin:8px 0 20px}
.study-choices dialog::backdrop{background:var(--folio-scrim)}
@container(max-width:530px){
 .study-switches{grid-template-columns:minmax(0,1fr)}
 .study-sets{grid-template-columns:minmax(0,1fr)}
 .study-choices .study-sets button{display:flex;justify-content:space-between;gap:12px}
}
@media(forced-colors:active){.study-choices .study-switches input[type=checkbox]{appearance:auto}.study-switches input:after{content:none}}
</style>
