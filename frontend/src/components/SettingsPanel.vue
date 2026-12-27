<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {Search,X,Command} from 'lucide-vue-next'
import type {Book} from '../book_types'
import type {CenterEntry} from '../source_center'
import {appearance,changeAppearance} from '../appearance'
import {flushPreferences,preferenceWarning} from '../preferences_sync'
import CoverPreferences from './CoverPreferences.vue'
import ReadingDefaults from './ReadingDefaults.vue'
import ContentPreferences from './ContentPreferences.vue'

const pages=[
  {id:'appearance',name:'外观',terms:'主题 颜色 字号 密度 动效 封面 工坊 书脊 纸纹 导航栏 图标 深色 浅色 跟随系统 暖纸 窗口外观'},
  {id:'reading',name:'阅读',terms:'字体 排版 纸色 行距 版心 缩进 翻页 段距 漫画 方向 布局'},
  {id:'content',name:'书源与内容',terms:'来源 组合 默认 更新 追更 分级 成人 隐私 搜索 历史 联网 本地'},
  {id:'data',name:'数据与备份',terms:'书库 位置 回收站 文件 数据 存储 恢复 迁移'},
  {id:'models',name:'助手',terms:'模型 AI 写作 阅读 助手 外部 服务 隐私'},
  {id:'about',name:'关于',terms:'版本 快捷键 帮助 声明 更新 盲读 阅读尺 换书 预览 手机传书 仿真书架 胡桃书墙 白橡展台 海上夜航 架内查找'}
] as const
export type SettingsTab=typeof pages[number]['id']
const props=defineProps<{section:SettingsTab;busy:boolean;generation:string;books:Book[]}>()
const emit=defineEmits<{
  change:[section:SettingsTab];sources:[entry:CenterEntry];busy:[value:boolean];trash:[family:'novel'|'comic']
}>()
const theme=defineModel<string>('theme',{required:true})
const canvas=ref<HTMLElement>(),query=ref(''),status=ref('')
const papers={light:'纸白',paper:'柔和暖纸',dark:'暗墨深色'}
const themes={...papers,system:'跟随系统'}
const sizes=[{n:.94,label:'小'},{n:1,label:'标准'},{n:1.08,label:'较大'},{n:1.16,label:'大'}]
const styleOptions=[
  {key:'density',label:'文字密度',help:'设置书架、来源和列表的留白。',values:[['normal','舒展'],['compact','紧凑']]},
  {key:'navigation',label:'导航栏',help:'根据窗口宽度收放文字，或始终只显示图标。',values:[['auto','随窗口调整'],['icons','仅图标']]},
  {key:'texture',label:'封面装帧',help:'选择合成书封的书脊和纸面效果，保留原图。',values:[['print','显示纸纹'],['flat','平面']]},
  {key:'motion',label:'界面动效',help:'控制窗口内的过渡与动画。',values:[['system','跟随系统'],['reduce','减少动效']]}
] as const
const matches=computed(()=>pages.filter(p=>(p.name+p.terms).toLowerCase().includes(query.value.trim().toLowerCase())))
const visible=computed(()=>query.value.trim()?matches.value:pages)
const shortcuts=[
  ['搜索藏书和来源','Ctrl K'],['最近、书架、漫画、写作、发现','Ctrl 1 – 5'],
  ['在仿真书架找书','Ctrl F'],['在多架陈列中翻架','Page Up / Down'],
  ['在主书或盲读里换书','← / →'],['回到最近一本','Home'],['开关阅读尺','F8'],
  ['固定阅读尺或跟随鼠标','Shift F8'],['上下移动阅读尺','Alt ↑ / ↓'],
  ['临时隐藏私密内容','Ctrl Shift H'],['返回上一页','Alt ←'],['退出弹窗或清除当前搜索','Esc']
]
function switchPage(id:SettingsTab){
  query.value=''
  emit('change',id)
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
watch(()=>props.section,()=>{status.value='';canvas.value?.scrollTo(0,0)},{flush:'post'})
watch(theme,()=>void saveStyle())
</script>

<template>
  <main class="ui panel preferences">
    <header class="pref-heading">
      <div><h1>偏好设置</h1><small role="status" :class="{problem:!!preferenceWarning}">{{preferenceWarning?'尚未同步':status}}</small></div>
      <div class="field-search" role="search">
        <Search/><input type="search" v-model="query" placeholder="搜索设置" aria-label="查找设置"
          @keydown.enter.prevent="matches[0]&&switchPage(matches[0].id)" @keydown.esc.stop="query=''">
        <button v-if="query" class="compact" aria-label="清空搜索" @click="query=''"><X/></button>
      </div>
    </header>
    <nav class="top-tabs" aria-label="设置分区">
      <button v-for="item in visible" :key="item.id" :disabled="busy" :aria-current="section===item.id?'page':undefined" @click="switchPage(item.id)">
        {{item.name}}
      </button>
      <span v-if="!visible.length">没找到这项设置，试试“封面”或“分级”。</span>
    </nav>
    <div ref="canvas" class="preference-scroll">
      <div class="preference-content">
        <template v-if="section==='appearance'">
          <section class="window-theme">
            <header class="pref-row">
              <h2>窗口外观</h2>
              <select aria-label="窗口外观" v-model="theme">
                <option v-for="(label,key) in themes" :key="key" :value="key">{{label}}</option>
              </select>
            </header>
            <div class="theme-choice" role="radiogroup" aria-label="预览窗口颜色">
              <label v-for="(label,key) in papers" :key="key">
                <input type="radio" name="window-theme" v-model="theme" :value="key">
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
          <CoverPreferences :books="books" :busy="busy"/>
        </template>
        <ReadingDefaults v-else-if="section==='reading'" :generation="generation" @status="status=$event" @busy="emit('busy',$event)"/>
        <ContentPreferences v-else-if="section==='content'" :generation="generation" @sources="emit('sources',$event)" @status="status=$event" @busy="emit('busy',$event)"/>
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
          <header class="pref-row"><h2>光猫阅读</h2><span>GlowCat Reader　0.2.6</span></header>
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
            <p>在「书架」或「漫画」顶部点「仿真书架」。在胡桃书墙点书脊看封面，在白橡展台按封面找书，或在海上夜航左右拖动选书。再点当前封面即可阅读，返回时会定位到刚才那一本。</p>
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
  display:flex;flex-direction:column;gap:0;--pref-w:968px;padding:0;overflow:hidden
}
.pref-heading,.preferences .top-tabs,.preference-content{
  box-sizing:border-box;width:100%;max-width:calc(var(--pref-w) + var(--folio-gutter)*2);margin:0 auto;
  padding-inline:var(--folio-gutter)
}
.pref-heading,.pref-heading>div:first-child,.pref-actions,.preferences :deep(.pref-row){display:flex;align-items:center;gap:16px}
.pref-heading,.preferences :deep(.pref-row){justify-content:space-between}
.pref-heading{padding-top:clamp(20px,2.7vh,32px);padding-bottom:6px}
.pref-heading h1{font:600 calc(23px * var(--font-scale))/1.4 var(--ink-serif)}
.pref-heading small{font-size:13px;color:var(--ui-accent)}
.pref-heading .problem,.preferences :deep(.pref-error){color:var(--danger)}
.preferences .top-tabs{gap:4px clamp(17px,2.1vw,31px);min-height:44px}
.preferences .top-tabs span{color:var(--ui-muted);font-size:14px}
.preference-scroll{min-height:0;flex:1;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable both-edges}
.preference-content{
  display:flex;flex-direction:column;gap:var(--page-gap);padding-block:clamp(19px,3vh,32px) 54px;
  padding-inline:var(--folio-gutter)
}
.preference-content>*{flex:none;min-width:0}
.preferences :deep(.pref-row h2),.preferences :deep(.content-prefs h2),.preferences :deep(.reading-defaults h2){font:600 20px/1.45 var(--ink-serif)}
.preferences :deep(.pref-row h3),.preferences h3{font:600 16px/1.5 var(--font-ui)}
.preferences :deep(.pref-row p),.preferences :deep(.content-prefs p),.help p{
  font-size:var(--desk-size,14px);line-height:1.75;margin:5px 0 0;color:var(--ui-muted);text-wrap:pretty
}
.pref-row select{width:auto;min-width:106px}
.pref-actions{flex-wrap:wrap;gap:8px}
.preferences :deep(.pref-twins){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 30px}
.pref-heading .field-search{background:color-mix(in srgb,var(--ui-ink) 3%,var(--ui-page));border-color:transparent;border-radius:4px}
.pref-heading .field-search:focus-within{border-color:var(--ui-focus)}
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
