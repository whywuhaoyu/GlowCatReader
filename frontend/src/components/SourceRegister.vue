<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {dateLabel} from '../online'
import {accessName,familyName,health,offline,type Entry} from '../source_center'
import {privacy} from '../privacy'

const props=defineProps<{
  shown:Entry[];locked:boolean;runs:Map<string,{phase:string;ms?:number;error?:string}>
}>()
const emit=defineEmits<{toggle:[row:Entry];inspect:[row:Entry];test:[row:Entry];browse:[row:Entry]}>()
const chosen=ref('')
const site=computed(()=>props.shown.find(row=>row.key===chosen.value)??props.shown[0])
const run=computed(()=>props.runs.get(site.value?.key))
const side=ref<HTMLElement>()
watch(()=>site.value?.key,()=>side.value?.scrollTo(0,0))
function state(row:Entry){
  const current=props.runs.get(row.key)
  return current?.phase||(current?.error?'待复核':health(row))
}
function format(date?:string){
  if(!date||!Number.isFinite(Date.parse(date)))return '—'
  return dateLabel(date).replace(/\//g,'.')
}
</script>

<template>
  <section class="register" v-if="site" aria-label="来源可用性与范围">
    <div class="register-body">
      <div class="register-head">
        <span>来源名称</span><span class="register-type">内容类型</span><span class="register-time">最近检查</span><span>当前可用范围</span><span>启用</span>
      </div>
      <article class="source-item register-item" v-for="row in shown" :key="row.key" :class="{selected:row.key===site.key}">
        <button class="register-line" :aria-pressed="row.key===site.key" :title="row.name" @click="chosen=row.key" @dblclick="emit('inspect',row)">
          <strong>{{row.name}}</strong>
          <span class="register-type">{{familyName[row.family]}}<template v-if="row.rating==='adult'"> · 成人向</template><template v-else-if="row.genres?.length"> · {{row.genres[0]}}</template></span>
          <span class="register-time">{{format(row.test?.checked)}}</span>
          <span :class="{'harbor-error':row.test?.error||runs.get(row.key)?.error}">{{state(row)}}</span>
        </button>
        <button class="source-toggle tile-toggle" role="switch" :aria-checked="row.enabled" :disabled="locked"
          :aria-label="(row.enabled?'停用 ':'启用 ')+row.name" @click="chosen=row.key;emit('toggle',row)"><span/></button>
      </article>
    </div>
    <aside ref="side" class="register-summary" aria-label="当前来源">
      <h2>{{site.name}}</h2>
      <small>{{state(site)}}{{site.rating==='adult'?' · 成人向':''}}</small>
      <dl>
        <div><dt>检索</dt><dd>{{site.platform?'仅官网':site.discovery==='fixed'?'固定书目':site.discovery==='catalog'?'目录筛选':'站内检索'}}</dd></div>
        <div><dt>阅读</dt><dd>{{accessName[site.access]}}</dd></div>
        <div><dt>离线</dt><dd>{{offline(site)?'已允许':site.platform?'不支持':'未授权'}}</dd></div>
        <div v-if="site.test?.checked"><dt>检测</dt><dd>{{format(site.test.checked)}}</dd></div>
      </dl>
      <p v-if="run?.error||site.test?.error" class="harbor-error"><b>最近一次失败</b>{{run?.error||site.test?.error}}</p>
      <p v-else-if="site.test?.stage">{{site.test.stage}}</p>
      <button v-if="(!site.platform||site.builtin)&&(site.rating!=='adult'||site.enabled)" class="primary"
        :disabled="locked||privacy.localOnly" @click="emit('test',site)">只检查该来源</button>
      <button v-if="site.enabled" :disabled="locked||privacy.localOnly" @click="emit('browse',site)">{{site.platform?'打开官网':'浏览作品'}}</button>
      <button class="link" @click="emit('inspect',site)">查看详情</button>
    </aside>
  </section>
</template>

<style scoped>
.register{--space:clamp(14px,2.1vw,34px);--rule:1px solid var(--ui-line);display:grid;grid-template-columns:minmax(0,1fr) clamp(210px,25%,340px);gap:var(--space);align-items:start}
.register-body{min-width:0;--columns:minmax(0,1.35fr) minmax(0,1fr) minmax(106px,.94fr) minmax(85px,.82fr)}
.register-head,.register-item{display:grid;grid-template-columns:minmax(0,1fr) 34px;column-gap:14px;align-items:center;border-bottom:var(--rule);padding-inline:14px}
.register-head{grid-template-columns:var(--columns) 34px;position:sticky;top:0;background:var(--ui-page);font-weight:600;font-size:clamp(14px,calc(1.16vw * var(--font-scale)),19px);min-height:50px;z-index:2}
.register-item:has(.register-line:hover){background:var(--ui-hover)}
.register-item.selected{background:color-mix(in srgb,var(--ui-accent) 12%,var(--ui-page))}
.register-item .register-line{display:grid;grid-template-columns:var(--columns);gap:14px;align-items:center;min-width:0;min-height:clamp(54px,8.45vh,78px);padding:6px 0;text-align:left;color:var(--ui-ink);box-shadow:none;background:none;border:0;font-size:clamp(15px,calc(1.28vw * var(--font-scale)),21px)}
.register-line>*{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.register-line strong{font-weight:520}
.register-line .register-time{font-variant-numeric:tabular-nums;font-size:.93em}
.register-summary{position:sticky;top:0;min-width:0;border-left:var(--rule);padding:12px 0 12px var(--space);max-height:calc(100vh - 240px);overflow:auto;overflow-wrap:anywhere;scrollbar-width:thin}
.register-summary h2{font:650 clamp(22px,2vw,32px)/1.4 var(--ink-serif);margin:0 0 8px}
.register-summary small{color:var(--ui-muted);font-size:14px}
.register-summary dl{font-size:clamp(15px,calc(1.24vw * var(--font-scale)),19px);margin:22px 0;border-top:var(--rule)}
.register-summary dl div{display:flex;flex-wrap:wrap;justify-content:space-between;gap:5px 12px;border-bottom:var(--rule);padding:12px 0}
.register-summary dd{margin:0;color:var(--ui-accent)}
.register-summary p{font-size:14px;line-height:1.7;margin:0 0 20px}
.register-summary b{display:block}
.register-summary button{width:100%;margin-bottom:9px;padding:9px}
:root[data-density=compact] .register-line{min-height:38px}
@container source-width (max-width:1000px){
 .register-body{--columns:minmax(0,1.35fr) minmax(0,1fr) minmax(85px,.8fr)}
 .register-time{display:none}
}
@container source-width (max-width:775px){
 .register-body{--columns:minmax(0,1.5fr) minmax(82px,.9fr)}
 .register-summary{padding-top:5px;max-height:calc(100vh - 200px)}
 .register-summary dl{margin:12px 0}
 .register-summary dl div{padding:8px 0}
 .register-type{display:none}
 .register-head,.register-item{padding-inline:6px}
}
@container source-width (max-width:536px){
 .register{grid-template-columns:minmax(0,1fr)}
 .register-summary{grid-row:1;position:static;padding:6px 0;border:0;border-bottom:var(--rule)}
 .register-summary button{width:auto;margin-inline-end:6px}
}
</style>
