<script setup lang="ts">
import {ArrowLeft,LibraryBig,Shield} from 'lucide-vue-next'
import {inPrivate,shield,type Family} from '../privacy'

const props=defineProps<{section:'updates'|'downloads';family:Family;disabled?:boolean}>()
const emit=defineEmits<{peer:[];switch:[next:'discover'|'updates'|'downloads'|'sources']}>()
</script>

<template>
  <header class="ui harbor queue-bar">
    <template v-if="section==='downloads'">
      <h1>下载管理</h1>
      <nav class="top-tabs" aria-label="下载内容类型">
        <button v-for="(title,k) in {novel:'小说',comic:'漫画'}" :key="k" :aria-current="family===k?'page':undefined"
          :disabled="disabled" @click="family!==k&&emit('peer')">{{title}}</button>
      </nav>
      <span class="queue-fill"/>
      <button class="link" :disabled="disabled" @click="emit('switch','updates')">我的追更</button>
      <button class="link" :disabled="disabled" @click="emit('switch','discover')">发现{{family==='novel'?'小说':'漫画'}}</button>
    </template>
    <template v-else>
      <button class="link" :disabled="disabled" @click="emit('switch','discover')"><ArrowLeft/>发现{{family==='novel'?'小说':'漫画'}}</button>
      <nav class="top-tabs" aria-label="追更内容类型">
        <button v-for="(title,k) in {novel:'小说追更',comic:'漫画追更'}" :key="k" :aria-current="family===k?'page':undefined"
          :disabled="disabled" @click="family!==k&&emit('peer')">{{title}}</button>
      </nav>
      <span class="queue-fill"/>
      <button class="link" :disabled="disabled" @click="emit('switch','downloads')">下载管理</button>
    </template>
    <button class="link" :disabled="disabled" @click="emit('switch','sources')"><LibraryBig/>来源中心</button>
    <button class="link" :aria-pressed="inPrivate" :disabled="disabled||shield" @click="inPrivate=!inPrivate"
      :title="(inPrivate?'退出':'进入')+'私密'+(props.section==='updates'?'追更':'下载')"><Shield/>{{inPrivate?'退出私密':'私密'}}</button>
  </header>
</template>

<style scoped>
.queue-bar{
  display:flex;flex:none;align-items:center;gap:clamp(14px,1.7vw,30px);flex-wrap:wrap;margin-inline:var(--folio-inset,32px);
  min-height:66px;border-bottom:1px solid var(--ui-line);padding-block:4px 0
}
.queue-bar>h1{font:600 calc(22px * var(--font-scale))/1.35 var(--ink-serif);margin:0 8px 0 0;letter-spacing:.04em}
.queue-bar .top-tabs{flex:none;border:0;gap:24px;align-self:stretch}
.queue-bar .top-tabs button{font-size:calc(15px * var(--font-scale))}
.queue-fill{flex:1}
.queue-bar .link{min-height:34px;color:var(--ui-muted);font-size:calc(14px * var(--font-scale));gap:6px;padding:4px 0}
.queue-bar .link:hover,.queue-bar .link[aria-pressed="true"]{color:var(--ui-accent)}
@media(max-width:1050px){.queue-bar{min-height:54px;gap:4px 14px;margin-inline:22px}.queue-bar .top-tabs{gap:16px}.queue-bar .link{font-size:13px}}
@media(max-width:830px){.queue-bar{margin-inline:14px}.queue-bar>h1{margin-right:0;font-size:18px}.queue-bar .link svg{display:none}.queue-bar .top-tabs button{font-size:14px}}
</style>
