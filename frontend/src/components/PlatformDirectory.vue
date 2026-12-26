<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {ArrowDown,ArrowUp,ArrowUpRight,ChevronRight,ExternalLink,Eye,EyeOff,PanelsTopLeft,Pin,Plus,Search,SlidersHorizontal,Star,X} from 'lucide-vue-next'
import {activePlatform,siteFamily,addPlatform,moveSite,openPlatform,platformHints,platformNotes,platformPrefs as prefs,platforms,platformTabs,toggleSite,type Platform} from '../platforms'
const props=defineProps<{comic?:boolean;region?:string;language?:string}>()
const emit=defineEmits<{added:[id:string]}>()
const cardsPane=ref<HTMLElement>(),search=ref<HTMLInputElement>()
const query=ref(''),group=ref('全部'),manage=ref(false),dialog=ref<HTMLDialogElement>()
const name=ref(''),url=ref(''),issue=ref(''),notice=ref('')
const all=computed(()=>platforms.value.filter(s=>(siteFamily(s)==='comic')===!!props.comic))
const visible=computed(()=>all.value.filter(s=>manage.value||!prefs.value.hidden.includes(s.id)))
const groups=computed(()=>['全部','常用',...new Set(visible.value.flatMap(p=>p.group.split(' · ')))])
const cards=computed(()=>visible.value.filter(p=>
  (manage.value||(!props.language||p.language===props.language)&&(!props.region||p.group.includes(props.region)))&&
  (group.value==='全部'||(group.value==='常用'?prefs.value.favorites.includes(p.id):p.group.split(' · ').includes(group.value)))&&
  [p.name,p.group,p.host,p.language].join(' ').toLowerCase().includes(query.value.trim().toLowerCase())))
const inApp=!!window.__TAURI__
const browserOnly=(site:Platform)=>site.browser||!inApp
const shortcut=(site:Platform)=>prefs.value.pins.includes(site.id)||prefs.value.favorites.includes(site.id)
const directory=computed(()=>{
  // 管理和筛选沿用原顺序，保证上移和下移对应真实的相邻站点。
  const list=cards.value
  const standard={name:manage.value?'管理平台':query.value.trim()?'搜索结果':group.value==='全部'?'平台目录':group.value,list,featured:false}
  if(manage.value||group.value!=='全部'||query.value.trim())return [standard]
  const first=list.filter(shortcut)
  if(!first.length)return [standard]
  const rest=list.filter(site=>!shortcut(site))
  const featured={name:first.some(site=>prefs.value.pins.includes(site.id))?'置顶与常用':'常用平台',list:first,featured:true}
  return rest.length?[featured,{...standard,name:'其他平台',list:rest}]:[featured]
})
// 复用已打开的官网窗口，不取网页内容、完整地址或登录状态。
const openTabs=computed(()=>{
  const latest=new Map<string,number>()
  for(const tab of platformTabs.value){
    if(tab.status!=='layout_failed'&&tab.status!=='unavailable')latest.set(tab.site.id,tab.id)
  }
  return latest
})
let returnId=''
function platformCard(id:string){
  return cardsPane.value?.querySelector<HTMLElement>('[data-platform="'+CSS.escape(id)+'"]')
}
watch(activePlatform,(id,previous)=>{
  if(id||!previous||document.activeElement!==document.body||document.querySelector('dialog[open]'))return
  const site=platformTabs.value.find(t=>t.id===previous)?.site.id||returnId
  if(!site)return
  const target=platformCard(site)?.querySelector<HTMLButtonElement>('.return-tab,.site-open')||search.value
  target?.focus({preventScroll:true})
},{flush:'post'})
function revisit(site:Platform){
  const id=openTabs.value.get(site.id)
  if(id){returnId=site.id;activePlatform.value=id}
}
async function mark(id:string,field:'favorites'|'pins',event:MouseEvent){
  toggleSite(field,id)
  if(event.detail)return
  await nextTick()
  // 收藏和置顶都可能改变分组或位置。键盘操作完成后继续停在同一站点。
  const next=platformCard(id)?.querySelector<HTMLButtonElement>(field==='favorites'?'.platform-favorite':'.platform-pin')
  if(next){next.focus({preventScroll:true});next.scrollIntoView({block:'nearest'})}
  else search.value?.focus({preventScroll:true})
}
function toggleManage(){
  manage.value=!manage.value
  group.value='全部';query.value=notice.value=''
}
function canMove(i:number,delta:number){
  const other=cards.value[i+delta]
  return !!other&&prefs.value.pins.includes(cards.value[i].id)===prefs.value.pins.includes(other.id)
}
async function move(i:number,delta:number,event:MouseEvent){
  const target=cards.value[i+delta],id=cards.value[i].id
  if(!target||!canMove(i,delta))return
  const button=event.currentTarget as HTMLButtonElement
  moveSite(id,target.id)
  if(event.detail)return
  await nextTick()
  // 持续按回车时方向不变。到达分组边界后停在本行，不跳到相反操作。
  const focus=button.isConnected&&!button.disabled?button:platformCard(id)
  focus?.focus({preventScroll:true})
  focus?.scrollIntoView({block:'nearest'})
}
function add(){
  try{
    const id=addPlatform(name.value,url.value,!!props.comic)
    name.value=url.value=issue.value=query.value='';group.value='我的平台'
    dialog.value?.close()
    emit('added',id)
    notice.value='已添加到我的平台。'
    void nextTick(()=>{
      const card=platformCard(id)
      card?.focus({preventScroll:true});card?.scrollIntoView({block:'nearest'})
    })
  }catch(e){issue.value=e instanceof TypeError?'请填写有效的 HTTPS 官网域名。':(e as Error).message}
}
function open(s:Platform){
  notice.value=''
  if(!browserOnly(s))returnId=s.id
  openPlatform(s).catch(()=>{notice.value='系统浏览器未能打开，请检查默认浏览器设置。'})
}
const hint=(s:Platform)=>platformNotes[s.id]||'登录、地区、书架及阅读权限以官网为准。'
</script>
<template>
  <section class="ui online-page platform-list" aria-label="官方平台">
    <header class="online-head">
      <label class="online-query"><Search aria-hidden="true"/><input ref="search" type="search" v-model="query" placeholder="搜索平台名称或域名" aria-label="搜索平台名称或域名"></label>
      <small role="status">{{cards.length===visible.length?visible.length:cards.length+' / '+visible.length}} 个站点</small>
      <button :aria-pressed="manage" @click="toggleManage"><SlidersHorizontal/>{{manage?'完成':'管理'}}</button>
      <button class="primary" @click="issue='';dialog?.showModal()"><Plus/>添加平台</button>
    </header>
    <nav class="online-filter" aria-label="平台分类">
      <button v-for="g in groups" :key="g" :aria-pressed="g===group" @click="group=g">{{g}}</button>
      <small>{{manage?'按顺序整理，隐藏后可随时恢复。':'登录、订阅和阅读权限由官网管理。'}}</small>
    </nav>
    <p class="online-message" role="status" v-if="notice">{{notice}}</p>
    <div class="platform-cards" :class="{managing:manage}" ref="cardsPane">
      <section v-for="part in directory" v-show="part.list.length" :key="part.name" :class="{'platform-featured':part.featured}">
        <h2>{{part.name}}</h2>
        <div class="platform-grid">
          <article v-for="(s,i) in part.list" :key="s.id" tabindex="-1" :data-platform="s.id" :class="{hidden:prefs.hidden.includes(s.id),opened:openTabs.has(s.id)}">
            <span class="monogram" :data-stamp="s.id" aria-hidden="true">{{s.id==='17k'?'17':Array.from(s.name)[0]}}</span>
            <div class="platform-name">
              <h3><Pin v-if="prefs.pins.includes(s.id)" aria-label="已置顶"/>{{s.name}}</h3>
              <small :title="s.host">{{s.host}}</small>
              <span v-if="openTabs.has(s.id)" class="opened-hint">标签已打开</span>
            </div>
            <button class="compact platform-favorite" :title="prefs.favorites.includes(s.id)?'移出常用':'加入常用'"
              :aria-label="'收藏 '+s.name" :aria-pressed="prefs.favorites.includes(s.id)" @click="mark(s.id,'favorites',$event)">
              <Star :fill="prefs.favorites.includes(s.id)?'currentColor':'none'"/>
            </button>
            <footer>
              <small>{{comic?s.language:s.group}}</small>
              <button v-if="openTabs.has(s.id)" class="online-link return-tab" :aria-label="'回到官网标签 '+s.name"
                title="回到上次打开的官网标签" @click="revisit(s)">回到标签<ChevronRight/></button>
              <button v-if="inApp&&platformHints[s.id]&&!s.browser" class="online-link fallback"
                :aria-label="'浏览器打开 '+s.name" :title="platformHints[s.id]" @click="open({...s,browser:true})">浏览器<ExternalLink/></button>
              <button class="online-link site-open" :aria-label="(browserOnly(s)?'浏览器打开 ':'打开 ')+s.name" :title="hint(s)" @click="open(s)">
                <template v-if="browserOnly(s)">系统浏览器<ArrowUpRight/></template>
                <template v-else><PanelsTopLeft/>{{openTabs.has(s.id)?'新开标签':'光猫内打开'}}</template>
              </button>
            </footer>
            <template v-if="manage">
              <p>{{s.group}} · {{hint(s)}}</p>
              <div class="online-actions">
                <button class="icon" :disabled="!canMove(i,-1)" title="上移" aria-label="上移" @click="move(i,-1,$event)"><ArrowUp/></button>
                <button class="icon" :disabled="!canMove(i,1)" title="下移" aria-label="下移" @click="move(i,1,$event)"><ArrowDown/></button>
                <button class="platform-pin" :aria-pressed="prefs.pins.includes(s.id)" @click="mark(s.id,'pins',$event)"><Pin/>{{prefs.pins.includes(s.id)?'取消置顶':'置顶'}}</button>
                <button @click="toggleSite('hidden',s.id)"><Eye v-if="prefs.hidden.includes(s.id)"/><EyeOff v-else/>{{prefs.hidden.includes(s.id)?'显示':'隐藏'}}</button>
              </div>
            </template>
          </article>
        </div>
      </section>
    </div>
    <div class="blank" v-if="!cards.length">
      <template v-if="!visible.length&&!manage">
        <h2>平台已全部隐藏</h2><p>在管理中重新显示需要的平台。</p>
        <button @click="toggleManage">管理平台</button>
      </template>
      <template v-else-if="group==='常用'&&!query.trim()&&!visible.some(s=>prefs.favorites.includes(s.id))">
        <h2>还没有常用平台</h2><p>点击平台旁的星标，下次就能在目录顶部找到它。</p>
      </template>
      <template v-else><h2>没有匹配的平台</h2><p>试试更短的平台名称，或更换分类。</p></template>
      <button v-if="query.trim()||group!=='全部'" @click="group='全部';query='';search?.focus()">查看全部平台</button>
    </div>
    <dialog class="ui new-work" ref="dialog" aria-label="添加官方平台">
      <form class="sheet" @submit.prevent="add">
        <header class="sheet-top"><h2>添加官方平台</h2><button class="icon" type="button" aria-label="取消" @click="dialog?.close()"><X/></button></header>
        <div class="sheet-body">
          <label>平台名称<input v-model="name" required maxlength="40" autofocus></label>
          <label>官网域名<input v-model="url" required placeholder="www.example.org" maxlength="253"></label>
          <small>自定义平台在系统浏览器打开。只填写官网域名，不粘贴登录或订阅链接。</small>
          <p v-if="issue" role="alert" class="error-text">{{issue}}</p>
        </div>
        <footer class="sheet-actions"><button type="button" @click="dialog?.close()">取消</button><button class="primary">添加平台</button></footer>
      </form>
    </dialog>
  </section>
</template>
<style scoped>
.platform-list>:is(.online-head,.online-filter,.platform-cards,.online-message){max-width:var(--folio-measure);margin-inline:auto}
.platform-list .online-head{gap:12px 15px;margin-bottom:17px}
.platform-list .online-head .online-query{width:min(42%,450px)}
.platform-list .online-query svg{left:3px;width:18px;height:18px;pointer-events:none}
.platform-list .online-query input{
  height:43px;padding:6px 5px 6px 34px;background:transparent;border:0;border-radius:0;
  border-bottom:1px solid color-mix(in srgb,var(--ui-muted) 55%,var(--ui-page));font-size:16px
}
.platform-list .online-query input:focus{box-shadow:0 1px var(--ui-accent);border-color:var(--ui-accent)}
.platform-list .online-head>small{font-size:13px;font-variant-numeric:tabular-nums}
.platform-list .online-filter{align-items:center;margin-bottom:22px;padding-bottom:14px;gap:5px}
.platform-list .online-filter button{padding-inline:12px;color:var(--ui-muted)}
.platform-list .online-filter>small{margin-left:auto}
.platform-list :is(button[aria-pressed=true],.site-open){color:var(--ui-accent);font-weight:600}
.platform-cards section+section{margin-top:28px}
.platform-cards h2,.platform-list .blank h2{font:600 21px/1.5 var(--ink-serif);margin-bottom:6px}
.platform-grid{display:grid;grid-template-columns:minmax(0,1fr)}
.platform-grid article{
  min-width:0;display:grid;align-items:center;grid-template-columns:auto minmax(155px,1fr) auto minmax(285px,1fr);
  column-gap:clamp(12px,1.6cqw,25px);padding:13px 3px;border-bottom:1px solid var(--ui-line)
}
.platform-grid article:focus-visible{outline:2px solid var(--ui-accent);outline-offset:-2px}
.platform-grid article.hidden{background:var(--ui-surface)}
.monogram{width:38px;aspect-ratio:1;display:grid;place-items:center;border-radius:4px;font:600 20px/1 var(--ink-serif)}
.platform-name{min-width:0}
.platform-name h3{display:flex;align-items:center;gap:6px;font:600 17px/1.55 var(--ink-serif);overflow-wrap:anywhere}
.platform-name small{display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;user-select:text}
.platform-name .opened-hint{color:var(--ui-accent);font-size:12px}
.platform-grid .platform-favorite{color:var(--ui-muted)}
.platform-grid .platform-favorite[aria-pressed=true]{color:var(--folio-rust)}
.platform-grid footer,.platform-grid .online-actions,.platform-grid p{display:flex;align-items:center;gap:5px 16px;flex-wrap:wrap}
.platform-grid footer small{margin-right:auto}
.platform-grid footer .online-link{min-height:30px;font-size:13px;gap:5px}
.platform-grid footer .online-link:is(:hover,:focus-visible){text-decoration:underline;text-underline-offset:4px;background:none}
.platform-grid footer .fallback,.platform-grid .opened .site-open{color:var(--ui-muted);font-weight:500}
.platform-grid footer svg,.platform-name h3 svg{width:14px;height:14px}
.platform-featured .platform-grid,.managing .platform-grid{grid-template-columns:repeat(auto-fill,minmax(min(100%,251px),1fr));gap:14px;margin-top:13px}
.platform-featured article,.managing article{grid-template-columns:auto minmax(0,1fr) auto;grid-template-rows:auto 1fr;gap:12px}
.platform-featured article{background:var(--ui-control);border:1px solid var(--ui-line);border-radius:4px;padding:18px 17px 12px}
.platform-featured article:is(:hover,:focus-within){border-color:color-mix(in srgb,var(--ui-accent) 40%,var(--ui-line))}
.platform-featured .monogram{width:44px}
.platform-featured h3{font-size:18px}
.platform-featured .platform-favorite,.managing .platform-favorite{align-self:start}
.platform-featured footer,.managing footer,.managing .online-actions,.managing article p{grid-column:1/-1;align-self:end}
.platform-featured footer{gap:4px 12px}
.platform-featured .site-open,.platform-grid .return-tab{font-weight:600}
.managing .platform-grid{grid-template-columns:repeat(auto-fill,minmax(min(100%,325px),1fr));gap:0 25px}
.managing article{grid-template-rows:auto auto 1fr auto}
.managing article>p{color:var(--ui-muted);font-size:13px;line-height:1.65;align-self:start}
.managing .online-actions{gap:6px}
.managing .online-actions button:first-child{margin-left:auto}
@container (min-width:950px){
  .platform-cards:not(.managing) section:not(.platform-featured) .platform-name{
    display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:1px 12px;align-items:center
  }
  .platform-name .opened-hint{grid-column:1/-1}
}
@container (max-width:860px){
  .platform-grid article{column-gap:10px;padding-block:13px 10px}
  .platform-featured article{padding-inline:14px}
  .platform-grid footer{gap:3px 12px}
  .platform-list .online-filter>small{font-size:12px}
}
@container (max-width:580px){
  .platform-list .online-head{gap:8px 12px}
  .platform-list .online-head .online-query{width:100%}
  .platform-list .online-filter>small{width:100%;margin-top:5px}
  .platform-grid article{grid-template-columns:auto minmax(0,1fr) auto;row-gap:7px}
  .platform-grid footer{grid-column:1/-1}
}
</style>
