<script setup lang="ts">
import {computed,ref,useId} from 'vue'
import {LayoutGrid,GalleryHorizontal,List,Table2,BookOpen,ChevronDown,Maximize2,Check} from 'lucide-vue-next'
import {columnOptions,useShelfPopup,type ShelfView} from '../shelf_layout'
import {arrangements,studyFor,studyImmersive,updateStudy,rooms,type Arrangement,type Study} from '../study'
import StudyChoices from './StudyChoices.vue'
import AppSelect from './AppSelect.vue'
import {catalogue} from '../catalogue'
const emit=defineEmits<{settings:[]}>()

const props=defineProps<{columns:number;comic?:boolean;ordinary?:boolean}>()
const view=defineModel<ShelfView>('view',{required:true})
const density=defineModel<string>('density',{required:true})
const modes=[
  {value:'grid',label:'宫格',icon:LayoutGrid},
  {value:'cover',label:'纯封面',icon:GalleryHorizontal},
  {value:'rows',label:'列表',icon:List},
  {value:'table',label:'表格',icon:Table2}
] as const
const sizes={roomy:'舒展',normal:'标准',dense:'密集'} as const
const family=computed(()=>props.comic?'comic':'novel')
const pref=computed(()=>studyFor(family.value))
const real=computed(()=>!props.ordinary&&pref.value.physical)
const options=computed(()=>modes.filter(m=>!props.comic||m.value!=='table'))
const manual=computed(()=>real.value&&pref.value.poses&&catalogue.value[family.value].manual&&Object.keys(catalogue.value[family.value].pose).length>0)
const label=computed(()=>manual.value?'手动摆放':real.value?pref.value.style==='C'?'主书展台':arrangements[pref.value.layout]:options.value.find(m=>m.value===view.value)?.label)
const uid=useId(),mode=ref<HTMLElement>(),space=ref<HTMLElement>()
const modeButton=ref<HTMLButtonElement>(),spaceButton=ref<HTMLButtonElement>()
const shown=useShelfPopup()
function close(room=false){
  ;(room?space:mode).value?.hidePopover()
  ;(room?spaceButton:modeButton).value?.focus({preventScroll:true})
}
function ordinaryView(item:ShelfView){
  view.value=item
  if(real.value)updateStudy(family.value,{physical:false})
  close()
}
function arrange(layout:Arrangement){
  updateStudy(family.value,{layout,physical:true},true)
  close()
}
function spacing(value:Study['spacing']){updateStudy(family.value,{spacing:value})}
</script>
<template>
  <div class="study-picker">
    <button ref="modeButton" type="button" :popovertarget="uid+'-m'" class="study-toggle" :title="'视图 · '+label" aria-label="视图">
      <LayoutGrid/><span>视图</span><ChevronDown/>
    </button>
    <button v-if="!ordinary" ref="spaceButton" type="button" :popovertarget="uid+'-r'" class="study-toggle" :title="'书房 · '+rooms[pref.room]" aria-label="书房">
      <BookOpen/><span>书房</span><ChevronDown/>
    </button>
    <div ref="mode" :id="uid+'-m'" popover="auto" class="study-pop study-modes" aria-label="书架视图" @toggle="shown" @keydown.esc.stop.prevent="close()">
      <h3>平面浏览<small v-if="!real">{{label}}</small></h3>
      <div class="mode-row">
        <button v-for="item in options" :key="item.value" type="button" :aria-label="'切换'+item.label"
          :aria-pressed="!real&&view===item.value" @click="ordinaryView(item.value)"><component :is="item.icon"/>{{item.label}}</button>
      </div>
      <div v-if="!real&&(view==='grid'||view==='cover')" class="mode-row columns-select">每行数量
        <span v-if="columns>0">当前 {{columns}} 列</span>
        <AppSelect v-model="density" :label="comic?'漫画列数':'书架列数'" :options="columnOptions"/>
      </div>
      <template v-if="!ordinary">
        <h3>实体陈列<small v-if="real">{{label}}</small></h3>
        <p v-if="manual">另选陈列会暂停本架手动姿态，保留顺序和固定位置。</p>
        <p v-else-if="pref.style==='C'">选择指定陈列时，主书展台会切换成底部题录。</p>
        <div class="room-layouts">
          <button v-for="(name,value) in arrangements" :key="value" :aria-pressed="real&&!manual&&pref.layout===value" @click="arrange(value)">
            {{name}}<Check v-if="real&&!manual&&pref.layout===value"/>
          </button>
        </div>
        <div v-if="real" class="mode-row"><span>密度</span>
          <button v-for="(name,value) in sizes" :key="value" :aria-pressed="pref.spacing===value" @click="spacing(value)">{{name}}</button>
        </div>
        <button v-if="real" class="full-room" @click="close();studyImmersive=true"><Maximize2/>沉浸浏览 <kbd>Esc 退出</kbd></button>
      </template>
    </div>
    <div v-if="!ordinary" :id="uid+'-r'" popover="auto" ref="space" class="study-pop study-room-picker" aria-label="快速切换书房" @toggle="shown" @keydown.esc.stop.prevent="close(true)">
      <StudyChoices :family="family" @settings="close(true);emit('settings')"/>
    </div>
  </div>
</template>
<style scoped>
.study-picker{display:flex;align-items:center;gap:3px;flex:none;font:inherit}
.study-picker button.study-toggle,.study-picker .study-modes button{
  color:var(--ui-ink);background:transparent;border:none;padding:6px 9px;display:inline-flex;align-items:center;justify-content:center;
  min-height:36px;height:auto;gap:6px;white-space:nowrap;cursor:pointer;font:inherit;border-radius:4px
}
.study-picker button.study-toggle svg,.study-modes button svg{width:16px;height:16px;flex:none;stroke-width:1.6}
.study-picker .study-toggle svg:last-child{width:12px;color:var(--ui-muted)}
.study-picker .study-toggle:hover,.study-picker .study-modes button:enabled:hover{color:var(--ui-accent);background:var(--ui-hover)}
.study-picker .study-modes button[aria-pressed=true]{color:var(--ui-accent);background:var(--chosen);box-shadow:inset 0 -2px var(--ui-accent)}
.study-picker .study-pop{
  position:fixed;margin:0;inset:auto;top:50px;left:10px;max-width:calc(100vw - 20px);max-height:calc(100vh - 70px);
  padding:17px 18px;overflow:auto;overscroll-behavior:contain;border-radius:7px;border:1px solid var(--ui-line);
  background:var(--ui-control);color:var(--ui-ink);box-shadow:0 12px 48px #111c1c30,0 2px 8px #111c1c0d;
  text-align:left;font:400 var(--desk-size)/1.5 var(--font-ui);white-space:normal;box-sizing:border-box
}
.study-picker .study-room-picker{
  width:min(68em,var(--room-span,calc(100vw - 20px)));padding:9px 16px 12px;
  box-shadow:0 8px 26px #111c1c24,0 1px 3px #111c1c0d
}
@media(max-width:1000px),(max-height:700px){.study-picker .study-room-picker{padding:6px 10px 9px}}
.study-picker .study-modes{width:384px}
.study-modes h3{display:flex;align-items:center;justify-content:space-between;font:600 var(--desk-subtitle)/1.5 var(--ink-serif);margin:0 0 8px;color:var(--ui-ink)}
.study-modes p,.study-modes h3 small{margin:0 0 4px;font:400 var(--desk-small)/1.5 var(--font-ui);color:var(--ui-muted)}
.study-modes h3 small{margin:0;color:var(--ui-accent)}
.study-modes .app-select{min-width:7em}
.study-modes h3:not(:first-child){border-top:1px solid var(--ui-line);margin-top:14px;padding-top:12px}
.study-modes .mode-row{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.study-modes .mode-row button{flex:auto}.study-modes .mode-row span{color:var(--ui-muted)}
.study-modes .mode-row.columns-select{justify-content:space-between;margin-top:8px}
.study-modes .room-layouts{display:grid;gap:3px 8px;grid-template-columns:1fr 1fr;margin-bottom:12px}
.study-picker .study-pop .room-layouts button{justify-content:space-between}
.study-picker .study-pop button.full-room{margin-top:9px;width:100%;background:var(--ui-surface);gap:12px}
.study-modes kbd{font:12px var(--font-ui);color:var(--ui-muted)}
@media(max-width:1180px){.study-picker .study-toggle svg:last-child{display:none}}
@media(max-width:970px){.study-picker button.study-toggle{padding:6px}.study-picker .study-toggle svg:first-child{display:none}}
@media(max-width:675px){.study-picker .study-toggle span{display:none}.study-picker button.study-toggle svg:first-child{display:block}}
</style>
