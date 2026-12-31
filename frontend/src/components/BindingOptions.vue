<script setup lang="ts">
import {computed} from 'vue'
import {RotateCcw,Shuffle} from 'lucide-vue-next'
import {editionFor} from '../edition_art'
import type {CoverChoice,WorkshopBook} from '../cover_design'
import BindingPicker from './BindingPicker.vue'
import AppSelect from './AppSelect.vue'
import BindingPresets from './BindingPresets.vue'

const props=defineProps<{book:WorkshopBook;choice:CoverChoice;art:boolean;solo:boolean;busy:boolean}>()
const emit=defineEmits<{browse:[id:number];set:[value:CoverChoice];apply:[value:CoverChoice];shuffle:[];reset:[];busy:[value:boolean]}>()
const edition=computed(()=>props.choice.edition||1)
const active=computed(()=>editionFor(props.book,props.choice))
const fonts=[{value:'',label:'随版式'},{value:'song',label:'宋体'},{value:'hei',label:'黑体'},{value:'kai',label:'楷体'}] as const
const colors=['#14473f','#566353','#25334a','#773f32','#e3d8c2']
const crop=[
  ['zoom','放大',100,300,100],['focusX','水平焦点',0,100,50],['focusY','垂直焦点',0,100,50],['exposure','明暗',45,165,100]
] as const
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
    <BindingPicker :book="book" :choice="choice" :art="art" @set="emit('set',$event)"
      @browse="emit('browse',$event)">
      <div class="press-row quick">
        <button @click="emit('shuffle')"><Shuffle/>{{edition===1?'换一种图案':'换一种版式'}}</button>
        <button @click="emit('reset')"><RotateCcw/>{{solo?'按本书重新搭配':'按各书重新搭配'}}</button>
      </div>
    </BindingPicker>
    <template v-if="edition!==1">
      <div v-if="edition===3" class="press-row press-inks cloth" aria-label="精装布面">
        <button v-for="(color,i) in colors" :key="color" :style="{backgroundColor:color}" :aria-pressed="active.bg===color"
          :aria-label="['墨绿','鼠尾草','深海','红棕','象牙'][i]" @click="emit('set',{paper:color,ink:i===4?'#283333':undefined})"/>
      </div>
      <details><summary>纸墨与装订</summary>
        <label>封面底色<input type="color" :value="active.bg" @input="emit('set',{paper:value($event)})"></label>
        <label>印墨颜色<input type="color" :value="active.ink" @input="emit('set',{ink:value($event)})"></label>
        <button @click="emit('set',{paper:undefined,ink:undefined,font:undefined,authorFont:undefined,scale:undefined,tracking:undefined})">恢复版式默认</button>
        <label class="press-switch">内框线<input type="checkbox" :checked="choice.frame" @change="emit('set',{frame:checked($event)})"></label>
        <label class="press-switch">丝带书签<input type="checkbox" :checked="choice.ribbon" @change="emit('set',{ribbon:checked($event)})"></label>
      </details>
      <details><summary>题名与署名</summary>
        <div class="press-option">标题字体<AppSelect label="标题字体" :model-value="choice.font||''" :options="fonts" @update:model-value="emit('set',{font:$event||undefined})"/></div>
        <div class="press-option">署名字体<AppSelect label="署名字体" :model-value="choice.authorFont||''" :options="fonts" @update:model-value="emit('set',{authorFont:$event||undefined})"/></div>
        <label>标题字号<input type="range" min="70" max="125" :value="choice.scale||100" @input="val($event,'scale')"></label>
        <label>字距<input type="range" min="0" max="8" :value="choice.tracking??2" @input="val($event,'tracking')"></label>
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
    <template v-if="solo&&book.cover_url&&(edition===4||edition===7)">
      <label class="press-switch">原图取景<input type="checkbox" :checked="choice.photo" @change="usePhoto"></label>
      <div v-if="choice.photo">
        <label v-for="[k,name,min,max,initial] in crop" :key="k">{{name}}
          <input type="range" :min="min" :max="max" :value="choice[k]??initial" @input="val($event,k)">
        </label>
        <button @click="emit('set',{zoom:undefined,focusX:undefined,focusY:undefined,exposure:undefined})">重置取景</button>
      </div>
    </template>
    <slot/>
    <BindingPresets :choice="choice" :busy="busy" @use="emit('apply',$event)" @busy="emit('busy',$event)"/>
  </div>
</template>
