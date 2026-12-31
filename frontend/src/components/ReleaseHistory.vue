<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUpRight,Copy,Search,X} from 'lucide-vue-next'
import {buildVersion,currentRelease,releaseHistory} from '../releases'
import logo from '../../../desktop/loading/icon.svg?inline'

const version=defineModel<string>('version',{required:true})
const filter=defineModel<string>('filter',{required:true})
const emit=defineEmits<{visit:[page:'study'|'covers'|'privacy'|'data']}>()
const search=ref<HTMLInputElement>(),copyNote=ref('')
function collectionGuide(lines:string[]){
  return lines.some(line=>line.includes('藏书卡'))?'私人藏书可从书架或漫画架的「更多操作」进入，选择「藏书卡与套书」。':''
}
const visible=computed(()=>{
  const q=filter.value.trim().toLowerCase()
  return releaseHistory.filter(row=>('v'+row.version+' '+row.date+' '+row.lines.join(' ')+' '+collectionGuide(row.lines)).toLowerCase().includes(q))
})
const active=computed(()=>visible.value.find(row=>row.version===version.value)||visible.value[0])
const groups=computed(()=>{
  const byTitle=new Map<string,string[]>()
  for(const line of active.value?.lines||[]){
    const title=/迁移|升级前|旧资料|恢复前|换机/.test(line)?'迁移与提醒':
      /^(修复|解决|修正)|故障|错误|异常|失败|丢失|错位/.test(line)?'修复':
      /新增|新加入|支持|增加|首次/.test(line)?'新增':'改进'
    if(!byTitle.has(title))byTitle.set(title,[])
    byTitle.get(title)!.push(line)
  }
  return ['新增','改进','修复','迁移与提醒'].filter(title=>byTitle.has(title)).map(title=>({title,lines:byTitle.get(title)!}))
})
const topics=computed(()=>active.value?.lines.join(' ')||'')
async function copy(){
  try{
    await navigator.clipboard.writeText('光猫阅读 GlowCat Reader v'+buildVersion+(currentRelease?.date?' · '+currentRelease.date:''))
    copyNote.value='版本信息已复制'
  }catch{copyNote.value='未能复制，请选中上方版本信息手动复制。'}
}
</script>
<template>
  <section class="release-info" aria-label="软件版本">
    <img :src="logo" alt="">
    <div class="version"><h2>光猫阅读 <small>GlowCat Reader</small></h2>
      <p>当前版本 v{{buildVersion}}　{{currentRelease?.date||'发布日期未记录'}}</p>
    </div>
    <button data-pref="version" @click="copy"><Copy/>复制版本信息</button>
    <button class="primary" @click="filter='';version=buildVersion;$nextTick(()=>search?.focus())">查看当前版更新</button>
    <small v-if="copyNote" role="status">{{copyNote}}</small>
  </section>
  <section class="release-history" aria-label="离线更新记录">
    <header><h2>更新记录</h2>
      <div class="field-search"><Search/>
        <input ref="search" type="search" aria-label="查找版本号或关键词" data-pref="history" placeholder="版本号或关键词" v-model="filter"
          @keydown.esc.stop="filter=''">
        <button v-if="filter" class="compact" aria-label="清空版本搜索" @click="filter='';search?.focus()"><X/></button>
      </div>
    </header>
    <p v-if="!active" role="status">本机更新记录中没有匹配项。<button class="link" @click="filter=''">查看全部版本</button></p>
    <div v-else class="release-body">
      <nav aria-label="版本目录">
        <button v-for="row in visible" :key="row.version" :data-version="row.version"
          :aria-current="active.version===row.version?'true':undefined" @click="version=row.version">
          v{{row.version}}<small v-if="row.version===buildVersion">当前</small>
        </button>
      </nav>
      <article>
        <header><h3>v{{active.version}}</h3><span>{{active.date||'发布日期未记录'}}</span></header>
        <div class="actions">
          <button v-if="/装帧|封面工坊/.test(topics)" class="link" data-go="covers" @click="emit('visit','covers')">去看看装帧<ArrowUpRight/></button>
          <button v-if="/书房|陈列/.test(topics)" class="link" data-go="study" @click="emit('visit','study')">去看看书房<ArrowUpRight/></button>
          <button v-if="/隐私|无痕/.test(topics)" class="link" data-go="privacy" @click="emit('visit','privacy')">隐私与记录<ArrowUpRight/></button>
          <button v-if="/备份|迁移/.test(topics)" class="link" data-go="data" @click="emit('visit','data')">数据与备份<ArrowUpRight/></button>
        </div>
        <p v-if="collectionGuide(active.lines)">{{collectionGuide(active.lines)}}</p>
        <section v-for="group in groups" :key="group.title">
          <h4>{{group.title}}</h4><ul><li v-for="line in group.lines" :key="line">{{line}}</li></ul>
        </section>
      </article>
    </div>
  </section>
</template>
<style scoped>
.release-info,.release-history header,.actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
.release-info{padding-block:16px;border-block:1px solid var(--ui-line)}
.release-info img{width:44px;height:44px}
.version{margin-right:auto;user-select:text}
.version h2,.release-history h2,.release-history h3{font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.version p,.version small,.release-history header span{color:var(--ui-muted);font:400 calc(13px * var(--font-scale))/1.6 var(--font-ui)}
.release-info>small{flex-basis:100%}
.release-history{container-type:inline-size}
.release-history header{justify-content:space-between;margin-bottom:12px}
.release-history .field-search{flex:0 1 270px;display:flex;align-items:center;border:1px solid var(--ui-line);padding:0 8px;min-width:0;gap:8px;background:var(--ui-control)}
.release-history .field-search input{border:0;background:none;min-width:0;flex:1;padding:4px 0}
.field-search:focus-within{outline:2px solid var(--ui-focus)}
.release-history .field-search button{min-width:28px;padding:2px}
.release-body{display:grid;grid-template-columns:9em minmax(0,1fr);gap:24px}
.release-body nav{display:flex;flex-direction:column;gap:4px}
.release-body nav button{font-variant-numeric:tabular-nums;justify-content:space-between;min-height:36px;border-color:transparent;background:none}
.release-body nav button:hover{background:var(--ui-hover)}
.release-body nav button[aria-current]{background:var(--chosen);color:var(--ui-accent);box-shadow:inset 3px 0 var(--ui-accent)}
.release-body article{padding-inline-start:24px;border-inline-start:1px solid var(--ui-line);user-select:text}
.release-body h4{color:var(--ui-accent);margin:16px 0 4px}
.release-body ul{padding-inline-start:1.25em;margin:0;line-height:1.8;text-wrap:pretty}
.release-body li+li{margin-top:6px}
.release-body .actions button{padding-inline:0}
@container (max-width:660px){
  .release-body{grid-template-columns:1fr;gap:16px}
  .release-body nav{flex-direction:row;flex-wrap:wrap}
  .release-body article{padding:0;border:0}
}
</style>
