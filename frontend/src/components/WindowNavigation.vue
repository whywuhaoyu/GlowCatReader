<script lang="ts">
import {BookOpen, Compass, History, PanelsTopLeft, PenLine, Plus, Search, Settings} from 'lucide-vue-next'

// 导航本身也是 Ctrl + 数字 的顺序。阅读和创作时整栏收起。
export const windowTabs = [
  {id:'recent',name:'最近',icon:History},
  {id:'shelf',name:'书架',icon:BookOpen},
  {id:'comics',name:'漫画',icon:PanelsTopLeft},
  {id:'writing',name:'写作',icon:PenLine},
  {id:'find',name:'找书',icon:Compass}
] as const
export type WindowTab=typeof windowTabs[number]['id']|'settings'
</script>

<script setup lang="ts">
import logo from '../desk-mark.svg?inline'

defineProps<{active:WindowTab;disabled:boolean;canImport:boolean}>()
const emit=defineEmits<{navigate:[page:WindowTab];search:[];import:[]}>()
</script>

<template>
  <nav class="folio-masthead" aria-label="导航">
    <div class="desk-rail">
      <div class="folio-nameplate"><img :src="logo" alt=""><b>光猫阅读</b></div>
      <div class="main-links">
        <button v-for="(item,i) in windowTabs" :key="item.id" class="nav-link"
          :aria-current="item.id===active?'page':undefined" :aria-keyshortcuts="'Control+'+(i+1)"
          :title="item.name+'　Ctrl + '+(i+1)" :disabled="disabled" @click="emit('navigate',item.id)">
          <component :is="item.icon"/><span>{{item.name}}</span>
        </button>
      </div>
      <div class="desk-foot">
        <button v-if="active!=='recent'" class="quick-search" aria-label="搜索藏书" aria-keyshortcuts="Control+k"
          title="搜索藏书　Ctrl + K" :disabled="disabled" @click="emit('search')">
          <Search/><span>搜索</span><kbd>Ctrl K</kbd>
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
  display:flex;flex-direction:column;gap:clamp(20px,4vh,45px);
  padding:0 13px 17px;border-right:1px solid var(--ui-line);background:var(--ui-page);
}
.folio-nameplate{
  flex:none;display:flex;align-items:center;justify-content:center;gap:9px;height:var(--folio-bar);
  padding-top:9px;font:700 19px/1.25 var(--ink-serif);letter-spacing:.05em;white-space:nowrap;
}
.folio-nameplate img{width:27px;height:27px}
:root[data-theme=dark] .folio-nameplate img{filter:brightness(1.85) saturate(.58)}
.main-links,.desk-foot{display:flex;flex-direction:column;gap:6px}
.desk-foot{margin-top:auto;padding-top:15px;border-top:1px solid var(--ui-line)}
.folio-masthead button{
  display:flex;align-items:center;gap:14px;flex:none;white-space:nowrap;letter-spacing:.04em;
  font:500 15px/1.4 var(--font-ui);min-height:0;height:44px;color:var(--ui-ink);cursor:pointer;
  padding:0 14px;margin:0;border:0;border-radius:4px;background:none;box-shadow:none;
  transition:color var(--folio-tap),background-color var(--folio-tap);
}
.folio-masthead svg{width:19px;height:19px;flex:none;stroke-width:1.75}
.folio-masthead button:disabled{opacity:.55;cursor:default}
.folio-masthead button:focus-visible{outline:2px solid var(--ui-focus);outline-offset:-2px}
.folio-masthead button:enabled:hover{color:var(--ui-accent);background:var(--ui-hover)}
.folio-masthead [aria-current],.folio-masthead button:enabled:active{
  background:color-mix(in srgb,var(--chosen) 73%,var(--ui-page));color:var(--ui-accent);font-weight:650
}
.main-links .nav-link{position:relative}
.main-links .nav-link::before{
  content:'';position:absolute;left:0;width:3px;height:19px;border-radius:1px;
  background:var(--ui-accent);transform:scaleY(0);transition:transform var(--folio-move)
}
.main-links button[aria-current]::before{transform:scaleY(1)}
.desk-foot button{font-size:14px;color:var(--ui-muted);gap:11px;height:39px}
.quick-search kbd{font:12px var(--font-ui);margin-left:auto;letter-spacing:0;color:var(--ui-muted)}
.mast-actions{
  grid-area:1/2/2/3;display:flex;align-items:center;justify-content:space-between;
  height:var(--folio-bar);padding:0 max(var(--folio-gutter),calc((100% - var(--folio-measure))/2));
  border-bottom:1px solid var(--ui-line);gap:24px;
}
.mast-actions button{height:35px;font-size:14px;gap:10px}
.mast-actions .quick-search{
  font-weight:400;letter-spacing:.015em;border-radius:0;
  border-bottom:1px solid color-mix(in srgb,var(--ui-muted) 40%,transparent);
  padding:0 0 0 4px;width:clamp(249px,25vw,350px);color:var(--ui-muted);
}
.mast-actions .quick-search svg{color:var(--ui-ink)}
.mast-actions kbd{border:1px solid var(--ui-line);padding:1px 6px}
.mast-actions .desk-import{border:1px solid color-mix(in srgb,var(--ui-muted) 45%,transparent);gap:6px}
@media(max-width:1179px){
  .desk-rail{padding:0 6px 10px;gap:15px}
  .folio-nameplate{height:72px;flex-direction:column;gap:6px;font-size:12px;letter-spacing:0}
  .folio-nameplate img{width:24px;height:24px}
  .main-links,.desk-foot{gap:4px}
  .desk-rail button{height:54px;flex-direction:column;justify-content:center;gap:4px;font-size:12px;padding:0}
  .desk-rail :is(kbd,.full-name){display:none}
  .desk-foot{padding-top:8px}
}
@media(max-height:560px){
  .desk-rail{gap:5px;padding-bottom:4px}
  .main-links,.desk-foot{gap:1px}
  .desk-rail button{height:44px;gap:2px}
  .desk-rail svg{width:17px;height:17px}
  .folio-nameplate{height:58px;padding-top:0}
}
</style>
