<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight,Check,ChevronDown,Plus,Search,X} from 'lucide-vue-next'
import {iconMap} from '../group_icons'
import {center,changeSources,familyName,defaultScope,groups,joinGroup,mayJoinGroup,resolveScope,scopeName,visibleEntries,type CenterEntry,type Entry,type Scope} from '../source_center'
import {permitted,privacy,type Family,type Purpose} from '../privacy'
import {friendlyError} from '../online'

const props=defineProps<{generation:string;family:Family;scope:Scope;purpose:Purpose;exclude?:string}>()
const emit=defineEmits<{apply:[scope:Scope];manage:[where:CenterEntry]}>()
const popup=ref<HTMLDialogElement>()
const draft=ref<Scope>(defaultScope()),query=ref(''),message=ref(''),name=ref(''),busy=ref(false),creating=ref(false)
const temporary=computed(()=>resolveScope(props.family,draft.value,props.purpose,props.exclude))
const savable=computed(()=>temporary.value.sources.filter(s=>mayJoinGroup(s.key)).map(s=>s.key))
const active=computed(()=>resolveScope(props.family,props.scope,props.purpose,props.exclude))
const mode=computed(()=>draft.value.mode)
const candidates=computed(()=>visibleEntries.value.filter(s=>!s.platform&&s.family===props.family&&s.id!==props.exclude&&
  [s.name,s.host,s.language].join(' ').toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
const shown=ref(48)
function open(){
  draft.value={mode:props.scope.mode,keys:[...props.scope.keys]}
  creating.value=false
  query.value=message.value=name.value=''
  shown.value=48
  popup.value?.showModal()
}
function choose(mode:Scope['mode']){
  if(mode===draft.value.mode)return
  const previous=temporary.value
  draft.value={mode,keys:mode==='picked'?previous.sources.map(s=>s.key):mode==='groups'&&previous.active.mode==='groups'?[...previous.active.keys]:[]}
  creating.value=false
  message.value=''
}
function toggle(id:string){
  const list=draft.value.keys
  if(list.includes(id))draft.value.keys=list.filter(k=>k!==id)
  else list.push(id)
}
function groupStatus(group:string){
  const resolved=resolveScope(props.family,{mode:'groups',keys:[group]},props.purpose,props.exclude)
  if(resolved.sources.length)return resolved.sources.length+' 个可查'
  if(privacy.value.localOnly)return '0 个可查 · 仅本地阅读'
  if(!resolved.members.length)return '0 个可查 · '+(props.exclude?'无其他匹配来源':'未含'+familyName[props.family]+'来源')
  const direct=resolved.members.filter(s=>!s.platform)
  if(!direct.length)return '0 个可查 · 仅含官网'
  return '0 个可查 · '+(direct.some(s=>s.enabled)?'偏好限制':'未启用')
}
async function enable(s:Entry){
  busy.value=true
  try{
    await changeSources(props.generation,[s],{enabled:true})
    if(!draft.value.keys.includes(s.key))draft.value.keys.push(s.key)
    message.value='已全局启用「'+s.name+'」，可在来源中心随时停用。'
  }catch(e){message.value=friendlyError(e)}
  finally{busy.value=false}
}
function manage(where:CenterEntry){
  popup.value?.close()
  emit('manage',where)
}
function save(){
  try{
    const selected=savable.value
    if(!selected.length)throw Error('还没有可保存的成员。')
    const group=joinGroup('',selected,name.value)
    draft.value={mode:'groups',keys:[group.id]}
    message.value='已创建「'+group.name+'」，没有更改默认组合。'
    creating.value=false
  }catch(e){message.value=friendlyError(e)}
}
function apply(){
  popup.value?.close()
  emit('apply',{mode:mode.value,keys:[...draft.value.keys]})
}
defineExpose({open})
</script>

<template>
  <button type="button" class="scope-trigger" aria-label="搜索来源" :title="scopeName(family,scope)+' · '+active.sources.length+' 个可查'" @click="open">
    <span>{{scopeName(family,scope)}}</span><b>{{active.sources.length}}</b><ChevronDown/>
  </button>
  <dialog ref="popup" class="ui scope-picker" aria-label="搜索来源范围" @click.self="!busy&&popup?.close()" @cancel="busy&&$event.preventDefault()">
    <section class="sheet">
      <header class="sheet-top"><h2>搜索来源 · 本次{{familyName[family]}}范围</h2><button class="compact" aria-label="关闭来源选择" :disabled="busy" @click="popup?.close()"><X/></button></header>
      <nav class="top-tabs">
        <button v-for="(title,id) in {default:'使用默认',all:'全部已启用',groups:'多选组合',picked:'自定义'}" :key="id"
          :disabled="busy" :aria-current="mode===id?'page':undefined" @click="choose(id)">{{title}}</button>
      </nav>
      <div class="sheet-body">
        <p v-if="exclude">换源时已排除当前版本所在的来源。</p>
        <template v-if="mode==='groups'">
          <label v-for="g in groups" :key="g.id" class="range-row range-group" :class="{selected:draft.keys.includes(g.id)}">
            <span class="range-mark" :data-color="g.color"><component :is="iconMap[g.icon]"/></span>
            <span class="range-copy"><strong>{{g.name}} <b v-if="g.id===center.defaults[family]">默认</b></strong><small>{{groupStatus(g.id)}}</small></span>
            <input type="checkbox" :checked="draft.keys.includes(g.id)" @change="toggle(g.id)">
          </label>
          <p v-if="!groups.length">还没有组合。可先从“自定义”中选几个常用来源，再存为组合。</p>
        </template>
        <template v-else-if="mode==='picked'">
          <div class="scope-tools">
            <div class="field-search"><Search/><input type="search" aria-label="查找本次来源" placeholder="名称、语言或域名" v-model="query"></div>
            <button class="link" @click="draft.keys=[]">清空选择</button>
          </div>
          <div class="range-row" v-for="s in candidates.slice(0,shown)" :key="s.key">
            <label><input type="checkbox" :checked="draft.keys.includes(s.key)" :disabled="!s.enabled||!permitted(s.rating,purpose)" @change="toggle(s.key)">
              <strong>{{s.name}}</strong></label>
            <small v-if="!permitted(s.rating,purpose)">当前范围不含</small>
            <button v-else-if="!s.enabled&&s.rating!=='adult'" class="link" :disabled="busy" @click="enable(s)">启用并选中</button>
            <button v-else-if="!s.enabled" class="link" @click="manage({id:s.key})">单独确认</button>
            <small v-else>{{s.language}}</small>
          </div>
          <button class="link" v-if="candidates.length>shown" @click="shown+=48">继续显示</button>
          <p v-if="!candidates.length">没有匹配的来源。</p>
        </template>
        <template v-else>
          <h3>{{scopeName(family,draft)}}</h3>
          <p>只访问已启用且符合分级的来源。官网入口需要单独打开。更换本次范围不会更改默认组合。</p>
          <p class="range-names">{{temporary.sources.map(s=>s.name).join('、')}}</p>
        </template>
        <p v-if="!temporary.sources.length" class="empty-scope">{{privacy.localOnly?'当前为仅本地模式。':'没有可查询的来源。请调整范围、分级或启用来源。'}}不会自动扩大范围。</p>
        <p v-if="message" role="status">{{message}}</p>
      </div>
      <small v-if="creating" class="scope-count">保存本次可查询的 {{savable.length}} 个来源，不包含官网和不允许入组的来源。</small>
      <form v-if="creating" @submit.prevent="save" class="save-scope">
        <input aria-label="新组合名称" maxlength="48" placeholder="组合名称" v-model="name" required>
        <button type="button" @click="creating=false">取消</button>
        <button class="primary" :disabled="busy||!savable.length">保存组合</button>
      </form>
      <footer class="sheet-actions">
        <small v-if="mode==='groups'" class="range-total">已去重 · {{temporary.sources.length}} 个有效来源</small>
        <button class="link" :disabled="busy" @click="manage({section:'groups'})">管理组合<ArrowUpRight/></button>
        <button v-if="!creating" class="link" :disabled="busy||!savable.length" @click="creating=true"><Plus/>存为组合</button>
        <button :class="{primary:!creating}" :disabled="busy||creating" @click="apply"><Check/>应用 · {{temporary.sources.length}} 个来源</button>
      </footer>
    </section>
  </dialog>
</template>

<style scoped>
.ui button.scope-trigger{min-width:0;max-width:clamp(146px,20vw,268px);gap:6px;padding-inline:12px;border-radius:4px;background:var(--ui-surface)}
.scope-trigger b{color:var(--ui-accent);font-weight:600}
.scope-trigger span{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.scope-trigger svg{flex:none}
.ui.scope-picker{width:min(622px,94vw)}
.ui.scope-picker::backdrop{backdrop-filter:blur(2px)}
.range-mark{background:var(--ui-control);color:var(--group-ink);display:grid;place-items:center;flex:none;width:36px;height:36px;border-radius:4px;box-shadow:0 1px 4px #151f180d}
.range-mark svg{width:20px;height:20px;stroke-width:1.6}
.scope-picker label.range-group{flex-direction:row;cursor:pointer;padding:12px 16px;gap:15px;min-height:76px;background:var(--ui-surface);border-radius:4px;border:1px solid transparent;margin-bottom:8px}
.scope-picker .range-group:hover{border-color:var(--ui-line)}
.scope-picker .range-group.selected{border-color:var(--ui-accent);background:color-mix(in srgb,var(--ui-accent) 7%,var(--ui-page))}
.range-copy{display:grid;gap:3px;flex:1;min-width:0;text-align:left}
.range-group .range-copy strong{font:600 calc(16px * var(--font-scale))/1.4 var(--ink-serif);color:var(--ui-ink)}
.range-group .range-copy b{display:inline-block;font:500 calc(11px * var(--font-scale))/1.5 var(--font-ui);margin-left:6px;background:var(--ui-control);color:var(--ui-muted);padding:1px 5px}
.range-group .range-copy small{margin:0;font-size:calc(13px * var(--font-scale))}
.range-total{margin-right:auto;color:var(--ui-muted)}
.scope-picker .sheet-actions{min-height:66px;flex-wrap:wrap}
.scope-picker .sheet h2{font:600 calc(19px * var(--font-scale))/1.4 var(--ink-serif)}
.scope-picker .range-group input{width:17px;height:17px;flex:none}
.scope-picker .top-tabs{margin-inline:24px}
.scope-picker .sheet{max-height:min(730px,90vh)}
.scope-picker .sheet-body{display:block;min-height:140px;max-height:53vh;overflow:auto}
.scope-picker p{line-height:1.75;color:var(--ui-muted);margin:8px 0}
.scope-picker .empty-scope{color:var(--folio-rust)}
.scope-picker .range-names{color:var(--ui-ink);overflow-wrap:anywhere}
.range-row,.range-row label,.scope-tools,.save-scope{display:flex;align-items:center;gap:12px;min-width:0}
.range-row{min-height:46px;border-bottom:1px solid var(--ui-line);padding:6px 0}
.range-row strong{font-weight:500;overflow-wrap:anywhere}
.range-row small,.range-row button,.scope-tools button{color:var(--ui-muted);margin-left:auto;white-space:nowrap}
.range-row button,.scope-tools button{color:var(--ui-accent)}
.scope-count{display:block;margin:10px 24px 0;color:var(--ui-muted)}
.save-scope{padding:10px 24px;flex-wrap:wrap}
.save-scope input{min-width:100px;flex:1}
.scope-picker .sheet-actions button:first-child{margin-right:auto}
@media(max-width:880px){.ui button.scope-trigger{padding-inline:7px}}
</style>
