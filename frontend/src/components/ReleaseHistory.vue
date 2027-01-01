<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {ArrowUp,ArrowUpRight,BookOpen,Check,ChevronDown,Compass,Copy,Feather,Layers,Library,NotebookText,PanelsTopLeft,Search,X} from 'lucide-vue-next'
import {buildVersion,currentRelease,findReleases} from '../releases'
import logo from '../../../desktop/loading/icon.svg?inline'
import lighthouse from '../settings-lighthouse.jpg'

const version=defineModel<string>('version',{required:true})
const filter=defineModel<string>('filter',{required:true})
const emit=defineEmits<{visit:[page:'study'|'covers'|'privacy'|'data']}>()
const search=ref<HTMLInputElement>(),archive=ref(false),copyNote=ref('')
const byKind=ref(false)
const query=computed(()=>filter.value.trim().toLowerCase())
const results=computed(()=>findReleases(query.value))
const term=computed(()=>results.value.term)
function includes(text:string){return text.toLowerCase().includes(term.value)}
// 保留原始主题，另提供按变更性质阅读的入口。迁移提示优先于一般改进。
function kind(line:string){
  if(/迁移|升级前|旧资料|恢复前|换机/.test(line))return '迁移与提醒'
  if(/修复|解决|修正|故障|错误|异常|失败|丢失|错位/.test(line))return '修复'
  return /新增|新加入|支持|增加|首次/.test(line)?'新增':'改进'
}
const visible=computed(()=>results.value.rows)
const active=computed(()=>visible.value.find(row=>row.version===version.value)||visible.value[0])
const byText=computed(()=>!!term.value&&!!active.value&&!includes('v'+active.value.version)&&!includes(active.value.date))
const groups=computed(()=>{
  const topics=(active.value?.sections??[]).map(section=>({
    title:section.title,lines:byText.value&&!includes(section.title)?section.lines.filter(includes):section.lines
  })).filter(group=>group.lines.length)
  if(!byKind.value)return topics
  const lines=topics.flatMap(s=>s.lines)
  return ['新增','改进','修复','迁移与提醒'].map(title=>({title,lines:lines.filter(line=>kind(line)===title)}))
    .filter(group=>group.lines.length)
})
const count=computed(()=>groups.value.reduce((n,g)=>n+g.lines.length,0))
const guide=computed(()=>active.value?.guide&&(!byText.value||includes(active.value.guide))?active.value.guide:'')
// 从本组原文中摘取可验证的检索词，不给旧版补写它当时没有的功能。
const keywords=['续读','回看','读书笔记','双书对照','阅读尺','盲读','手动摆放','实体书架','套书','书房搭配','智能书架',
  '版心宽度','更新记录','搜索词','方向键','默认装帧','书名','字号','版心缩览','双页顺序','搜索范围','追更','搜索记录',
  '文件大小','在线接口','密钥','封面工坊','书脊','混搭','装帧','快捷键','键盘','高对比度','设置','动效','助手','手稿','保存冲突',
  '来源组合','离线下载','手机传书','导入','恢复备份','隐私','备份']
const hints=computed(()=>groups.value.map(group=>{
  const body=group.lines.join(' ')
  const words=keywords.filter(word=>!group.title.includes(word)&&body.includes(word))
  return words.filter(word=>!words.some(other=>other!==word&&other.includes(word))).slice(0,3).join('  ·  ')
}))
const destinations=[
  {id:'covers',label:'去看看装帧',test:/装帧|封面工坊/},
  {id:'study',label:'去看看书房',test:/书房|陈列/},
  {id:'privacy',label:'隐私与记录',test:/隐私|无痕/},
  {id:'data',label:'数据与备份',test:/备份|迁移/}
] as const
const links=computed(()=>{
  const text=groups.value.flatMap(g=>g.lines).join(' ')
  return destinations.filter(link=>link.test.test(text))
})
const shownVersions=computed(()=>{
  const rows=visible.value
  if(archive.value||rows.length<=4)return rows
  // 从全局搜索跳到历次发布时，选中的旧版本也要常驻在目录中。
  return rows.slice(0,3).concat(active.value&&!rows.slice(0,3).includes(active.value)?active.value:rows[3])
})
const limits=ref<number[]>([])
const allOpen=computed(()=>groups.value.every((g,i)=>limits.value[i]>=g.lines.length))
watch([()=>active.value?.version,query,byKind],()=>{
  archive.value=false
  limits.value=groups.value.map(g=>byText.value||groups.value.length===1||g.title==='迁移与提醒'?Math.min(4,g.lines.length):0)
},{immediate:true})
function toggleAll(){
  const open=!allOpen.value
  limits.value=groups.value.map(g=>open?g.lines.length:0)
  if(!open)backToIndex()
}
function backToIndex(){
  search.value?.focus({preventScroll:true})
  search.value?.closest('section')?.scrollIntoView({block:'start'})
}
function clearSearch(){
  filter.value=''
  search.value?.focus({preventScroll:true})
}
function cancelSearch(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||event.key!=='Escape'||!filter.value)return
  event.stopPropagation()
  event.preventDefault()
  clearSearch()
}
function more(event:MouseEvent,index:number){
  const topic=(event.currentTarget as HTMLElement).closest('section')
  const n=limits.value[index]
  limits.value[index]+=4
  void nextTick(()=>{
    const line=topic?.querySelectorAll('li')[n]
    if(!line)return
    line.focus({preventScroll:true})
    line.scrollIntoView({block:'nearest'})
  })
}
function icon(title:string){
  if(title==='阅读与写作助手')return Feather
  if(title.startsWith('阅读')||title==='新增')return BookOpen
  if(title.startsWith('书房'))return Library
  if(title.startsWith('封面'))return Layers
  if(title.startsWith('界面')||title==='改进')return PanelsTopLeft
  if(title.startsWith('写作')||title==='修复')return Feather
  if(title.startsWith('来源')||title==='迁移与提醒')return Compass
  return NotebookText
}
function pieces(text:string){
  if(!byText.value||!includes(text))return [text]
  const parts:string[]=[]
  const value=text.toLowerCase(),n=term.value.length
  let last=0,pos=value.indexOf(term.value)
  while(pos>=0){
    parts.push(text.slice(last,pos),text.slice(pos,pos+n))
    last=pos+n
    pos=value.indexOf(term.value,last)
  }
  return [...parts,text.slice(last)]
}
function selectVersion(value:string){
  version.value=value
  archive.value=false
}
function navigate(event:KeyboardEvent,index:number){
  const rows=visible.value
  const next=({ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:rows.length-1} as Record<string,number>)[event.key]
  if(next===undefined||event.altKey||event.ctrlKey||event.metaKey||event.isComposing||event.keyCode===229)return
  event.preventDefault()
  const row=rows[next]
  if(!row)return
  const nav=(event.currentTarget as HTMLElement).closest('nav')
  selectVersion(row.version)
  nextTick(()=>nav?.querySelector<HTMLButtonElement>('[aria-current]')?.focus())
}
let noticeTimer=0
onBeforeUnmount(()=>clearTimeout(noticeTimer))
async function copy(){
  clearTimeout(noticeTimer)
  try{
    await navigator.clipboard.writeText('光猫阅读 GlowCat Reader v'+buildVersion+(currentRelease?.date?' · '+currentRelease.date:''))
    copyNote.value='版本信息已复制'
    noticeTimer=window.setTimeout(()=>copyNote.value='',2600)
  }catch{copyNote.value='未能复制，请选中上方版本信息手动复制。'}
}
function current(){
  filter.value=''
  selectVersion(buildVersion)
  void nextTick(backToIndex)
}
</script>
<template>
  <section class="release-info" aria-label="软件版本">
    <div class="version">
      <div class="wordmark">
        <img :src="logo" alt="">
        <div><h1>光猫阅读</h1><small lang="en">GlowCat Reader</small></div>
      </div>
      <p>当前版本 <strong>v{{buildVersion}}</strong><time v-if="currentRelease?.date" :datetime="currentRelease.date">{{currentRelease.date}}</time></p>
      <div class="version-tools">
        <button data-pref="version" @click="copy"><Check v-if="copyNote==='版本信息已复制'"/><Copy v-else/>复制版本信息</button>
        <button class="link" @click="current">查看当前版更新<ChevronDown/></button>
      </div>
      <small role="status">{{copyNote}}</small>
    </div>
    <img class="imprint" :src="lighthouse" alt="">
  </section>
  <section class="release-history" aria-label="离线更新记录">
    <header class="history-head">
      <h2>更新记录</h2>
      <div class="field-search"><Search/>
        <input ref="search" type="search" aria-label="查找版本号或关键词" data-pref="history" placeholder="搜索版本或内容，如 0.2.7 装帧" v-model="filter"
          @keydown="cancelSearch">
        <button v-if="filter" class="compact" aria-label="清空版本搜索" @click="clearSearch"><X/></button>
      </div>
    </header>
    <p v-if="!active" class="empty-history" role="status">没有找到匹配的更新。<button class="link" @click="clearSearch">查看全部版本</button></p>
    <div v-else class="release-body">
      <nav aria-label="版本目录" :class="{archive}">
        <button v-for="row in shownVersions" :key="row.version" :data-version="row.version"
          :aria-current="active.version===row.version?'true':undefined" @click="selectVersion(row.version)"
          @keydown="navigate($event,visible.indexOf(row))">
          <span>v{{row.version}}</span><small v-if="row.version===buildVersion">当前</small><time v-else-if="row.date" :datetime="row.date">{{row.date.slice(5).replace('-','.')}}</time>
        </button>
        <button v-if="visible.length>4" class="archive-toggle" :aria-expanded="archive" @click="archive=!archive">
          {{archive?'收起目录':'更多版本'}}<ChevronDown/>
        </button>
      </nav>
      <article :key="active.version">
        <header class="issue">
          <div class="choice-switch" role="group" aria-label="更新分组">
            <button :aria-pressed="!byKind" @click="byKind=false">按主题</button>
            <button :aria-pressed="byKind" @click="byKind=true">按类型</button>
          </div>
          <span role="status">
            <template v-if="active.version!==buildVersion"><time :datetime="active.date||undefined">{{active.date||'日期未记录'}}</time><span class="issue-gap"> · </span></template>
            {{count?(byText?'匹配 '+count+' 条':count+' 条更新'):'使用说明'}}
          </span>
          <button v-if="count" class="link expand-all" @click="toggleAll">{{allOpen?'全部收起':'全部展开'}}</button>
          <button v-if="limits.some(Boolean)" class="link jump-index" @click="backToIndex"><ArrowUp/>返回目录</button>
        </header>
        <p v-if="guide" class="guide">
          <template v-for="(part,k) in pieces(guide)" :key="k"><mark v-if="k%2">{{part}}</mark><template v-else>{{part}}</template></template>
        </p>
        <section v-for="(group,i) in groups" :key="i" class="release-topic">
          <h3><button class="topic-toggle" :aria-expanded="!!limits[i]" @click="limits[i]=limits[i]?0:4">
            <component :is="icon(group.title)" aria-hidden="true"/>
            <span>{{group.title}}</span>
            <span class="topic-hint" aria-hidden="true">{{!byKind&&!byText?hints[i]:''}}</span>
            <small>{{group.lines.length}} 条</small><ChevronDown aria-hidden="true"/>
          </button></h3>
          <ul v-if="limits[i]">
            <li v-for="(line,j) in group.lines.slice(0,limits[i])" :key="j" tabindex="-1">
              <template v-for="(part,k) in pieces(line)" :key="k"><mark v-if="k%2">{{part}}</mark><template v-else>{{part}}</template></template>
            </li>
          </ul>
          <button v-if="limits[i]&&limits[i]<group.lines.length" class="link more-lines" @click="more($event,i)">
            继续查看（还有 {{group.lines.length-limits[i]}} 条）<ChevronDown/>
          </button>
        </section>
        <footer v-if="links.length" class="actions">
          <button v-for="link in links" :key="link.id" class="link" :data-go="link.id" @click="emit('visit',link.id)">{{link.label}}<ArrowUpRight aria-hidden="true"/></button>
        </footer>
      </article>
    </div>
  </section>
</template>
<style scoped>
.release-info,.release-history{container-type:inline-size;user-select:text}
.release-info,.wordmark,.version-tools,.history-head,.issue,.actions,.release-body nav{display:flex;align-items:center}
.release-info{position:relative;justify-content:space-between;gap:12px;padding-bottom:var(--page-gap);border-bottom:1px solid var(--ui-line)}
.wordmark{gap:16px}
.wordmark img{width:52px;height:52px}
.version{position:relative;padding-block:4px;min-width:0;flex:auto}
.release-info .wordmark h1{font:600 calc(29px * var(--font-scale))/1.35 var(--ink-serif);letter-spacing:.035em;margin:0}
.version small,.version p,.release-history .issue span{font:400 var(--desk-size)/1.55 var(--font-ui);color:var(--ui-muted)}
.wordmark small{letter-spacing:.06em}
.version p{display:flex;align-items:center;flex-wrap:wrap;margin:12px 0;gap:6px;font-variant-numeric:tabular-nums}
.version strong{color:var(--ui-ink);font-weight:600}
.version time{border-left:1px solid var(--ui-line);padding-left:16px;margin-left:10px;line-height:1.15}
.version-tools{gap:4px 14px;flex-wrap:wrap}
.version .version-tools button{min-height:36px;font-size:var(--desk-small)}
.version small[role=status]:not(:empty){position:absolute;top:100%;left:0;color:var(--ui-accent);font-size:var(--desk-small)}
.imprint{display:block;width:40%;max-width:344px;height:clamp(150px,17cqw,176px);object-fit:contain;object-position:100% 50%;pointer-events:none;mix-blend-mode:multiply;mask-image:linear-gradient(90deg,transparent,#000 12%,#000 88%,transparent),linear-gradient(0deg,transparent,#000 12%,#000 86%,transparent);mask-composite:intersect}
:root[data-theme=dark]:not([data-study]) .imprint,:root[data-study="1"] .imprint,:root[data-study="3"] .imprint{
  mix-blend-mode:screen;filter:invert(1) hue-rotate(180deg) contrast(1.12);opacity:.86
}
.history-head{justify-content:space-between;gap:8px 16px;flex-wrap:wrap}
.history-head h2{font:600 calc(22px * var(--font-scale))/1.45 var(--ink-serif);letter-spacing:.025em}
.release-history .field-search{flex:0 1 21em;display:flex;align-items:center;border:1px solid var(--ui-line);border-radius:5px;
  padding:0 10px;min-height:36px;min-width:0;gap:8px;color:var(--ui-muted);background:var(--ui-control)}
.release-history .field-search input{border:0;background:none;min-width:0;flex:1;padding:4px 0;box-shadow:none;font-size:var(--desk-size)}
.field-search:focus-within{outline:2px solid var(--ui-focus)}
.release-history .field-search button{min-width:26px;min-height:26px;padding:2px}
.release-body nav{flex-wrap:wrap;gap:8px;border-bottom:1px solid var(--ui-line);padding-block:14px}
.release-body nav button,.release-history .topic-toggle{
  background:transparent;border:0;border-radius:0;color:var(--ui-ink);padding:0;min-width:0;font:400 var(--desk-size)/1.55 var(--font-ui)
}
.release-body nav button{
  min-height:36px;gap:8px;white-space:nowrap;color:var(--ui-muted);font-variant-numeric:tabular-nums;
  border:1px solid var(--ui-line);border-radius:var(--radius-control);background:var(--ui-control);padding:4px 14px
}
.release-body nav button:enabled:hover{color:var(--ui-accent);background:var(--ui-hover);border-color:var(--ui-accent)}
.release-body nav button[aria-current],.release-body nav button[aria-current]:hover{
  font-weight:600;color:var(--ui-on-accent);background:var(--ui-accent);border-color:var(--ui-accent)
}
.release-body nav time,.release-body nav small{font-size:var(--desk-small);font-weight:400}
.release-body nav small{color:inherit}
.release-history{scroll-margin-top:var(--pref-space)}
.release-body nav .archive-toggle{margin-left:auto;gap:4px}
.release-body nav.archive{display:grid;grid-template-columns:repeat(auto-fit,minmax(8.2em,1fr));gap:4px 8px;padding-block:8px}
.release-body nav.archive button{margin:0;min-height:36px}
.release-body button[aria-expanded=true]>svg:last-child{transform:rotate(180deg)}
.issue{
  position:sticky;top:0;z-index:2;flex-wrap:wrap;gap:4px 14px;padding:12px 0;
  background:var(--ui-page);border-bottom:1px solid var(--ui-line)
}
.issue .jump-index svg{width:15px;height:15px}
.release-body .issue .jump-index{margin-left:0}
.release-history .topic-toggle,.release-history li,.release-history .more-lines{scroll-margin-top:76px}
.issue .choice-switch button{font-size:var(--desk-size);min-height:30px}
.issue .link{margin-left:auto}
.release-body .link{padding-inline:0;gap:4px;font-size:var(--desk-small)}
.release-topic+.release-topic{border-top:1px solid var(--ui-line)}
.release-topic h3{margin:0}
.release-history .topic-toggle{
  display:grid;grid-template-columns:1.5em minmax(0,10.5em) minmax(0,1fr) auto auto;gap:14px;text-align:left;align-items:center;
  font-weight:600;font-size:calc(15px * var(--font-scale));width:100%;min-height:calc(32px + var(--pref-space));padding:9px 6px
}
.release-topic .topic-toggle svg:first-child{width:20px;height:20px;color:var(--ui-accent);stroke-width:1.65}
.topic-hint{color:var(--ui-muted);font:400 var(--desk-small)/1.6 var(--font-ui);margin-left:10px;word-spacing:.12em}
.topic-hint:not(:empty)::before{content:'';display:inline-block;width:24px;margin:0 12px 4px 0;border-top:1px solid var(--ui-line)}
.release-history .topic-toggle[aria-expanded=true] .topic-hint{visibility:hidden}
.topic-toggle small,.topic-toggle svg:last-child{font:400 var(--desk-small)/1.5 var(--font-ui);white-space:nowrap;color:var(--ui-muted)}
.release-history .topic-toggle:hover{color:var(--ui-accent);background:color-mix(in srgb,var(--ui-hover) 55%,transparent)}
.release-history .topic-toggle[aria-expanded=true]{color:var(--ui-accent)}
.release-topic ul{font-size:var(--desk-size);padding:0 18px 18px 3.8em;max-width:61em;margin:0;line-height:1.85;overflow-wrap:anywhere;text-wrap:pretty}
.release-topic li{padding-inline-start:5px}
.release-topic li:focus-visible{outline:2px solid var(--ui-focus);outline-offset:3px}
.release-topic ul{list-style:decimal-leading-zero}
.release-topic li::marker{font:500 var(--desk-small)/1.6 var(--font-ui);font-variant-numeric:tabular-nums}
.release-topic li::marker{color:var(--ui-accent)}
.release-topic li+li{margin-top:10px}
.release-history mark{background:var(--chosen);color:var(--ui-accent);font-weight:600;text-decoration:underline;text-underline-offset:.2em}
.release-topic .more-lines{margin:-5px 0 12px 3.5em}
.guide,.empty-history{margin:12px 0;color:var(--ui-muted);line-height:1.8}
.empty-history{padding:34px 0;text-align:center}
.actions{flex-wrap:wrap;gap:4px 24px;padding-top:12px;border-top:1px solid var(--ui-line)}
.actions:empty{display:none}
.actions button svg{width:14px;height:14px}
@container(max-width:47em){
  .release-history .topic-toggle{grid-template-columns:1.5em minmax(0,1fr) auto auto}
  .topic-hint{display:none}
  .release-body nav:not(.archive) button{padding-inline:9px}
  .issue{gap:5px 10px}
  .issue time{font-size:var(--desk-small);white-space:nowrap}
}
@container (max-width:675px){
  .release-body nav:not(.archive) button time{display:none}
  .release-body nav{column-gap:8px}
  .wordmark img{width:46px;height:46px}
  .imprint{width:33%;height:auto;object-fit:contain}
  .version p{margin:10px 0}
}
@container (max-width:490px){
  .imprint{display:none}
  .version small[role=status]:not(:empty){position:static;display:block}
  .release-body nav{gap:4px 12px}
  .release-body nav .archive-toggle{margin:0}
  .release-history .topic-toggle{gap:9px}
  .release-topic ul{padding-inline:2.1em .3em}
  .issue{padding-block:8px;gap:4px 8px}
}
@media(max-height:700px){
  .imprint{height:120px}
  .version{padding:0}
  .wordmark img{width:42px;height:42px}
  .version .wordmark h1{font-size:var(--desk-title)}
  .wordmark>div{display:flex;align-items:baseline;flex-wrap:wrap;gap:0 12px}
  .version p{margin:8px 0}
  .version small[role=status]:not(:empty){position:static;display:block}
  .issue,.release-body nav{padding-block:8px}
}
@media(forced-colors:active){
  .release-body nav button[aria-current]{outline:2px solid Highlight;outline-offset:-2px}
  .release-history mark{background:Highlight;color:HighlightText}
  .imprint{display:none}
}
</style>
