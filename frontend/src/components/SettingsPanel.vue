<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {Search,X,Command,CornerDownLeft,PanelLeftClose,PanelLeftOpen,Palette,Library,BookOpen,Image,Layers,Database,Shield,Compass,Feather,Info,ArrowLeft,ChevronDown,CircleCheck,BookMarked,Copyright,MousePointer2} from 'lucide-vue-next'
import type {Book} from '../book_types'
import {center,familyName,groups,type CenterEntry} from '../source_center'
import StudyChoices from './StudyChoices.vue'
import AppearancePreview from './AppearancePreview.vue'
import {study,extendStudy,studyFor,rooms,roomPalettes,themeNames,arrangements,woodNames,
  directions,studyStyles,studyEdges,studyLight,studyFronts} from '../study'
import {appearance,changeAppearance} from '../appearance'
import {flushPreferences,preferenceWarning} from '../preferences_sync'
import CoverPreferences from './CoverPreferences.vue'
import ReadingDefaults from './ReadingDefaults.vue'
import ContentPreferences from './ContentPreferences.vue'

import {buildVersion,findReleases,releaseHistory} from '../releases'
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
import {storedReaderSystemFont} from '../reader_fonts'

const sectionGroups:Partial<Record<SettingsTab,string>>={
  appearance:'视觉与空间',reading:'阅读体验',content:'网络与数据',models:'扩展与关于'
}
const pages=[
  {id:'appearance',icon:Palette,name:'软件外观'},
  {id:'study',icon:Library,name:'书房与书架'},
  {id:'covers',icon:Layers,name:'封面与装帧'},
  {id:'reading',icon:BookOpen,name:'小说阅读'},
  {id:'comic',icon:Image,name:'漫画阅读'},
  {id:'content',icon:Compass,name:'来源与网络'},
  {id:'privacy',icon:Shield,name:'隐私与记录'},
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
const collapsed=ref(false)
function showSearch(){
  collapsed.value=false
  void nextTick(()=>{findInput.value?.focus();findInput.value?.select()})
}
const papers={light:'纸白',paper:'柔和暖纸',dark:'暗墨深色'}
const themes={...papers,system:'跟随系统'}
const windowThemes={study:'跟随书房',...themes}
const roomPreview=computed(()=>{
  const room=studyFor(study.value.last)
  const [paper,rail,ink,,accent]=roomPalettes[room.palette??room.room]
  return {'--sample-paper':paper,'--sample-rail':rail,'--sample-ink':ink,'--sample-accent':accent}
})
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
  {key:'density',label:'文字密度',help:'改变书架、来源和列表的行间留白。',values:[['normal','舒展'],['compact','紧凑']]},
  {key:'navigation',label:'导航栏',help:'窗口变窄时可自动收起文字。',values:[['auto','随窗口调整'],['icons','仅图标']]},
  {key:'texture',label:'封面纹理显示',help:'只影响合成封面的书脊和纸面，原图不变。',values:[['print','显示纸纹'],['flat','平面']]},
  {key:'motion',label:'界面动效',help:'可跟随系统偏好，或减少界面过渡和动画。',values:[['system','跟随系统'],['reduce','减少动效']]}
] as const
const term=computed(()=>query.value.trim().toLowerCase().replace(/\s/g,''))
const compactNav=computed(()=>collapsed.value&&!term.value)
type Hit={id:SettingsTab;label:string;value:string;target:string;terms:string;version?:string;filter?:string}
const matches=computed(()=>{
  if(/\d+\.\d+\.\d+/.test(term.value)){
    const {version,term:keyword,rows}=findReleases(query.value)
    if(version&&keyword)return rows.map((row):Hit=>({
      id:'about',label:'v'+row.version+' 更新记录',value:keyword,target:'[data-pref="history"]',
      terms:'',version:row.version,filter:query.value.trim()
    }))
  }
  const entries:Hit[]=[]
  function add(id:SettingsTab,label:string,value:string,target:string,terms='',version?:string){
    if(!value&&(id==='reading'||id==='comic'))value=(id==='reading'?textDefaults:comicDefaults).value.loadState
    entries.push({id,label,value,target,terms,version})
  }
  const current=studyFor(side.value)
  const book=textDefaults.value,comic=comicDefaults.value
  add('appearance','窗口外观',study.value.extend?'跟随书房':themes[theme.value as keyof typeof themes],'[aria-label="窗口外观"]','主题 窗口主题 跟随书房 纸白 柔和暖纸 暗墨深色 浅色 跟随系统')
  add('appearance','界面字号',sizes.find(s=>s.n===appearance.value.size)?.label||'标准','[aria-label="界面字号"] [aria-pressed=true]','文字大小 界面大小 '+sizes.map(s=>s.label).join(' '))
  for(const item of styleOptions)add('appearance',item.label,item.values.find(([key])=>appearance.value[item.key]===key)?.[1]||'',
    '[aria-label="'+item.label+'"] [aria-pressed=true]',item.values.map(v=>v[1]).join(' '))
  const setting=(key:string,label:string,value:string,terms='')=>add('study',label,value,'[data-study="'+key+'"]',terms)
  const roomIndex=rooms.findIndex(name=>name.includes(term.value))
  add('study','当前书房',rooms[current.room],roomIndex<0?'[data-study="room"]':'[data-room-id="'+roomIndex+'"]',rooms.join(' '))
  const choice=(key:'style'|'edge'|'warmth'|'fronts',label:string,options:readonly {value:string|number;label:string}[],terms='')=>{
    setting(key,label,options.find(o=>o.value===current[key])?.label||'',terms+' '+options.map(o=>o.label).join(' '))
  }
  choice('style','书房布局',studyStyles)
  for(const opt of directions)add('study',opt.name,opt.detail,'[data-study-set="'+opt.style+'"]','整窗搭配 '+opt.detail)
  setting('layout','书架陈列',arrangements[current.layout],Object.values(arrangements).join(' '))
  const inkIndex=themeNames.findIndex(name=>name.includes(term.value))
  add('study','书房配色',study.value.extend?themeNames[current.palette??current.room]:'跟随软件外观',
    inkIndex<0?'[data-study="palette"]':'[data-ink-id="'+inkIndex+'"]','整窗配色 色板 '+themeNames.join(' '))
  setting('name','书房名称',current.name||rooms[current.room],'改名 个人书房名称 书房名字 重命名')
  setting('shared','小说和漫画共用搭配',onOff(!!study.value.shared),'共享')
  setting('extend','全局跟随书房配色',onOff(study.value.extend),'管理页')
  setting('remember','记住上次视图',onOff(current.remember))
  setting('decorate','书房装饰',onOff(current.decorate))
  setting('trace','进度书签',onOff(current.trace))
  setting('wood','层板材质',woodNames[current.wood],Object.values(woodNames).join(' '))
  setting('light','环境亮度',current.light+'%','光线')
  choice('warmth','环境光',studyLight,'色温')
  setting('lean','书籍倾斜',current.lean+'%')
  choice('fronts','混排正封比例',studyFronts)
  choice('edge','层板收边',studyEdges)
  setting('plaque','显示收藏铭牌',onOff(current.plaque))
  const summary=(family:Family)=>{
    const list=defaultChoices(family)
    return list.length===0?'自动搭配':list.length===1?bindingLabel(list[0]):'混搭 '+list.length+' 款'
  }
  const applied='小说 '+summary('novel')+' · 漫画 '+summary('comic')
  add('covers','默认装帧',applied,'[aria-label="搭配方式"] [aria-pressed=true]','默认封面 自动搭配 指定一款 混搭多款 搭配方式')
  add('covers','适用范围',applied,'.scope-explainer summary','本地缺图小说 缺图漫画 锁定 影响范围')
  editionNames.slice(1).forEach((name,i)=>add('covers',name,applied,'[data-cover-edition="'+(i+1)+'"]',
    editionPrints[i+1].join(' ')+(i===0?' 工坊 经典系列':'')))
  const measure=(key:string,unit:string)=>book[key]!=null?book[key]+' '+unit:''
  add('reading','阅读主题',readerThemes.find(t=>t.id===book.theme)?.label||'','[data-pref="paper"]','纸色 '+readerThemes.map(t=>t.label).join(' '))
  add('reading','默认字体',book.font==='auto'?'随本机默认':book.font==='default'?'宋体':storedReaderSystemFont(book.font)?.label||(book.font?'已导入字体':''),'[aria-label="默认字体"]','字形')
  add('reading','翻页方式',book.mode?book.mode==='page'?'逐页翻阅':'上下滚动':'','[data-pref="turn"]','上下滚动 逐页翻阅 翻页')
  add('reading','默认字号',measure('fontSize','px'),'[aria-label="默认字号"]','正文排版')
  add('reading','实时书页预览','','[aria-label="样张显示比例"] [aria-pressed=true]','字号实样 版心缩览')
  add('reading','恢复默认排版','','.text-settings .reset','重置小说排版')
  add('reading','默认行距',measure('lineHeight','倍'),'[aria-label="默认行距"]','行间距')
  add('reading','默认段距',measure('paragraphSpacing','行'),'[aria-label="默认段距"]')
  add('reading','版心宽度',measure('width','px'),'[aria-label="默认版心宽度"]','版芯')
  add('reading','首行缩进两字',book.indent==null?'':onOff(book.indent),'[data-pref="indent"]')
  add('comic','画面布局',modeNames[comic.mode]||'','[data-pref="mode"]','单页 双页 横向连续 纵向连续 条漫 智能 自动适配')
  add('comic','阅读方向',comic.rtl==null?'':comic.rtl?'从右到左':'从左到右','[data-pref="rtl"]','从右到左 从左到右')
  add('comic','缩放',comic.mode==='auto'&&comic.autoFit?'随画面切换':({contain:'适应窗口',width:'适应宽度',height:'适应高度',actual:'原始尺寸'} as Record<string,string>)[comic.fit]||'','[data-pref="fit"]','适宽 适高 原始尺寸 适应高度 适应宽度 适应窗口 完整显示 随画面切换')
  add('comic','恢复默认排版','','.text-settings .reset','重置漫画排版')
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
  add('privacy','临时隐藏私密内容','Ctrl + Shift + H','[data-pref="shield"]','隐私遮挡 隐私屏 立即隐藏 防窥')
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
  add('models','阅读助手的发送范围','','.purpose-choice button:first-child','使用范围 模型说明')
  add('models','写作助手的发送范围','','.purpose-choice button:last-child','使用范围 模型说明')
  add('models','高级设置','','[data-pref="model-consent"]','发送与授权 删除密钥')
  add('models','刷新状态','','[aria-label="刷新状态"]')
  add('models','助手连接','','[data-pref="connection"]','连接助手 启用已保存配置 断开助手')
  add('about','版本号',buildVersion,'[data-pref="version"]','当前版本 复制版本信息')
  add('about','更新记录',releaseHistory.length+' 个版本','[data-pref="history"]','更新日志 版本历史')
  for(const row of releaseHistory)add('about','v'+row.version,row.date||'日期未记录','[data-version="'+row.version+'"]','',row.version)
  add('about','从哪里开始','','[data-pref="intro"]','帮助 上手 手机传书 导入')
  add('about','常用操作','','[data-pref="how-to"]','帮助 主书 抽书 阅读尺')
  add('about','常用快捷键','','.preference-shortcuts summary','帮助 阅读尺 盲读 F6 F8 主导航 Ctrl K Home Esc')
  add('about','第三方声明','','[data-pref="license"]','许可')
  // 区名用于整组浏览。键入具体选项时优先给出该项，不让同名分区的第一条截走回车。
  const rank=(hit:Hit)=>{
    const label=hit.label.toLowerCase().replace(/\s/g,'')
    return label===term.value?0:label.includes(term.value)?1:hit.terms.toLowerCase().replace(/\s/g,'').includes(term.value)?2:3
  }
  const results=entries.filter(hit=>rank(hit)<3)
  if(!results.length||pages.some(p=>p.name===term.value))return entries.filter(hit=>pathOf(hit.id).includes(term.value))
  return results.sort((a,b)=>rank(a)-rank(b))
})
function pathOf(id:SettingsTab){return pages.find(page=>page.id===id)?.name||''}
watch(query,()=>{
  activeMatch.value=0
  if(term.value&&pending)cancelJump()
  if(term.value)requested=undefined
  if(!term.value)revealSection()
  else void nextTick(()=>document.getElementById('pref-result-0')?.scrollIntoView({block:'nearest'}))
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
  load(textDefaults,'/books/settings',data=>({...defaultReaderSettings,...data.global_settings,font:data.global_settings?.font||'auto'}))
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
let pending='',pendingOption='',marked:HTMLElement|undefined
// 从传书等页面打开时，导航解锁不会触发右侧内容区的 DOM 变动。
watch(()=>props.busy,busy=>{if(!busy&&pending)void locate()},{flush:'post'})
const historyReturn=ref<{top:number;target:string}>()
function cancelJump(){
  observer?.disconnect();clearTimeout(timer);clearTimeout(flash)
  marked?.removeAttribute('data-found')
  pending=pendingOption=''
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
    // 命中分段选择中的具体选项时，只把焦点送到该选项，不改变当前值。
    const group=target.closest('.choice-switch,.layout-strip')
    if(pendingOption&&group){
      const matched=Array.from(group.querySelectorAll('button')).find(button=>
        button.textContent?.trim().toLowerCase().replace(/\s/g,'')===pendingOption)
      if(matched)target=matched
    }
    const details=target.closest('details')
    if(details)details.open=true
    if(!target.getClientRects().length)return false
    // 备份列表和追更计划异步读取，等控件启用后再交付焦点。
    // 仅当偏好本身禁止操作时，才保留在说明行上。
    if(props.busy)return false
    if(target.matches(':disabled')){
      const conditional=target.matches('[data-pref^="visibility-"],[data-pref="connection"]')||
        (privacy.value.localOnly&&target.matches('[data-pref^="schedule-"]'))
      const row=conditional&&target.closest<HTMLElement>('label,.pref-row,.current-service')
      if(!row)return false
      target=row
    }
    cancelJump()
    // 发送范围是只读说明。打开对应说明不触碰模型选择与未保存的输入。
    if(target.matches('[data-pref="purpose"][aria-pressed=false]'))target.click()
    if(!target.matches('button,input,select,summary,[tabindex]'))target.tabIndex=-1
    target.focus({preventScroll:true})
    // 已露出的目标不强制居中。保留上面的分区名和操作说明，底部给固定操作栏留出空间。
    target.scrollIntoView({block:'nearest',inline:'nearest'})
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
let requested:Hit|undefined
function acceptPage(id:SettingsTab){
  const hit=requested?.id===id?requested:undefined
  requested=undefined
  cancelJump()
  pending=hit?.target||''
  pendingOption=hit?term.value:''
  if(hit?.version){release.value=hit.version;releaseFilter.value=hit.filter||''}
  query.value=''
  revealSection()
}
function revealSection(){
  void nextTick(()=>findInput.value?.closest('aside')?.querySelector('[aria-current="page"]')?.scrollIntoView({block:'nearest'}))
}
function switchPage(id:SettingsTab,hit?:Hit){
  if(props.busy)return
  // 有试调或未保存的模型时，等离开确认真正通过再清除搜索和切换版本。
  requested=hit
  if(id===props.section){acceptPage(id);canvas.value?.scrollTo(0,0);void locate()}
  else emit('change',id)
}
function focusSettingsSearch(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||!event.ctrlKey||event.altKey||
    event.shiftKey||event.metaKey||event.key.toLowerCase()!=='f'||!canvas.value?.getClientRects().length||
    document.querySelector('dialog[open],[aria-modal="true"],:popover-open'))return
  event.preventDefault()
  showSearch()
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
  acceptPage(id)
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
  <main class="ui panel preferences" :class="{'nav-compact':compactNav}" :data-section="section">
    <aside class="pref-index">
      <div class="index-head">
        <button ref="returnButton" class="pref-return" :disabled="busy" :aria-label="historyReturn?'返回更新记录':'返回'" :title="compactNav?(historyReturn?'返回更新记录':'返回'):undefined" @click="emit('back')"><ArrowLeft/><span>{{historyReturn?'返回更新记录':'返回'}}</span></button>
        <h2 class="pref-caption">偏好设置</h2>
        <button v-if="compactNav" class="index-find" aria-label="搜索设置" title="搜索设置（Ctrl + F）" @click="showSearch"><Search/></button>
        <div v-show="!compactNav" class="field-search" role="search">
          <Search/><input ref="findInput" type="search" v-model="query" :aria-activedescendant="term&&matches.length?'pref-result-'+activeMatch:undefined" aria-controls="pref-index-list" placeholder="搜索设置" aria-label="查找设置" aria-keyshortcuts="Control+f" title="搜索设置（Ctrl + F）"
            @keydown="searchKey">
          <kbd v-if="!query" aria-hidden="true">Ctrl F</kbd>
          <button v-if="query" class="compact" aria-label="清空搜索" @click="query='';findInput?.focus()"><X/></button>
        </div>
        <button v-if="!term" class="index-fold" :aria-label="compactNav?'展开设置导航':'收起设置导航'" :title="compactNav?'展开设置导航':'收起设置导航'" :aria-expanded="!compactNav" aria-controls="pref-index-list" @click="collapsed=!collapsed">
          <PanelLeftOpen v-if="compactNav"/><PanelLeftClose v-else/>
        </button>
      </div>
      <nav v-if="term" id="pref-index-list" aria-label="设置搜索结果">
        <p v-if="matches.length" class="match-count" role="status">找到 {{matches.length}} 项设置</p>
        <template v-for="(item,i) in matches" :key="item.id+item.label">
          <h3 v-if="matches[i-1]?.id!==item.id" class="pref-group">{{pathOf(item.id)}}</h3>
          <button :id="'pref-result-'+i" class="pref-match" :aria-description="pathOf(item.id)"
            :class="{pointed:i===activeMatch}" :disabled="busy" @click="switchPage(item.id,item)">
            <strong>{{item.label}}</strong><small v-if="item.value">{{item.value}}</small>
            <CornerDownLeft v-if="i===activeMatch" aria-hidden="true"/>
          </button>
        </template>
        <p v-if="!matches.length" role="status" class="no-match">没有找到设置。试试「行距」「装帧」或版本号。</p>
      </nav>
      <nav v-else id="pref-index-list" aria-label="设置分区">
        <template v-for="item in pages" :key="item.id">
          <h3 v-if="sectionGroups[item.id]" class="pref-group">{{sectionGroups[item.id]}}</h3>
          <button :disabled="busy" :aria-label="item.name" :title="compactNav?item.name:undefined" :aria-current="section===item.id?'page':undefined" @click="switchPage(item.id)">
            <component :is="item.icon"/><span>{{item.name}}</span>
          </button>
        </template>
      </nav>
      <small v-if="term&&matches.length" class="match-keys" aria-hidden="true">↑ ↓ 选择　Enter 定位　Esc 返回</small>
    </aside>
    <div ref="canvas" class="preference-scroll">
      <div class="preference-content">
        <header v-if="section!=='about'" class="pref-heading">
          <h1>{{pathOf(section)}}</h1>
          <small role="status" :class="{problem:!!preferenceWarning||['未保存','保存未确认','尚未同步'].includes(status)}"><CircleCheck v-if="!preferenceWarning&&status==='已保存'"/>{{preferenceWarning?'尚未同步':status}}</small>
          <div v-if="section==='data'" class="pref-actions">
            <button :disabled="busy" data-pref="trash-novel" @click="emit('trash','novel')"><BookOpen aria-hidden="true"/>图书回收站</button>
            <button :disabled="busy" data-pref="trash-comic" @click="emit('trash','comic')"><Image aria-hidden="true"/>漫画回收站</button>
          </div>
          <AppSelect v-if="section==='appearance'" v-model="windowTheme" label="窗口外观" :options="Object.entries(windowThemes).map(([value,label])=>({value,label}))"/>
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
              <h2>窗口外观</h2>
              <small v-if="windowTheme==='study'">{{rooms[studyFor(study.last).room]}} · {{themeNames[studyFor(study.last).palette??studyFor(study.last).room]}}</small>
              <small v-else>窗口配色不影响正文纸色</small>
            </header>
            <div class="theme-choice" role="radiogroup" aria-label="预览窗口颜色">
              <label v-for="(label,key) in windowThemes" :key="key">
                <input type="radio" name="window-theme" v-model="windowTheme" :value="key">
                <span :class="['theme-frame',key]" :style="key==='study'?roomPreview:undefined" aria-hidden="true">
                  <span class="window-strip"><i></i><i></i></span>
                  <span class="sample-nav"><i></i><i></i><i></i></span>
                  <span class="sample-page"><span class="sample-binding"></span><i></i><i></i><i></i><i></i></span>
                  <CircleCheck/>
                </span>
                <span class="theme-label">{{label}}</span>
              </label>
            </div>
          </section>
          <div class="appearance-desk">
            <AppearancePreview/>
            <section class="appearance-choices">
              <h2>排版与布局</h2>
              <div class="pref-row">
                <div><h3>界面字号</h3><p>调整导航、列表和按钮的文字大小。</p></div>
                <div class="choice-switch" role="group" aria-label="界面字号">
                  <button v-for="s in sizes" :key="s.n" :aria-pressed="appearance.size===s.n" @click="saveStyle({size:s.n})">{{s.label}}</button>
                </div>
              </div>
              <template v-for="item in styleOptions" :key="item.key">
                <h2 v-if="item.key==='texture'">纹理与动效</h2>
                <div class="pref-row">
                  <div><h3>{{item.label}}</h3><p>{{item.help}}</p></div>
                  <div class="choice-switch" role="group" :aria-label="item.label">
                    <button v-for="[id,label] in item.values" :key="id" :aria-pressed="appearance[item.key]===id" @click="saveStyle({[item.key]:id})">{{label}}</button>
                  </div>
                </div>
              </template>
            </section>
          </div>
        </template>
        <template v-else-if="section==='covers'">
          <slot name="cover-status"/>
          <CoverPreferences :initial-family="side" :books="books" :busy="busy" :comics="comics" :incomplete="incomplete" @busy="emit('busy',$event)"/>
        </template>
        <ReadingDefaults ref="readingDefaults" v-else-if="section==='reading'||section==='comic'" :key="section" :comic-only="section==='comic'" :generation="generation" @status="status=$event" @busy="emit('busy',$event)"/>
        <ContentPreferences v-else-if="section==='content'||section==='privacy'" :key="section" :privacy-only="section==='privacy'" :generation="generation" @sources="emit('sources',$event)" @status="status=$event" @busy="emit('busy',$event)"/>
        <template v-else-if="section==='data'">
          <slot name="data"/>
        </template>
        <slot v-else-if="section==='models'" name="models"/>
        <KeepAlive>
          <ReleaseHistory v-if="section==='about'" v-model:version="release" v-model:filter="releaseFilter" @visit="visit"/>
        </KeepAlive>
        <section v-if="section==='about'" class="help-index" aria-label="使用帮助">
          <h2>使用帮助</h2>
          <details class="help">
            <summary data-pref="intro"><BookMarked/>从哪里开始<ChevronDown/></summary>
            <p>把图书和漫画拖入书架，或用「手机传书」从同一局域网的手机导入。漫画图片文件夹和漫画 PDF 可在「漫画」中导入。在线找书前，先在来源中心选择可信的来源，启用后再去发现。</p>
            <p>在来源中心建立组合，在发现里临时多选。组合只决定本次查询范围，单书追更在书籍详情里管理。完整规则兼容范围见随附说明。</p>
          </details>
          <details class="preference-shortcuts">
            <summary><Command/>常用快捷键<ChevronDown/></summary>
            <div v-for="[label,key] in shortcuts" :key="key">{{label}}<kbd>{{key}}</kbd></div>
          </details>
          <details class="help">
            <summary data-pref="how-to"><MousePointer2/>常用操作<ChevronDown/></summary>
            <p>在「书架」或「漫画」顶部点「书房」可立即换房间。点「详细设置」试调搭配，选「应用搭配」保存或「取消试调」还原。点「视图」可切回平面书架。</p>
            <p>在实体书架上用方向键选书，空格抽出，回车开读。进入整理后，空格改为勾选或取消勾选。想给缺图的书统一换装，到「封面与装帧」先预览影响范围，再应用。</p>
            <p>在「最近」点主书下方的箭头预览其他书，点「回到最近」或在主书区按 Home 回到上次读的书。点「盲读一页」先读本地 TXT 或 EPUB 的开篇，揭晓书名后再决定要不要打开。</p>
            <p>从书桌、详情或笔记中心回看摘录时保留上次进度。想从眼前这段接着读，点「从此处续读」。无痕阅读时不会记录新位置。</p>
            <p>读小说时打开「阅读尺」，用鼠标指向当前行。点图钉可以固定高度，滚动时让文字从尺下经过。退出本书后自动收起。</p>
          </details>
          <details class="help">
            <summary><Shield/>数据与隐私<ChevronDown/></summary><p>书库与记录保存在本机。无痕阅读只影响新打开的作品，临时隐藏不会加密原文件。备份和恢复请到「数据与备份」。</p>
          </details>
          <details class="help">
            <summary data-pref="license"><Copyright/>第三方声明<ChevronDown/></summary>
            <p>本应用使用 Vue、Tauri、PDF.js、PDFium 等开源组件。版权和许可见程序目录中的第三方声明。书籍和漫画版权归权利人所有，阅读与离线保存遵循原站许可。</p>
          </details>
        </section>
      </div>
    </div>
  </main>
</template>

<style scoped>
.ink-window .ui.preferences{
  display:grid;grid-template-columns:clamp(202px,17vw,262px) minmax(0,1fr);grid-template-rows:minmax(0,1fr);
  gap:0;padding:0;overflow:hidden;--pref-space:clamp(16px,2.4vh,24px)
}
.pref-index{
  display:flex;min-height:0;min-width:0;flex-direction:column;gap:clamp(10px,1.7vh,16px);
  padding:clamp(12px,2.3vh,24px) clamp(12px,1.25vw,20px);border-right:1px solid var(--ui-line);
  background:color-mix(in srgb,var(--nav-bg) 66%,var(--ui-page))
}
.index-head{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;row-gap:inherit}
.index-head .pref-return{justify-self:start}
.index-head :is(.pref-caption,.field-search){grid-column:1/-1}
.index-head .index-fold{grid-column:2;grid-row:1}
.ink-window .preferences .pref-index :is(.index-find,.index-fold){
 min-height:32px;width:32px;display:grid;place-items:center;border:0;padding:0;background:transparent;color:var(--ui-muted)
}
.ink-window .preferences .pref-index :is(.index-find,.index-fold):hover{background:var(--ui-hover);color:var(--ui-accent)}
.ink-window .ui.preferences.nav-compact{grid-template-columns:68px minmax(0,1fr)}
.nav-compact .index-head{display:flex;flex-direction:column;gap:6px}
.nav-compact .pref-index{align-items:center;padding-inline:6px;gap:8px}
.nav-compact .pref-index :is(.pref-group,.pref-caption,button span){display:none}
.ink-window .nav-compact .pref-index nav{width:100%;margin:0;padding:4px 5px}
.ink-window .nav-compact .pref-index nav button{justify-content:center;min-height:36px;padding-inline:0}
.ink-window .nav-compact .pref-index .pref-return{width:32px;justify-content:center;padding:0}
.pref-index nav{display:flex;flex-direction:column;gap:2px;overflow:auto;overscroll-behavior:contain;min-height:0;
  margin:0 -8px;padding:3px 8px 6px;scrollbar-width:thin}
.ink-window .preferences .pref-caption{font:600 calc(20px * var(--font-scale))/1.35 var(--ink-serif);letter-spacing:.04em;padding-left:4px}
.ink-window .preferences .pref-index h3.pref-group{
  color:var(--ui-muted);font:500 calc(12px * var(--font-scale))/1.5 var(--font-ui);
  letter-spacing:.1em;padding:clamp(8px,1.8vh,20px) 9px 4px;margin:0
}
.ink-window .preferences .pref-index h3.pref-group:first-child{padding-top:0}
.ink-window .preferences .pref-index nav button,.ink-window .preferences .pref-index .pref-return{
  display:flex;justify-content:flex-start;align-items:center;gap:11px;border:0;border-radius:5px;color:var(--ui-ink);
  font:400 var(--desk-size)/1.5 var(--font-ui);padding:6px 9px;min-width:0;flex:none;
  min-height:clamp(34px,4.75vh,44px);background:transparent;text-align:left;white-space:normal
}
.ink-window .preferences .pref-index nav button:hover,.ink-window .preferences .pref-index .pref-return:hover{background:var(--ui-hover)}
.ink-window .preferences .pref-index nav button[aria-current]{font-weight:600;color:var(--ui-accent);background:var(--chosen);box-shadow:inset 3px 0 var(--ui-accent)}
.ink-window .preferences .pref-index button svg{width:18px;height:18px;stroke-width:1.75;flex:none}
.ink-window .preferences .pref-index .pref-return{padding:3px 5px;gap:8px;min-height:30px;align-self:flex-start;color:var(--ui-muted)}
.ink-window .preferences .pref-index .field-search{display:flex;align-items:center;width:100%;max-width:none;min-width:0;
  color:var(--ui-muted);padding:0 9px;gap:7px;line-height:1.5;min-height:37px;background:var(--ui-control);border:1px solid var(--ui-line);border-radius:5px}
.pref-index kbd,.preference-shortcuts kbd{white-space:nowrap;font:500 calc(12px * var(--font-scale))/1.55 var(--font-ui);
  border:1px solid var(--ui-line);background:var(--ui-page);color:var(--ui-muted);border-radius:4px;padding:0 6px}
.ink-window .preferences .pref-index .field-search input{padding:4px 0;min-width:0;width:100%;border:0;background:none}
.ink-window .preferences .pref-index .field-search:focus-within{outline:2px solid var(--ui-accent)}
.ink-window .preferences .pref-index .field-search button{padding:1px 3px;min-width:24px}
.ink-window .preferences .pref-index nav .pref-match{display:grid;gap:2px;align-content:center;justify-content:stretch;overflow-wrap:anywhere;padding:8px 10px}
.ink-window .preferences .pref-index nav .pref-match{grid-template-columns:minmax(0,1fr) auto;column-gap:8px;min-height:44px}
.pref-match strong,.pref-match small{grid-column:1}
.pref-match strong{font-weight:500}
.pref-match small,.match-count,.no-match,.match-keys,.window-theme small{color:var(--ui-muted);font:400 var(--desk-small)/1.55 var(--font-ui)}
.pref-match.pointed strong,.pref-match.pointed small,.pref-match.pointed svg{color:var(--ui-accent)}
.pref-match svg{grid-column:2;grid-row:1/3;align-self:center}
.match-count,.no-match{padding:4px 8px;margin:0}
.match-keys{border-top:1px solid var(--ui-line);padding:10px 0 0;text-align:center;font-size:calc(12px * var(--font-scale));text-wrap:balance}
.ink-window .preferences .pref-index nav .pointed{background:var(--chosen);box-shadow:inset 3px 0 var(--ui-accent)}
.preferences :deep([data-found]){outline:2px solid var(--ui-focus);outline-offset:3px;scroll-margin:12px}
.preferences :deep(.field-search input[data-found]){outline:none}
.preferences :deep(.field-search:has(input[data-found])){outline:2px solid var(--ui-focus);outline-offset:2px}
.preference-scroll{min-height:0;min-width:0;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable both-edges;scroll-padding-block:16px 82px}
.preference-content{
  box-sizing:border-box;display:flex;flex-direction:column;gap:var(--page-gap);width:100%;margin:0 auto;
  max-width:calc(1080px + var(--folio-gutter)*2);padding:clamp(18px,3.65vh,38px) var(--folio-gutter) 36px
}
.preference-content>*{flex:none;min-width:0}
.preference-content:has(.study-choices.full,.cover-preferences,.assistant-settings){padding-bottom:0}
.pref-heading,.pref-actions,.preferences :deep(.pref-row){display:flex;align-items:center;gap:16px;justify-content:space-between}
.pref-heading{flex-wrap:wrap;gap:7px 14px;min-height:calc(36px + var(--pref-space) + 1px);padding-bottom:var(--pref-space);border-bottom:1px solid var(--ui-line)}
.ink-window .preferences .pref-heading h1{font:600 var(--desk-title)/1.38 var(--ink-serif);letter-spacing:.04em}
.pref-heading small{display:flex;align-items:center;gap:6px;margin-left:auto;font-size:var(--desk-small);color:var(--ui-accent)}
.pref-heading .problem,.preferences :deep(.pref-error){color:var(--danger)}
.preferences :deep(.pref-row .link){white-space:nowrap}
.preferences :deep(.pref-row input[role=switch]){flex:none}
.preferences :deep(.pref-row h2),.preferences :deep(.content-prefs h2),.preferences :deep(.reading-defaults h2),
.preferences .appearance-choices h2,.preferences .help-index h2{font:600 var(--desk-subtitle)/1.45 var(--ink-serif);letter-spacing:.02em}
.preferences :deep(.pref-row h3),.preferences h3{font:600 calc(15px * var(--font-scale))/1.55 var(--font-ui)}
.preferences :deep(.pref-row p),.preferences :deep(.content-prefs p),.help p{
  font-size:var(--desk-size);line-height:1.75;margin:4px 0 0;color:var(--ui-muted);text-wrap:pretty
}
.pref-actions{flex-wrap:wrap;gap:8px}
.pref-actions button{white-space:nowrap}
.preferences :deep(.pref-twins){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 30px}
.preferences .pref-study{display:grid;min-width:0;gap:20px;margin:0}
.pref-study :deep(.study-mini){max-height:112px;width:100%;align-self:center}
.window-theme{display:grid;gap:15px}
.pref-heading :deep(.app-select-trigger){min-width:9em;justify-content:space-between}
.appearance-desk{
 display:grid;grid-template-columns:minmax(0,39fr) minmax(0,61fr);align-items:start;
 gap:clamp(26px,3.5vw,52px);border-top:1px solid var(--ui-line);padding-top:var(--pref-space)
}
.appearance-choices{container-type:inline-size;min-width:0}
.appearance-choices h2:first-child{border-top:0;padding-top:0}
.appearance-choices h2{padding-block:var(--pref-space) 6px;border-top:1px solid var(--ui-line)}
.appearance-choices .pref-row{padding:11px 0}
.appearance-choices .pref-row:has(+h2){padding-bottom:var(--pref-space)}
.preferences .appearance-choices :is(h3,p){margin:0}
.preferences .appearance-choices p{font-size:var(--desk-small)}
.preferences :deep(.choice-switch){
  display:inline-flex;align-items:stretch;gap:2px;min-width:0;padding:2px;
  background:color-mix(in srgb,var(--ui-ink) 4%,var(--ui-page));border:1px solid var(--ui-line);border-radius:6px
}
.preferences :deep(.choice-switch button){
  min-height:30px;padding:3px 12px;font-size:var(--desk-size);white-space:nowrap;flex:1;
  color:var(--ui-muted);border:1px solid transparent;background:transparent;border-radius:4px
}
.preferences :deep(.choice-switch button:enabled:hover){color:var(--ui-accent);background:var(--ui-hover)}
.preferences :deep(.choice-switch button[aria-pressed=true]){
  font-weight:600;color:var(--ui-on-accent);background:var(--ui-accent);
  border-color:var(--ui-accent);box-shadow:0 1px 2px #151c1610
}
.preferences :deep(.choice-switch button[aria-pressed=true]:enabled:hover){
  color:var(--ui-on-accent);background:color-mix(in srgb,var(--ui-accent) 92%,var(--ui-ink))
}
.preferences :deep(.choice-switch button:focus-visible){outline:2px solid var(--ui-focus);outline-offset:1px}
.appearance-choices .choice-switch{width:max(212px,16em);max-width:100%;flex:none}
.appearance-choices .choice-switch button{padding-inline:5px}
.preferences .help-index h2{margin-bottom:12px}
.help-index details{border-top:1px solid var(--ui-line)}
.help-index summary{cursor:pointer;display:flex;align-items:center;gap:12px;list-style:none;
  min-height:48px;font-weight:500;color:var(--ui-ink);padding:8px 5px}
.help-index summary svg{width:17px;height:17px;color:var(--ui-muted)}
.help-index summary svg:last-child{margin-left:auto}
.help-index details[open] summary svg:last-child{transform:rotate(180deg)}
.help-index summary:hover{color:var(--ui-accent);background:var(--ui-hover)}
.help-index details[open]{padding-bottom:16px}
.help p{max-width:56em;margin:0 2em .7em 2.45em}
.preference-shortcuts div{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:7px 1em 7px 2.45em;color:var(--ui-muted)}
.preference-shortcuts kbd{background:var(--ui-control);padding-block:2px}
.theme-choice{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:clamp(12px,1.45vw,22px)}
.preferences .theme-choice label{display:grid;gap:10px;position:relative;min-width:0;cursor:pointer}
.theme-frame{
  --sample-ink:#222d29;--sample-paper:#faf9f5;--sample-rail:#efefea;--sample-accent:#205949;
  display:grid;grid-template-columns:24% 1fr;grid-template-rows:16% 1fr;aspect-ratio:1.85;min-width:0;
  border-radius:5px;border:1px solid color-mix(in srgb,var(--ui-ink) 25%,var(--ui-page));position:relative;
  color:var(--sample-ink);background:var(--sample-paper);overflow:hidden;forced-color-adjust:none
}
.theme-frame.paper{--sample-ink:#332f25;--sample-paper:#f1ece0;--sample-rail:#e8e1d3;--sample-accent:#a04530}
.theme-frame.dark{--sample-ink:#e2e7e2;--sample-paper:#191e1c;--sample-rail:#252e2b;--sample-accent:#9ccab6}
.theme-frame.system{background:linear-gradient(116deg,#faf9f5 49.5%,#252e2b 50%)}
.theme-frame.system .sample-page{color:#e2e7e2}
.window-strip{grid-column:1/-1;display:flex;align-items:center;gap:4%;padding-inline:5%;background:var(--sample-rail);border-bottom:1px solid #83898140}
.window-strip i:first-child{width:4%;aspect-ratio:1;border-radius:50%;background:var(--sample-accent)}
.window-strip i+i{width:15%;height:27%;background:currentColor;opacity:.16;border-radius:2px}
.sample-nav{height:100%;padding:34% 15% 0;background:var(--sample-rail);border-right:1px solid #83898140}
.sample-page{
 display:grid;grid-template-columns:32% minmax(0,1fr);grid-template-rows:repeat(4,1fr);
 column-gap:10%;padding:12% 8% 9%
}
.sample-binding{
 display:block;grid-row:1/5;width:100%;height:100%;border-radius:1px 2px 2px 1px;
 background:linear-gradient(90deg,#0003 5%,#fff3 7%,transparent 11%),var(--sample-accent);box-shadow:1px 2px 3px #1c160f26;
 position:relative
}
.sample-binding:before,.sample-binding:after{content:'';position:absolute;left:25%;right:20%;top:23%;height:5%;background:var(--sample-paper);opacity:.78}
.sample-binding:after{top:34%;right:35%}
.theme-frame :is(.sample-page,.sample-nav) i{display:block;height:7%;border-radius:2px;background:currentColor;opacity:.25;margin-bottom:7%}
.theme-frame .sample-nav i{margin-bottom:26%;height:6%}
.theme-frame .sample-nav i:first-child{height:11%;background:var(--sample-accent);opacity:.52}
.theme-frame .sample-page i{height:30%;margin:0;align-self:center}
.theme-frame .sample-page i:nth-child(2){width:60%;height:47%;opacity:.85}
.theme-frame .sample-page i:nth-child(3){width:90%}
.theme-frame .sample-page i:last-child{width:81%}
.preferences .theme-frame svg{position:absolute;right:5%;top:21%;width:18px;height:18px;color:var(--ui-accent);
  background:var(--ui-control);border-radius:50%;stroke-width:2.25;visibility:hidden}
.theme-choice label:hover .theme-frame{border-color:var(--ui-muted)}
.theme-choice input:checked~.theme-frame{border-color:var(--ui-accent);box-shadow:0 0 0 1px var(--ui-accent)}
.theme-choice input:checked~.theme-frame svg{visibility:visible}
.theme-choice input:focus-visible~.theme-frame{outline:2px solid var(--ui-focus);outline-offset:4px}
.preferences .theme-choice label input[type=radio]{position:absolute;width:1px;height:1px;opacity:0;margin:0;padding:0}
.theme-label{font-size:var(--desk-size);white-space:nowrap;text-align:center}
.theme-choice input:checked~.theme-label{color:var(--ui-accent);font-weight:600}
@media(max-height:760px){
  .ink-window .preferences .pref-index nav button:not(.pref-match){min-height:32px;padding-block:5px}
  .ink-window .preferences .pref-index h3.pref-group{padding-block:9px 2px}
  .pref-index{padding-block:12px;gap:10px}
}
@media(max-height:650px){
  .ink-window .preferences .pref-index .pref-caption{display:none}
  .ink-window .ui.preferences{--page-gap:14px;--pref-space:10px}
  .ink-window .preferences .preference-content{padding-top:14px}
  .pref-index{gap:6px;padding-block:8px}
  .ink-window .preferences .pref-index h3.pref-group{padding-block:5px 1px}
  .ink-window .preferences .pref-index nav button:not(.pref-match){padding-block:3px;min-height:30px}
}
@media(max-width:1050px){
  .ink-window .preferences .preference-content{padding-inline:18px}
  .preferences :deep(.pref-row){flex-wrap:wrap;gap:10px}
  .ink-window .preferences .pref-index nav button{padding-inline:6px;gap:8px}
  .pref-index .field-search kbd{display:none}
  .theme-choice{gap:10px}
}
@media(max-width:1160px){
  .appearance-desk{grid-template-columns:minmax(0,1fr)}
  .appearance-choices{grid-row:1}
  .appearance-desk .appearance-proof{display:none}
}
@container(max-width:29em){
  .appearance-choices .pref-row{display:grid;gap:8px;justify-content:stretch}
  .appearance-choices .choice-switch{width:100%}
}
@media(max-width:740px){
  .preferences :deep(.pref-twins){gap:15px}
  .theme-choice{grid-template-columns:repeat(3,minmax(0,1fr))}
}
@media(max-width:630px){
  .nav-compact .index-head{flex-direction:row}
  .pref-index .index-head{grid-column:1/-1;grid-template-columns:auto minmax(0,1fr) auto;gap:8px}
  .index-head .field-search{grid-row:1;grid-column:2}
  .index-head .index-fold{grid-column:3}
  .ink-window .ui.preferences.nav-compact,.ink-window .ui.preferences{grid-template-rows:auto minmax(0,1fr);grid-template-columns:minmax(0,1fr)}
  .pref-index{display:grid;grid-template-columns:auto minmax(0,1fr);padding:10px;gap:2px 12px}
  .pref-index nav{grid-column:1/-1;flex-direction:row;overflow-x:auto}
  .pref-index :is(.pref-caption,.pref-group){display:none}
  .ink-window .preferences .pref-index nav button{white-space:nowrap}
  .preferences :deep(.pref-twins){grid-template-columns:1fr}
  .theme-label{font-size:var(--desk-small)}
  .preference-shortcuts div,.help p{padding-inline:0;margin-inline:0}
}
@media(forced-colors:active){
  .preferences :deep(.choice-switch button[aria-pressed=true]){outline:2px solid Highlight;outline-offset:-2px}
  .ink-window .preferences .pref-index nav .pointed{outline:2px solid Highlight;outline-offset:-2px}
  .theme-choice input:checked~.theme-frame{outline:2px solid Highlight;outline-offset:2px}
  .theme-choice input:checked~.theme-label{text-decoration:underline}
  .ink-window .preferences .pref-index nav button[aria-current]{outline:2px solid Highlight;outline-offset:-2px}
}
</style>
