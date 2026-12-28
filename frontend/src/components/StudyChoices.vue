<script setup lang="ts">
import {computed,ref} from 'vue'
import {Check,ChevronLeft,ChevronRight} from 'lucide-vue-next'
import StudyMiniature from './StudyMiniature.vue'
import {appearance,changeAppearance} from '../appearance'
import type {Family} from '../privacy'
import {directions,roomDetails,woodNames,study,updateStudy,extendStudy,rooms,themeNames,roomPalettes,studyIssue,type Study} from '../study'

const props=defineProps<{family:Family;settings?:boolean}>()
const emit=defineEmits<{choose:[]}>()
const current=computed(()=>study.value[props.family])
const first=ref([0,5,6].includes(current.value.room)?1:Math.min(4,current.value.room))
const sceneIds=computed(()=>[0,1,2].map(i=>(i+first.value)%rooms.length))
function apply(values:Partial<Study>){
  updateStudy(props.family,{...values,physical:true},true)
  emit('choose')
}
</script>
<template>
  <div class="study-choices" :class="{full:settings}">
    <div v-if="settings" class="study-album">
      <button class="page" aria-label="上一间书房" @click="first=(first+rooms.length-1)%rooms.length"><ChevronLeft/></button>
      <button v-for="i in sceneIds" :key="i" :aria-pressed="current.physical&&current.room===i" @click="apply({room:i})">
        <StudyMiniature :room="i"/><span>{{rooms[i]}}</span>
      </button>
      <button class="page" aria-label="下一间书房" @click="first=(first+1)%rooms.length"><ChevronRight/></button>
    </div>
    <h3 v-if="!settings">整窗搭配</h3>
    <div class="study-sets">
      <button v-for="opt in directions" :key="opt.style" type="button" :aria-label="opt.style+' '+opt.name"
        :aria-pressed="current.physical&&opt.style===current.style"
        @click="apply({...roomDetails(),style:opt.style,room:opt.room,palette:undefined,layout:'auto'})">
        <span v-if="!settings" :class="'study-mini set-'+opt.style" aria-hidden="true"><i v-for="i in 8" :key="i"/></span>
        <strong>{{opt.name}}</strong><small>{{opt.detail}}</small>
      </button>
    </div>
    <div v-if="!settings" class="study-choice-line"><h3>更换书房</h3><span>保留整窗布局与装帧</span></div>
    <div v-if="!settings" class="study-rooms">
      <button v-for="(name,i) in rooms" :key="name" type="button" :aria-pressed="current.physical&&current.room===i"
        :aria-label="name" :title="themeNames[i]" @click="apply({room:i})">
        <span class="study-swatch" :style="{background:roomPalettes[i][0]}">
          <i v-for="j in [1,4,2,7]" :key="j" :style="{background:roomPalettes[i][j]}"/></span>
        {{name}}<Check v-if="current.physical&&current.room===i"/>
      </button>
    </div>
    <div class="study-inks" role="group" aria-label="整窗配色">
      <h3>配色</h3>
      <button type="button" :aria-pressed="current.palette===undefined" @click="apply({palette:undefined})">随书房</button>
      <button v-for="(name,i) in themeNames" :key="name" type="button" :aria-label="name" :title="name"
        :aria-pressed="current.palette===i" class="study-chip" :style="{'--leaf':roomPalettes[i][0],'--pen':roomPalettes[i][4]}"
        @click="apply({palette:i})"><span/></button>
    </div>
    <div v-if="settings" class="study-choice-line"><h3>{{current.name||rooms[current.room]}}</h3><span>更换书房保留整窗布局和书籍装帧</span></div>
    <div class="study-switches">
      <label v-if="settings" title="关闭后，下次启动回到平面书架"><input type="checkbox" :checked="current.remember" @change="updateStudy(family,{remember:!current.remember})">记住上次视图</label>
      <label><input type="checkbox" :checked="study.extend" @change="extendStudy(!study.extend,family)">管理页也用书房配色</label>
      <label v-if="settings"><input type="checkbox" :checked="appearance.motion==='reduce'" @change="changeAppearance({motion:appearance.motion==='reduce'?'system':'reduce'})">减少动态效果</label>
      <label><input type="checkbox" :checked="current.decorate" @change="updateStudy(family,{decorate:!current.decorate})">装饰</label>
      <label><input type="checkbox" :checked="current.trace" @change="updateStudy(family,{trace:!current.trace})">进度书签</label>
    </div>
    <p v-if="settings" class="study-footnote">小说和漫画可分别设置。切换书房会保留书籍装帧和阅读纸色。</p>
    <label v-if="settings" class="study-choice-line">书房名称<input :value="current.name" maxlength="24" placeholder="使用书房原名" @change="updateStudy(family,{name:($event.target as HTMLInputElement).value.trim()})"></label>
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
.study-choices{font:400 var(--desk-size)/1.55 var(--font-ui);color:var(--ui-ink);display:grid;gap:11px;min-width:0}
.study-choice-line,.study-switches,.study-switches label{display:flex;align-items:center;flex-wrap:wrap;gap:7px}
.study-choices .study-switches label{flex-direction:row;flex-wrap:nowrap;width:auto;white-space:nowrap;font-size:13px}
.study-choice-line{justify-content:space-between;gap:10px}
.study-choice-line span,.study-sets small{font-size:12px;color:var(--ui-muted)}
.study-choices h3{margin:0;font:600 16px/1.45 var(--ink-serif)}
.study-sets,.study-rooms{display:grid;gap:6px;grid-template-columns:repeat(3,minmax(0,1fr))}
.study-rooms{grid-template-columns:repeat(2,minmax(0,1fr))}
.study-choices :is(.study-rooms,.study-sets) button{border-radius:4px;min-width:0;display:flex;gap:7px;padding:8px;border:1px solid transparent;background:transparent;
 align-items:center;justify-content:flex-start;height:auto;width:auto;white-space:normal;text-align:left;font:inherit;color:inherit}
.study-choices .study-sets button{flex-direction:column;align-items:stretch;gap:4px;line-height:1.35;padding:5px 6px 9px}
.study-choices .study-sets strong{font-weight:600;font-size:13px}
.study-choices .study-sets button:hover,.study-choices .study-rooms button:hover{background:var(--ui-hover)}
.study-choices :is(.study-rooms,.study-sets) button[aria-pressed=true]{background:var(--chosen);border-color:color-mix(in srgb,var(--ui-accent) 35%,transparent)}
.study-inks{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.study-inks h3{margin-right:auto}
.study-choices .study-inks button{padding:4px 7px;color:inherit;height:auto;min-height:28px;background:none;border:1px solid transparent;border-radius:4px}
.study-choices .study-inks button[aria-pressed=true]{background:var(--chosen);border-color:var(--ui-accent)}
.study-choices .study-inks button:hover{border-color:var(--ui-muted)}
.study-choices .study-inks button.study-chip{padding:4px}
.study-chip span{display:block;height:20px;width:24px;margin:0;border:1px solid #8885;background:linear-gradient(125deg,var(--leaf) 55%,var(--pen) 56%)}
.study-swatch{flex:none;height:21px;width:42px;display:flex;overflow:hidden;border:1px solid #80808050;border-radius:2px}
.study-swatch i{flex:1}.study-swatch i:last-child{flex:.55}
.study-rooms svg{margin-left:auto;flex:none;width:15px;color:var(--ui-accent)}
.study-switches{border-top:1px solid var(--ui-line);padding-top:10px;gap:8px 16px;font-size:13px}
.study-choices .study-switches input{margin:0;width:15px;height:15px}
.study-mini{display:grid;grid-template-columns:repeat(4,1fr);gap:11% 9%;position:relative;aspect-ratio:1.95;
 background:#f7f6ef;border:1px solid #8884;border-left:10px solid #d9e4df;padding:10% 9% 5%;margin-bottom:4px}
.study-mini i{display:block;background:#243c43;box-shadow:2px 2px 3px #0004}
.study-mini i:nth-child(2n){background:#b0bfb1}.study-mini i:nth-child(3n){background:#e4ddcc}
.study-mini i:nth-child(7n){background:#a14a32}
.study-mini.set-B{border-color:#18332e;border-right-width:25%;padding:9% 7% 4%;background:linear-gradient(#493024 46%,#a37755 47% 51%,#301e19 52%,#7d5439)}
.study-mini.set-C{background:linear-gradient(90deg,#b0c2c8 0 41%,#f6f4f0 41%);padding:6% 5% 5% 42%;border-left-color:#eaeae6;gap:14% 6%}
.study-mini.set-C::before{content:"";position:absolute;inset:15% 66% 10% 8%;background:linear-gradient(140deg,#223036 52%,#afc3c8 53% 62%,#212b30 63%);clip-path:polygon(50% 0,100% 25%,80% 25%,95% 100%,5% 100%,20% 25%,0 25%)}
.study-mini.set-A::before{content:"";height:11%;background:linear-gradient(155deg,transparent 54%,#53716455 55% 62%,#c16349 63% 68%,#36575055 69%);position:absolute;inset:4% 6% auto 10%}
.study-choice-line input{max-width:70%}
@media(max-width:580px){.study-sets small{display:none}.study-rooms{grid-template-columns:1fr}.study-choices .study-rooms button{padding-block:5px}}
.study-choices.full{gap:20px;display:flex;flex-direction:column}
.study-choices.full .study-album{order:-3}
.study-choices.full .study-switches{order:-2;margin-top:clamp(10px,3vh,36px)}
.study-footnote{font:400 13px/1.6 var(--font-ui);color:var(--ui-muted)}
.study-choices.full .study-album button.page:not(:focus-visible){opacity:.45}
.study-choices.full .study-album:hover button.page{opacity:1}
.study-choices.full .study-choice-line:has(h3){display:none}
.study-album{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(10px,1.55vw,27px);position:relative}
.study-album button{display:flex;flex-direction:column;gap:10px;border:0;background:none;font:500 clamp(13px,1.2vw,18px)/1.55 var(--font-ui);color:var(--ui-ink);padding:0;min-width:0}
.study-album .room-thumb{border-radius:6px}
.study-album button[aria-pressed=true] .room-thumb,.study-album button:hover .room-thumb{outline:2px solid var(--ui-accent);outline-offset:3px}
.study-album button.page{position:absolute;top:32%;z-index:2;border-radius:50%;background:var(--ui-control);box-shadow:0 3px 12px #15191528;padding:7px}
.study-album button.page:first-child{left:-15px}.study-album button.page:last-child{right:-15px}
.study-choices.full .study-switches{display:grid;gap:0;padding:0;border:1px solid var(--ui-line);border-radius:6px;background:color-mix(in srgb,var(--ui-control) 60%,transparent)}
.study-choices.full .study-switches label{font-size:var(--desk-size);display:flex;flex-direction:row-reverse;justify-content:space-between;align-items:center;padding:13px 18px;cursor:pointer}
.study-choices.full .study-switches label+label{border-top:1px solid var(--ui-line)}
.study-choices.full .study-switches input{appearance:none;width:37px;height:21px;background:var(--ui-muted);border-radius:14px;cursor:pointer;padding:3px;border:none}
.study-choices.full .study-switches input:checked{background:var(--ui-accent)}
.study-choices.full .study-switches input:before{display:block;content:"";width:15px;height:15px;background:var(--ui-page);border-radius:50%}
.study-choices.full .study-switches input:checked:before{margin-left:auto}
.study-choices.full .study-sets button{justify-content:center;align-items:center;padding:8px 5px}
.study-choices.full .study-sets strong{font-size:clamp(14px,1.15vw,17px)}
.study-choices.full .study-inks{gap:clamp(6px,1vw,14px)}
.study-choices.full .study-chip span{width:clamp(24px,3.1vw,48px);height:25px}
.study-choices.full .study-choice-line{display:flex;flex-direction:row;align-items:center;justify-content:space-between}
.study-detail{border-top:1px solid var(--ui-line);padding-top:13px;margin-bottom:22px}
.study-detail summary{font-weight:500;cursor:pointer}
.study-detail>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(192px,1fr));gap:16px 22px;margin-block:16px}
.study-detail>div>label{display:flex;flex-direction:column;align-items:stretch;gap:6px}
.study-detail>div>label.detail-check{align-items:center;flex-direction:row}
.study-detail label select{color:var(--ui-ink);background:var(--ui-control);border:1px solid var(--ui-line);padding:6px;border-radius:4px}
.study-detail label input[type=range]{width:100%;accent-color:var(--ui-accent)}
</style>
