<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ArrowUpRight,Check,Plus,RefreshCw,SlidersHorizontal,X} from 'lucide-vue-next'
import Cover from './Cover.vue'
import {friendlyError} from '../online'
import {entryMap, familyName,type Entry} from '../source_center'
import {mayOpenSite,openExternal} from '../platforms'
import {permitted,type Family} from '../privacy'
import {cleanList,defaults,genres,matchInterests,platformQuery,suggestions,type Taste} from '../interests'
import {searchText} from '../search_text'

const props=defineProps<{family:Family;view:Taste;topic:string;term:string;busy:boolean;ignored:number;
  matches:number;restrict:boolean;members:string[];showCovers:boolean;already:Set<string>;sensitive:(name:string)=>string}>()
const emit=defineEmits<{save:[value:Taste];select:[label:string];direct:[source:Entry,name:string];restore:[];error:[message:string]}>()
const name=familyName[props.family]
const sheet=ref<HTMLDialogElement>(),custom=ref(''),muted=ref(''),tip=ref(''),turn=ref(0)
const draft=ref<Taste>(defaults(props.family))
const labels=computed(()=>[...new Set([...draft.value.topics,...genres[props.family]])])
const picked=computed(()=>props.topic&&!props.term?props.topic:'')
// 完整题材词或已核对的官网书名才补充选书入口。原始检索词、来源范围和逐站结果保持不变。
const topic=computed(()=>{
  if(!props.term)return picked.value
  if(props.sensitive(props.term))return ''
  const word=searchText(props.term)
  if(props.family==='novel'&&['男频后宫文','后宫文','多女主','多女主文'].includes(word))return '男频后宫'
  return genres[props.family].find(t=>searchText(t)===word)
    ||suggestions[props.family].find(item=>item.path&&searchText(item.title)===word)?.title||''
})
const topics=computed(()=>topic.value?[topic.value]:props.view.topics)
const keyword=computed(()=>props.term||picked.value)
const hidden=computed(()=>matchInterests(props.view.avoid))
const platform=(id:string)=>{
  if(props.restrict&&!props.members.includes('platform:'+id))return null
  const entry=entryMap.value.get('platform:'+id)
  return entry?.platform&&entry.family===props.family&&entry.rating!=='adult'&&permitted(entry.rating,'discovery')&&mayOpenSite(entry.platform)?entry.platform:null
}
const pickList=computed(()=>{
  if(!props.view.personal||picked.value==='*'||(props.term&&!topic.value)||!topics.value.length)return []
  const all=suggestions[props.family].flatMap(item=>{
    const site=entryMap.value.get((item.path?'platform':props.family)+':'+item.site)
    if(!site||site.rating==='adult'||!site.builtin||!permitted(site.rating,'discovery')||props.sensitive(item.title)||
      (item.path&&!platform(site.id))||(!item.path&&props.restrict&&!props.members.includes(site.key))||
      hidden.value(searchText([item.title,item.author,item.label,...item.tags].join('|')))||props.already.has(searchText(item.title)))return []
    const topic=topics.value.find(t=>item.tags.includes(t)||searchText([item.title,item.author].join('|')).includes(searchText(t)))
    return topic?[{...item,site,topic}]:[]
  })
  // 先各取一个题材，再轮到同题材的下一本。只列有效入口，绝不把官网看作直读。
  const buckets=topics.value.map(topic=>all.filter(item=>item.topic===topic))
  return Array.from({length:all.length},(_,i)=>buckets.flatMap(group=>group[i]?[group[i]]:[])).flat()
})
const showPicks=computed(()=>!!picked.value||props.matches<4)
const batch=computed(()=>props.showCovers?6:4)
const picks=computed(()=>{
  const pool=pickList.value
  if(!showPicks.value||!pool.length)return []
  const start=turn.value%pool.length
  return [...pool.slice(start),...pool.slice(0,start)].slice(0,batch.value)
})
const searchSites=computed(()=>{
  if(!keyword.value||keyword.value==='*'||props.sensitive(keyword.value))return []
  const word=!props.term&&keyword.value==='男频后宫'?'后宫文':keyword.value
  return (props.family==='novel'?['zongheng','ciweimao']:['tencent','kuaikan']).flatMap(id=>{
    const site=platform(id),url=platformQuery(id,word)
    return site&&url?[{id,url,label:site.name,word}]:[]
  })
})
watch([()=>props.term,()=>props.topic,()=>props.view.topics],()=>turn.value=0)
function edit(){
  draft.value={topics:[...props.view.topics],avoid:[...props.view.avoid],personal:props.view.personal}
  custom.value=tip.value=''
  muted.value=draft.value.avoid.join('、')
  sheet.value?.showModal()
}
function toggle(label:string){
  const items=draft.value.topics
  tip.value=''
  if(items.includes(label))draft.value.topics=items.filter(t=>t!==label)
  else if(items.length<12)items.push(label)
  else tip.value='最多选择 12 个兴趣。'
}
function add(){
  const word=custom.value.trim()
  if(!word)return
  if(!searchText(word)||word==='*'){tip.value='请输入具体的题材、作者或关键词。';return}
  if(!draft.value.topics.includes(word))toggle(word)
  if(!tip.value)custom.value=''
}
function save(){
  if(custom.value.trim())add()
  if(tip.value)return
  const block=muted.value.split(/[、,，;\n]/).map(s=>s.trim()).filter(Boolean)
  if(block.some(s=>s.length>20)||block.length>12){tip.value='不感兴趣的词最多 12 个，每个不超过 20 字。';return}
  if(block.some(s=>draft.value.topics.includes(s))){tip.value='同一个词不能同时放在喜欢和不感兴趣中。';return}
  emit('save',{...draft.value,avoid:cleanList(block)})
  sheet.value?.close()
}
function reset(){
  draft.value=defaults(props.family)
  tip.value=custom.value=muted.value=''
}
async function visit(url:string){
  try{await openExternal(url)}catch(e){emit('error',friendlyError(e))}
}
function selectTopic(label:string){
  if(sheet.value?.open)return
  emit('select',label)
}
async function openPick(item:(typeof pickList.value)[number]){
  if(item.path){
    const site=platform(item.site.id)
    if(site)await visit('https://'+site.host+item.path)
  }else emit('direct',item.site,item.title)
}
</script>

<template>
  <div class="taste">
    <div class="taste-line">
      <div class="taste-topics" role="group" :aria-label="name+'兴趣'">
        <button v-if="view.personal" :aria-pressed="!term&&!picked" @click="selectTopic('')">兴趣优先</button>
        <button :aria-pressed="!term&&(picked==='*'||!view.personal)" @click="selectTopic('*')">全部</button>
        <template v-if="view.personal">
          <button v-for="tag in view.topics" :key="tag" :aria-pressed="picked===tag" @click="selectTopic(picked===tag?'':tag)">{{tag}}</button>
        </template>
      </div>
      <button class="taste-edit" aria-label="兴趣偏好" @click="edit"><SlidersHorizontal/>兴趣偏好</button>
    </div>
    <div v-if="picks.length" class="taste-suggestions" :class="{'taste-showcase':showCovers}" :style="{'--pick-count':picks.length}">
      <div class="taste-caption">
        <span v-if="topic==='男频后宫'">官网选书 · 后宫文与多女主</span>
        <span v-else-if="picks.every(r=>r.path)">官网选书 · {{topic||'兴趣推荐'}}</span>
        <span v-else>{{topic?topic+'选书':'按兴趣选书'}}</span>
        <button v-if="pickList.length>batch" @click="turn+=batch"><RefreshCw/>换一批</button>
      </div>
      <div class="taste-cards">
        <button v-for="entry in picks" :key="entry.site.key+entry.title" :disabled="busy&&!entry.path"
          :title="entry.title+' · '+entry.site.name+' · '+(entry.path?'在系统浏览器打开官网':entry.site.enabled?'在此来源查找':'启用该来源并查找')"
          @click="openPick(entry)">
          <span v-if="showCovers" class="taste-jacket" aria-hidden="true">
            <Cover :preview="entry.variant?{variant:entry.variant}:undefined" :book="{title:entry.title,author:entry.author||'',source_name:entry.site.name,source_id:entry.site.id,cover_url:null,
              format:family==='novel'?'web':'漫画',rating:entry.site.rating,tags:entry.tags}"/>
          </span>
          <strong>{{entry.title}}</strong>
          <small v-if="entry.path"><span v-if="entry.label">{{entry.label}} · </span><span>{{entry.label&&entry.site.id==='zongheng'?'纵横':entry.site.name}}官网<ArrowUpRight/></span></small>
          <small v-else><span>{{entry.site.enabled?'查找':'启用并查找'}} · </span><span>{{entry.site.id==='cn-originals'?'中文原创':entry.site.name.split(' · ')[0]}}</span></small>
        </button>
      </div>
    </div>
    <div v-if="searchSites.length" class="taste-sites">
      <span>去官网搜「{{searchSites[0].word}}」</span>
      <button v-for="link in searchSites" :key="link.id" title="在系统浏览器打开，仅点击时将关键词交给该站" @click="visit(link.url)">{{link.label}}<ArrowUpRight/></button>
      <small>点击后在浏览器打开</small>
    </div>
    <dialog ref="sheet" class="ui taste-dialog" :aria-label="name+'兴趣偏好'" @keydown.stop>
      <form @submit.prevent="save">
        <header><h2>{{name}}兴趣偏好</h2><button type="button" aria-label="关闭兴趣偏好" @click="sheet?.close()"><X/></button></header>
        <p>只调整{{name}}发现页，不改变已启用来源。按书名搜索时仍可找到忽略的作品。</p>
        <label class="taste-check"><input type="checkbox" v-model="draft.personal">优先展示喜欢的题材</label>
        <div class="taste-options" role="group" aria-label="喜欢的题材">
          <button type="button" v-for="label in labels" :key="label" :aria-pressed="draft.topics.includes(label)" @click="toggle(label)">
            <Check v-if="draft.topics.includes(label)"/>{{label}}
          </button>
        </div>
        <div class="taste-field">
          <input v-model="custom" aria-label="自定义兴趣" maxlength="20" placeholder="添加其他题材、作者或关键词" @input="tip=''" @keydown.enter="!$event.isComposing&&$event.keyCode!==229&&add()">
          <button type="button" @click="add"><Plus/>添加</button>
        </div>
        <label class="taste-muted">不感兴趣的词<input v-model="muted" maxlength="252" placeholder="例如 古典、历史演义，用顿号隔开" @input="tip=''"></label>
        <button v-if="ignored" class="link" type="button" @click="emit('restore')">恢复忽略的 {{ignored}} 部{{name}}</button>
        <p v-if="tip" class="taste-warn" role="alert">{{tip}}</p>
        <footer><button type="button" @click="reset">恢复默认</button>
          <button type="button" @click="sheet?.close()">取消</button><button type="submit" class="primary">保存偏好</button>
        </footer>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.taste{margin-top:13px}
.taste-line,.taste-topics,.taste-sites,.taste-caption,.taste-field,.taste-options,.taste-dialog header,.taste-dialog footer,.taste-check{
  display:flex;align-items:center;gap:7px;min-width:0
}
.taste-line{align-items:baseline;flex-wrap:wrap;gap:5px 13px}
.taste-topics,.taste-sites,.taste-options{flex-wrap:wrap}
.taste .taste-line button,.taste .taste-options button,.taste .taste-sites button,.taste .taste-caption button{
  min-height:30px;padding:4px 10px;border:0;background:none;line-height:1.5;color:var(--ui-muted);overflow-wrap:anywhere
}
.taste .taste-topics button{font-weight:500;color:var(--ui-ink)}
.taste .taste-line button:hover,.taste .taste-options button:hover,.taste .taste-cards button:hover{background:var(--ui-control);color:var(--ui-accent)}
.taste .taste-line button[aria-pressed=true],.taste .taste-options button[aria-pressed=true]{
  color:var(--ui-accent);background:color-mix(in srgb,var(--ui-accent) 11%,transparent);font-weight:600
}
.taste .taste-edit{white-space:nowrap}
.taste .taste-edit svg,.taste .taste-caption svg,.taste-options svg,.taste-field svg{width:15px;height:15px}
.taste-suggestions{display:flex;gap:12px;align-items:center;border-block:1px solid var(--ui-line);padding:9px 0;margin-top:12px}
.taste-caption{flex-direction:column;align-items:flex-start;gap:2px;max-width:10em;line-height:1.5;font-size:calc(13px * var(--font-scale));color:var(--ui-muted);overflow-wrap:anywhere}
.taste .taste-caption button,.taste .taste-sites button{color:var(--ui-accent);padding:0;min-height:24px;font-size:inherit}
.taste .taste-caption button:hover,.taste .taste-sites button:hover{text-decoration:underline}
.taste-cards{display:grid;grid-template-columns:repeat(min(4,var(--pick-count)),minmax(0,1fr));gap:6px;flex:1;min-width:0}
.taste .taste-cards button{
  display:grid;gap:3px;min-width:0;text-align:left;justify-content:stretch;justify-items:start;background:none;border:0;
  border-left:2px solid color-mix(in srgb,var(--ui-accent) 32%,transparent);border-radius:0 4px 4px 0;padding:5px 10px;line-height:1.5
}
.taste .taste-cards strong,.taste .taste-cards small{max-width:100%;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.taste .taste-cards strong{font:600 calc(15px * var(--font-scale))/1.5 var(--ink-serif);color:var(--ui-ink)}
.taste .taste-cards small{color:var(--ui-accent);font-size:calc(12px * var(--font-scale))}
.taste-sites{margin-top:7px;gap:4px 16px;font-size:calc(13px * var(--font-scale));color:var(--ui-muted)}
.taste-sites span{max-width:32em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.taste .taste-cards small svg,.taste-sites button svg{display:inline;width:13px;height:13px;vertical-align:-2px}
.taste-sites small{font-size:calc(12px * var(--font-scale))}
.taste .taste-dialog{
  width:min(530px,93vw);max-height:90vh;margin:auto;padding:0;overflow:auto;background:var(--ui-control);
  border:1px solid var(--ui-line);border-radius:7px;box-shadow:0 20px 64px #11291e28;color:var(--ui-ink)
}
.taste-dialog::backdrop{background:var(--folio-scrim)}
.taste .taste-dialog .taste-check{display:inline-flex;flex-direction:row;gap:8px;align-items:center;color:var(--ui-ink);letter-spacing:normal}
.taste .taste-dialog .taste-check input{width:16px;height:16px;margin:0;accent-color:var(--ui-accent);flex:none}
.taste .taste-dialog .taste-muted{display:grid;align-items:stretch;letter-spacing:normal}
.taste .taste-dialog .taste-muted input,.taste .taste-dialog .taste-field input{background:var(--ui-page)}
.taste-suggestions.taste-showcase{display:block;padding:9px 0 18px}
.taste-showcase .taste-caption{flex-direction:row;justify-content:space-between;margin:0 0 13px;max-width:none;min-height:24px}
.taste-showcase .taste-cards{gap:var(--find-gap);grid-template-columns:repeat(auto-fill,minmax(min(145px,100%),1fr))}
.taste-showcase .taste-cards button{
  display:flex;flex-direction:column;align-items:stretch;justify-content:start;border:0;text-align:left;padding:0;background:none;min-height:0;white-space:normal
}
.taste-showcase .taste-cards button:hover{background:none}
.taste-jacket{display:block;position:relative;width:100%;aspect-ratio:172/248;margin-bottom:9px;border-radius:2px;transition:transform var(--folio-move)}
.taste-showcase button:hover .taste-jacket,.taste-showcase button:focus-visible .taste-jacket{transform:translateY(-2px)}
.taste-showcase .taste-cards strong{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;white-space:normal;overflow-wrap:anywhere}
.taste-showcase .taste-cards small{display:block;white-space:normal;text-align:left;margin-top:auto}
.taste-showcase .taste-cards small span{display:inline-block;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis;vertical-align:middle}
.taste-showcase .taste-cards small span+span{margin-left:.2em}
.taste-dialog form{display:grid;gap:16px;padding:23px 27px;min-width:0}
.taste-dialog header{justify-content:space-between}
.taste-dialog h2{margin:0;font:600 calc(21px * var(--font-scale))/1.5 var(--ink-serif)}
.taste-dialog p{margin:0;font-size:calc(13px * var(--font-scale));line-height:1.7;color:var(--ui-muted)}
.taste .taste-options button{background:var(--ui-page);max-width:100%;white-space:normal}
.taste-check{width:fit-content;cursor:pointer}
.taste-field input{flex:1;min-width:0}
.taste-muted{display:grid;gap:7px}
.taste-muted input{min-width:0;width:100%}
.taste-dialog .link{justify-self:start}
.taste-dialog p.taste-warn{color:var(--ui-danger,var(--ui-ink))}
.taste-dialog footer{gap:10px;border-top:1px solid var(--ui-line);padding-top:15px}
.taste-dialog footer button:first-child{margin-right:auto}
@container discovery (max-width:900px){
  .taste-topics{gap:3px}
  .taste .taste-line button{padding-inline:7px}
  .taste-cards{grid-template-columns:repeat(min(2,var(--pick-count)),minmax(0,1fr))}
  .taste-caption{max-width:7em}
}
@container discovery (max-width:1240px){
  .taste-showcase .taste-cards{grid-template-columns:repeat(6,minmax(0,1fr))}
}
@container discovery (max-width:835px){
  .taste-showcase .taste-cards{grid-template-columns:repeat(auto-fill,minmax(min(120px,100%),1fr))}
}
@container discovery (max-width:600px){
  .taste-suggestions{display:block}
  .taste-caption{max-width:100%;flex-direction:row;justify-content:space-between;margin-bottom:6px}
}
</style>
