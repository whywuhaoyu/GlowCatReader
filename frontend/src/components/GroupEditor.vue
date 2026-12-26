<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {iconMap} from '../group_icons'
import {ArrowDown,ArrowUp,Plus,Search,X} from 'lucide-vue-next'
import {icons,colors,entryMap,visibleEntries,mayJoinGroup,putGroup,health,familyName,type Group} from '../source_center'
import {showRestricted,privacy} from '../privacy'
import {friendlyError} from '../online'
import ResultPager from './ResultPager.vue'

const props=defineProps<{group:Group;creating:boolean}>()
const emit=defineEmits<{close:[];saved:[group:Group]}>()
const box=ref<HTMLDialogElement>(),query=ref(''),error=ref(''),family=ref('all')
const initial=props.creating?props.group.members.filter(mayJoinGroup):[...props.group.members]
const skipped=props.group.members.length-initial.length
const membersOnly=ref(initial.length>0),checked=ref<string[]>([]),page=ref(1)
const iconNames={library:'藏书',book:'书本',leaf:'叶子',moon:'月亮',planet:'星球',flame:'火焰',compass:'指南针',cloud:'云'}
const colorNames={pine:'松绿',ocean:'海蓝',clay:'赭红',moss:'苔绿',iris:'藤紫',ink:'墨灰'}
const starting={...props.group,members:initial}
const draft=ref<Group>({...starting,members:[...initial]})
const selected=computed(()=>new Set(draft.value.members))
const matches=computed(()=>{
  const word=query.value.trim().toLocaleLowerCase()
  return (membersOnly.value?draft.value.members:visibleEntries.value.filter(s=>!selected.value.has(s.key)).map(s=>s.key))
    .filter(key=>{
      const site=entryMap.value.get(key)
      if(!site)return membersOnly.value&&family.value==='all'&&!word
      if(site.rating==='adult'&&!showRestricted.value)return membersOnly.value&&!word&&family.value==='all'
      return (family.value==='all'||site.family===family.value||family.value==='official'&&site.platform)&&
        [site.name,site.host,site.language,...site.genres||[]].join(' ').toLocaleLowerCase().includes(word)
    })
})
const displayed=computed(()=>matches.value.slice((page.value-1)*24,page.value*24))
const active=computed(()=>new Set(checked.value))
function pickable(key:string){
  const entry=entryMap.value.get(key)
  if(entry?.rating==='adult'&&(!showRestricted.value||!privacy.value.allowGroups&&!membersOnly.value))return false
  return true
}
function shown(key:string){
  const entry=entryMap.value.get(key)
  return entry?.rating!=='adult'||showRestricted.value?entry:undefined
}
const available=computed(()=>matches.value.filter(pickable))
const changed=computed(()=>JSON.stringify(draft.value)!==JSON.stringify(starting))
const leaving=ref(false)
function leave(){
  if(changed.value)leaving.value=true
  else emit('close')
}
function filter(){page.value=1;checked.value=[]}
function switchTab(value:boolean){membersOnly.value=value;query.value='';family.value='all';filter()}
function toggle(key:string){checked.value=active.value.has(key)?checked.value.filter(k=>k!==key):[...checked.value,key]}
function apply(targets:string[]){
  const keys=new Set(targets)
  draft.value.members=membersOnly.value?draft.value.members.filter(k=>!keys.has(k)):[...new Set([...draft.value.members,...keys])]
  checked.value=[]
  page.value=Math.max(1,Math.min(page.value,Math.ceil(matches.value.length/24)))
}
function move(key:string,delta:number){
  const list=draft.value.members,index=list.indexOf(key),next=index+delta
  if(index<0||next<0||next>=list.length)return
  list.splice(index,1)
  list.splice(next,0,key)
  if(!query.value&&family.value==='all')page.value=Math.floor(next/24)+1
}
function save(){
  try{emit('saved',putGroup(draft.value))}
  catch(e){error.value=friendlyError(e)}
}
onMounted(()=>box.value?.showModal())
defineExpose({changed,leave})
</script>

<template>
  <dialog ref="box" class="ui group-editor" aria-label="编辑来源组合" @cancel.prevent="leave" @click.self="leave">
    <section class="sheet">
      <header class="sheet-top"><h2>{{creating?'新建组合':'编辑组合'}}</h2><button class="compact" aria-label="关闭组合编辑" @click="leave"><X/></button></header>
      <div class="sheet-body">
        <div class="group-identity">
        <div class="group-fields">
          <label><span class="group-badge" :data-color="draft.color"><component :is="iconMap[draft.icon]"/></span>
            <input aria-label="组合名称" v-model="draft.name" maxlength="48" placeholder="组合名称，如周末书单" autofocus></label>
          <label><input aria-label="说明" v-model="draft.description" maxlength="240" placeholder="选填说明，方便以后识别这套来源"></label>
        </div>
        <div class="group-looks">
          <small>组合图标</small><div role="group" aria-label="组合图标">
            <button v-for="icon in icons" :key="icon" :aria-pressed="draft.icon===icon" :aria-label="iconNames[icon]" :title="iconNames[icon]" @click="draft.icon=icon"><component :is="iconMap[icon]"/></button>
          </div>
          <small>标识色</small><div role="group" aria-label="标识色">
            <button v-for="color in colors" :key="color" :aria-pressed="draft.color===color" :aria-label="colorNames[color]" :title="colorNames[color]" @click="draft.color=color">
              <i class="source-swatch" :data-color="color"/>
            </button>
          </div>
        </div>
        </div>
        <p v-if="skipped" role="status">已按当前分级设置跳过 {{skipped}} 个来源。其他成员仍可单独调整。</p>
        <nav class="top-tabs">
          <button :aria-current="membersOnly?'page':undefined" @click="switchTab(true)">组合成员 {{draft.members.length}}</button>
          <button :aria-current="!membersOnly?'page':undefined" @click="switchTab(false)"><Plus/>添加来源</button>
        </nav>
        <div class="group-find">
          <div class="field-search"><Search/><input v-model="query" @input="filter" type="search" placeholder="来源、域名或题材" aria-label="查找组合成员"></div>
          <select v-model="family" aria-label="成员类型" @change="filter"><option value="all">全部类型</option><option value="novel">小说</option><option value="comic">漫画</option><option value="official">官方平台</option></select>
          <button class="link" :disabled="!available.length" @click="checked=checked.length===available.length?[]:[...available]">{{checked.length&&checked.length===available.length?'清空勾选':'全选 '+available.length}}</button>
          <button :disabled="!checked.length" @click="apply(checked)">{{membersOnly?'移出':'加入'}} {{checked.length}} 项</button>
        </div>
        <div class="member-list">
          <div class="member-line" v-for="key in displayed" :key="key" :class="{missing:!shown(key)}">
            <label>
              <input type="checkbox" :disabled="!pickable(key)" :checked="active.has(key)" @change="toggle(key)">
              <span v-if="membersOnly" class="ordinal">{{draft.members.indexOf(key)+1}}</span>
              <span class="member-copy">
                <strong>{{shown(key)?.name||(entryMap.has(key)?'已隐藏的成员':'缺失来源')}}</strong>
                <small v-if="shown(key)" class="group-family">{{shown(key)?.platform?'官网':familyName[shown(key)!.family]}}</small>
                <small v-else>{{entryMap.has(key)?'按内容偏好隐藏':'请重新配置来源，或在此移出'}}</small>
              </span>
            </label>
            <small v-if="shown(key)" class="group-result" :class="{error:shown(key)?.enabled&&shown(key)?.test?.error,valid:shown(key)?.enabled&&shown(key)?.test?.level==='readable'&&!shown(key)?.test?.error}">
              {{shown(key)?.enabled?health(shown(key)!):'未启用'}}
            </small>
            <template v-if="membersOnly">
              <button class="compact" aria-label="上移优先级" :disabled="draft.members[0]===key" @click="move(key,-1)"><ArrowUp/></button>
              <button class="compact" aria-label="下移优先级" :disabled="draft.members.at(-1)===key" @click="move(key,1)"><ArrowDown/></button>
            </template>
            <button class="link" :disabled="!pickable(key)" @click="apply([key])">{{membersOnly?'移出':pickable(key)?'加入':'分级限制'}}</button>
          </div>
          <p v-if="!displayed.length" class="empty-line">{{membersOnly?'没有匹配的成员，添加来源后可以在这里调整顺序。':'没有更多匹配的来源。'}}</p>
          <ResultPager v-if="matches.length>24" :total="matches.length" :page="page" :size="24" @page="page=$event" fixed/>
        </div>
        <p v-if="error" class="harbor-error" role="alert">{{error}}</p>
      </div>
      <footer class="sheet-actions" v-if="leaving">
        <span>组合修改还没有保存。</span>
        <button @click="leaving=false">继续编辑</button><button @click="emit('close')">放弃修改</button>
      </footer>
      <footer class="sheet-actions" v-else>
        <span class="harbor-muted">加入组合不会启用来源。</span>
        <button @click="leave">取消</button><button class="primary" :disabled="!draft.name.trim()" @click="save">保存组合</button>
      </footer>
    </section>
  </dialog>
</template>
<style scoped>
.ui.group-editor{width:min(920px,94vw)}
.group-editor .sheet{max-height:92vh}
.group-editor .sheet-top h2{font:600 calc(18px * var(--font-scale))/1.4 var(--ink-serif)}
.group-identity{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:24px}
.group-badge{display:grid;place-items:center;flex:none;width:44px;height:44px;background:var(--group-ink);color:var(--ui-control);border-radius:4px}
.group-badge svg{width:23px;height:23px}
.group-identity .group-fields{display:flex;flex-direction:column;min-width:0;gap:12px}
.group-identity .group-fields label{display:flex;align-items:center;flex-direction:row;gap:12px}
.group-identity .group-fields input{flex:1;width:0;min-width:0;padding:9px 11px;box-sizing:border-box}
.group-identity .group-fields label:first-child input{font:600 calc(22px * var(--font-scale))/1.45 var(--ink-serif);border-radius:0;border:0;border-bottom:1px solid var(--ui-line);padding:4px 1px;background:transparent}
.group-identity .group-looks{display:grid;align-items:center;gap:3px;border:1px solid var(--ui-line);padding:9px 13px;border-radius:4px;background:var(--ui-control)}
.group-looks small{font-size:calc(12px * var(--font-scale));line-height:1.4;color:var(--ui-muted)}
.group-identity .group-looks button{min-height:28px;padding:5px}
.group-looks svg{width:16px;height:16px}
.group-editor .member-list{border:1px solid var(--ui-line);border-radius:4px;min-height:0}
.group-editor .member-line{padding:6px 12px}
.group-editor .member-line:last-child{border-bottom:0}
.group-editor .member-line.missing{background:var(--ui-surface)}
.group-editor .member-copy{display:flex;align-items:center;column-gap:8px;flex-wrap:wrap}
.member-line .group-family{display:inline-block;background:var(--chosen);color:var(--ui-accent);padding:1px 6px;font-size:calc(11px * var(--font-scale))}
.member-line .group-result{min-width:8em;margin-right:2%;color:var(--ui-muted);font-size:calc(13px * var(--font-scale))}
.member-line .group-result.valid{color:var(--ui-accent)}
.member-line .group-result.error{color:var(--folio-rust)}
.member-line .group-result::before{content:'';display:inline-block;width:5px;height:5px;border-radius:50%;background:currentColor;margin-right:6px;vertical-align:middle}
@media(max-width:810px){
  .group-identity{grid-template-columns:minmax(0,1fr);gap:12px}
  .group-identity .group-looks{grid-template-columns:minmax(0,1fr) auto;gap:6px;overflow:auto}
  .group-looks small{display:none}
  .group-looks>div{flex-wrap:wrap}
  .group-editor .member-line{padding-inline:6px;gap:4px}
  .member-line .group-result{min-width:0;margin-right:0}
}
.group-editor .sheet-body{display:grid;gap:14px;align-content:start;overflow:auto;min-height:0}
.group-looks>div,.group-find,.member-line,.member-line label{display:flex;align-items:center;flex-direction:row;gap:9px}
.group-looks>div{gap:4px}
.group-looks button{border:1px solid transparent;background:none;padding:7px;color:var(--ui-muted)}
.group-looks button[aria-pressed=true]{color:var(--ui-accent);border-color:currentColor;background:var(--chosen)}
.source-swatch{display:block;width:16px;height:16px;border-radius:50%;background:var(--group-ink)}
.group-find{flex-wrap:wrap}
.group-find .field-search{flex:1;min-width:168px}
.group-find select{width:auto}
.member-line{min-height:53px;padding:5px 0;border-bottom:1px solid var(--ui-line)}
.member-line label{flex:1;min-width:0;cursor:pointer}
.member-copy{gap:2px;min-width:0;overflow-wrap:anywhere}
.member-copy strong{font-weight:500}
.member-copy small,.ordinal,.empty-line{font-size:13px;color:var(--ui-muted)}
.ordinal{min-width:1.5em}
.group-editor .sheet-actions span{margin-right:auto}
</style>
