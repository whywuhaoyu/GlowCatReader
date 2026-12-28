<script setup lang="ts">
import {computed} from 'vue'
import {Check,RefreshCw,RotateCcw,Shuffle} from 'lucide-vue-next'
import {editionFor,editionNames,editionPrints} from '../edition_art'
import {allSeries,allTones,seriesNames,tones,type CoverChoice,type WorkshopBook} from '../cover_design'
import Cover from './Cover.vue'
import BindingPresets from './BindingPresets.vue'

const props=defineProps<{book:WorkshopBook;choice:CoverChoice;art:boolean;solo:boolean;busy:boolean}>()
const emit=defineEmits<{set:[value:CoverChoice];apply:[value:CoverChoice];shuffle:[];reset:[];busy:[value:boolean]}>()
const edition=computed(()=>props.choice.edition||1)
const active=computed(()=>editionFor(props.book,props.choice))
const sample=computed(()=>({...props.book,cover_url:null}))
const fonts={song:'宋体',hei:'黑体',kai:'楷体'}
const colors=['#14473f','#566353','#25334a','#773f32','#e3d8c2']
const crop=[
  ['zoom','放大',100,300,100],['focusX','水平焦点',0,100,50],['focusY','垂直焦点',0,100,50],['exposure','明暗',45,165,100]
] as const
function variant(id:number,print=0):CoverChoice{
  return id===1?{series:'coast'}:{edition:id,print}
}
function selectMode(id:number,print=id===7?3:0){
  if(!id||id>8)return
  if(id===edition.value&&props.art&&id>1)emit('set',{print})
  else emit('apply',variant(id,print))
}
const value=(e:Event)=>(e.target as HTMLInputElement).value
const checked=(e:Event)=>(e.target as HTMLInputElement).checked||undefined
function val(e:Event,k:keyof CoverChoice){
  const raw=value(e)
  emit('set',{[k]:raw?Number(raw):undefined})
}
function usePhoto(e:Event){
  if(checked(e))emit('set',{photo:true})
  else emit('set',{photo:undefined,focusX:undefined,focusY:undefined,zoom:undefined,exposure:undefined})
}
</script>

<template>
  <div class="press-stack">
    <label class="press-mode"><span>装帧模式</span>
      <select aria-label="装帧模式" :value="edition" @change="selectMode(Number(value($event)))">
        <option v-for="(name,i) in editionNames.slice(1)" :key="name" :value="i+1">{{name}}</option>
      </select>
    </label>
    <div class="press-row quick">
      <button @click="emit('shuffle')" :title="edition===1?'为这本书自动挑选其他设计':'使用相同工艺的下一种版式'"><Shuffle/>{{edition===1?(solo?'换一款':'重新搭配'):'相似风格'}}</button>
      <button @click="selectMode(edition%8+1)"><RefreshCw/>换一组</button>
      <button @click="emit('reset')"><RotateCcw/>自动搭配</button>
    </div>
    <div v-if="edition!==1" class="press-samples" role="group" aria-label="版式">
      <button v-for="(name,i) in editionPrints[edition]" :key="name" :aria-label="name" :title="name"
        :aria-pressed="art&&i===(choice.print||0)" @click="selectMode(edition,i)">
        <Cover :book="sample" :preview="variant(edition,i)"/>
      </button>
    </div>
    <template v-if="edition===1">
      <div class="press-row press-inks" role="group" aria-label="封面配色">
        <button :aria-pressed="!choice.tone" @click="emit('set',{tone:undefined})">随款</button>
        <button v-for="id in allTones" :key="id" :aria-label="tones[id].name" :title="tones[id].name"
          :style="{background:tones[id].colors[0],color:tones[id].colors[1]}" :aria-pressed="choice.tone===id" @click="emit('set',{tone:id})">
          <Check v-if="choice.tone===id"/>
        </button>
      </div>
      <div class="press-samples classics" role="group" aria-label="装帧系列">
        <button v-for="id in allSeries" :key="id" :title="seriesNames[id]" :aria-label="seriesNames[id]"
          :aria-pressed="art&&choice.series===id" @click="emit('set',{series:id,variant:undefined})">
          <Cover :book="sample" :preview="{series:id,tone:choice.tone}"/><span>{{seriesNames[id]}}</span>
        </button>
      </div>
    </template>
    <template v-else>
      <template v-if="solo&&book.cover_url&&(edition===4||edition===7)">
        <label class="press-switch">原图取景<input type="checkbox" :checked="choice.photo" @change="usePhoto"></label>
        <div v-if="choice.photo">
          <label v-for="[k,name,min,max,initial] in crop" :key="k">{{name}}
            <input type="range" :min="min" :max="max" :value="choice[k]??initial" @input="val($event,k)">
          </label>
          <button @click="emit('set',{zoom:undefined,focusX:undefined,focusY:undefined,exposure:undefined})">重置取景</button>
        </div>
      </template>
      <label>标题字体<select :value="choice.font||''" @change="emit('set',{font:(value($event)||undefined) as CoverChoice['font']})">
        <option value="">随版式</option><option v-for="(name,k) in fonts" :key="k" :value="k">{{name}}</option></select>
      </label>
      <label>字距<input type="range" min="0" max="8" :value="choice.tracking??2" @input="val($event,'tracking')"></label>
      <div v-if="edition===3" class="press-row press-inks cloth" aria-label="精装布面">
        <button v-for="(color,i) in colors" :key="color" :style="{background:color}" :aria-pressed="active.bg===color"
          :aria-label="['墨绿','鼠尾草','深海','红棕','象牙'][i]" @click="emit('set',{paper:color,ink:i===4?'#283333':undefined})"/>
      </div>
      <details><summary>纸墨与排版</summary>
        <label>署名字体<select :value="choice.authorFont||''" @change="emit('set',{authorFont:(value($event)||undefined) as CoverChoice['font']})">
          <option value="">随版式</option><option v-for="(name,k) in fonts" :key="k" :value="k">{{name}}</option></select></label>
        <label>标题字号<input type="range" min="70" max="125" :value="choice.scale||100" @input="val($event,'scale')"></label>
        <label>封面底色<input type="color" :value="active.bg" @input="emit('set',{paper:value($event)})"></label>
        <label>印墨颜色<input type="color" :value="active.ink" @input="emit('set',{ink:value($event)})"></label>
        <button @click="emit('set',{paper:undefined,ink:undefined,font:undefined,authorFont:undefined,scale:undefined,tracking:undefined})">恢复版式默认</button>
      </details>
      <details><summary>工艺与装订</summary>
        <label>材质<select :value="choice.material||''" @change="emit('set',{material:(value($event)||undefined) as CoverChoice['material']})">
          <option value="">随版式</option><option value="cloth">亚麻布面</option><option value="paper">纸面</option><option value="hide">皮纹</option>
        </select></label>
        <label class="press-switch">内框线<input type="checkbox" :checked="choice.frame" @change="emit('set',{frame:checked($event)})"></label>
        <label class="press-switch">丝带书签<input type="checkbox" :checked="choice.ribbon" @change="emit('set',{ribbon:checked($event)})"></label>
      </details>
    </template>
    <details :open="edition===6||edition===7">
      <summary>书脊与卷号</summary>
      <label>厚度<input type="range" min="10" max="46" :value="active.d" @input="val($event,'thickness')"></label>
      <button @click="emit('set',{thickness:undefined})">按开本估算</button>
      <template v-if="solo">
        <label>卷号<input type="number" min="1" max="9999" :value="choice.volume" :placeholder="active.vol?String(active.vol):'未编号'" @change="val($event,'volume')"></label>
        <label>脊题<input maxlength="28" :value="choice.spine" placeholder="同书名" @input="emit('set',{spine:value($event)||undefined})"></label>
      </template>
      <small v-else>只采用各书确认的卷号，样书编号不会复制给其他作品。</small>
    </details>
    <details v-if="solo&&edition!==1" :open="edition===8">
      <summary>藏书印与封底</summary>
      <label>印记<input maxlength="24" :value="choice.imprint" placeholder="藏书印或书房名" @input="emit('set',{imprint:value($event)||undefined})"></label>
      <label>书腰<input maxlength="28" :value="choice.belt" placeholder="一句荐语" @input="emit('set',{belt:value($event)||undefined})"></label>
      <textarea maxlength="72" aria-label="封底题字" placeholder="封底题字或收藏日期" :value="choice.memo" @input="emit('set',{memo:value($event)||undefined})"/>
    </details>
    <slot/>
    <BindingPresets :choice="choice" :busy="busy" @use="emit('apply',$event)" @busy="emit('busy',$event)"/>
  </div>
</template>
