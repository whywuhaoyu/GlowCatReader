<script setup lang="ts">
import {BookOpen,Clock3,Images,Library} from 'lucide-vue-next'
import {appearance} from '../appearance'
import Cover from './Cover.vue'

// 固定样书只反映界面排版，不读取书架、最近打开或个人进度。
const examples=[
  {title:'雾港来信',author:'林屿',series:'coast'},
  {title:'山林手记',author:'方白',series:'wash'},
  {title:'长日短笺',author:'顾和',series:'petal'}
] as const
</script>
<template>
  <aside class="appearance-proof" aria-label="书架外观示例">
    <h2>书架预览</h2>
    <div class="preview-window" :class="{icons:appearance.navigation==='icons',condensed:appearance.density==='compact'}" aria-hidden="true">
      <div class="preview-spine">
        <span><Clock3/><span>最近</span></span>
        <span><Library/><span>书架</span></span>
        <span><Images/><span>漫画</span></span>
      </div>
      <div class="preview-sheet">
        <strong>全部藏书</strong>
        <div v-for="row in examples" :key="row.title" class="preview-entry">
          <Cover :book="{title:row.title,author:row.author,format:'txt',cover_url:null}" :preview="{series:row.series}"/>
          <span>{{row.title}}<small>{{row.author}}</small></span>
        </div>
      </div>
    </div>
    <p><BookOpen aria-hidden="true"/>正文纸色和字号可在「小说阅读」中单独设置。</p>
  </aside>
</template>
<style scoped>
.appearance-proof{display:grid;min-width:0;align-content:start;gap:14px}
.appearance-proof h2{font:600 var(--desk-subtitle)/1.45 var(--ink-serif);letter-spacing:.02em}
.preview-window{
 display:grid;grid-template-columns:auto minmax(0,1fr);overflow:hidden;
 color:var(--ui-ink);border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-page)
}
.preview-spine{display:grid;align-content:start;gap:6px;padding:16px 10px;background:var(--nav-bg);border-right:1px solid var(--ui-line)}
.preview-spine>span{display:flex;align-items:center;gap:9px;min-height:36px;padding:6px 10px;font:500 var(--desk-size)/1.5 var(--font-ui)}
.preview-spine>span:nth-child(2){color:var(--ui-accent);background:var(--chosen);border-radius:4px}
.icons .preview-spine>span span{display:none}
.appearance-proof svg{width:16px;height:16px;flex:none}
.preview-sheet{min-width:0;padding:18px 22px 8px}
.preview-sheet strong{display:block;font:600 var(--desk-book)/1.6 var(--ink-serif);padding-block:0 8px;border-bottom:1px solid var(--ui-line)}
.preview-entry{display:flex;align-items:center;padding:12px 0;gap:16px}
.preview-entry+.preview-entry{border-top:1px solid var(--ui-line)}
.preview-entry>.ink-book-cover{flex:none;width:48px;box-shadow:2px 3px 6px #18130b25}
.preview-entry>span{font:500 var(--desk-size)/1.6 var(--font-ui)}
.preview-entry small{display:block;font-size:var(--desk-small);color:var(--ui-muted);margin-top:3px}
.appearance-proof p{display:flex;align-items:baseline;gap:8px;font:400 var(--desk-small)/1.65 var(--font-ui);color:var(--ui-muted);margin:0;text-wrap:pretty}
.appearance-proof p svg{align-self:flex-start;margin-top:2px}
.condensed .preview-entry{padding-block:7px}
.condensed .preview-entry>.ink-book-cover{width:42px}
.condensed .preview-spine{gap:2px}
</style>
