<script lang="ts">
import {BookOpen, BookOpenText, Compass, Network, Download, History, PanelsTopLeft, PenLine, Plus, Search, Settings, Smartphone} from 'lucide-vue-next'

// 导航本身也是 Ctrl + 数字 的顺序。阅读和创作时整栏收起。
export const windowTabs = [
  {id:'recent',name:'最近',icon:History},
  {id:'shelf',name:'书架',icon:BookOpen},
  {id:'comics',name:'漫画',icon:PanelsTopLeft},
  {id:'writing',name:'写作',icon:PenLine},
  {id:'find',name:'发现',icon:Compass}
] as const
export type WindowTab=typeof windowTabs[number]['id']|'settings'|'sources'|'downloads'
</script>

<script setup lang="ts">
import logo from '../desk-mark.svg?inline'

defineProps<{active:WindowTab;disabled:boolean;canImport:boolean}>()
const emit=defineEmits<{navigate:[page:WindowTab];search:[];import:[];phone:[];blind:[]}>()
</script>

<template>
  <nav class="folio-masthead" aria-label="导航">
    <div class="desk-rail">
      <div class="folio-nameplate"><img :src="logo" alt=""><b>光猫阅读</b></div>
      <div class="main-links">
        <button v-for="(item,i) in windowTabs" :key="item.id" class="nav-link"
          :aria-label="item.name" :aria-current="item.id===active?'page':undefined" :aria-keyshortcuts="'Control+'+(i+1)"
          :title="item.name+'　Ctrl + '+(i+1)" :disabled="disabled" @click="emit('navigate',item.id)">
          <component :is="item.icon"/><span>{{item.name}}</span>
        </button>
      </div>
      <div class="desk-foot">
        <button v-if="active!=='recent'" class="quick-search" aria-label="搜索藏书" aria-keyshortcuts="Control+k"
          title="搜索藏书　Ctrl + K" :disabled="disabled" @click="emit('search')">
          <Search/><span>搜索</span><kbd>Ctrl K</kbd>
        </button>
        <button class="nav-link source-link" title="来源中心" aria-label="来源中心"
          :aria-current="active==='sources'?'page':undefined" :disabled="disabled" @click="emit('navigate','sources')">
          <Network/><span>来源<span class="full-name">中心</span></span>
        </button>
        <button class="nav-link download-link" title="下载管理" aria-label="下载管理"
          :aria-current="active==='downloads'?'page':undefined" :disabled="disabled" @click="emit('navigate','downloads')">
          <Download/><span>下载<span class="full-name">管理</span></span>
        </button>
        <button class="nav-link settings-link" title="偏好设置" aria-label="设置"
          :aria-current="active==='settings'?'page':undefined" :disabled="disabled" @click="emit('navigate','settings')">
          <Settings/><span><span class="full-name">偏好</span>设置</span>
        </button>
      </div>
    </div>
    <div v-if="active==='recent'" class="mast-actions">
      <button class="quick-search" aria-label="搜索藏书" aria-keyshortcuts="Control+k"
        title="搜索书名、作者、来源或漫画　Ctrl + K" :disabled="disabled" @click="emit('search')">
        <Search/><span>书名、作者或来源</span><kbd>Ctrl K</kbd>
      </button>
      <button class="desk-blind" title="先读几段本地藏书，再揭晓书名" :disabled="disabled||!canImport" @click="emit('blind')">
        <BookOpenText/>盲读一页
      </button>
      <button class="desk-phone" title="通过同一 Wi-Fi 从手机传书" :disabled="disabled||!canImport" @click="emit('phone')">
        <Smartphone/>手机传书
      </button>
      <button class="desk-import" :disabled="disabled||!canImport" title="选择本地图书导入" @click="emit('import')">
        <Plus/>导入
      </button>
    </div>
  </nav>
</template>

<style scoped>
/* 两块区域直接参与窗口的网格布局，进入正文时不保留占位。 */
.folio-masthead{display:contents}
.desk-rail{
  grid-area:1/1/3/2;width:var(--folio-rail);min-height:0;overflow:auto;
  display:flex;flex-direction:column;gap:clamp(12px,1.7vh,18px);
  padding:0 8px 8px;border-right:1px solid var(--ui-line);background:var(--nav-bg);
}
.folio-nameplate{
  flex:none;display:flex;align-items:center;justify-content:center;gap:10px;height:var(--folio-bar);
  padding-top:4px;font:700 19px/1.25 var(--ink-serif);letter-spacing:.05em;white-space:nowrap;
}
.folio-nameplate img{width:27px;height:27px}
:root[data-theme=dark] .folio-nameplate img{filter:brightness(1.85) saturate(.58)}
.main-links,.desk-foot{display:flex;flex-direction:column;gap:4px}
.desk-foot{margin-top:auto;padding-top:15px;border-top:1px solid var(--ui-line)}
.folio-masthead button{
  display:flex;align-items:center;gap:12px;flex:none;white-space:nowrap;letter-spacing:.04em;
  font:500 15px/1.4 var(--font-ui);min-height:0;height:38px;color:var(--ui-ink);cursor:pointer;
  padding:0 14px;margin:0;border:0;border-radius:4px;background:none;box-shadow:none;
  transition:color var(--folio-tap),background-color var(--folio-tap);
}
.folio-masthead svg{width:19px;height:19px;flex:none;stroke-width:1.75}
.folio-masthead button:disabled{opacity:.55;cursor:default}
.folio-masthead button:focus-visible{outline:2px solid var(--ui-focus);outline-offset:-2px}
.folio-masthead button:enabled:hover{color:var(--ui-accent);background:var(--ui-hover)}
.folio-masthead [aria-current],.folio-masthead button:enabled:active{
  background:color-mix(in srgb,var(--ui-accent) 12%,var(--nav-bg));color:var(--ui-accent);font-weight:650
}
.desk-rail button{justify-content:flex-start;color:color-mix(in srgb,var(--ui-ink) 82%,var(--nav-bg))}
.desk-rail .nav-link{position:relative}
.desk-rail .nav-link::before{
  content:'';position:absolute;left:0;width:3px;height:21px;border-radius:1px;
  background:var(--ui-accent);transform:scaleY(0);transition:transform var(--folio-move)
}
.desk-rail button[aria-current]::before{transform:scaleY(1)}
.desk-foot button{font-size:14px;gap:11px;height:37px}
.quick-search kbd{font:12px var(--font-ui);margin-left:auto;letter-spacing:0;color:var(--ui-muted)}
.mast-actions{
  grid-area:1/2/2/3;display:flex;align-items:center;justify-content:space-between;
  height:var(--folio-bar);padding:0 max(var(--folio-gutter),calc((100% - var(--folio-measure))/2));
  padding-top:clamp(8px,1.6vh,16px);gap:clamp(6px,1vw,16px);min-width:0;
}
.mast-actions button{height:35px;font-size:14px;gap:10px}
.mast-actions .quick-search{
  font-weight:400;letter-spacing:.015em;border-radius:4px;justify-content:flex-start;
  background:var(--nav-bg);padding:0 12px;width:clamp(246px,30vw,380px);color:var(--ui-muted);
}
.mast-actions .quick-search svg{color:var(--ui-ink)}
.mast-actions kbd{font-size:13px;margin:0 0 0 6px}
.mast-actions :is(.desk-blind,.desk-phone){gap:7px;padding:0 9px}
.mast-actions .desk-blind{margin-left:auto}
.mast-actions .desk-import{background:var(--ui-accent);color:var(--ui-on-accent);gap:6px}
.mast-actions .desk-import:enabled:hover{background:var(--ui-accent);color:var(--ui-on-accent);filter:brightness(1.1)}
.mast-actions .desk-import:focus-visible{outline:2px solid var(--ui-focus);outline-offset:3px}
@media(max-width:850px){
  .mast-actions .quick-search{width:auto;min-width:36px;flex:1 1 200px;max-width:246px}
  .mast-actions .quick-search span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .mast-actions kbd{display:none}
}
@media(max-width:600px){
  .mast-actions button:is(.desk-phone,.desk-blind,.desk-import){gap:0;padding:0 6px}
  .mast-actions button:not(.quick-search) svg,.mast-actions .quick-search span{display:none}
  .mast-actions .quick-search{flex:0 0 36px;padding:0;justify-content:center}
}
:root[data-navigation=icons] .folio-masthead .desk-rail{padding:0 7px 10px;gap:12px}
:root[data-navigation=icons] .desk-rail :is(button>span,kbd,.folio-nameplate b){display:none}
:root[data-navigation=icons] .desk-rail .folio-nameplate{height:56px}
:root[data-navigation=icons] .desk-rail button{height:40px;padding:0;justify-content:center;align-items:center}
@media(max-width:1179px){
  .desk-rail{padding:0 6px 10px;gap:15px}
  .folio-nameplate{height:72px;flex-direction:column;gap:6px;font-size:12px;letter-spacing:0}
  .folio-nameplate img{width:24px;height:24px}
  .main-links,.desk-foot{gap:4px}
  .desk-rail button{height:54px;flex-direction:column;justify-content:center;gap:4px;font-size:12px;padding:0}
  .desk-rail :is(kbd,.full-name){display:none}
  .desk-foot{padding-top:8px}
}
@media(max-width:1179px) and (max-height:690px){
  .desk-rail{gap:6px}.desk-rail button{height:45px}.desk-foot{padding-top:6px}
  .folio-nameplate{height:61px}.main-links,.desk-foot{gap:2px}
}
@media(max-height:560px){
  .desk-rail{gap:5px;padding-bottom:4px}
  .main-links,.desk-foot{gap:1px}
  .desk-rail button{height:44px;gap:2px}
  .desk-rail svg{width:17px;height:17px}
  .folio-nameplate{height:58px;padding-top:0}
}
</style>
