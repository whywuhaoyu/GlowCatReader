<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue'
import {Search,X,Command,PanelsTopLeft,Library,BookOpen,Image,Layers,Database,Lock,Compass,Feather,Info,ChevronLeft} from 'lucide-vue-next'
import type {Book} from '../book_types'
import type {CenterEntry} from '../source_center'
import StudyChoices from './StudyChoices.vue'
import {study,extendStudy} from '../study'
import {appearance,changeAppearance} from '../appearance'
import {flushPreferences,preferenceWarning} from '../preferences_sync'
import CoverPreferences from './CoverPreferences.vue'
import ReadingDefaults from './ReadingDefaults.vue'
import ContentPreferences from './ContentPreferences.vue'

const pages=[
  {id:'appearance',icon:PanelsTopLeft,name:'软件外观',terms:'主题 颜色 字号 密度 动效 纸纹 导航栏 图标 深色 暗墨 浅色 纸白 跟随系统 暖纸 窗口外观'},
  {id:'study',icon:Library,name:'书房与书架',terms:'陈列 共用 同步 搭配 全局 记住上次视图 减少动态效果 私人 配色 主题 风格 胡桃 白橡 海上夜航 旧书店 现代 海岸 进度书签 装饰 书房名称 管理页'},
  {id:'covers',icon:Layers,name:'封面与装帧',terms:'默认封面 自动搭配 图案 纹理 工坊 书脊 纸纹'},
  {id:'reading',icon:BookOpen,name:'小说阅读',terms:'正文 字体 排版 纸色 行距 版心 缩进 翻页 段距 字号 主题'},
  {id:'comic',icon:Image,name:'漫画阅读',terms:'方向 布局 双页 从右到左 画面 缩放 单页 条漫 连续'},
  {id:'content',icon:Compass,name:'来源与网络',terms:'书源 内容 组合 默认 更新 追更 搜索 联网 本地 仅本地阅读'},
  {id:'privacy',icon:Lock,name:'隐私与记录',terms:'本次无痕阅读 阅读记录 分级 成人 屏蔽 遮挡 显示 隐藏 保存发现搜索历史 封面'},
  {id:'data',icon:Database,name:'数据与备份',terms:'书库 位置 回收站 文件 数据 存储 恢复 迁移'},
  {id:'models',icon:Feather,name:'阅读与写作助手',terms:'模型 AI 写作 阅读 助手 外部 服务 隐私'},
  {id:'about',icon:Info,name:'关于光猫阅读',terms:'版本 快捷键 帮助 声明 更新 盲读 阅读尺 换书 预览 手机传书 仿真书架 架内查找'}
] as const
export type SettingsTab=typeof pages[number]['id']
const props=defineProps<{section:SettingsTab;busy:boolean;generation:string;books:Book[]}>()
const emit=defineEmits<{
  back:[];change:[section:SettingsTab];sources:[entry:CenterEntry];busy:[value:boolean];trash:[family:'novel'|'comic']
}>()
const theme=defineModel<string>('theme',{required:true})
const canvas=ref<HTMLElement>(),query=ref(''),status=ref('')
const papers={light:'纸白',paper:'柔和暖纸',dark:'暗墨深色'}
const themes={...papers,system:'跟随系统'}
const side=ref<'novel'|'comic'>(study.value.last)
const sizes=[{n:.94,label:'小'},{n:1,label:'标准'},{n:1.08,label:'较大'},{n:1.16,label:'大'}]
const styleOptions=[
  {key:'density',label:'文字密度',help:'设置书架、来源和列表的留白。',values:[['normal','舒展'],['compact','紧凑']]},
  {key:'navigation',label:'导航栏',help:'根据窗口宽度收放文字，或始终只显示图标。',values:[['auto','随窗口调整'],['icons','仅图标']]},
  {key:'texture',label:'封面装帧',help:'选择合成书封的书脊和纸面效果，保留原图。',values:[['print','显示纸纹'],['flat','平面']]},
  {key:'motion',label:'界面动效',help:'控制窗口内的过渡与动画。',values:[['system','跟随系统'],['reduce','减少动效']]}
] as const
const term=computed(()=>query.value.trim().toLowerCase().replace(/\s/g,''))
const matches=computed(()=>pages.filter(p=>(p.name+p.terms).toLowerCase().replace(/\s/g,'').includes(term.value)))
const visible=computed(()=>query.value.trim()?matches.value:pages)
const shortcuts=[
  ['搜索藏书和来源','Ctrl K'],['最近、书架、漫画、写作、发现','Ctrl 1 – 5'],
  ['在仿真书架找书','Ctrl F'],['在多架陈列中翻架','Page Up / Down'],
  ['在主书或盲读里换书','← / →'],['回到最近一本','Home'],['开关阅读尺','F8'],
  ['固定阅读尺或跟随鼠标','Shift F8'],['上下移动阅读尺','Alt ↑ / ↓'],
  ['临时隐藏私密内容','Ctrl Shift H'],['返回上一页','Alt ←'],['退出弹窗或清除当前搜索','Esc']
]
let jumpWatch:MutationObserver|undefined,timeout=0,pending=''
function cancelJump(){
  jumpWatch?.disconnect();clearTimeout(timeout);pending=''
}
onBeforeUnmount(cancelJump)
async function locate(){
  await nextTick()
  const body=canvas.value
  if(!body||!pending)return
  const attempt=()=>{
    const matches=(s:string|null)=>s?.toLowerCase().replace(/\s/g,'').includes(pending)
    const group=Array.from(body.querySelectorAll<HTMLElement>('label,button,[aria-label],h2,h3,summary')).find(node=>
      node.getClientRects().length&&(matches(node.textContent)||matches(node.getAttribute('aria-label'))))
    if(!group)return false
    const row=group.closest<HTMLElement>('.pref-row,fieldset,.font-option,section')
    const target=group.matches('input,button,select,summary')?group:(group.querySelector<HTMLElement>('button,input,select')||
      row?.querySelector<HTMLElement>('button:not(:disabled),input:not(:disabled),select:not(:disabled)')||group)
    target.scrollIntoView({block:'center',inline:'nearest'})
    target.focus({preventScroll:true})
    cancelJump()
    return true
  }
  if(attempt())return
  jumpWatch=new MutationObserver(()=>attempt())
  jumpWatch.observe(body,{childList:true,subtree:true})
  timeout=window.setTimeout(cancelJump,3000)
}
function switchPage(id:SettingsTab){
  if(props.busy)return
  cancelJump();pending=term.value;query.value=''
  if(id===props.section){canvas.value?.scrollTo(0,0);void locate()}
  else emit('change',id)
}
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
watch(()=>props.section,()=>{status.value='';canvas.value?.scrollTo(0,0);void locate()},{flush:'post'})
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
      <button class="pref-return" :disabled="busy" @click="emit('back')"><ChevronLeft/>返回</button>
      <div class="field-search" role="search">
        <Search/><input type="search" v-model="query" placeholder="搜索设置" aria-label="查找设置"
          @keydown.enter.prevent="matches[0]&&switchPage(matches[0].id)" @keydown.esc.stop="query=''">
        <button v-if="query" class="compact" aria-label="清空搜索" @click="query=''"><X/></button>
      </div>
      <nav aria-label="设置分区">
        <button v-for="item in visible" :key="item.id" :disabled="busy" :aria-current="section===item.id?'page':undefined" @click="switchPage(item.id)">
          <component :is="item.icon"/>{{item.name}}
        </button>
        <span v-if="!visible.length">没有匹配的设置</span>
      </nav>
    </aside>
    <div ref="canvas" class="preference-scroll">
      <div class="preference-content">
        <header class="pref-heading">
          <h1>{{pages.find(p=>p.id===section)?.name}}</h1>
          <div v-if="section==='study'" class="choice-switch" role="group" aria-label="书房类型">
            <button v-for="f in (['novel','comic'] as const)" :key="f" :aria-pressed="side===f" @click="side=f">{{f==='comic'?'漫画':'小说'}}</button>
          </div>
          <small role="status" :class="{problem:!!preferenceWarning}">{{preferenceWarning?'尚未同步':status}}</small>
        </header>
        <template v-if="section==='study'">
          <section class="pref-study">
            <StudyChoices :key="side" :family="side" settings @choose="saveStyle()"/>
          </section>
        </template>
        <template v-else-if="section==='appearance'">
          <section class="window-theme">
            <header class="pref-row">
              <h2>窗口外观</h2>
              <select aria-label="窗口外观" v-model="windowTheme">
                <option value="study">跟随书房</option>
                <option v-for="(label,key) in themes" :key="key" :value="key">{{label}}</option>
              </select>
            </header>
            <div class="theme-choice" role="radiogroup" aria-label="预览窗口颜色">
              <label v-for="(label,key) in papers" :key="key">
                <input type="radio" name="window-theme" v-model="windowTheme" :value="key">
                <span :class="['theme-frame',key]" aria-hidden="true">
                  <span>秋深时，书店窗外的梧桐叶落尽了。书页间夹着一张从前的船票，背面用铅笔记着归港的时间。</span>
                  <small>第 14 页</small>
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
        <CoverPreferences v-else-if="section==='covers'" :books="books" :busy="busy"/>
        <ReadingDefaults v-else-if="section==='reading'||section==='comic'" :key="section" :comic-only="section==='comic'" :generation="generation" @status="status=$event" @busy="emit('busy',$event)"/>
        <ContentPreferences v-else-if="section==='content'||section==='privacy'" :key="section" :privacy-only="section==='privacy'" :generation="generation" @sources="emit('sources',$event)" @status="status=$event" @busy="emit('busy',$event)"/>
        <template v-else-if="section==='data'">
          <header class="pref-row">
            <div><h2>数据与备份</h2><p>书库包含原文、进度与笔记，备份请保存在可信位置。</p></div>
            <div class="pref-actions">
              <button :disabled="busy" @click="emit('trash','novel')">图书回收站</button>
              <button :disabled="busy" @click="emit('trash','comic')">漫画回收站</button>
            </div>
          </header>
          <slot name="data"/>
        </template>
        <template v-else-if="section==='models'">
          <header class="pref-row"><div><h2>阅读与写作助手</h2><p>发送前请核对使用范围。外部服务会接收你选择提交的内容。</p></div></header>
          <slot name="models"/>
        </template>
        <template v-else>
          <header class="pref-row"><h2>光猫阅读</h2><span>GlowCat Reader　0.2.8</span></header>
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
            <h3>本次更新</h3>
            <p>选一间书房就能配好布局、陈列和颜色。打开「全局跟随书房配色」，「最近」等页面也会换色。小说和漫画可以共用搭配，阅读纸色单独保留。</p>
            <p>午后旧书店可以从露出的书口选中下层书。胡桃木柜调整了光影和铜猫摆放，封面工坊更新了衬纸、皮纹和摄影书衣。</p>
            <p>从头重读失败后再试，成功时会清除旧错误。想回到原来的章节，可以在「阅读记录」里找「重读前」。</p>
            <h3>常用操作</h3>
            <p>在「书架」或「漫画」顶部点「书房」选择房间，再按需要微调。左右键选书，空格抽出，回车开读。点「视图」可切回平面书架。封面工坊支持逐本锁定、版式对照与撤销。</p>
            <p>在「最近」点主书封面下方的箭头换书，点中间的序号回到最近一本。点「盲读一页」先读本地 TXT 或 EPUB 的开篇，揭晓书名后再决定要不要打开。</p>
            <p>读小说时打开「阅读尺」，用鼠标指向当前行。点图钉可以固定高度，滚动时让文字从尺下经过。退出本书后自动收起。</p>
            <h3>第三方声明</h3>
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
.pref-heading .choice-switch{display:flex;gap:5px;margin-left:auto}.choice-switch button[aria-pressed=true]{color:var(--ui-accent);background:var(--chosen)}
.pref-study :deep(.study-mini){max-height:112px;width:100%;align-self:center}
.window-theme{display:grid;gap:18px}
.window-theme select{min-width:120px}
.preferences .appearance-choices>.pref-row{padding:15px 0;border-top:1px solid var(--ui-line)}
.preferences .appearance-choices>.pref-row:last-child{padding-bottom:0}
.preferences .appearance-choices :is(h3,p){margin:0}
.appearance-choices .choice-switch{display:flex;align-items:stretch;gap:3px;background:var(--ui-surface);border-radius:5px;padding:4px}
.appearance-choices .choice-switch button{background:none;border:none;min-height:29px;padding:4px 13px;border-radius:3px;color:var(--ui-muted);white-space:nowrap}
.appearance-choices .choice-switch button:hover{color:var(--ui-accent)}
.appearance-choices .choice-switch button[aria-pressed=true]{background:var(--ui-control);color:var(--ui-accent);box-shadow:0 1px 3px #1c302610;font-weight:600}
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
  padding:clamp(14px,1.5vw,21px);height:clamp(154px,21vh,195px);min-width:0;
  border-radius:5px;border:1px solid #7773;transition:border-color var(--folio-tap);
  font:400 14px/1.75 var(--ink-serif);text-wrap:pretty;overflow:hidden
}
.theme-frame>span{overflow:hidden}
.preferences .theme-frame small{color:inherit;font:400 12px/1.5 var(--font-ui);padding-top:8px;text-align:right;border-top:1px solid color-mix(in srgb,currentColor 14%,transparent)}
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
</style>
