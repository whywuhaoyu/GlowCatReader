<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {Search,X,Command,PanelsTopLeft,Library,BookOpen,Image,Layers,Database,Lock,Compass,Feather,Info,ChevronLeft} from 'lucide-vue-next'
import type {Book} from '../book_types'
import {center,familyName,groups,type CenterEntry} from '../source_center'
import StudyChoices from './StudyChoices.vue'
import {study,extendStudy,studyFor,rooms,themeNames,arrangements,woodNames} from '../study'
import {appearance,changeAppearance} from '../appearance'
import {flushPreferences,preferenceWarning} from '../preferences_sync'
import CoverPreferences from './CoverPreferences.vue'
import ReadingDefaults from './ReadingDefaults.vue'
import ContentPreferences from './ContentPreferences.vue'

import {buildVersion,releaseHistory} from '../releases'
import ReleaseHistory from './ReleaseHistory.vue'
import type {Comic} from '../comic_pages'
import {editionNames,editionPrints,bindingLabel} from '../edition_art'
import {defaultChoices} from '../cover_design'
import {privacy,privacyChoices,quietReading} from '../privacy'
import AppSelect from './AppSelect.vue'
import {api} from '../api'
import {defaultReaderSettings} from '../book_types'
import {comicReaderPreferences} from '../comic_pages'
import {readerThemes} from '../reader_themes'

const pages=[
  {id:'appearance',icon:PanelsTopLeft,name:'软件外观'},
  {id:'study',icon:Library,name:'书房与书架'},
  {id:'covers',icon:Layers,name:'封面与装帧'},
  {id:'reading',icon:BookOpen,name:'小说阅读'},
  {id:'comic',icon:Image,name:'漫画阅读'},
  {id:'content',icon:Compass,name:'来源与网络'},
  {id:'privacy',icon:Lock,name:'隐私与记录'},
  {id:'data',icon:Database,name:'数据与备份'},
  {id:'models',icon:Feather,name:'阅读与写作助手'},
  {id:'about',icon:Info,name:'关于光猫阅读'}
] as const
export type SettingsTab=typeof pages[number]['id']
const props=defineProps<{section:SettingsTab;busy:boolean;generation:string;books:Book[];comics:Comic[];incomplete:boolean;initialFamily?:Family;localTarget?:boolean}>()
const emit=defineEmits<{
  back:[];change:[section:SettingsTab];sources:[entry:CenterEntry];busy:[value:boolean];trash:[family:'novel'|'comic']
}>()
const theme=defineModel<string>('theme',{required:true})
const canvas=ref<HTMLElement>(),query=ref(''),status=ref('')
const papers={light:'纸白',paper:'柔和暖纸',dark:'暗墨深色'}
const themes={...papers,system:'跟随系统'}
type Family='novel'|'comic'
const side=ref<Family>(props.initialFamily||study.value.last)
const studyChoices=ref<InstanceType<typeof StudyChoices>>()
const readingDefaults=ref<InstanceType<typeof ReadingDefaults>>()
const release=ref(buildVersion),releaseFilter=ref('')
const findInput=ref<HTMLInputElement>(),activeMatch=ref(0)
const textDefaults=ref<Record<string,any>>({}),comicDefaults=ref<Record<string,any>>({})
const modeNames:Record<string,string>={auto:'智能',strip:'纵向连续',single:'单页',spread:'双页',horizontal:'横向连续'}
const onOff=(on?:boolean)=>on?'已开启':'已关闭'
function requestExit(next:()=>void){
  if(studyChoices.value)studyChoices.value.requestExit(next)
  else if(readingDefaults.value)readingDefaults.value.requestExit(next)
  else next()
}
function switchFamily(family:Family){
  if(side.value!==family)requestExit(()=>{side.value=family})
}
const sizes=[{n:.94,label:'小'},{n:1,label:'标准'},{n:1.08,label:'较大'},{n:1.16,label:'大'}]
const styleOptions=[
  {key:'density',label:'文字密度',help:'设置书架、来源和列表的留白。',values:[['normal','舒展'],['compact','紧凑']]},
  {key:'navigation',label:'导航栏',help:'根据窗口宽度收放文字，或始终只显示图标。',values:[['auto','随窗口调整'],['icons','仅图标']]},
  {key:'texture',label:'封面纹理显示',help:'选择合成书封的书脊和纸面效果，保留原图。',values:[['print','显示纸纹'],['flat','平面']]},
  {key:'motion',label:'界面动效',help:'控制窗口内的过渡与动画。',values:[['system','跟随系统'],['reduce','减少动效']]}
] as const
const term=computed(()=>query.value.trim().toLowerCase().replace(/\s/g,''))
type Hit={id:SettingsTab;label:string;value:string;target:string;terms:string;version?:string}
const matches=computed(()=>{
  const entries:Hit[]=[]
  function add(id:SettingsTab,label:string,value:string,target:string,terms='',version?:string){
    if(!value&&(id==='reading'||id==='comic'))value=(id==='reading'?textDefaults:comicDefaults).value.loadState
    entries.push({id,label,value,target,terms,version})
  }
  const current=studyFor(side.value)
  const book=textDefaults.value,comic=comicDefaults.value
  add('appearance','窗口外观',study.value.extend?'跟随书房':themes[theme.value as keyof typeof themes],'[aria-label="窗口外观"]','主题 纸白 柔和暖纸 暗墨深色 浅色 跟随系统')
  add('appearance','界面字号',sizes.find(s=>s.n===appearance.value.size)?.label||'标准','[aria-label="界面字号"] [aria-pressed=true]','文字大小')
  for(const item of styleOptions)add('appearance',item.label,item.values.find(([key])=>appearance.value[item.key]===key)?.[1]||'',
    '[aria-label="'+item.label+'"] [aria-pressed=true]',item.values.map(v=>v[1]).join(' '))
  const setting=(key:string,label:string,value:string,terms='')=>add('study',label,value,'[data-study="'+key+'"]',terms)
  setting('room','当前书房',rooms[current.room],rooms.join(' '))
  setting('style','书房布局',({A:'底部题录',B:'右侧题录',C:'主书展台'})[current.style],'海岸人文书房 经典私人藏书馆 现代独立艺术书店')
  setting('layout','书架陈列',arrangements[current.layout],Object.values(arrangements).join(' '))
  setting('palette','书房配色',themeNames[current.palette??current.room],themeNames.join(' '))
  setting('name','书房名称',current.name||rooms[current.room],'改名')
  setting('shared','小说和漫画共用搭配',onOff(!!study.value.shared),'共享')
  setting('extend','全局跟随书房配色',onOff(study.value.extend),'管理页')
  setting('remember','记住上次视图',onOff(current.remember))
  setting('decorate','书房装饰',onOff(current.decorate))
  setting('trace','进度书签',onOff(current.trace))
  setting('wood','层板材质',woodNames[current.wood],Object.values(woodNames).join(' '))
  setting('light','环境亮度',current.light+'%','光线')
  setting('warmth','环境光',current.warmth===0?'自然':current.warmth>0?'暖调':'冷调','色温')
  setting('lean','书籍倾斜',current.lean+'%')
  setting('fronts','混排正封比例',current.fronts<0?'随书房':current.fronts+'%')
  setting('edge','层板收边',({plain:'原样',thin:'薄边',brass:'黄铜细线'})[current.edge])
  setting('plaque','显示收藏铭牌',onOff(current.plaque))
  const summary=(family:Family)=>{
    const list=defaultChoices(family)
    return list.length===0?'自动搭配':list.length===1?bindingLabel(list[0]):'混搭 '+list.length+' 款'
  }
  const applied='小说 '+summary('novel')+' · 漫画 '+summary('comic')
  editionNames.slice(1).forEach((name,i)=>add('covers',name,applied,'[data-cover-edition="'+(i+1)+'"]',
    editionPrints[i+1].join(' ')+(i===0?' 默认封面 工坊 自动搭配 混搭 经典系列':'')))
  const measure=(key:string,unit:string)=>book[key]!=null?book[key]+' '+unit:''
  add('reading','阅读主题',readerThemes.find(t=>t.id===book.theme)?.label||'','[data-pref="paper"]','纸色')
  add('reading','默认字体',book.font==='default'?'宋体':book.font?'已自选':'','[aria-label="默认字体"]','字形')
  add('reading','翻页方式',book.mode?book.mode==='page'?'逐页翻阅':'上下滚动':'','[data-pref="turn"]','滚动 翻页')
  add('reading','默认字号',measure('fontSize','px'),'[aria-label="默认字号"]')
  add('reading','默认行距',measure('lineHeight','倍'),'[aria-label="默认行距"]','行间距')
  add('reading','默认段距',measure('paragraphSpacing','行'),'[aria-label="默认段距"]')
  add('reading','版心宽度',measure('width','px'),'[aria-label="版心宽度"]','版芯')
  add('reading','首行缩进两字',book.indent==null?'':onOff(book.indent),'[data-pref="indent"]')
  add('comic','画面布局',modeNames[comic.mode]||'','[data-pref="mode"]','单页 双页 横向连续 纵向连续 条漫 智能 自动适配')
  add('comic','阅读方向',comic.rtl==null?'':comic.rtl?'从右到左':'从左到右','[data-pref="rtl"]','从右到左 从左到右')
  add('comic','缩放',comic.mode==='auto'&&comic.autoFit?'随画面切换':({contain:'适应窗口',width:'适应宽度',height:'适应高度',actual:'原始尺寸'} as Record<string,string>)[comic.fit]||'','[data-pref="fit"]','适宽 适高 原始尺寸 适应高度 适应宽度 适应窗口 完整显示 随画面切换')
  add('content','仅本地阅读',onOff(privacy.value.localOnly),'[aria-label="仅本地阅读"]','联网 手机传书')
  for(const family of ['novel','comic'] as const){
    const id=center.value.defaults[family]
    const value=id?(groups.value.some(g=>g.id===id)?'已指定组合':'组合已移除'):'全部已启用来源'
    add('content',familyName[family]+'来源组合',value,'[data-pref="scope-'+family+'"]','默认搜索范围 书源')
    add('content','每 6 小时检查'+familyName[family]+'追更',privacy.value.localOnly?'仅本地阅读期间暂停':'',
      '[data-pref="schedule-'+family+'"]','定时检查 自动更新')
  }
  add('content','管理我的组合','','[data-pref="manage-groups"]','创建第一个组合')
  add('content','来源中心','','.content-prefs button.primary','管理来源')
  add('privacy','本次无痕阅读',onOff(quietReading.value),'[aria-label="本次无痕阅读"]','无痕搜索')
  const show='[aria-label="显示成人向来源"]'
  add('privacy','显示成人向来源',onOff(privacy.value.showAdult),show,'分级 私密书架')
  const hidden='已隐藏成人向来源'
  for(const [key,name] of privacyChoices){
    add('privacy',name,privacy.value.showAdult?onOff(privacy.value[key]):hidden,
      privacy.value.showAdult?'[data-pref="visibility-'+key+'"]':show,'成人向内容的显示范围')
  }
  add('privacy','相关封面',privacy.value.showAdult?({hide:'隐藏',blur:'模糊',show:'正常显示'})[privacy.value.covers]:hidden,
    privacy.value.showAdult?'[data-pref="restricted-covers"]':show,'封面遮挡 模糊封面 隐藏封面')
  add('privacy','保存发现搜索历史',onOff(privacy.value.saveHistory),'[aria-label="保存发现搜索历史"]')
  add('privacy','临时隐藏私密内容','Ctrl + Shift + H','[data-pref="shield"]','遮挡 隐私屏')
  add('data','当前书库','',window.__TAURI__?'[data-pref="open-library"]':'[data-pref="library-location"]','数据目录 位置 存储 书库管理')
  add('data','图书回收站','','[data-pref="trash-novel"]','小说回收站')
  add('data','漫画回收站','','[data-pref="trash-comic"]')
  add('data','创建备份','','[data-pref="backup"]','当前书库与备份')
  add('data','同时备份引用漫画的原文件','','[data-pref="linked-originals"]','附件 原件')
  add('data','历史备份与恢复','','[aria-label="刷新备份"]','找回 刷新备份')
  add('data','从文件恢复','',window.__TAURI__?'[data-pref="restore"]':'[aria-label="备份或分拣包路径"]','恢复备份')
  add('data','导入分拣包','',window.__TAURI__?'[data-pref="migration"]':'[aria-label="备份或分拣包路径"]','迁移')
  add('models','模型来源','','[aria-label="模型来源"] [aria-pressed=true]','助手配置 模型配置 AI 模型服务')
  add('models','本机模型','','[data-pref="local-model"]','本地模型 Ollama')
  add('models','在线模型','','[data-pref="external-model"]','外部模型')
  for(const [key,label] of [['endpoint','接口地址'],['model','模型名称'],['credential','访问密钥']]){
    // 本机模式下先聚焦在线模型入口，搜索本身不会切换服务或修改配置。
    add('models',label,'在线模型','[data-pref="'+key+'"],[data-pref="external-model"][aria-pressed=false]')
  }
  add('models','高级设置','','[data-pref="model-consent"]','发送与授权 删除密钥')
  add('models','刷新状态','','[aria-label="刷新状态"]')
  add('models','助手连接','','[data-pref="connection"]','连接助手 启用已保存配置 断开助手')
  add('about','版本号',buildVersion,'[data-pref="version"]','当前版本 复制版本信息')
  add('about','更新记录',releaseHistory.length+' 个版本','[data-pref="history"]','更新日志 版本历史')
  for(const row of releaseHistory)add('about','v'+row.version,row.date||'日期未记录','[data-version="'+row.version+'"]','',row.version)
  add('about','常用快捷键','','.preference-shortcuts','帮助 阅读尺 盲读 F6 F8 主导航 Ctrl K Home Esc')
  add('about','第三方声明','','[data-pref="license"]','许可')
  return entries.filter(hit=>(pathOf(hit.id)+hit.label+hit.terms).toLowerCase().replace(/\s/g,'').includes(term.value))
})
function pathOf(id:SettingsTab){return pages.find(page=>page.id===id)?.name||''}
watch(query,()=>{
  activeMatch.value=0
  if(term.value&&pending)cancelJump()
})
let refresh=0
function readValues(){
  const id=++refresh
  // 两种阅读设置独立读取，漫画慢载或失败时不阻塞小说的当前值。
  function load(target:typeof textDefaults,url:string,parse:(data:any)=>Record<string,any>){
    target.value={loadState:'正在读取…'}
    void api(url).then(data=>{
      if(id===refresh)target.value=parse(data)
    }).catch(()=>{
      if(id===refresh)target.value={loadState:'未能读取当前值'}
    })
  }
  load(textDefaults,'/books/settings',data=>({...defaultReaderSettings,...data.global_settings}))
  load(comicDefaults,'/comics/settings',data=>comicReaderPreferences(data.reader||{}))
}
watch(()=>!!term.value,open=>{if(open)void readValues()})
const shortcuts=[
  ['切换主导航与内容，或小说正文与工具栏','F6 / Shift F6'],
  ['搜索藏书、正文和笔记','Ctrl K'],['最近、书架、漫画、写作、发现','Ctrl 1 – 5'],
  ['在书架找书或在设置中查找功能','Ctrl F'],['在多架陈列中翻架','Page Up / Down'],
  ['在主书或盲读里换书','← / →'],['回到最近一本','Home'],['开关阅读尺','F8'],
  ['固定阅读尺或跟随鼠标','Shift F8'],['上下移动阅读尺','Alt ↑ / ↓'],
  ['临时隐藏私密内容','Ctrl Shift H'],['返回上一页','Alt ←'],['退出弹窗或清除当前搜索','Esc']
]
let observer:MutationObserver|undefined,timer=0,flash=0
let pending='',marked:HTMLElement|undefined
// 从传书等页面打开时，导航解锁不会触发右侧内容区的 DOM 变动。
watch(()=>props.busy,busy=>{if(!busy&&pending)void locate()},{flush:'post'})
const historyReturn=ref<{top:number;target:string}>()
function cancelJump(){
  observer?.disconnect();clearTimeout(timer);clearTimeout(flash)
  marked?.removeAttribute('data-found')
  pending=''
}
onBeforeUnmount(cancelJump)
async function locate(){
  await nextTick()
  const body=canvas.value
  if(!body||!pending||props.busy)return
  observer?.disconnect()
  clearTimeout(timer)
  const attempt=()=>{
    let target=body.querySelector<HTMLElement>(pending)
    if(!target)return false
    const details=target.closest('details')
    if(details)details.open=true
    if(!target.getClientRects().length)return false
    // 备份列表和追更计划异步读取，等控件启用后再交付焦点。
    // 仅当偏好本身禁止操作时，才保留在说明行上。
    if(props.busy)return false
    if(target.matches(':disabled')){
      const conditional=target.matches('[data-pref^="visibility-"]')||
        (privacy.value.localOnly&&target.matches('[data-pref^="schedule-"]'))
      const row=conditional&&target.closest<HTMLElement>('label,.pref-row')
      if(!row)return false
      target=row
    }
    cancelJump()
    if(!target.matches('button,input,select,summary,[tabindex]'))target.tabIndex=-1
    target.focus({preventScroll:true})
    target.scrollIntoView({block:'center',inline:'nearest'})
    marked=target
    target.dataset.found='true'
    flash=window.setTimeout(()=>target.removeAttribute('data-found'),2400)
    return true
  }
  if(attempt())return
  observer=new MutationObserver(attempt)
  observer.observe(body,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled']})
  timer=window.setTimeout(()=>{cancelJump();status.value='该项暂不可用，请核对当前分区。'},4000)
}
function switchPage(id:SettingsTab,hit?:Hit){
  if(props.busy)return
  cancelJump()
  pending=hit?.target||''
  if(hit?.version){release.value=hit.version;releaseFilter.value=''}
  query.value=''
  if(id===props.section){canvas.value?.scrollTo(0,0);void locate()}
  else emit('change',id)
}
function focusSettingsSearch(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||!event.ctrlKey||event.altKey||
    event.shiftKey||event.metaKey||event.key.toLowerCase()!=='f'||!findInput.value?.getClientRects().length||
    document.querySelector('dialog[open],[aria-modal="true"],:popover-open'))return
  event.preventDefault()
  findInput.value.focus()
  findInput.value.select()
}
onMounted(()=>window.addEventListener('keydown',focusSettingsSearch))
onBeforeUnmount(()=>window.removeEventListener('keydown',focusSettingsSearch))
function searchKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||!term.value)return
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();query.value='';return}
  const total=matches.value.length
  if(!total)return
  if(event.key==='Enter'){
    event.preventDefault()
    const hit=matches.value[activeMatch.value]
    if(hit)switchPage(hit.id,hit)
  }else if(event.key==='ArrowDown'||event.key==='ArrowUp'){
    event.preventDefault()
    activeMatch.value=(activeMatch.value+(event.key==='ArrowDown'?1:-1)+total)%total
    void nextTick(()=>document.getElementById('pref-result-'+activeMatch.value)?.scrollIntoView({block:'nearest'}))
  }
}
function visit(id:SettingsTab){
  historyReturn.value={top:canvas.value?.scrollTop||0,target:id}
  switchPage(id)
}
function consumeBack(){
  if(term.value){query.value='';findInput.value?.focus();return true}
  if(historyReturn.value&&props.section!=='about'){switchPage('about');return true}
  return false
}
defineExpose({requestExit,consumeBack})
const returnButton=ref<HTMLButtonElement>()
onMounted(()=>{
  if(props.localTarget&&props.section==='content'){
    pending='[aria-label="仅本地阅读"]'
    void locate()
    return
  }
  // 只在首次进来时补上随主导航消失的焦点，不打断已经开始的查找。
  const enter=()=>{
    // 再次进入时组件已缓存，WebView 可能尚未把焦点从隐藏的导航移走。
    const active=document.activeElement
    if(active===document.body||active?.closest('.folio-masthead'))returnButton.value?.focus({preventScroll:true})
  }
  if(props.busy)watch(()=>props.busy,enter,{once:true,flush:'post'})
  else enter()
})
let saveId=0
async function saveStyle(patch?:Partial<typeof appearance.value>){
  const id=++saveId
  status.value='正在保存'
  try{
    if(patch)changeAppearance(patch)
    await nextTick()
    await flushPreferences()
    if(id===saveId)status.value='已保存'
  }catch{if(id===saveId)status.value='尚未同步'}
}
watch(()=>props.section,id=>{
  ++saveId
  status.value=''
  const prior=historyReturn.value
  if(id==='about'&&prior&&!pending){
    historyReturn.value=undefined
    canvas.value?.scrollTo(0,prior.top)
    canvas.value?.querySelector<HTMLElement>('[data-go="'+prior.target+'"]')?.focus({preventScroll:true})
  }else{
    if(id==='about')historyReturn.value=undefined
    canvas.value?.scrollTo(0,0)
    void locate()
  }
},{flush:'post'})
const windowTheme=computed({
  get:()=>study.value.extend?'study':theme.value,
  set:(value:string)=>{
    if(value!=='study')theme.value=value
    extendStudy(value==='study')
    void saveStyle()
  }
})
</script>

<template>
  <main class="ui panel preferences">
    <aside class="pref-index">
      <button ref="returnButton" class="pref-return" :disabled="busy" @click="emit('back')"><ChevronLeft/>{{historyReturn?'返回更新记录':'返回'}}</button>
      <div class="field-search" role="search">
        <Search/><input ref="findInput" type="search" v-model="query" :aria-activedescendant="term&&matches.length?'pref-result-'+activeMatch:undefined" aria-controls="pref-index-list" placeholder="搜索设置" aria-label="查找设置" aria-keyshortcuts="Control+f" title="搜索设置（Ctrl + F）"
          @keydown="searchKey">
        <kbd v-if="!query" aria-hidden="true">Ctrl F</kbd>
        <button v-if="query" class="compact" aria-label="清空搜索" @click="query='';findInput?.focus()"><X/></button>
      </div>
      <nav v-if="term" id="pref-index-list" aria-label="设置搜索结果">
        <button v-for="(item,i) in matches" :key="item.id+item.label" :id="'pref-result-'+i" class="pref-match"
          :class="{pointed:i===activeMatch}" :disabled="busy" @click="switchPage(item.id,item)">
          <small>{{pathOf(item.id)}}</small><strong>{{item.label}}</strong><small v-if="item.value">{{item.value}}</small>
        </button>
        <p v-if="!matches.length" role="status">没有匹配的设置，请换个关键词。</p>
      </nav>
      <nav v-else id="pref-index-list" aria-label="设置分区">
        <button v-for="item in pages" :key="item.id" :disabled="busy" :aria-current="section===item.id?'page':undefined" @click="switchPage(item.id)">
          <component :is="item.icon"/>{{item.name}}
        </button>

      </nav>
    </aside>
    <div ref="canvas" class="preference-scroll">
      <div class="preference-content">
        <header class="pref-heading">
          <h1>{{pages.find(p=>p.id===section)?.name}}</h1>
          <small role="status" :class="{problem:!!preferenceWarning}">{{preferenceWarning?'尚未同步':status}}</small>
          <div v-if="section==='study'" class="choice-switch" role="group" aria-label="书房类型">
            <button v-for="f in (['novel','comic'] as const)" :key="f" :aria-pressed="side===f" @click="switchFamily(f)">{{f==='comic'?'漫画':'小说'}}</button>
          </div>
        </header>
        <template v-if="section==='study'">
          <section class="pref-study">
            <StudyChoices ref="studyChoices" :key="side" :family="side" settings @choose="saveStyle()"/>
          </section>
        </template>
        <template v-else-if="section==='appearance'">
          <section class="window-theme">
            <header class="pref-row">
              <div><h2>窗口外观</h2><p>调整导航和页面配色。正文纸色在「小说阅读」中单独设置。</p></div>
              <AppSelect v-model="windowTheme" label="窗口外观" :options="[{value:'study',label:'跟随书房'},...Object.entries(themes).map(([value,label])=>({value,label}))]"/>
            </header>
            <div class="theme-choice" role="radiogroup" aria-label="预览窗口颜色">
              <label v-for="(label,key) in papers" :key="key">
                <input type="radio" name="window-theme" v-model="windowTheme" :value="key">
                <span :class="['theme-frame',key]" aria-hidden="true">
                  <strong>最近阅读</strong>
                  <span class="theme-item"><i></i><span>雾港来信<small>第七章 · 75%</small></span></span>
                  <span class="theme-resume">继续阅读</span>
                </span>
                <span class="theme-label">{{label}}</span>
              </label>
            </div>
          </section>
          <section class="appearance-choices">
            <div class="pref-row">
              <div><h3>界面字号</h3><p>调整导航、列表和按钮的文字大小。</p></div>
              <div class="choice-switch" role="group" aria-label="界面字号">
                <button v-for="s in sizes" :key="s.n" :aria-pressed="appearance.size===s.n" @click="saveStyle({size:s.n})">{{s.label}}</button>
              </div>
            </div>
            <div v-for="item in styleOptions" class="pref-row" :key="item.key">
              <div><h3>{{item.label}}</h3><p>{{item.help}}</p></div>
              <div class="choice-switch" role="group" :aria-label="item.label">
                <button v-for="[id,label] in item.values" :key="id" :aria-pressed="appearance[item.key]===id" @click="saveStyle({[item.key]:id})">{{label}}</button>
              </div>
            </div>
          </section>
        </template>
        <template v-else-if="section==='covers'">
          <slot name="cover-status"/>
          <CoverPreferences :initial-family="side" :books="books" :busy="busy" :comics="comics" :incomplete="incomplete" @busy="emit('busy',$event)"/>
        </template>
        <ReadingDefaults ref="readingDefaults" v-else-if="section==='reading'||section==='comic'" :key="section" :comic-only="section==='comic'" :generation="generation" @status="status=$event" @busy="emit('busy',$event)"/>
        <ContentPreferences v-else-if="section==='content'||section==='privacy'" :key="section" :privacy-only="section==='privacy'" :generation="generation" @sources="emit('sources',$event)" @status="status=$event" @busy="emit('busy',$event)"/>
        <template v-else-if="section==='data'">
          <header class="pref-row">
            <div><h2>书库管理</h2><p>书库包含原文、进度与笔记，备份请保存在可信位置。</p></div>
            <div class="pref-actions">
              <button :disabled="busy" data-pref="trash-novel" @click="emit('trash','novel')">图书回收站</button>
              <button :disabled="busy" data-pref="trash-comic" @click="emit('trash','comic')">漫画回收站</button>
            </div>
          </header>
          <slot name="data"/>
        </template>
        <template v-else-if="section==='models'">
          <header class="pref-row"><div><h2>模型配置</h2><p>发送前请核对使用范围。外部服务会接收你选择提交的内容。</p></div></header>
          <slot name="models"/>
        </template>
        <template v-else>
          <ReleaseHistory v-model:version="release" v-model:filter="releaseFilter" @visit="visit"/>
          <article class="help">
            <h3>从哪里开始</h3>
            <p>把图书和漫画拖入书架，或用「手机传书」从同一局域网的手机导入。漫画图片文件夹和漫画 PDF 可在「漫画」中导入。在线找书前，先在来源中心选择可信的来源，启用后再去发现。</p>
            <p>在来源中心建立组合，在发现里临时多选。组合只决定本次查询范围，单书追更在书籍详情里管理。完整规则兼容范围见随附说明。</p>
          </article>
          <section class="preference-shortcuts">
            <h3><Command/>常用快捷键</h3>
            <div v-for="[label,key] in shortcuts" :key="key">{{label}}<kbd>{{key}}</kbd></div>
          </section>
          <article class="help">
            <h3>常用操作</h3>
            <p>在「书架」或「漫画」顶部点「书房」可立即换房间。点「详细设置」试调搭配，选「应用搭配」保存或「取消试调」还原。点「视图」可切回平面书架。</p>
            <p>在实体书架上用方向键选书，空格抽出，回车开读。进入整理后，空格改为勾选或取消勾选。想给缺图的书统一换装，到「封面与装帧」先预览影响范围，再应用。</p>
            <p>在「最近」点主书下方的箭头预览其他书，点「回到最近」或在主书区按 Home 回到上次读的书。点「盲读一页」先读本地 TXT 或 EPUB 的开篇，揭晓书名后再决定要不要打开。</p>
            <p>从书桌、详情或笔记中心回看摘录时保留上次进度。想从眼前这段接着读，点「从此处续读」。无痕阅读时不会记录新位置。</p>
            <p>读小说时打开「阅读尺」，用鼠标指向当前行。点图钉可以固定高度，滚动时让文字从尺下经过。退出本书后自动收起。</p>
            <h3>数据与隐私</h3><p>书库与记录保存在本机。无痕阅读只影响新打开的作品，临时隐藏不会加密原文件。备份和恢复请到「数据与备份」。</p>
            <h3 data-pref="license">第三方声明</h3>
            <p>本应用使用 Vue、Tauri、PDF.js、PDFium 等开源组件。版权和许可见程序目录中的第三方声明。书籍和漫画版权归权利人所有，阅读与离线保存遵循原站许可。</p>
          </article>
        </template>
      </div>
    </div>
  </main>
</template>

<style scoped>
.ink-window .ui.preferences{
  display:grid;grid-template-columns:clamp(190px,21.1vw,304px) minmax(0,1fr);grid-template-rows:minmax(0,1fr);
  gap:0;--pref-w:1056px;padding:0;overflow:hidden
}
.preference-content{
  box-sizing:border-box;width:100%;max-width:calc(var(--pref-w) + var(--folio-gutter)*2);margin:0 auto;
  padding-inline:var(--folio-gutter)
}
.pref-heading,.pref-heading>div:first-child,.pref-actions,.preferences :deep(.pref-row){display:flex;align-items:center;gap:16px}
.pref-heading,.preferences :deep(.pref-row){justify-content:space-between}
.pref-heading{padding:2px 0 1px;margin:0}
.pref-index{display:flex;min-height:0;overflow:auto;flex-direction:column;gap:14px;background:color-mix(in srgb,var(--nav-bg) 68%,var(--ui-page));
  border-right:1px solid var(--ui-line);padding:clamp(12px,2.32vh,26px) clamp(12px,1.8vw,25px)}
.pref-index nav{display:flex;flex-direction:column;align-items:stretch;gap:3px}
.ink-window .preferences .pref-index nav button,.ink-window .preferences .pref-index .pref-return{
  display:flex;justify-content:flex-start;align-items:center;gap:12px;border:0;border-radius:3px;color:var(--ui-ink);
  font:400 var(--desk-size)/1.5 var(--font-ui);padding:8px 9px;
  min-height:clamp(39px,5.6vh,55px);background:none;text-align:left;white-space:normal;flex:none}
.ink-window .preferences .pref-index nav button:hover,.ink-window .preferences .pref-index .pref-return:hover{background:var(--ui-hover)}
.ink-window .preferences .pref-index nav button[aria-current]{font-weight:600;color:var(--ui-accent);background:var(--chosen);box-shadow:inset 0 -2px color-mix(in srgb,var(--ui-accent) 55%,transparent)}
.ink-window .preferences .pref-index button svg{width:19px;height:19px;stroke-width:1.55}
.ink-window .preferences .pref-index .pref-return{padding-left:0;gap:5px;font-size:var(--desk-size)}
.ink-window .preferences .pref-index .field-search{display:flex;align-items:center;width:100%;max-width:none;min-width:0;
  color:var(--ui-muted);padding:0 8px;gap:6px;line-height:1.5;min-height:37px;background:var(--ui-control);border:1px solid var(--ui-line)}
.pref-index .field-search kbd{white-space:nowrap;font:inherit;font-size:var(--desk-small);color:var(--ui-muted)}
.ink-window .preferences .pref-index .field-search input{padding:4px 0;min-width:0;width:100%;border:0;background:none}
.ink-window .preferences .pref-index .field-search:focus-within{outline:2px solid var(--ui-accent)}
.ink-window .preferences .pref-index .field-search button{padding:1px 3px;min-width:21px}
.ink-window .preferences .pref-heading h1{font:600 var(--desk-title)/1.4 var(--ink-serif);letter-spacing:.03em}
@media(max-width:900px){
 .ink-window .preferences .pref-index nav button{font-size:var(--desk-size);padding-inline:4px;gap:8px}
 .ink-window .preferences .preference-content{padding-inline:22px}
}
@media(max-width:630px){
 .ink-window .ui.preferences{grid-template-rows:auto minmax(0,1fr);grid-template-columns:minmax(0,1fr)}
 .pref-index{display:grid;grid-template-columns:auto minmax(0,1fr);padding:10px;gap:2px 12px}
 .pref-index nav{grid-column:1/-1;flex-direction:row;overflow-x:auto}
 .ink-window .preferences .pref-index nav button{white-space:nowrap}
}
.pref-heading small{font-size:13px;color:var(--ui-accent)}
.pref-heading .problem,.preferences :deep(.pref-error){color:var(--danger)}
.preference-scroll{min-height:0;flex:1;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable both-edges}
.preference-content{
  display:flex;flex-direction:column;gap:var(--page-gap);padding-block:clamp(19px,3vh,32px) 54px;
  padding-inline:var(--folio-gutter)
}
.preference-content>*{flex:none;min-width:0}
.preferences :deep(.pref-row h2),.preferences :deep(.content-prefs h2),.preferences :deep(.reading-defaults h2){font:600 var(--desk-subtitle)/1.45 var(--ink-serif)}
.preferences :deep(.pref-row h3),.preferences h3{font:600 var(--desk-book)/1.5 var(--font-ui)}
.preferences :deep(.pref-row p),.preferences :deep(.content-prefs p),.help p{
  font-size:var(--desk-size,14px);line-height:1.75;margin:5px 0 0;color:var(--ui-muted);text-wrap:pretty
}
.pref-row select{width:auto;min-width:106px}
.pref-actions{flex-wrap:wrap;gap:8px}
.preferences :deep(.pref-twins){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 30px}
.pref-heading .field-search{background:color-mix(in srgb,var(--ui-ink) 3%,var(--ui-page));border-color:transparent;border-radius:4px}
.pref-heading .field-search:focus-within{border-color:var(--ui-focus)}
.preferences .pref-study{display:grid;gap:20px;margin:0}
.pref-study :deep(.study-mini){max-height:112px;width:100%;align-self:center}
.window-theme{display:grid;gap:18px}
.window-theme select{min-width:120px}
.preferences .appearance-choices>.pref-row{padding:15px 0;border-top:1px solid var(--ui-line)}
.preferences .appearance-choices>.pref-row:last-child{padding-bottom:0}
.preferences .appearance-choices :is(h3,p){margin:0}
.preferences :deep(.choice-switch){display:flex;align-items:stretch;flex-wrap:wrap;gap:4px;padding:2px;background:var(--ui-surface);border-radius:var(--radius-control)}
.preferences :deep(.choice-switch button){min-height:32px;padding:4px 12px;font-size:var(--desk-size);white-space:nowrap;background:transparent;color:var(--ui-muted);border:1px solid transparent;border-radius:4px}
.preferences :deep(.choice-switch button:enabled:hover){color:var(--ui-accent);background:var(--ui-hover)}
.preferences :deep(.choice-switch button[aria-pressed=true]){color:var(--ui-accent);background:var(--ui-control);border-color:var(--ui-accent)}
.preferences :deep(.choice-switch button:focus-visible){outline:2px solid var(--ui-focus);outline-offset:1px}
@media(max-width:1000px){.preferences :deep(.choice-switch button){padding-inline:8px}}
.preferences :deep(.cover-preferences),.preference-shortcuts,.help{border-top:1px solid var(--ui-line);padding-top:22px}
.help h3:not(:first-child){margin-top:23px}
.help p+p{margin-top:10px}
.preference-shortcuts{display:grid;gap:14px}
.preference-shortcuts h3,.preference-shortcuts div{display:flex;align-items:center;gap:10px}
.preference-shortcuts div{justify-content:space-between;color:var(--ui-muted)}
.preference-shortcuts kbd{border:1px solid var(--ui-line);border-radius:4px;padding:2px 7px;white-space:nowrap;background:var(--ui-control);font:500 12px/1.5 var(--font-ui)}
.theme-choice{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(12px,1.55vw,20px)}
.preferences .theme-choice label{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:10px 8px;position:relative;min-width:0;cursor:pointer}
.theme-frame{
  grid-column:1/-1;grid-row:1;display:flex;flex-direction:column;justify-content:space-between;gap:8px;
  padding:clamp(10px,1.3vw,18px);min-height:clamp(140px,18vh,172px);min-width:0;
  border-radius:5px;border:1px solid #7773;transition:border-color var(--folio-tap);
  font:400 14px/1.55 var(--font-ui);container-type:inline-size
}
.theme-frame strong{font:600 16px/1.35 var(--ink-serif)}
.theme-item{display:flex;gap:10px;align-items:center}
.theme-item i{width:30px;height:42px;border-radius:1px 3px 3px 1px;background:color-mix(in srgb,currentColor 18%,transparent);border-left:3px solid color-mix(in srgb,currentColor 40%,transparent)}
.theme-item span{display:grid;gap:2px}
.theme-resume{padding:3px 9px;align-self:flex-start;font-size:12px;background:color-mix(in srgb,currentColor 9%,transparent);border-radius:3px}
@container (max-width:118px){.theme-item i{display:none}}
.preferences .theme-frame small{color:inherit;font:400 12px/1.5 var(--font-ui);white-space:nowrap}
.theme-frame.light{color:#222d29;background:#faf9f5}
.theme-frame.paper{color:#332f25;background:#f1ece0}
.theme-frame.dark{color:#e2e7e2;background:#232b28}
.theme-choice label:hover .theme-frame{border-color:var(--ui-muted)}
.theme-choice input:checked~.theme-frame{border-color:var(--ui-accent);box-shadow:0 0 0 1px var(--ui-accent)}
.theme-choice input:focus-visible~.theme-frame{outline:2px solid var(--ui-focus);outline-offset:4px}
.preferences .theme-choice label input[type=radio]{width:16px;height:16px;margin:0;padding:0;accent-color:var(--ui-accent);cursor:pointer}
.theme-label{font-size:var(--desk-size)}
.theme-choice input:checked~.theme-label{color:var(--ui-accent);font-weight:600}
@media(max-width:920px){.preferences .top-tabs{gap:4px 17px}}
@media(max-width:740px){
  .preferences :deep(.pref-row){align-items:start;flex-wrap:wrap}
  .pref-heading h1{font-size:21px}
  .preferences .top-tabs{gap:4px 12px}
  .preferences :deep(.pref-twins){gap:15px}
  .theme-frame{padding:12px;height:176px}
}
@media(max-width:580px){
  .preferences :deep(.pref-twins){grid-template-columns:1fr}
  .theme-choice{gap:8px}
  .theme-label{font-size:13px}
  .theme-frame{height:154px;padding:8px;font-size:13px}
  .pref-heading{flex-wrap:wrap}
}
.ink-window .preferences .pref-index nav .pref-match{display:grid;gap:2px;align-content:center;justify-content:stretch;overflow-wrap:anywhere;padding:8px 12px}
.pref-match small{color:var(--ui-muted);font:400 calc(13px * var(--font-scale))/1.4 var(--font-ui)}
.ink-window .preferences .pref-index nav .pointed{background:var(--chosen);box-shadow:inset 3px 0 var(--ui-accent)}
.preferences :deep([data-found]){outline:2px solid var(--ui-focus);outline-offset:3px;scroll-margin:12px}
.pref-heading{min-height:40px;flex-wrap:wrap}
.pref-heading small{margin-left:auto}
.pref-actions{flex-wrap:wrap;gap:8px}
.pref-actions button{white-space:nowrap}
.pref-index{overscroll-behavior:contain;scrollbar-gutter:stable}
@media(max-width:1000px){
  .preferences :deep(.pref-row){flex-wrap:wrap;gap:12px}
  .ink-window .preferences .preference-content{padding-inline:16px}
}
</style>
