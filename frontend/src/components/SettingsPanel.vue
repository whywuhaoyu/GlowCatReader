<script setup lang="ts">
import {ref,watch} from 'vue'
import {ArrowRight,Check} from 'lucide-vue-next'

const pages=[
  {id:'appearance',name:'外观'},
  {id:'reading',name:'阅读与来源'},
  {id:'data',name:'数据与备份'},
  {id:'models',name:'阅读与写作助手'}
] as const
export type SettingsTab=typeof pages[number]['id']
const props=defineProps<{section:SettingsTab;busy:boolean}>()
const emit=defineEmits<{
  change:[section:SettingsTab]
  sources:[kind:'comics'|'find']
  open:[page:'comics'|'shelf'|'find']
}>()
const theme=defineModel<string>('theme',{required:true})
const canvas=ref<HTMLElement>()
const themes={light:'浅色',dark:'深色'}
watch(()=>props.section,()=>canvas.value?.scrollTo(0,0),{flush:'post'})
</script>

<template>
  <main class="ui panel preferences">
    <div class="preference-layout">
      <div class="preference-sidebar">
        <h1>偏好设置</h1>
        <nav aria-label="设置分区">
          <button v-for="item in pages" :key="item.id" :disabled="busy"
            :aria-current="section===item.id?'page':undefined" @click="emit('change',item.id)">
            {{item.name}}
          </button>
        </nav>
        <small>光猫阅读 0.2.3　·　Folio</small>
      </div>
      <div ref="canvas" class="preference-content">
        <template v-if="section==='appearance'">
          <header class="preference-topic">
            <h2>窗口外观</h2>
            <select aria-label="窗口外观" v-model="theme">
              <option v-for="(label,key) in themes" :key="key" :value="key">{{label}}</option>
            </select>
          </header>
          <div class="theme-choice" role="radiogroup" aria-label="预览窗口颜色">
            <label v-for="(label,key) in themes" :key="key">
              <input type="radio" name="window-theme" v-model="theme" :value="key">
              <Check v-if="theme===key" aria-hidden="true"/>
              <span class="theme-frame" aria-hidden="true">
                <svg class="diagram" :class="key" viewBox="0 0 336 172" fill="currentColor">
                  <path d="M0 0h58v172H0z" opacity=".035"/>
                  <path d="M58 0v172M58 28h278" stroke="currentColor" opacity=".14"/>
                  <g fill="none" stroke="currentColor" stroke-linejoin="round">
                    <path d="M11 13V8l2 1h4l2-1v5m-10 0q4 0 6 2 2-2 6-2v5q-4 0-6 2-2-2-6-2zM15 15v5"/>
                    <circle cx="77" cy="13" r="3"/><path d="m79 15 3 3"/>
                  </g>
                  <g font-family="var(--font-ui)" font-size="6.5">
                    <text x="24" y="16" font-weight="600">光猫阅读</text>
                    <rect x="6" y="48" width="46" height="16" rx="2" opacity=".11"/>
                    <text v-for="(item,i) in ['最近','书架','漫画','写作','找书']" :key="item" x="20" :y="41+i*17">{{item}}</text>
                    <text x="10" y="159">偏好设置</text>
                  </g>
                  <path d="M88 14h46M12 39h2m-2 17h2m-2 17h2m-2 17h2m-2 17h2M245 48h34m9 0h24" stroke="currentColor" stroke-width="3" stroke-linecap="round" opacity=".32"/>
                  <text x="74" y="52" font-family="var(--ink-serif)" font-size="11" font-weight="600">我的书架</text>
                  <g transform="translate(74 67)">
                    <rect width="40" height="60" fill="#204d44"/>
                    <circle cx="29" cy="20" r="6" fill="#dc845b"/>
                    <path d="M15 45l2-22h4l2 22Zm1-24v-5h6v5z" fill="#f9e9c8"/>
                    <path d="M15 15h8l-4-4Z" fill="#c46742"/>
                    <path d="M7 47q5-3 13 0t13 0M7 51q5-3 13 0t13 0" fill="none" stroke="#a4ccba"/>
                  </g>
                  <g transform="translate(125 67)">
                    <rect width="40" height="60" fill="#e4d5b5"/>
                    <circle cx="24" cy="21" r="9" fill="#b15537"/>
                    <path d="M0 38 8 25l5 8 5-10 14 11 8-11v37H0Z" fill="#718878"/>
                    <path d="M0 32 16 45l9-8 15 8v15H0Z" fill="#284238"/>
                  </g>
                  <g transform="translate(176 67)">
                    <rect width="40" height="60" fill="#8b3f31"/>
                    <path d="M8 9h24v42H8zM14 19h12m-12 4h12m-9 6h6" stroke="#f7d8ab" stroke-width="1" fill="none"/>
                    <circle cx="20" cy="39" r="3" fill="#d9975b"/>
                  </g>
                  <g transform="translate(227 67)">
                    <rect width="40" height="60" fill="#28364a"/>
                    <circle cx="18" cy="22" r="10" fill="#f7e6c8"/>
                    <path d="m0 40 20-7 20 8v19H0Z" fill="#597485"/>
                    <path d="m0 44 17 3 23-6v19H0Z" fill="#142839"/>
                  </g>
                  <g transform="translate(278 67)">
                    <rect width="40" height="60" fill="#d9d9c7"/>
                    <path d="M7 51 31 12m-11 18L9 18m17 3 4-11M12 43l20-9" fill="none" stroke="#284238"/>
                    <path d="M10 18q8 0 7 8-7 0-7-8m11 21q6-11 12-5-5 5-12 5" fill="#597565"/>
                    <circle cx="29" cy="12" r="4" fill="#be634d"/>
                  </g>
                  <g v-for="i in 5" :key="i" :transform="'translate('+(74+(i-1)*51)+' 67)'">
                    <rect width="2" height="60" fill="#000" opacity=".19"/>
                    <rect y="66" :width="i%2?28:34" height="3" rx="1" opacity=".54"/>
                    <rect y="74" width="18" height="2" rx="1" opacity=".23"/>
                  </g>
                </svg>
              </span>
              <span class="theme-label">{{label}}<small v-if="theme===key" aria-hidden="true">当前使用</small></span>
            </label>
          </div>
          <div class="preference-topic read-topic">
            <div><h2>阅读时的外观</h2><p>阅读时打开「排版」，可单独调整字体、纸色与翻页方式。</p></div>
            <button class="link" :disabled="busy" aria-label="查看阅读与来源" @click="emit('change','reading')">阅读与来源<ArrowRight aria-hidden="true"/></button>
          </div>
          <footer class="preference-shortcuts">
            <h2>常用快捷键</h2>
            <div>搜索藏书<kbd>Ctrl K</kbd></div>
            <div>依次切换到最近、书架、漫画、写作、找书<kbd>Ctrl 1 – 5</kbd></div>
          </footer>
        </template>
        <template v-else-if="section==='reading'">
          <header class="preference-topic"><div>
            <h2>阅读与来源</h2><p>本地图书可直接阅读。需要在线找书或订阅更新时，再选择要使用的来源。</p>
          </div></header>
          <div class="preference-row">
            <div><h3>小说排版</h3><p>打开一本小说，点「排版」即可边看正文边调整。选择「仅本书」可为它保留独立设置。</p></div>
            <button :disabled="busy" @click="emit('open','shelf')">打开书架<ArrowRight aria-hidden="true"/></button>
          </div>
          <div class="preference-row">
            <div><h3>网络小说</h3><p>在「找书」中搜索已启用的来源。可离线保存的范围由各书源决定。</p></div>
            <button :disabled="busy" @click="emit('sources','find')">书源管理<ArrowRight aria-hidden="true"/></button>
          </div>
          <div class="preference-row">
            <div><h3>漫画</h3><p>在漫画阅读设置中调整翻页方向、画面布局和背景。联网来源默认关闭。</p></div>
            <div class="preference-actions">
              <button :disabled="busy" @click="emit('open','comics')">管理漫画<ArrowRight aria-hidden="true"/></button>
              <button :disabled="busy" @click="emit('sources','comics')">漫画源管理<ArrowRight aria-hidden="true"/></button>
            </div>
          </div>
        </template>
        <template v-else-if="section==='data'">
          <header class="preference-topic"><h2>数据与备份</h2></header>
          <slot name="data"/>
        </template>
        <template v-else>
          <header class="preference-topic"><h2>阅读与写作助手</h2></header>
          <slot name="models"/>
        </template>
      </div>
    </div>
  </main>
</template>

<style scoped>
.ink-window .ui.preferences{
  --prefs-y:clamp(26px,5.5vh,58px);--prefs-x:clamp(32px,4.1vw,72px);
  padding:0;overflow:hidden
}
.preference-layout{
  height:100%;display:grid;grid-template-columns:clamp(200px,17.3vw,268px) minmax(0,1fr);
  margin-inline:auto;max-width:1260px
}
.preference-sidebar{
  display:flex;flex-direction:column;gap:28px;overflow:auto;
  border-right:1px solid var(--ui-line);padding:var(--prefs-y) 22px var(--prefs-y) var(--folio-gutter)
}
.preferences .preference-sidebar h1{font:700 26px/1.4 var(--ink-serif)}
.preference-sidebar nav{display:grid;gap:5px;margin-left:-12px}
.preference-sidebar nav button{
  justify-content:start;background:transparent;border:0;border-left:2px solid transparent;border-radius:0;
  padding:11px 10px;font-size:15px;color:var(--ui-muted)
}
.preference-sidebar nav button:enabled:hover{background:var(--ui-hover);color:var(--ui-ink)}
.preference-sidebar nav button[aria-current]{
  background:var(--chosen);color:var(--ui-accent);border-left-color:currentColor;font-weight:600
}
.preference-sidebar small{margin-top:auto;font-size:12px}
.preference-content{
  overflow:auto;scrollbar-gutter:stable;overscroll-behavior:contain;
  display:flex;flex-direction:column;gap:clamp(20px,3vh,32px);min-width:0;
  padding:var(--prefs-y) var(--prefs-x);scroll-padding-block:12px 22px
}
.preference-content>*{flex:none}
.preference-topic,.preference-row{display:flex;justify-content:space-between;align-items:center;gap:18px}
.preferences .preference-topic h2{font:600 21px/1.65 var(--ink-serif)}
.preferences .read-topic h2,.preferences .preference-shortcuts h2,.preference-row h3{font:600 16px/1.5 var(--font-ui)}
.preferences .preference-topic p,.preferences .preference-row p{
  font-size:14px;line-height:1.8;margin:5px 0 0;color:var(--ui-muted);text-wrap:pretty
}
.preference-topic select{min-width:88px;width:auto;cursor:pointer;background-color:var(--ui-page)}
.theme-choice{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(16px,2vw,32px)}
.theme-choice label{display:grid;position:relative;gap:11px;cursor:pointer;min-width:0}
.theme-frame{display:block;border-radius:5px;border:1px solid var(--ui-line);overflow:hidden;transition:border-color var(--folio-tap)}
.theme-frame svg{display:block;width:100%}
.theme-frame .light{color:#222d29;background:#faf9f5}
.theme-frame .dark{color:#e2e7e2;background:#191e1c}
.theme-choice label:hover .theme-frame{border-color:var(--ui-muted)}
.theme-choice input:checked~.theme-frame{border-color:var(--ui-accent);box-shadow:0 0 0 1px var(--ui-accent)}
.theme-choice input:focus-visible~.theme-frame{outline:2px solid var(--ui-accent);outline-offset:4px}
.theme-choice label input[type=radio],.theme-choice label>svg{
  position:absolute;top:8px;right:8px;width:19px;height:19px;padding:0;cursor:pointer
}
.theme-choice label input[type=radio]{appearance:none;border:0;box-shadow:none;background:none}
.theme-choice label input[type=radio]:checked{background:var(--ui-accent);box-shadow:0 0 0 1px var(--ui-control)}
.theme-choice label>svg{pointer-events:none;color:var(--ui-on-accent);stroke-width:2.7;padding:2px}
.theme-label{display:flex;gap:12px;align-items:baseline;font-size:15px}
.theme-choice input:checked~.theme-label,.theme-label small{color:var(--ui-accent);font-weight:600}
.theme-label small{font-size:12px;font-weight:400}
.read-topic,.preference-shortcuts,.preference-row{border-top:1px solid var(--ui-line);padding-top:clamp(18px,3vh,30px)}
.preference-row p{max-width:34em}
.preference-row>div:first-child{flex:1}
.preference-actions{display:flex;flex-wrap:wrap;gap:9px;justify-content:end}
.preference-shortcuts{display:grid;gap:14px}
.preference-shortcuts div{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:14px;color:var(--ui-muted)}
.preference-shortcuts kbd{
  background:var(--ui-control);border:1px solid var(--ui-line);color:var(--ui-ink);white-space:nowrap;
  border-radius:3px;padding:2px 7px;font:500 12px/1.5 var(--font-ui)
}
@media(max-width:1060px){
  .ink-window .ui.preferences{--prefs-x:24px}
  .preference-layout{grid-template-columns:175px minmax(0,1fr)}
  .preference-sidebar{padding-inline:23px 14px}
  .preference-sidebar nav button{font-size:14px}
  .preference-actions{flex-direction:column}
  .preference-topic,.preference-row{gap:12px}
}
@media(max-height:679px){
  .ink-window .ui.preferences{--prefs-y:21px}
  .preference-content,.preference-sidebar{gap:16px}
  .theme-choice label,.preference-shortcuts{gap:9px}
  .read-topic,.preference-row,.preference-shortcuts{padding-top:16px}
}
@media(max-width:740px){
  .preference-layout{grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr)}
  .preference-sidebar{border-right:none;border-bottom:1px solid var(--ui-line);padding:8px 16px}
  .preferences .preference-sidebar h1,.preference-sidebar small{display:none}
  .preference-sidebar nav{display:flex;margin:0;overflow:auto}
  .preference-sidebar nav button{font-size:13px;padding:6px 8px;border-left:none;border-bottom:2px solid transparent}
  .preference-sidebar nav button[aria-current]{border-bottom-color:currentColor}
  .preference-topic,.preference-row{align-items:start;flex-wrap:wrap}
  .preference-row>div:first-child{min-width:min(220px,100%)}
}
</style>
