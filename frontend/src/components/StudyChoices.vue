<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {Check,ChevronLeft,ChevronRight,RotateCcw} from 'lucide-vue-next'
import StudyMiniature from './StudyMiniature.vue'
import {appearance,changeAppearance} from '../appearance'
import type {Family} from '../privacy'
import {arrangements,directions,roomDetails,roomMatch,roomIdeas,woodNames,study,studyFor,updateStudy,extendStudy,
  shareStudy,rooms,themeNames,roomPalettes,studyIssue,type Study} from '../study'

const props=defineProps<{family:Family;settings?:boolean}>()
const emit=defineEmits<{choose:[]}>()
const current=computed(()=>studyFor(props.family))
const indices=rooms.map((_,i)=>i)
const first=ref(0)
const sceneIds=computed(()=>[0,1,2].map(i=>(i+first.value)%rooms.length))
watch(()=>current.value.room,room=>{
  if(!sceneIds.value.includes(room))first.value=Math.min(room,rooms.length-3)
},{immediate:true})
function apply(values:Partial<Study>){
  updateStudy(props.family,'palette' in values?values:{...values,physical:true},true)
}
function match(room:number,style?:Study['style']){
  if(!sceneIds.value.includes(room))first.value=Math.min(room,rooms.length-3)
  const recommended=roomMatch(room)
  updateStudy(props.family,{...recommended,style:style??recommended.style,physical:true},true)
  emit('choose')
}
const arrangement=computed(()=>current.value.poses?'手动摆放':current.value.style==='C'?'主书展台':
  current.value.layout==='auto'?roomIdeas[current.value.room]:arrangements[current.value.layout])
const palette=computed(()=>themeNames[current.value.palette??current.value.room])
</script>
<template>
  <div class="study-choices" :class="{full:settings}">
    <div class="study-choice-line summary">
      <h3>{{current.name||rooms[current.room]}}</h3>
      <span>{{arrangement}} · {{study.extend?palette:'使用软件配色'}}</span>
    </div>
    <div :class="settings?'study-album':'study-rooms'" role="group" aria-label="一键搭配书房">
      <button v-if="settings" class="page" aria-label="上一间书房" @click="first=(first+rooms.length-1)%rooms.length"><ChevronLeft/></button>
      <button v-for="i in (settings?sceneIds:indices)" :key="i" class="scene-card" type="button"
        :aria-label="rooms[i]" :aria-pressed="current.room===i" :title="roomIdeas[i]+' · '+themeNames[i]" @click="match(i)">
        <StudyMiniature :room="i"/>
        <span class="scene-name">{{rooms[i]}}</span>
        <span v-if="current.room===i" class="in-use"><Check/><span v-if="settings">已选</span></span>
      </button>
      <button v-if="!settings" class="reset-tile" type="button" aria-label="恢复推荐" title="恢复当前书房的布局、材质和配色" @click="match(current.room)">
        <RotateCcw/><span>恢复推荐</span>
      </button>
      <button v-if="settings" class="page" aria-label="下一间书房" @click="first=(first+1)%rooms.length"><ChevronRight/></button>
    </div>
    <div v-if="settings" class="room-index" role="group" aria-label="切换至任意书房">
      <button v-for="(name,i) in rooms" :key="i" :aria-label="'切换至'+name" :aria-pressed="i===current.room"
        :title="name" @click="match(i)">{{['海岸','胡桃','白橡','夜航','东方','艺术','旧书店'][i]}}</button>
    </div>
    <div class="study-choice-line"><h3>整窗搭配</h3><span>选书房自动搭配，下方可微调</span></div>
    <div class="study-sets">
      <button v-for="opt in directions" :key="opt.style" type="button" :aria-label="opt.style+' '+opt.name"
        :aria-pressed="!current.poses&&opt.style===current.style&&opt.room===current.room&&current.layout==='auto'&&current.palette===undefined"
        @click="match(opt.room,opt.style)">
        <strong>{{opt.name}}</strong><small>{{opt.detail}}</small>
      </button>
    </div>
    <div class="study-match">
      <label>布局<select aria-label="书房布局" :value="current.style" @change="apply({style:($event.target as HTMLSelectElement).value as Study['style']})">
        <option value="A">底部题录</option><option value="B">右侧题录</option><option value="C">主书展台</option>
      </select></label>
      <label>陈列<select aria-label="书架陈列" :value="current.layout" @change="apply({layout:($event.target as HTMLSelectElement).value as Study['layout']})">
        <option v-for="(name,key) in arrangements" :value="key" :key="key">{{name}}</option>
      </select></label>
      <button v-if="settings" type="button" class="reset-look" @click="match(current.room)">恢复推荐</button>
      <button v-else type="button" class="done" @click="emit('choose')">完成</button>
    </div>
    <div class="study-inks" role="group" aria-label="整窗配色">
      <h3>配色</h3>
      <button type="button" :aria-pressed="!!study.extend&&current.palette===undefined" @click="apply({palette:undefined})">随书房</button>
      <button v-for="(name,i) in themeNames" :key="name" type="button" :aria-label="name" :title="name"
        :aria-pressed="!!study.extend&&current.palette===i" class="study-chip" :style="{'--leaf':roomPalettes[i][0],'--pen':roomPalettes[i][4]}"
        @click="apply({palette:i})"><span/><Check v-if="study.extend&&current.palette===i"/></button>
    </div>
    <div class="study-switches">
      <label><input type="checkbox" :checked="!!study.shared" @change="shareStudy(!study.shared,family)">小说和漫画共用搭配</label>
      <label><input type="checkbox" :checked="study.extend" @change="extendStudy(!study.extend,family)">全局跟随书房配色</label>
      <label v-if="settings" title="关闭后，下次启动回到平面书架"><input type="checkbox" :checked="current.remember" @change="updateStudy(family,{remember:!current.remember})">记住上次视图</label>
      <label v-if="settings"><input type="checkbox" :checked="appearance.motion==='reduce'" @change="changeAppearance({motion:appearance.motion==='reduce'?'system':'reduce'})">减少动态效果</label>
      <label><input type="checkbox" :checked="current.decorate" @change="updateStudy(family,{decorate:!current.decorate})">装饰</label>
      <label><input type="checkbox" :checked="current.trace" @change="updateStudy(family,{trace:!current.trace})">进度书签</label>
    </div>
    <p v-if="settings" class="study-footnote">关闭共用搭配可恢复小说和漫画各自的选择。阅读纸色与封面装帧单独保留。</p>
    <label v-if="settings" class="study-choice-line">{{family==='comic'?'漫画':'小说'}}书房名称<input :value="current.name" maxlength="24" placeholder="使用书房原名" @change="updateStudy(family,{name:($event.target as HTMLInputElement).value.trim()})"></label>
    <details class="study-detail" v-if="settings">
      <summary>材质、光线与陈列</summary>
      <div>
        <label>层板材质<select :value="current.wood" @change="updateStudy(family,{wood:($event.target as HTMLSelectElement).value as Study['wood']})">
          <option v-for="(name,k) in woodNames" :key="k" :value="k">{{name}}</option></select></label>
        <label>层板收边<select :value="current.edge" @change="updateStudy(family,{edge:($event.target as HTMLSelectElement).value as Study['edge']})">
          <option value="plain">原样</option><option value="thin">薄边</option><option value="brass">黄铜细线</option></select></label>
        <label>环境亮度 · {{current.light}}%<input type="range" min="74" max="120" step="2" :value="current.light" @change="updateStudy(family,{light:Number(($event.target as HTMLInputElement).value)})"></label>
        <label>环境光<select :value="current.warmth" @change="updateStudy(family,{warmth:Number(($event.target as HTMLSelectElement).value)})">
          <option value="-1">冷调</option><option value="0">自然</option><option value="1">暖调</option></select></label>
        <label>书籍倾斜 · {{current.lean}}%<input type="range" min="0" max="130" step="10" :value="current.lean" @change="updateStudy(family,{lean:Number(($event.target as HTMLInputElement).value)})"></label>
        <label>混排正封比例<select :value="current.fronts" @change="updateStudy(family,{fronts:Number(($event.target as HTMLSelectElement).value)})">
          <option value="-1">随书房</option><option v-for="n in [0,25,50,75,100]" :value="n" :key="n">{{n}}%</option></select></label>
        <label class="detail-check"><input type="checkbox" :checked="current.plaque" @change="updateStudy(family,{plaque:!current.plaque})">显示收藏铭牌</label>
        <button @click="updateStudy(family,roomDetails())">恢复本房间默认值</button>
      </div>
    </details>
    <p v-if="studyIssue" role="alert">{{studyIssue}}</p>
  </div>
</template>
<style scoped>
.study-choices{font:400 var(--desk-size)/1.5 var(--font-ui);color:var(--ui-ink);display:grid;gap:12px;min-width:0;grid-template-columns:minmax(0,1fr)}
.study-choice-line,.study-switches,.study-switches label,.study-match,.study-inks,.room-index,.study-match label{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.study-choice-line{justify-content:space-between;gap:6px}
.study-choice-line h3,.study-inks h3{margin:0;font:600 var(--desk-size)/1.5 var(--font-ui);overflow-wrap:anywhere}
.study-choice-line.summary h3{font:600 var(--desk-subtitle)/1.45 var(--ink-serif);letter-spacing:.04em}
.study-choice-line span,.study-sets small,.study-footnote{font-size:var(--desk-small);color:var(--ui-muted)}
.study-choices button{cursor:pointer;min-width:0;min-height:0;background:none;border:1px solid transparent;border-radius:5px;font:inherit;color:inherit;padding:4px 8px;height:auto}
.study-choices button:hover{background:var(--ui-hover);color:var(--ui-accent)}
.study-choices button:focus-visible{outline:2px solid var(--ui-focus);outline-offset:2px}
.study-choices button[aria-pressed=true]{background:var(--chosen);border-color:var(--ui-accent);color:var(--ui-accent);font-weight:600}
.study-album,.study-rooms,.study-sets{display:grid;gap:9px;grid-template-columns:repeat(3,minmax(0,1fr));position:relative}
.study-rooms{grid-template-columns:repeat(4,minmax(0,1fr))}
.study-choices button.scene-card{position:relative;display:grid;grid-template-columns:minmax(0,1fr);gap:0;border-radius:6px;padding:0;overflow:hidden;border:1px solid var(--ui-line)}
.study-choices button.scene-card:not([aria-pressed=true]):hover{border-color:var(--ui-accent)}
.study-choices button.scene-card[aria-pressed=true]{border-color:var(--ui-accent);box-shadow:0 0 0 2px var(--ui-accent)}
.study-choices .scene-card .room-thumb{width:100%;display:flex;border-radius:0;aspect-ratio:2.1}
.study-choices .scene-name{display:block;width:100%;font:500 var(--desk-small)/1.55 var(--font-ui);padding:5px 0;text-align:center;white-space:nowrap}
.study-choices [aria-pressed=true] .scene-name,.study-choices .in-use,.study-choices .room-index button[aria-pressed=true]{background:var(--ui-accent);color:var(--ui-on-accent)}
.study-choices .in-use{display:inline-flex;align-items:center;gap:4px;position:absolute;right:6px;top:6px;z-index:2;border:1px solid var(--ui-on-accent);border-radius:20px;padding:3px;box-shadow:0 2px 6px #17181359;font:600 var(--desk-small)/1.35 var(--font-ui)}
.study-choices .in-use svg,.study-choices .study-chip svg{width:15px;height:15px;stroke-width:2.6}
.study-choices .study-sets button{display:flex;flex-direction:column;align-items:center;gap:2px;line-height:1.45;padding:7px 3px;border:1px solid var(--ui-line);white-space:normal}
.study-choices .study-sets strong{font-size:var(--desk-size);font-weight:550}
.study-choices .study-sets button[aria-pressed=true]{border-color:var(--ui-accent)}
.study-match{justify-content:space-between;gap:8px}
.study-match label{flex:auto;flex-direction:row;white-space:nowrap}
.study-match select{font:inherit;flex:1;min-width:5em;background:var(--ui-control);color:var(--ui-ink);border:1px solid var(--ui-line);padding:5px 8px;border-radius:4px}
.study-choices .reset-look{color:var(--ui-accent)}
.study-choices button.reset-tile{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;border:1px dashed var(--ui-line);color:var(--ui-muted);font-size:var(--desk-small)}
.study-choices .reset-tile svg{width:19px;height:19px;stroke-width:1.65}
.study-choices .reset-tile:hover{border-color:var(--ui-accent)}
.study-choices .study-match button.done{color:var(--ui-on-accent);background:var(--ui-accent);padding:5px 16px}
.study-choices button.done:hover{filter:brightness(1.08)}
.study-inks h3{margin-right:auto}
.study-choices .study-inks button.study-chip{padding:3px;position:relative}
.study-chip span{display:block;height:23px;width:30px;margin:0;border:1px solid #8886;background:linear-gradient(125deg,var(--leaf) 55%,var(--pen) 56%);border-radius:2px}
.study-choices .study-chip svg{position:absolute;left:5px;top:5px;color:var(--pen)}
.study-switches{border-top:1px solid var(--ui-line);padding-top:11px;gap:9px 15px}
.study-choices .study-switches label{flex-direction:row;flex-wrap:nowrap;width:auto;white-space:nowrap;cursor:pointer;font-size:var(--desk-small)}
.study-choices .study-switches input{margin:0;width:15px;height:15px;accent-color:var(--ui-accent)}
.study-choice-line input{max-width:70%}
.study-choices.full{gap:18px}
.study-choices.full .study-album{gap:clamp(10px,1.55vw,27px)}
.study-album .scene-card .room-thumb{aspect-ratio:1.58}
.study-album .scene-card .scene-name{font-size:var(--desk-size);font-weight:550;padding-block:9px}
.study-album .scene-card .in-use{top:10px;right:10px;padding:4px 9px}
.study-choices .study-album button.page{position:absolute;top:39%;transform:translateY(-50%);z-index:3;border:1px solid var(--ui-line);border-radius:50%;background:var(--ui-control);box-shadow:0 3px 12px #15191528;padding:7px;display:grid;place-items:center}
.study-album button.page:first-child{left:-14px}.study-album button.page:last-child{right:-14px}
.study-album .page svg{width:17px;height:17px}
.room-index{justify-content:center;gap:clamp(3px,1vw,18px)}
.study-choices .room-index button{font-size:var(--desk-small);padding:3px 10px}
.study-choices.full .study-switches{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0;padding:0;border:1px solid var(--ui-line);border-radius:6px;background:color-mix(in srgb,var(--ui-control) 60%,transparent)}
.study-choices.full .study-switches label{font-size:var(--desk-size);display:flex;flex-direction:row-reverse;justify-content:space-between;padding:13px 16px}
.study-choices.full .study-switches label:nth-child(n+3){border-top:1px solid var(--ui-line)}
.study-choices.full .study-switches label:nth-child(2n){border-left:1px solid var(--ui-line)}
.study-choices.full .study-switches input{appearance:none;width:37px;height:21px;background:var(--ui-muted);border-radius:14px;cursor:pointer;padding:3px;border:none;flex:none}
.study-choices.full .study-switches input:checked{background:var(--ui-accent)}
.study-choices.full .study-switches input:before{display:block;content:"";width:15px;height:15px;background:var(--ui-page);border-radius:50%}
.study-choices.full .study-switches input:checked:before{margin-left:auto}
.study-choices.full .study-sets button{padding:10px 5px}
.study-choices.full .study-inks{gap:clamp(6px,1vw,14px)}
.study-choices.full .study-chip span{width:clamp(24px,3.1vw,48px);height:25px}
@media(max-width:900px){.study-choices.full .study-switches{grid-template-columns:1fr}.study-choices.full .study-switches label+label{border-top:1px solid var(--ui-line);border-left:0}}
@media(max-width:610px){.study-sets small{display:none}.study-rooms{grid-template-columns:repeat(3,minmax(0,1fr))}}
.study-detail{border-top:1px solid var(--ui-line);padding-top:13px;margin-bottom:22px}
.study-detail summary{font-weight:500;cursor:pointer}
.study-detail>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(192px,1fr));gap:16px 22px;margin-block:16px}
.study-detail>div>label{display:flex;flex-direction:column;align-items:stretch;gap:6px}
.study-detail>div>label.detail-check{align-items:center;flex-direction:row}
.study-detail label select{color:var(--ui-ink);background:var(--ui-control);border:1px solid var(--ui-line);padding:6px;border-radius:4px}
.study-detail label input[type=range]{width:100%;accent-color:var(--ui-accent)}
</style>
