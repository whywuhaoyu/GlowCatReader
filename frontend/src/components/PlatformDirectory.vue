<script setup lang="ts">
import {computed,nextTick,ref} from 'vue'
import {ArrowDown,ArrowUp,ArrowUpRight,Eye,EyeOff,Pin,Plus,Search,Star,X} from 'lucide-vue-next'
import {addPlatform,moveSite,openPlatform,platformHints,platformNotes,platformPrefs as prefs,platforms,toggleSite,type Platform} from '../platforms'
const props=defineProps<{comic?:boolean;region?:string;language?:string}>()
const emit=defineEmits<{added:[id:string]}>()
const cardsPane=ref<HTMLElement>()
const query=ref(''),group=ref('全部'),manage=ref(false),dialog=ref<HTMLDialogElement>()
const name=ref(''),url=ref(''),issue=ref(''),notice=ref('')
const all=computed(()=>platforms.value.filter(s=>!!s.language===!!props.comic))
const visible=computed(()=>all.value.filter(s=>manage.value||!prefs.value.hidden.includes(s.id)))
const groups=computed(()=>['全部','常用',...new Set(visible.value.flatMap(p=>p.group.split(' · ')))])
const cards=computed(()=>visible.value.filter(p=>
  (manage.value||(!props.language||p.language===props.language)&&(!props.region||p.group.includes(props.region)))&&
  (group.value==='全部'||(group.value==='常用'?prefs.value.favorites.includes(p.id):p.group.split(' · ').includes(group.value)))&&
  [p.name,p.group,p.host,p.language].join(' ').toLowerCase().includes(query.value.trim().toLowerCase())))
function canMove(i:number,delta:number){
  const other=cards.value[i+delta]
  return !!other&&prefs.value.pins.includes(cards.value[i].id)===prefs.value.pins.includes(other.id)
}
function move(i:number,delta:number){
  const target=cards.value[i+delta]
  if(target)moveSite(cards.value[i].id,target.id)
}
function add(){
  try{
    const id=addPlatform(name.value,url.value,!!props.comic)
    name.value=url.value=issue.value=query.value='';group.value='我的平台'
    dialog.value?.close()
    emit('added',id)
    notice.value='已添加到我的平台。'
    void nextTick(()=>{
      const card=cardsPane.value?.querySelector<HTMLElement>('[data-platform="'+CSS.escape(id)+'"]')
      card?.focus({preventScroll:true});card?.scrollIntoView({block:'nearest'})
    })
  }catch(e){issue.value=e instanceof TypeError?'请填写有效的 HTTPS 官网域名。':(e as Error).message}
}
function open(s:Platform){
  notice.value=''
  openPlatform(s).catch(()=>{notice.value='系统浏览器未能打开，请检查默认浏览器设置。'})
}
const hint=(s:Platform)=>platformNotes[s.id]||'登录、地区、书架及阅读权限以官网为准。'
</script>
<template>
  <section class="ui online-page platform-list">
    <header class="online-head">
      <h1>官方平台</h1><small role="status">{{cards.length===visible.length?visible.length:cards.length+' / '+visible.length}} 个站点</small>
      <label class="online-query"><Search/><input type="search" v-model="query" placeholder="搜索平台名称、域名或分类" aria-label="搜索平台名称或域名"></label>
      <button :aria-pressed="manage" @click="manage=!manage;group='全部';query=''">{{manage?'完成':'管理'}}</button>
      <button class="primary" @click="issue='';dialog?.showModal()"><Plus/>添加平台</button>
    </header>
    <nav class="online-filter" aria-label="平台分类">
      <button v-for="g in groups" :key="g" :aria-pressed="g===group" @click="group=g">{{g}}</button>
    </nav>
    <p role="status" v-if="notice">{{notice}}</p>
    <div class="platform-cards" ref="cardsPane">
      <article v-for="(s,i) in cards" :key="s.id" tabindex="-1" :data-platform="s.id" :class="{hidden:prefs.hidden.includes(s.id)}">
        <div class="platform-name">
          <span class="monogram" :data-stamp="s.id" aria-hidden="true">{{s.id==='17k'?'十':Array.from(s.name)[0]}}</span>
          <div><h3>{{s.name}}<Pin v-if="prefs.pins.includes(s.id)" :size="13"/></h3><small>{{s.host}}</small></div>
          <button class="icon" :title="prefs.favorites.includes(s.id)?'移出常用':'加入常用'" :aria-label="'收藏 '+s.name" :aria-pressed="prefs.favorites.includes(s.id)" @click="toggleSite('favorites',s.id)"><Star :fill="prefs.favorites.includes(s.id)?'currentColor':'none'"/></button>
        </div>
        <template v-if="manage">
          <p>{{s.group}} {{s.language}} · {{hint(s)}}</p>
          <div class="online-actions">
            <button class="icon" :disabled="!canMove(i,-1)" title="上移" aria-label="上移" @click="move(i,-1)"><ArrowUp/></button>
            <button class="icon" :disabled="!canMove(i,1)" title="下移" aria-label="下移" @click="move(i,1)"><ArrowDown/></button>
            <button :aria-pressed="prefs.pins.includes(s.id)" @click="toggleSite('pins',s.id)"><Pin/>{{prefs.pins.includes(s.id)?'取消置顶':'置顶'}}</button>
            <button @click="toggleSite('hidden',s.id)"><Eye v-if="prefs.hidden.includes(s.id)"/><EyeOff v-else/>{{prefs.hidden.includes(s.id)?'显示':'隐藏'}}</button>
          </div>
        </template>
        <footer>
          <small :title="hint(s)">{{s.browser?'浏览器打开':'站内阅读'}}{{comic?' · '+s.language:''}}</small>
          <button v-if="platformHints[s.id]" class="online-link fallback" :aria-label="'浏览器打开 '+s.name" :title="platformHints[s.id]" @click="open({...s,browser:true})">浏览器</button>
          <button class="online-link" :aria-label="'打开 '+s.name" :title="hint(s)" @click="open(s)">打开<ArrowUpRight/></button>
        </footer>
      </article>
    </div>
    <div class="blank" v-if="!cards.length">
      <template v-if="group==='常用'&&!query.trim()&&!visible.some(s=>prefs.favorites.includes(s.id))">点击站点右侧的星标，添加常用平台。</template>
      <template v-else>当前条件下没有匹配的平台。</template>
      <button v-if="query.trim()||group!=='全部'" @click="group='全部';query=''">查看全部平台</button>
    </div>
    <dialog class="ui new-work" ref="dialog">
      <form class="sheet" @submit.prevent="add">
        <header class="sheet-top"><h2>添加官方平台</h2><button class="icon" type="button" aria-label="取消" @click="dialog?.close()"><X/></button></header>
        <div class="sheet-body">
          <label>平台名称<input v-model="name" required maxlength="40" autofocus></label>
          <label>官网域名<input v-model="url" required placeholder="www.example.org" maxlength="253"></label>
          <small>自定义平台在系统浏览器打开。请仅填写官网域名，账号登录直接在官方页面完成。</small>
          <p v-if="issue" role="alert" class="error-text">{{issue}}</p>
        </div>
        <footer class="sheet-actions"><button type="button" @click="dialog?.close()">取消</button><button class="primary">添加平台</button></footer>
      </form>
    </dialog>
  </section>
</template>
<style scoped>
.platform-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,278px),1fr));gap:16px}
.platform-cards article{border:1px solid var(--ui-line);border-radius:7px;background:var(--online-card);padding:16px 16px 11px;display:flex;flex-direction:column;gap:14px;min-width:0}
.platform-cards article:focus{outline:2px solid var(--ui-accent);outline-offset:-2px}
.platform-cards article.hidden{background:var(--ui-surface)}
.platform-cards article>footer,.platform-name{display:flex;align-items:center;justify-content:space-between;gap:12px}
.platform-name>div{flex:1;min-width:0;overflow-wrap:anywhere}
.platform-name h3{display:flex;align-items:center;gap:6px}
.platform-name small{display:block;margin-top:3px}
.platform-name button{align-self:start;color:var(--ui-muted);border-color:transparent;background:transparent}
.platform-list [aria-pressed=true]{color:var(--ui-accent)}
.platform-cards article>footer{margin-top:auto;border-top:1px solid var(--ui-line);padding-top:9px}
.platform-cards article>footer .fallback{margin-left:auto;color:var(--ui-muted)}
.platform-cards article>p{color:var(--ui-muted);font-size:13px;line-height:1.75}
.monogram{width:40px;height:40px;flex:none;display:grid;place-items:center;border-radius:6px;font:bold 18px var(--font-ui)}
@container (min-width:900px){.platform-cards{grid-template-columns:repeat(3,minmax(0,1fr))}}
</style>
