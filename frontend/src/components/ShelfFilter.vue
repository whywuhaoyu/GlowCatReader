<script setup lang="ts">
import {computed,nextTick,ref,useId,watch} from 'vue'
import {Check,Search,SlidersHorizontal,X} from 'lucide-vue-next'
import {normalize} from '../book_shelf'

const props=defineProps<{
  fields:Record<string,{label:string;options:{value:string;label:string}[];matchAll?:boolean}>
  results:number;comic?:boolean;direct?:boolean
}>()
const emit=defineEmits<{clear:[]}>()
const selected=defineModel<Record<string,string[]>>({required:true})
const open=defineModel<boolean>('open',{required:true})
const uid=useId(),trigger=ref<HTMLButtonElement>(),panel=ref<HTMLElement>(),search=ref<HTMLInputElement>()
const current=ref(''),term=ref(''),choices=ref<HTMLElement>()
const optionLimit=ref(120)
const keys=computed(()=>Object.keys(props.fields))
const field=computed(()=>props.fields[current.value])
const values=computed(()=>selected.value[current.value]||[])
const count=computed(()=>Object.values(selected.value).reduce((n,v)=>n+v.length,0)+Number(!!props.direct))
const options=computed(()=>{
  const q=normalize(term.value)
  return field.value.options.filter(o=>!q||normalize(o.label).includes(q))
})
function change(value:string){
  const list=values.value
  selected.value={...selected.value,[current.value]:list.includes(value)?list.filter(v=>v!==value):[...list,value]}
}
function position(){
  const button=trigger.value,box=panel.value
  if(!button||!box)return
  const bounds=button.closest('.books-content,.cm-main')!.getBoundingClientRect()
  const anchor=button.getBoundingClientRect()
  const width=Math.min(454,bounds.width-22)
  const height=Math.min(398,Math.max(238,Math.min(bounds.bottom,innerHeight)-anchor.bottom-16))
  const left=Math.min(bounds.right-width-11,Math.max(bounds.left+11,anchor.left+anchor.width/2-width/2))
  const top=Math.min(anchor.bottom+6,Math.min(bounds.bottom,innerHeight)-height-8)
  Object.assign(box.style,{width:width+'px',height:height+'px',left:left+'px',top:top+'px'})
}
function focusTab(){
  panel.value?.querySelector<HTMLButtonElement>('[aria-selected=true]')?.focus()
}
function beforeToggle(e:Event){
  const showing=(e as ToggleEvent).newState==='open'
  open.value=showing
  if(!showing)return
  term.value=''
  current.value=keys.value.find(k=>selected.value[k]?.length)||keys.value[0]
  position()
}
function clear(){
  emit('clear')
  term.value=''
  void nextTick(focusTab)
}
function done(){
  panel.value?.hidePopover()
  trigger.value?.focus({preventScroll:true})
}
function focusOut(e:FocusEvent){
  // 回点触发按钮由浏览器切换，提前关闭会在同一次点击中重新弹出。
  if(e.relatedTarget===trigger.value)return
  if(e.relatedTarget instanceof Node&&!panel.value?.contains(e.relatedTarget))panel.value?.hidePopover()
}
function keydown(e:KeyboardEvent){
  if(e.isComposing)return
  if(e.key==='Tab'&&e.shiftKey&&(e.target as Element).matches('[role=tab]')){
    e.preventDefault();done()
  }else if(e.key==='Escape'){
    e.preventDefault()
    if(term.value){term.value='';search.value?.focus()}
    else done()
  }else if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f'){
    e.preventDefault();search.value?.focus();search.value?.select()
  }else if((e.key==='ArrowDown'||e.key==='ArrowUp')&&(e.target as Element).matches('[role=checkbox]')){
    e.preventDefault()
    const target=e.target as HTMLElement
    const next=e.key==='ArrowDown'?target.nextElementSibling:target.previousElementSibling
    if(next instanceof HTMLElement)next.focus()
    else if(e.key==='ArrowUp')search.value?.focus()
  }else if(e.key==='Enter'&&e.target===search.value){
    e.preventDefault()
    if(options.value.length===1)change(options.value[0].value)
    else choices.value?.querySelector('button')?.focus()
  }else if((e.target as Element).matches('[role=tab]')&&['ArrowDown','ArrowUp','Home','End'].includes(e.key)){
    e.preventDefault()
    const items=keys.value,index=items.indexOf(current.value)
    current.value=items[e.key==='Home'?0:e.key==='End'?items.length-1:(index+(e.key==='ArrowUp'?-1:1)+items.length)%items.length]
    void nextTick(focusTab)
  }
}
watch(open,(shown,_,onCleanup)=>{
  if(!shown){if(panel.value?.matches(':popover-open'))panel.value.hidePopover();return}
  // 主导航折叠时，目录在窗口变宽或变窄后才会移位。
  const observer=new ResizeObserver(position)
  observer.observe(trigger.value!.closest('.books-content,.cm-main')!)
  observer.observe(trigger.value!)
  window.addEventListener('resize',position)
  onCleanup(()=>{observer.disconnect();window.removeEventListener('resize',position)})
})
watch(current,()=>{term.value=''})
watch([current,term],()=>{optionLimit.value=120;choices.value?.scrollTo(0,0)})
watch([count,()=>props.results],()=>{if(open.value)void nextTick(position)})
</script>

<template>
  <div class="shelf-filter">
    <button ref="trigger" type="button" :aria-expanded="open" aria-haspopup="dialog" :popovertarget="uid"
      :class="{active:count}"><SlidersHorizontal/>筛选{{count?' · '+count:''}}</button>
    <div ref="panel" :id="uid" popover="auto" class="filter-sheet" role="dialog"
      :aria-label="comic?'筛选漫画':'筛选书籍'" @beforetoggle="beforeToggle" @toggle="open&&focusTab()" @keydown.stop="keydown" @focusout="focusOut">
      <template v-if="open&&field">
        <div class="filter-sections" role="tablist" aria-label="筛选条件" aria-orientation="vertical">
          <button v-for="key in keys" :key="key" type="button" role="tab" :aria-label="fields[key].label" :id="uid+'-'+key"
            :aria-controls="uid+'-values'" :aria-selected="key===current" :tabindex="key===current?0:-1"
            @click="current=key">
            {{fields[key].label}}<span v-if="selected[key]?.length">{{selected[key].length}}</span>
          </button>
        </div>
        <div class="filter-value-pane" role="tabpanel" :id="uid+'-values'" :aria-labelledby="uid+'-'+current">
          <label v-if="field.options.length>6||term" class="filter-lookup">
            <Search/><input ref="search" v-model="term" :placeholder="'查找'+field.label" :aria-label="'查找'+field.label">
            <button v-if="term" type="button" aria-label="清空查找" @click="term='';search?.focus()"><X/></button>
          </label>
          <div class="filter-mode">{{field.matchAll?'同时包含所选标签':'符合任一选项'}}<span>{{values.length?'已选 '+values.length:'不限'}}</span></div>
          <div ref="choices" class="filter-choices">
            <button v-for="o in options.slice(0,optionLimit)" :key="current+':'+o.value" type="button" role="checkbox"
              :aria-checked="values.includes(o.value)" @click="change(o.value)">
              <span class="filter-check"><Check v-if="values.includes(o.value)"/></span>
              <span>{{o.label}}</span>
            </button>
            <button v-if="options.length>optionLimit" type="button" @click="optionLimit+=120">继续显示余下 {{options.length-optionLimit}} 项</button>
            <div v-if="!options.length" class="filter-none">{{term?'没有匹配的选项':'暂无可选项'}}</div>
          </div>
        </div>
        <footer>
          <span role="status">{{results}} {{comic?'部漫画':'本书'}}</span>
          <button type="button" :disabled="!count" @click="clear">清空条件</button>
          <button type="button" aria-label="完成筛选" @click="done">完成</button>
        </footer>
      </template>
    </div>
  </div>
</template>
