<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {ArrowLeft,ArrowUpRight,BookOpen,ChevronRight,FolderOpen,Import,Link2,Search,SlidersHorizontal,X} from 'lucide-vue-next'
import {api} from '../api'
import {friendlyError,type Source} from '../online'
import {platforms,platformPrefs,openExternal,openPlatform} from '../platforms'
import PlatformDirectory from './PlatformDirectory.vue'
import AppSelect from './AppSelect.vue'

type Result={
  title:string;url:string;mode:string;source:string;source_name:string;region?:string;language?:string
  author?:string;cover?:string;latest?:string;comic_id?:string;trashed?:boolean;ext?:string;size?:number
}
const props=defineProps<{library?:{id:string;trashed:number}[]}>()
const emit=defineEmits<{edit:[];manage:[];import:[];downloads:[];updates:[];refresh:[];open:[id:string];trash:[id:string]}>()
const base='/comics/sources',volumes='/comics/downloads/volumes'
const modes=['全部','光猫直读','官方阅读','整卷下载','已启用来源'] as const
const regionOptions=['国漫','日漫','韩漫','欧美漫画','其他']
const languageOptions=['简体中文','繁体中文','日文','英文','韩文','其他']
const archives=[
  {source:'commons',title:'民国漫画期刊集粹',by:'维基共享资源',region:'国漫',language:'繁体中文',type:'PDF',url:'https://commons.wikimedia.org/wiki/Category:民國漫畫期刊集粹'},
  {source:'densho',title:'向黑杰克问好',by:'佐藤秀峰 · 電書バト',region:'日漫',language:'日文 / 英文',type:'ZIP 内含 PDF',url:'https://densho810.com/free/'},
  {source:'wolf',title:'Wolf’s Head',by:'Von Allan',region:'欧美漫画',language:'英文',type:'CBZ',url:'https://wolfs-head.vonallan.com/p/free-wolfs-head-digital-comics.html'},
  {source:'',title:'ワインドアップメイド',by:'BOOTH · 原站获取',region:'日漫',language:'日文',type:'JPG ZIP / PDF',url:'https://booth.pm/ja/items/1980836'},
  {source:'',title:'Matchmaker · 第 1 卷',by:'Little Good Frog · itch.io · 原站获取',region:'欧美漫画',language:'英文',type:'CBZ',url:'https://littlegoodfrog.itch.io/matchmaker-vol-1'}
]
const pane=ref<HTMLElement>(),mode=ref<typeof modes[number]>('全部')
const ui=ref(''),region=ref(''),language=ref(''),selected=ref(''),term=ref(''),message=ref('')
const officialRegion=ref(''),officialLanguage=ref('')
function showAddedPlatform(id:string){
  const site=platforms.value.find(p=>p.id===id)
  if(!site||mode.value!=='官方阅读')return
  if(!site.group.includes(officialRegion.value))officialRegion.value=''
  if(site.language!==officialLanguage.value)officialLanguage.value=''
}
const sources=ref<Source[]>([]),rows=ref<Result[]>([]),busy=ref(false)
const pending=ref<string[]>([]),errors=ref<Record<string,string>>({}),generation=ref('')
const active=computed(()=>sources.value.filter(s=>s.enabled))
const source=(id:string)=>sources.value.find(s=>s.id===id)
const filter=(r?:string,l?:string)=>(!region.value||(r||'其他').includes(region.value))&&
  (!language.value||(l||'其他').includes(language.value))
const matches=(...parts:(string|undefined)[])=>parts.join(' ').toLowerCase().includes(term.value.toLowerCase())
const enabled=computed(()=>active.value.filter(s=>filter(s.region,s.language)&&matches(s.name,s.title,s.host,s.note)))
const offered=computed(()=>sources.value.filter(s=>s.builtin&&!s.enabled&&!['wolf','densho'].includes(s.kind)
  &&filter(s.region,s.language)&&matches(s.name,s.title,s.host,s.note)))
const sites=computed(()=>platforms.value.filter(p=>p.language&&!platformPrefs.value.hidden.includes(p.id)&&
  filter(p.group,p.language)&&matches(p.name,p.host,p.group,p.language)))
const archiveFor=(id:string)=>id?archives.find(a=>a.source===id):undefined
const packs=computed(()=>archives.filter(a=>filter(a.region,a.language)&&matches(a.title,a.type,a.by,a.language)))
const shown=computed(()=>rows.value.filter(r=>filter(r.region,r.language)&&
  (mode.value!=='光猫直读'||r.mode!=='file')&&(mode.value!=='整卷下载'||r.mode==='file'||r.mode==='folder')))
// 发现首页给每个来源相同的展示空间。选站、检索或打开子目录时保留完整列表。
const highlights=computed(()=>{
  const counts=new Map<string,number>()
  const preview=shown.value.filter(row=>{
    if(searching.value||selected.value||folder.value)return true
    const n=(counts.get(row.source)||0)+1
    counts.set(row.source,n)
    return n<=3
  })
  const more=Array.from(counts).filter(([,count])=>count>3)
  return {preview,more}
})
const folder=ref(''),parents=ref<{url:string;name:string}[]>([]),folderTitle=ref('')
const searching=ref(false),volumeList=ref(false)
const catalog=computed(()=>!selected.value&&mode.value==='全部')
const historyKey='inkdesk.comics.discovery'
const history=ref<{terms:string[];sources:string[]}>({terms:[],sources:[]})
const historySites=computed(()=>history.value.sources.map(source).filter(s=>s?.enabled))
function remember(q='',id=''){
  const h=history.value
  if(q&&!/[:/\\?=&]/.test(q))h.terms=[q,...h.terms.filter(v=>v!==q)].slice(0,6)
  if(id)h.sources=[id,...h.sources.filter(v=>v!==id)].slice(0,4)
  try{localStorage.setItem(historyKey,JSON.stringify(h))}catch{}
}
let seq=0,closed=false
async function run(fn:()=>Promise<unknown>){
  if(busy.value)return
  busy.value=true;message.value=''
  try{await fn()}catch(e){message.value=friendlyError(e)}
  finally{busy.value=false}
}
async function refresh(id=''){
  sources.value=await api<Source[]>(base+'/rules')
  if(closed)return
  if(id)browse(id)
  else void find(true)
}
onMounted(()=>{
  try{
    const saved=JSON.parse(localStorage.getItem(historyKey)||'null')
    for(const field of ['terms','sources'] as const)
      if(Array.isArray(saved?.[field]))history.value[field]=saved[field].filter((s:unknown)=>typeof s==='string').slice(0,6)
  }catch{}
  void run(async()=>{generation.value=(await api('/bootstrap')).generation;await refresh()})
})
onBeforeUnmount(()=>{closed=true;seq++})
defineExpose({refresh})
function tab(m:typeof modes[number]){
  mode.value=m;selected.value='';folder.value=folderTitle.value='';parents.value=[]
  ui.value=term.value='';message.value='';volumeList.value=false
  if(m==='全部'||m==='光猫直读')void find(true)
  else{seq++;rows.value=[];pending.value=[];errors.value={};searching.value=false}
  pane.value?.scrollTo(0,0)
}
function browse(id:string,whole=false){
  selected.value=id;ui.value='';volumeList.value=whole
  mode.value=whole?'整卷下载':'全部'
  void find(false)
}
function submit(){
  volumeList.value=mode.value==='整卷下载'&&selected.value==='commons'
  if(mode.value==='已启用来源'){term.value=ui.value.trim();return}
  void find(false)
}
async function find(automatic=false,path?:string,retry=''){
  const index=++seq
  if(!retry){
    term.value=ui.value.trim()
    if(path===undefined){folder.value=folderTitle.value='';parents.value=[]}
    else folder.value=path
    rows.value=[];errors.value={};message.value=''
    searching.value=!automatic
    if(!automatic&&!path)remember(term.value,selected.value)
  }
  const ids=retry?[retry]:selected.value?[selected.value]:active.value.filter(s=>
    !automatic||s.builtin&&!['wolf','densho','xkcd'].includes(s.kind)).map(s=>s.id)
  pending.value=ids.slice()
  const work=async()=>{
    while(index===seq&&ids.length){
      const key=ids.shift()!
      try{
        const res=await api<{items:Result[];error:string}>(base+'/search',{source:key,folder:folder.value,
          query:term.value,volumes:volumeList.value||mode.value==='整卷下载'})
        if(index!==seq)return
        if(res.error)throw Error(res.error)
        delete errors.value[key]
        rows.value=rows.value.filter(r=>r.source!==key).concat(res.items)
        const order=new Map(sources.value.map((s,i)=>[s.id,i]))
        rows.value.sort((a,b)=>(order.get(a.source)??0)-(order.get(b.source)??0))
      }catch(e){if(index===seq)errors.value[key]=friendlyError(e)}
      finally{if(index===seq)pending.value=pending.value.filter(id=>id!==key)}
    }
  }
  await Promise.all(Array.from({length:Math.min(3,ids.length)},work))
}
function enable(id:string,whole=false){
  void run(async()=>{
    if(!source(id)?.enabled)sources.value=await api<Source[]>(base+'/rules/change',{generation:generation.value,ids:[id],enabled:true})
    if(!closed)browse(id,whole)
  })
}
function prior(){
  const prev=parents.value.pop()
  if(prev){folderTitle.value=prev.name;void find(false,prev.url)}
}
const previewDialog=ref<HTMLDialogElement>(),volumeDialog=ref<HTMLDialogElement>(),entry=ref<Result>()
const preview=ref<{chapters:number;first:string;pages:number;cover:string}>()
const failedPreview=ref(false)
const details=ref<{format:string;size:number}>()
const size=(bytes?:number)=>bytes?(bytes/1048576).toFixed(1)+' MB':'原站未标明大小'
const state=(item:Result)=>item.comic_id?((props.library?.find(c=>c.id===item.comic_id)?.trashed??item.trashed)?'去回收站':'查看章节'):
  item.mode==='folder'?'浏览目录':item.mode==='file'?'查看下载':'收藏并查看章节'
const previewOnly=(item:Result)=>!item.comic_id&&!['folder','file'].includes(item.mode)
async function look(item:Result){
  entry.value=item
  failedPreview.value=false
  preview.value=await api(base+'/preview',{source:item.source,item})
  await nextTick();previewDialog.value?.showModal()
}
async function open(item:Result){
  remember('',item.source)
  if(item.mode==='folder'){
    selected.value=item.source;parents.value.push({url:folder.value,name:folderTitle.value});folderTitle.value=item.title
    ui.value='';void find(false,item.url);return
  }
  if(item.comic_id){
    if(state(item)==='去回收站')emit('trash',item.comic_id)
    else emit('open',item.comic_id)
  }else if(item.mode==='file'){
    entry.value=item;details.value=undefined
    if(source(item.source)?.allow_download!==false)await inspectFile()
    await nextTick();volumeDialog.value?.showModal()
  }else{
    const result=await api(base+'/add',{source:item.source,item})
    if(closed)return
    item.comic_id=result.id;emit('refresh');emit('open',result.id)
  }
}
async function inspectFile(){
  const item=entry.value!
  const origin=source(item.source)
  if(!origin)throw new Error('请刷新漫画来源后再试。')
  if(!origin.builtin&&origin.allow_download===false){
    sources.value=await api(base+'/rules/change',{generation:generation.value,ids:[origin.id],allow_download:true})
  }
  details.value=await api(volumes+'/inspect',{source:item.source,item})
}
async function queue(){
  const item=entry.value!
  const res=await api(volumes+'/start',{generation:generation.value,source:item.source,item})
  volumeDialog.value?.close()
  if(res.id)emit('open',res.id)
  else emit('downloads')
}
const options=(values:string[],all:string)=>[{label:all,value:''},...values.map(value=>({value,label:value}))]
</script>

<template>
<section class="ui online-page discover" ref="pane">
  <header class="online-head"><h1>发现漫画</h1><small>已启用 {{active.length}} 个来源</small>
    <button @click="emit('edit')"><Link2/>添加文件直链</button>
    <button @click="emit('manage')"><SlidersHorizontal/>管理来源</button>
  </header>
  <form v-if="mode==='已启用来源'" class="discover-search source-filter" @submit.prevent="submit">
    <input v-model="ui" type="search" aria-label="筛选已启用来源" placeholder="输入来源名称、域名或说明" maxlength="160"/>
    <button class="primary"><Search/>筛选已启用来源</button>
  </form>
  <form v-else-if="mode!=='官方阅读'" class="discover-search" @submit.prevent="submit">
    <AppSelect v-model="selected" label="搜索来源" :options="[{value:'',label:'全部来源'},...active.map(s=>({value:s.id,label:s.name}))]" @change="submit"/>
    <input v-model="ui" type="search" aria-label="搜索网络漫画" placeholder="搜索漫画、作者或文件名" maxlength="160"/>
    <button class="primary"><Search/>搜索</button>
  </form>
  <div class="online-actions discovery-history" v-if="mode!=='官方阅读'&&mode!=='已启用来源'&&!folder&&(history.terms.length||historySites.length)">
    <small>最近使用</small><button v-for="s in historySites" :key="s!.id" @click="browse(s!.id)">{{s!.name}}</button>
    <button v-for="q in history.terms" :key="q" :title="q" @click="ui=q;submit()">{{q}}</button>
    <button class="online-link" @click="history={terms:[],sources:[]};remember()">清除记录</button>
  </div>
  <nav class="online-filter" aria-label="发现方式">
    <button v-for="m in modes" :key="m" :aria-pressed="m===mode" @click="tab(m)">{{m}}</button>
    <span class="fill"></span>
    <template v-if="mode==='官方阅读'">
      <AppSelect v-model="officialRegion" label="地区" :options="options(regionOptions,'全部地区')"/>
      <AppSelect v-model="officialLanguage" label="语言" :options="options(languageOptions,'全部语言')"/>
    </template>
    <template v-else>
      <AppSelect v-model="region" label="地区" :options="options(regionOptions,'全部地区')"/>
      <AppSelect v-model="language" label="语言" :options="options(languageOptions,'全部语言')"/>
    </template>
  </nav>
  <div v-if="message||busy" role="status" class="online-message">{{busy?'正在读取，请稍候…':message}}</div>
  <div v-if="mode==='整卷下载'&&archiveFor(selected)" class="online-actions">
    <small>若站点验证或网络受限，可在原站获取后导入。</small>
    <button class="online-link" @click="run(async()=>{await openExternal(archiveFor(selected)!.url)})">原站获取<ArrowUpRight/></button>
    <button @click="emit('import')"><Import/>导入刚下载的漫画</button>
  </div>
  <PlatformDirectory v-if="mode==='官方阅读'" comic :region="officialRegion" :language="officialLanguage" @added="showAddedPlatform"/>
  <template v-else-if="mode==='已启用来源'">
    <div class="discover-heading"><h2>已启用来源</h2><button @click="emit('manage')">管理来源</button></div>
    <button v-for="s in enabled" :key="s.id" class="source-row" @click="browse(s.id)">
      <strong>{{s.name}}</strong><small>{{s.note||s.host}}</small><span class="fill"></span><span>在此来源搜索漫画</span><ChevronRight/>
    </button>
    <p v-if="!active.length&&!busy&&!message" class="blank">尚未启用来源。请前往管理来源启用或导入漫画规则。</p>
    <p v-else-if="active.length&&!enabled.length" class="blank">没有符合条件的已启用来源。<button @click="ui=term=region=language=''">清空筛选条件</button></p>
  </template>
  <template v-else>
    <div v-if="pending.length||Object.keys(errors).length" class="load-status" role="status">
      <small v-if="pending.length">正在读取 {{pending.length}} 个来源…</small>
      <div v-for="(err,id) in errors" :key="id"><small class="online-warning">{{source(id)?.name}} · {{err}}</small>
        <button class="online-link" :disabled="!!pending.length" :title="'仅重试 '+(source(id)?.name||'该来源')" @click="find(false,folder,id)">重试</button></div>
    </div>
    <div v-if="folder" class="online-actions"><button @click="prior"><ArrowLeft/>返回</button>{{folderTitle}}</div>
    <section v-if="shown.length||searching" class="discovery-block">
      <div class="discover-heading"><h2>{{searching?(selected?source(selected)?.name:'搜索结果'):(mode==='全部'?'直读精选':'光猫直读')}}</h2>
        <button v-if="searching" @click="tab('全部')">返回发现</button>
        <button v-else @click="emit('updates')">查看追更</button></div>
      <div v-if="highlights.more.length" class="online-actions more-sources">
        <button v-for="[id,count] in highlights.more" :key="id" @click="browse(id)">
          {{source(id)?.name}} · 全部 {{count}} 部<ChevronRight/>
        </button>
      </div>
      <div class="discover-grid comic-results">
        <article v-for="r in highlights.preview" :key="r.source+' '+r.url">
          <button class="mini-cover" :aria-label="previewOnly(r)?'预览《'+r.title+'》':'查看 '+r.title" @click="run(()=>previewOnly(r)?look(r):open(r))" :disabled="busy">
            <img v-if="r.cover" :key="r.cover" :src="r.cover" loading="lazy" alt="" @error="($event.target as HTMLImageElement).hidden=true"/>
            <FolderOpen v-if="r.mode==='folder'"/><BookOpen v-else/>
          </button>
          <div class="result-text">
            <h3 :title="r.title">{{r.title}}</h3>
            <small class="access-kind">{{r.mode==='folder'?'目录':r.mode==='file'?'整卷 · 下载前核对授权':source(r.source)?.allow_download?'光猫直读 · 支持离线':'光猫直读 · 仅在线'}}</small>
            <small :title="r.author">{{r.source_name}} · {{r.language||'自定义'}}{{r.size?' · '+size(r.size):''}}</small>
            <small v-if="r.author&&r.author!==r.source_name&&!r.latest" :title="r.author">{{r.author}}</small>
            <small v-if="r.latest" :title="r.latest">最新 · {{r.latest}}</small>
            <div class="online-actions">
              <button class="online-link" :disabled="busy" @click="run(()=>open(r))">{{state(r)}}</button>
              <button class="online-link" v-if="!['file','folder'].includes(r.mode)" :disabled="busy" @click="run(()=>look(r))">预览</button>
            </div>
          </div>
        </article>
      </div>
      <p class="blank" v-if="!shown.length&&!pending.length&&!Object.keys(errors).length">当前条件下没有可显示的作品。可调整筛选条件或启用更多来源。</p>
    </section>
    <section v-if="!searching&&offered.length&&(mode==='光猫直读'||mode==='全部'&&!shown.length)" class="discovery-block">
      <div class="discover-heading"><h2>光猫直读</h2><button class="online-link" @click="emit('manage')">管理来源</button></div>
      <div class="discover-grid">
        <article v-for="s in (mode==='全部'?offered.slice(0,3):offered)" :key="s.id">
          <span class="mini-cover"><BookOpen/></span>
          <div class="result-text"><strong>{{s.title||s.name}}</strong><small>{{s.name}} · {{s.language}}</small>
            <small>{{s.allow_download?'启用后可离线保存':'启用后可在线阅读'}}</small>
            <button class="online-link" :disabled="busy" @click="enable(s.id)">启用并查看</button></div>
        </article>
      </div>
    </section>
    <section v-if="catalog&&sites.length" class="discovery-block">
      <div class="discover-heading"><h2>{{sites.every(s=>!s.language?.includes('中文'))?'官方漫画平台':'中文漫画平台'}}</h2><button class="online-link" @click="tab('官方阅读')">查看全部</button></div>
      <div class="site-cards">
        <button v-for="p in sites.slice(0,4)" :key="p.id" @click="run(()=>openPlatform(p))">
          <b :data-stamp="p.id" aria-hidden="true">{{Array.from(p.name)[0]}}</b><span><strong :title="p.name">{{p.name}}</strong><small :title="p.group">官网阅读 · {{p.group}}</small></span><ChevronRight/>
        </button>
      </div>
    </section>
    <section v-if="(catalog&&packs.length)||(mode==='整卷下载'&&!selected)" class="discovery-block">
      <div class="discover-heading"><h2>整卷下载</h2>
        <button v-if="catalog" class="online-link" @click="tab('整卷下载')">查看全部</button>
        <button v-else @click="emit('import')"><Import/>导入刚下载的漫画</button></div>
      <p v-if="!catalog"><small>选卷前需启用相应来源。需要登录或购买的作品，请在原站获取后导入。</small></p>
      <div v-for="a in (catalog?packs.slice(0,2):packs)" :key="a.title" class="pack">
        <BookOpen/><div class="pack-name"><strong>{{a.title}}</strong><small>{{a.by}}</small></div>
        <small>{{a.language}} · {{a.type}}</small>
        <button v-if="!catalog||!a.source" class="online-link" @click="run(async()=>{await openExternal(a.url)})">原站<ArrowUpRight/></button>
        <button v-if="a.source" :disabled="busy" @click="enable(a.source,true)">{{source(a.source)?.enabled?'选卷':'启用并选卷'}}</button>
      </div>
      <p v-if="!packs.length" class="blank">暂无匹配的整卷资源。</p>
    </section>
    <p v-if="!busy&&!message&&!Object.keys(errors).length&&!searching&&!shown.length&&!pending.length&&!offered.length&&(mode==='光猫直读'||catalog&&!packs.length&&!sites.length)" class="blank">未找到符合条件的直读来源。<button class="online-link" @click="emit('manage')">导入漫画源</button></p>
  </template>
  <dialog ref="previewDialog" class="ui new-work" aria-label="漫画预览">
    <div class="sheet" v-if="preview&&entry">
      <header class="sheet-top"><h2>{{entry.title}}</h2><button class="icon" aria-label="关闭预览" @click="previewDialog?.close()"><X/></button></header>
      <div class="sheet-body"><p>{{preview.chapters}} 话 · {{preview.first}} · {{preview.pages}} 页</p>
        <img v-if="preview.cover&&!failedPreview" class="first-page" :src="preview.cover" alt="首话预览" @error="failedPreview=true">
        <p v-else class="preview-missing" role="status">首话预览图暂时无法显示。可以关闭后重新预览。</p>
      </div>
      <footer class="sheet-actions"><button @click="previewDialog?.close()">关闭</button>
        <button class="primary" @click="previewDialog?.close();run(()=>open(entry!))">{{state(entry)}}</button></footer>
    </div>
  </dialog>
  <dialog ref="volumeDialog" class="ui new-work" :aria-label="details?'确认整卷下载':'核对来源与下载许可'">
    <div class="sheet" v-if="entry&&!details">
      <header class="sheet-top"><h2>核对来源与下载许可</h2></header>
      <div class="sheet-body"><h3>{{entry.title}}</h3><p>{{entry.source_name}} · {{source(entry.source)?.host}}</p>
        <p v-if="source(entry.source)?.allow_download===false">仅在原站允许下载时，为此来源开启离线功能。接下来会核对文件格式和大小，确认下载后才保存文件。</p>
        <p v-if="message" class="online-warning" role="alert">{{message}}</p>
      </div>
      <footer class="sheet-actions"><button @click="volumeDialog?.close()" :disabled="busy">取消</button>
        <button class="primary" @click="run(inspectFile)" :disabled="busy">{{busy?'正在核对…':source(entry.source)?.allow_download===false?'已确认此来源允许下载':'重新核对文件'}}</button></footer>
    </div>
    <div class="sheet" v-else-if="entry&&details">
      <header class="sheet-top"><h2>确认整卷下载</h2><button class="icon" aria-label="取消下载" :disabled="busy" @click="volumeDialog?.close()"><X/></button></header>
      <div class="sheet-body"><h3>{{entry.title}}</h3><p>{{entry.source_name}} · {{details.format}} · {{size(details.size)}}</p>
        <p>下载后会校验文件并显示章节和页数，确认后再加入书架。仅下载已获许可的作品。</p>
        <p v-if="message" class="online-warning" role="alert">{{message}}</p>
      </div>
      <footer class="sheet-actions"><button @click="volumeDialog?.close()" :disabled="busy">取消</button>
        <button class="primary" @click="run(queue)" :disabled="busy">{{busy?'正在提交…':'确认下载'}}</button></footer>
    </div>
  </dialog>
</section>
</template>
<style scoped>
.ui.discover{padding:26px clamp(26px,4.25vw,80px) 48px}
.discover .online-head{margin-bottom:18px}
.discover-search{max-width:990px}
.discover-search input{font-size:16px;min-height:42px}
.discover-search button.primary{min-height:42px}
.discover .online-head button{font-size:13px}
.discover .comic-results{gap:30px 26px}
.comic-results .result-text h3{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere;font:600 19px/1.45 var(--ink-serif);margin:0}
.discover .comic-results .mini-cover{width:88px;height:126px;border-radius:3px;box-shadow:2px 4px 8px #1b272513}
.discover .comic-results .access-kind{color:var(--ui-accent)}
.discover .load-status small.online-warning{color:var(--danger)}
.discover .source-row small{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.discover .source-row span:not(.fill){flex:none}
.discover .source-row strong{flex-shrink:0;max-width:32%}
.discover-search,.discover-heading,.site-cards button,.pack,.source-row,.load-status>div{display:flex;align-items:center;gap:12px}
.discover-search{margin-bottom:22px}
.discover-search input,.fill,.pack-name,.site-cards button span{min-width:0;flex:1}
.discover-search input{width:0}
.discover-search .primary{min-width:90px}
.discovery-history{margin:-8px 0 15px}
.discovery-history button{max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.discover .online-filter{padding-bottom:14px;margin-bottom:0}
.discover>.online-filter>button[aria-pressed=true]{background:var(--ui-accent);color:var(--ui-on-accent)}
.discover .platform-list{padding:24px 0;overflow:visible;scrollbar-gutter:auto}
.discover .load-status{padding-top:10px}
.discover .load-status small{overflow-wrap:anywhere}
.discovery-block{padding:22px 0 30px}
.more-sources{margin-bottom:18px}
.more-sources svg{width:15px;height:15px}
.discovery-block+.discovery-block{border-top:1px solid var(--ui-line)}
.discover-heading{justify-content:space-between;margin-bottom:15px}
.discover-heading h2{font:600 20px/1.45 var(--ink-serif);margin:0;overflow-wrap:anywhere}
.discover-grid,.site-cards{display:grid;gap:22px 18px;grid-template-columns:repeat(3,minmax(0,1fr))}
.discover-grid article{display:flex;gap:14px;align-items:stretch;min-width:0}
.discover .mini-cover{width:63px;height:90px;flex:none;display:grid;place-items:center;background:var(--ui-surface);border:1px solid var(--ui-line);border-radius:5px;overflow:hidden;padding:0;color:var(--ui-muted)}
.mini-cover img{width:100%;height:100%;object-fit:cover}
.mini-cover img:not([hidden])+svg,.mini-cover img[hidden]{display:none}
.preview-missing{color:var(--ui-muted);font-size:14px;line-height:1.75;padding:14px 16px;background:var(--ui-surface);border-left:2px solid var(--ui-line)}
.discover .mini-cover svg{width:25px;height:25px}
.result-text{display:flex;flex-direction:column;gap:4px;min-width:0;flex:1}
.discover strong,.result-text small,.site-cards small{display:block;font-size:14px;line-height:1.55;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.discover small{font-size:13px;line-height:1.6;color:var(--ui-muted)}
.result-text .online-actions,.result-text>button{margin-top:auto;align-self:flex-start;gap:14px}
.site-cards{grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}
.site-cards button{padding:11px 14px;min-width:0;text-align:left;justify-content:flex-start;background:var(--online-card);gap:10px}
.site-cards b{display:grid;place-items:center;flex:none;width:33px;height:33px;border-radius:6px}
.pack,.discover .source-row{border:0;border-top:1px solid var(--ui-line);border-radius:0;padding:10px 0;gap:16px;width:100%;text-align:left}
.pack>svg{width:20px;height:20px}
.pack:last-child{border-bottom:1px solid var(--ui-line)}
.first-page{max-height:52vh;max-width:100%;object-fit:contain}
@container (max-width:980px){
  .site-cards,.discover-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .discover .comic-results{gap:18px 16px}
  .discover .comic-results .mini-cover{width:76px;height:110px}
  .comic-results .result-text h3{font-size:17px}
  .discover .online-filter{gap:4px}
  .discover .online-filter>button{padding-inline:8px}
}
@media (max-height:680px){
  .ui.discover{padding-block:14px}
  .discover .online-head,.discover-search{margin-bottom:12px}
  .discovery-block{padding:14px 0 18px}
  .discover-heading{margin-bottom:10px}
}
@container (max-width:580px){
  .site-cards,.discover-grid{grid-template-columns:1fr}
  .pack,.discover-search{flex-wrap:wrap;gap:8px}
  .pack-name{flex-basis:75%}
  .discover-search input{min-width:140px}
}
</style>
