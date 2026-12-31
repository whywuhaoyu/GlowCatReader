<script setup lang="ts" generic="T extends string|number|null">
/** 沿用正式样式的公共单选，原生 select 承担表单和 change 事件语义。
 * @author why
 */
import {computed,nextTick,onMounted,onUnmounted,ref,useAttrs,watch,type StyleValue} from 'vue'
import {Check,ChevronDown,Search} from 'lucide-vue-next'

defineOptions({inheritAttrs:false})
const props=withDefaults(defineProps<{
  modelValue:T
  options:readonly {value:T;label:string;description?:string;disabled?:boolean}[]
  label:string
  placeholder?:string
  triggerLabel?:string
  searchable?:boolean
  searchPlaceholder?:string
  selectedLabel?:string
  menuHint?:string
  countLabel?:string
  disabled?:boolean
  required?:boolean
  name?:string
  form?:string
}>(),{placeholder:'请选择',searchable:false,searchPlaceholder:'搜索选项',selectedLabel:'',menuHint:'',countLabel:'',disabled:false,required:false})
const emit=defineEmits<{'update:modelValue':[value:T];change:[event:Event]}>()
const attrs=useAttrs()
const triggerAttrs=computed(()=>Object.fromEntries(Object.entries(attrs).filter(([key])=>key!=='class'&&key!=='style')))
const trigger=ref<HTMLButtonElement|null>(null),nativeSelect=ref<HTMLSelectElement|null>(null)
const panel=ref<HTMLDivElement|null>(null),search=ref<HTMLInputElement|null>(null)
const open=ref(false),query=ref(''),active=ref(-1),invalid=ref(false),fieldsetDisabled=ref(false)
const keyboardActive=ref(false)
const ariaInvalid=computed(()=>invalid.value?'true':attrs['aria-invalid'] as 'true'|'false'|'grammar'|'spelling'|undefined)
const uid='app-select-'+Math.random().toString(36).slice(2)
const selectedIndex=computed(()=>props.options.findIndex(option=>Object.is(option.value,props.modelValue)))
const selected=computed(()=>props.options[selectedIndex.value])
const disabled=computed(()=>props.disabled||fieldsetDisabled.value)
const visible=computed(()=>{
  const term=query.value.trim().toLocaleLowerCase()
  return props.options.map((option,index)=>({option,index})).filter(({option})=>!term||(option.label+' '+(option.description||'')).toLocaleLowerCase().includes(term))
})
const activeId=computed(()=>open.value&&active.value>=0?uid+'-option-'+visible.value[active.value]?.index:undefined)
let fieldsetObserver:MutationObserver|undefined
let activeValue:T|undefined

function isDisabled(){return props.disabled||!!nativeSelect.value?.matches(':disabled')}
function syncDisabled(){fieldsetDisabled.value=!!nativeSelect.value?.matches(':disabled');if(isDisabled())close()}
function syncNative(){
  if(!nativeSelect.value)return
  nativeSelect.value.selectedIndex=selectedIndex.value
  if(nativeSelect.value.validity.valid)invalid.value=false
}
function position(){
  if(!open.value||!trigger.value||!panel.value)return
  const rect=trigger.value.getBoundingClientRect(),edge=12,gap=6,scale=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--font-scale'))||1
  if(rect.bottom<=0||rect.top>=innerHeight||rect.right<=0||rect.left>=innerWidth){close();return}
  const minimum=props.searchable||props.options.some(option=>option.description)?330:140
  const width=Math.max(0,Math.min(innerWidth-edge*2,Math.max(rect.width,minimum*scale)))
  const below=Math.max(0,innerHeight-rect.bottom-gap-edge),above=Math.max(0,rect.top-gap-edge)
  const upward=below<Math.min(220*scale,innerHeight*.4)&&above>below
  const maxHeight=Math.max(0,Math.min(380*scale,upward?above:below))
  Object.assign(panel.value.style,{width:width+'px',maxHeight:maxHeight+'px',left:Math.max(edge,Math.min(rect.left,innerWidth-width-edge))+'px',top:'0px'})
  const height=panel.value.getBoundingClientRect().height
  panel.value.style.top=Math.max(edge,Math.min(upward?rect.top-gap-height:rect.bottom+gap,innerHeight-height-edge))+'px'
}
function scrollActive(){void nextTick(()=>{const id=activeId.value;if(id)panel.value?.querySelector('#'+id)?.scrollIntoView({block:'nearest'})})}
function enabledIndex(fromEnd=false){
  if(fromEnd){for(let i=visible.value.length-1;i>=0;i--)if(!visible.value[i].option.disabled)return i;return -1}
  return visible.value.findIndex(row=>!row.option.disabled)
}
function setActive(index:number){active.value=index;activeValue=visible.value[index]?.option.value}
function chooseActive(preferEnd=false){
  const selected=visible.value.findIndex(row=>row.index===selectedIndex.value&&!row.option.disabled)
  setActive(selected>=0?selected:enabledIndex(preferEnd))
}
function close(restoreFocus=false){
  if(panel.value?.matches(':popover-open'))panel.value.hidePopover()
  open.value=false
  keyboardActive.value=false
  if(restoreFocus&&!isDisabled())trigger.value?.focus({preventScroll:true})
}
function ownsTarget(target:EventTarget|null){return target instanceof Node&&(!!trigger.value?.contains(target)||!!panel.value?.contains(target))}
function outsideInteraction(event:Event){if(open.value&&!ownsTarget(event.target))close()}
function windowBlur(){if(open.value)close()}
async function show(preferEnd=false,fromKeyboard=false){
  syncDisabled();if(isDisabled())return
  query.value='';open.value=true;await nextTick()
  if(isDisabled()){close();return}
  keyboardActive.value=fromKeyboard;chooseActive(preferEnd);panel.value?.showPopover();position()
  if(props.searchable)search.value?.focus({preventScroll:true});else trigger.value?.focus({preventScroll:true})
  scrollActive()
}
function toggle(){if(open.value)close(true);else void show()}
function onToggle(){open.value=!!panel.value?.matches(':popover-open')}
function onNativeChange(event:Event){
  const select=event.target as HTMLSelectElement,option=props.options[select.selectedIndex]
  if(isDisabled()||!option||option.disabled){syncNative();return}
  // 只转发这一次原生事件；父级仍能异步写回真实 target.value。
  emit('update:modelValue',option.value);emit('change',event)
  void nextTick(syncNative)
}
function select(index:number){
  const option=props.options[index]
  if(isDisabled()||!option||option.disabled||!nativeSelect.value)return
  if(!Object.is(option.value,props.modelValue)){
    nativeSelect.value.selectedIndex=index
    nativeSelect.value.dispatchEvent(new Event('change',{bubbles:true}))
  }
  close(true)
}
function keydown(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||event.ctrlKey||event.metaKey||event.altKey||isDisabled())return
  if(!open.value){
    if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
      event.preventDefault();event.stopPropagation()
      void show(event.key==='ArrowUp'||event.key==='End',true).then(()=>{if(event.key==='Home'||event.key==='End'){setActive(enabledIndex(event.key==='End'));scrollActive()}})
    }
    return
  }
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close(true);return}
  if(event.key==='Tab'){close(true);return}
  if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
    event.preventDefault();event.stopPropagation()
    keyboardActive.value=true
    if(event.key==='Home'||event.key==='End')setActive(enabledIndex(event.key==='End'))
    else{
      const step=event.key==='ArrowDown'?1:-1
      let next=active.value<0?(step>0?0:visible.value.length-1):active.value+step
      while(next>=0&&next<visible.value.length&&visible.value[next].option.disabled)next+=step
      if(next>=0&&next<visible.value.length)setActive(next)
    }
    scrollActive()
  }else if(event.key==='Enter'||event.key===' '&&!props.searchable){
    event.preventDefault();event.stopPropagation();const row=visible.value[active.value];if(row)select(row.index)
  }
}
function onInvalid(event:Event){event.preventDefault();invalid.value=true;trigger.value?.focus({preventScroll:true})}
watch(query,()=>{keyboardActive.value=false;setActive(enabledIndex());void nextTick(position)})
watch(()=>props.disabled,()=>{if(props.disabled)close();void nextTick(syncDisabled)})
watch(()=>props.modelValue,()=>{void nextTick(()=>{syncNative();if(open.value){chooseActive();position();scrollActive()}})})
watch(()=>props.options.map(({value,label,description,disabled})=>({value,label,description,disabled})),(rows,previous)=>{
  const equivalent=previous&&rows.length===previous.length&&rows.every((row,index)=>Object.is(row.value,previous[index].value)&&row.label===previous[index].label&&row.description===previous[index].description&&row.disabled===previous[index].disabled)
  void nextTick(()=>{
    syncNative()
    if(!open.value)return
    if(!equivalent){const kept=visible.value.findIndex(row=>Object.is(row.option.value,activeValue)&&!row.option.disabled);if(kept>=0)setActive(kept);else chooseActive();scrollActive()}
    position()
  })
})
onMounted(()=>{
  syncNative();syncDisabled()
  fieldsetObserver=new MutationObserver(syncDisabled)
  for(let element=trigger.value?.parentElement;element;element=element.parentElement)if(element instanceof HTMLFieldSetElement)fieldsetObserver.observe(element,{attributes:true,attributeFilter:['disabled']})
  window.addEventListener('resize',position);window.addEventListener('scroll',position,true)
  document.addEventListener('pointerdown',outsideInteraction,true);document.addEventListener('focusin',outsideInteraction,true);window.addEventListener('blur',windowBlur)
})
onUnmounted(()=>{close();fieldsetObserver?.disconnect();window.removeEventListener('resize',position);window.removeEventListener('scroll',position,true);document.removeEventListener('pointerdown',outsideInteraction,true);document.removeEventListener('focusin',outsideInteraction,true);window.removeEventListener('blur',windowBlur)})
</script>

<template>
  <span class="app-select" :class="attrs.class" :style="attrs.style as StyleValue" @keydown="keydown">
    <button v-bind="triggerAttrs" ref="trigger" type="button" class="app-select-trigger" role="combobox" :aria-label="label" aria-haspopup="listbox" :aria-controls="uid+'-list'" :aria-expanded="open" :aria-activedescendant="!searchable?activeId:undefined" :aria-required="required||undefined" :aria-invalid="ariaInvalid" :aria-disabled="disabled||undefined" :disabled="disabled" :title="triggerLabel&&menuHint?menuHint:selected?selected.label+(selected.description?' · '+selected.description:''):placeholder" @click="toggle">
      <span class="app-select-value" :class="{'is-placeholder':!selected}"><span>{{triggerLabel??selected?.label??placeholder}}</span><small v-if="selected?.description">{{selected.description}}</small></span><ChevronDown class="app-select-chevron" :class="{'is-open':open}" aria-hidden="true"/>
    </button>
    <select ref="nativeSelect" class="app-select-native" tabindex="-1" aria-hidden="true" :name="name" :required="required" :form="form" :disabled="props.disabled" @change="onNativeChange" @invalid="onInvalid" @focus="trigger?.focus({preventScroll:true})">
      <option v-for="(option,index) in options" :key="index" :value="option.value===null?'':option.value" :disabled="option.disabled">{{option.label}}</option>
    </select>
    <div ref="panel" popover="auto" class="app-select-menu" @toggle="onToggle">
      <div v-if="searchable" class="app-select-search"><div class="app-select-search-field"><Search aria-hidden="true"/><input ref="search" v-model="query" type="search" role="searchbox" :aria-label="label+'搜索'" :aria-controls="uid+'-list'" :aria-activedescendant="activeId" :placeholder="searchPlaceholder" autocomplete="off"/></div></div>
      <div :id="uid+'-list'" class="app-select-options" role="listbox" :aria-label="label+'选项'">
        <button v-for="(row,index) in open?visible:[]" :id="uid+'-option-'+row.index" :key="row.index" type="button" role="option" tabindex="-1" class="app-select-option" :class="{'is-selected':Object.is(row.option.value,modelValue)}" :data-active="keyboardActive&&index===active" :aria-selected="Object.is(row.option.value,modelValue)" :aria-disabled="row.option.disabled||undefined" :disabled="row.option.disabled" :title="row.option.label+(row.option.description?' · '+row.option.description:'')" @pointermove="keyboardActive=false;!row.option.disabled&&setActive(index)" @pointerdown.prevent @click="select(row.index)">
          <span class="app-select-option-text"><span class="app-select-option-title"><span>{{row.option.label}}</span><small v-if="selectedLabel&&Object.is(row.option.value,modelValue)" class="app-select-current" aria-hidden="true">{{selectedLabel}}</small></span><small v-if="row.option.description">{{row.option.description}}</small></span><Check v-if="Object.is(row.option.value,modelValue)" class="app-select-check" aria-hidden="true"/><span v-else class="app-select-check-space"/>
        </button>
        <div v-if="!visible.length" class="app-select-empty"><p>{{query?'未找到匹配项':'暂无可选项'}}</p><button v-if="query" type="button" @click="query='';search?.focus()">清空搜索词</button></div>
      </div>
      <div v-if="menuHint||countLabel" class="app-select-footer"><span v-if="menuHint">{{menuHint}}</span><span v-if="countLabel" class="app-select-count">{{visible.length===options.length?'共'+options.length:visible.length+' / '+options.length}}{{countLabel}}</span></div>
    </div>
  </span>
</template>

<style scoped>
.app-select{--select-radius:min(var(--radius-control),6px);position:relative;display:inline-flex;vertical-align:middle;min-width:0;max-width:100%;font:inherit;color:var(--ui-ink)}
.app-select .app-select-trigger{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;min-width:0;min-height:36px;padding:6px 10px;border:1px solid var(--ui-line);border-radius:var(--select-radius)!important;background:var(--ui-control);color:var(--ui-ink);font:inherit;font-weight:400;line-height:1.5;text-align:left;white-space:normal}
.app-select-trigger:not(:disabled):hover{background:var(--ui-hover);border-color:var(--ui-line)}.app-select-trigger[aria-expanded=true]{border-color:var(--ui-line);background:var(--ui-surface)}.app-select-trigger:disabled{color:var(--ui-muted);cursor:not-allowed}.app-select-trigger[aria-invalid=true]{border-color:var(--ui-focus)}
.app-select-value{display:flex;flex:1;flex-direction:column;gap:2px;min-width:0;overflow:hidden}.app-select-value>span,.app-select-value>small{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.app-select-value:has(>small)>span{font-size:calc(13px * var(--font-scale,1));font-weight:600}.app-select-value>small{font-size:calc(11px * var(--font-scale,1));line-height:1.25;color:var(--ui-muted)}.app-select-value.is-placeholder{color:var(--ui-muted)}
.app-select-trigger .app-select-chevron{width:14px;height:14px;flex-shrink:0;color:var(--ui-muted);transition:transform .15s}.app-select-chevron.is-open{transform:rotate(180deg)}
.app-select .app-select-native{position:absolute!important;width:1px!important;height:1px!important;min-height:0!important;min-width:0!important;padding:0!important;margin:0!important;border:0!important;clip-path:inset(50%);opacity:0;pointer-events:none;overflow:hidden}
.app-select-menu{position:fixed;inset:auto;margin:0;padding:0;box-sizing:border-box;min-width:0;overflow:hidden;flex-direction:column;border:1px solid var(--ui-line);border-radius:var(--select-radius);background:var(--ui-control);color:var(--ui-ink);font-family:var(--font-ui);font-size:inherit;line-height:1.4;box-shadow:0 3px 10px color-mix(in srgb,var(--ui-ink) 10%,transparent)}
.app-select-menu:popover-open{display:flex}.app-select-menu:not(:popover-open){display:none}.app-select-menu::backdrop{background:transparent}
.app-select-search{padding:8px;border-bottom:1px solid var(--ui-line);flex-shrink:0;background:color-mix(in srgb,var(--ui-surface) 35%,var(--ui-control))}.app-select-search-field{display:flex;align-items:center;gap:7px;min-width:0;min-height:calc(28px * var(--font-scale,1));padding:4px 8px;border:1px solid var(--ui-line);border-radius:var(--select-radius);background:var(--ui-control)}.app-select-search-field:focus-within{border-color:var(--ui-focus)}.app-select-search-field>svg{width:14px;height:14px;color:var(--ui-muted);flex-shrink:0}.app-select-menu .app-select-search input{width:100%;min-width:0;min-height:0;padding:0!important;border:0!important;border-radius:0!important;outline:none!important;box-shadow:none!important;background:transparent!important;color:var(--ui-ink);font:inherit;font-size:calc(12px * var(--font-scale,1));line-height:1.5}.app-select-search input::-webkit-search-cancel-button{cursor:pointer}
.app-select-options{display:flex;flex-direction:column;gap:2px;flex:1;min-height:0;max-height:calc(268px * var(--font-scale,1));overflow:auto;overscroll-behavior:contain;padding:4px;scrollbar-width:thin}
.app-select-options .app-select-option{display:flex;align-items:flex-start;justify-content:flex-start;gap:8px;width:100%;min-width:0;min-height:30px;flex-shrink:0;padding:8px 10px;border:1px solid transparent;border-radius:min(var(--radius-control),4px)!important;box-shadow:none!important;background:transparent;color:var(--ui-ink);font:inherit;font-weight:400;line-height:1.5;text-align:left;white-space:normal}
.app-select-options .app-select-option:not(:disabled):hover,.app-select-options .app-select-option[data-active=true]{background:var(--ui-hover);border-color:var(--ui-line)}.app-select-options .app-select-option.is-selected{border-color:transparent;background:color-mix(in srgb,var(--ui-surface) 85%,var(--ui-control))}.app-select-options .app-select-option[data-active=true]{outline:2px solid var(--ui-focus);outline-offset:-3px}.app-select-option.is-selected .app-select-option-title>span{font-weight:600}.app-select-options .app-select-option:disabled{color:var(--ui-muted);cursor:not-allowed}
.app-select-option-text{display:flex;flex:1;flex-direction:column;gap:3px;min-width:0;overflow:hidden}.app-select-option-title{display:flex;align-items:baseline;gap:6px;min-width:0;font-size:inherit;line-height:1.5}.app-select-option-title>span{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.app-select-option-text>small{overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-size:calc(11px * var(--font-scale,1));line-height:1.5;color:var(--ui-muted)}.app-select-option-title .app-select-current{flex-shrink:0;padding:0 4px;border:1px solid var(--ui-line);border-radius:var(--select-radius);background:var(--ui-control);color:var(--ui-accent);font-size:.76em;font-weight:400;line-height:1.4;white-space:nowrap}.app-select-check,.app-select-check-space{width:16px;height:16px;flex-shrink:0;margin-top:2px}.app-select-check{color:var(--ui-accent)}
.app-select-empty{padding:22px 12px;text-align:center;color:var(--ui-muted)}.app-select-empty>button{min-height:24px;margin-top:6px;padding:2px 6px;border:0;background:transparent;color:var(--ui-ink);font:inherit}.app-select-empty>button:hover{text-decoration:underline}
.app-select-footer{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 11px;border-top:1px solid var(--ui-line);background:color-mix(in srgb,var(--ui-surface) 35%,var(--ui-control));color:var(--ui-muted);font-size:.82em;line-height:1.4;flex-shrink:0;flex-wrap:wrap}.app-select-count{margin-left:auto;white-space:nowrap}
@media(prefers-reduced-motion:reduce){.app-select-chevron{transition:none}}
</style>
