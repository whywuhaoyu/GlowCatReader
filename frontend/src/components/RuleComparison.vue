<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {X} from 'lucide-vue-next'
import {entryMap} from '../source_center'
import {ratingNames} from '../privacy'
import type {RuleRow} from '../online'

const props=defineProps<{row:RuleRow;targets:NonNullable<RuleRow['targets']>;prefix:string}>()
const emit=defineEmits<{close:[]}>()
const dialog=ref<HTMLDialogElement>()
const target=ref(props.row.targetId||props.targets[0]?.id||'')
const current=computed(()=>{
  if(!props.targets.some(v=>v.id===target.value))return
  return entryMap.value.get(props.prefix+target.value)
})
const labels:Record<string,string>={
  searchUrl:'检索地址',glowExplore:'分类目录',ruleSearch:'检索',ruleExplore:'发现',ruleBookInfo:'详情',
  ruleToc:'章节',ruleContent:'正文或图页',imageDomains:'图像域名',rules:'站点规则',domains:'图像域名',
  bookList:'作品列表',bookUrl:'详情地址',name:'名称',intro:'简介',coverUrl:'封面',author:'作者',lastChapter:'最新章节',
  chapterList:'章节列表',chapterName:'章节名',chapterUrl:'章节地址',nextTocUrl:'目录下一页',nextContentUrl:'内容下一页',
  updateTime:'更新时间',bookStatus:'连载状态',init:'起始节点',tocUrl:'目录地址',content:'内容'
}
function describe(value:unknown){
  return Array.isArray(value)?value.map(v=>typeof v==='object'?v.name+' · '+v.url:v).join('\n'):String(value??'')
}
function fields(src:Record<string,unknown>,name:string,url:string,language?:string,genres?:string[],rating?:string){
  const output=new Map<string,string>([['来源名称',name],['来源地址',url],['内容分级',rating||'未明确分级'],
    ['语言',language||'未标注'],['题材',genres?.join('、')||'未标注']])
  for(const key of ['searchUrl','imageDomains','domains','glowExplore','ruleSearch','ruleExplore','ruleBookInfo','ruleToc','ruleContent','rules']){
    const v=src[key]
    if(!v)continue
    if(typeof v==='object'&&!Array.isArray(v)){
      for(const [name,value] of Object.entries(v))output.set(labels[key]+' · '+(labels[name]||name),describe(value))
    }else output.set(labels[key],describe(v))
  }
  return output
}
const items=computed(()=>{
  const r=props.row,src=r.rule||{},s=current.value
  const after=fields(src,r.name,String(src.bookSourceUrl||src.url||''),r.language,r.genres,ratingNames[r.rating||'unknown'])
  const before=s?fields(s.kind==='legado'?s.rules||{}:{...s},s.name,s.url,s.language,s.genres,ratingNames[s.declared_rating||'unknown']):new Map<string,string>()
  return [...new Set([...after.keys(),...before.keys()])].map(k=>({
    label:k,before:before.get(k),after:after.get(k),changed:!!s&&before.get(k)!==after.get(k)
  }))
})
const changes=computed(()=>items.value.filter(i=>i.changed))
const changedOnly=ref(!!current.value&&!!changes.value.length)
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
</script>

<template>
  <dialog class="ui new-work rule-compare" ref="dialog" aria-label="核对规则" @cancel.prevent="emit('close')">
    <section class="sheet">
      <header class="sheet-top">
        <h2>核对「{{row.name}}」</h2>
        <button autofocus class="compact" aria-label="关闭核对" @click="emit('close')"><X/></button>
      </header>
      <div class="sheet-body">
        <div v-if="current" class="rule-compare-tools">
          <select v-if="targets.length>1" v-model="target" aria-label="选择对照来源" @change="changedOnly=false">
            <option v-for="s in targets" :key="s.id" :value="s.id">{{s.name}} · {{s.id.slice(0,8)}}</option>
          </select>
          <span>已有配置{{current.enabled?'已启用':'已停用'}}，{{current.allow_download?'已允许下载':'未允许下载'}}</span>
          <label><input type="checkbox" v-model="changedOnly">只看差异（{{changes.length}}）</label>
        </div>
        <p v-if="row.warnings?.length" class="online-warning">{{row.warnings.join(' · ')}}</p>
        <table class="online-table">
          <thead><tr><th>字段</th><th v-if="current">已有配置</th><th>导入内容</th></tr></thead>
          <tbody><tr v-for="item in changedOnly?changes:items" :key="item.label" :class="{changed:item.changed}">
            <td>{{item.label}}</td><td v-if="current">{{item.before||'—'}}</td><td>{{item.after||'—'}}</td>
          </tr></tbody>
        </table>
        <p v-if="changedOnly&&!changes.length">可导入字段相同，无需更新。</p>
      </div>
      <footer class="sheet-actions">
        <small>仅显示已识别的静态字段。{{current?'此处对照不改变更新目标。':''}}</small>
        <button @click="emit('close')">返回预览</button>
      </footer>
    </section>
  </dialog>
</template>

<style scoped>
.ui.rule-compare{width:min(920px,94vw);max-height:92vh;padding:0;border:none;background:var(--ui-page);color:var(--ui-ink)}
.ui.rule-compare .sheet{width:100%;max-width:none;max-height:92vh}
.rule-compare-tools{display:flex;flex-wrap:wrap;gap:10px 20px;align-items:center;margin-bottom:12px}
.rule-compare-tools label{margin:0 0 0 auto;white-space:nowrap;display:flex;flex-direction:row;align-items:center;gap:6px}
.ui.rule-compare .rule-compare-tools input[type=checkbox]{width:16px}
.rule-compare-tools select{width:auto;max-width:45%}
.rule-compare .sheet-top h2{font-family:var(--ink-serif);overflow-wrap:anywhere}
.rule-compare .sheet-top button,.rule-compare .sheet-actions button{flex:none}
.rule-compare .sheet-body{min-width:0}
.rule-compare .sheet-body table th{position:sticky;top:-20px;background:var(--ui-surface)}
.rule-compare table{table-layout:fixed}
.rule-compare table th:first-child{width:24%}
.rule-compare .online-table td{vertical-align:top;white-space:pre-wrap}
.rule-compare .changed td:last-child{background:var(--chosen);color:var(--ui-accent)}
.rule-compare .sheet-actions small{margin-right:auto}
</style>
