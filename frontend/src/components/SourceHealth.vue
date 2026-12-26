<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ChevronDown,ExternalLink} from 'lucide-vue-next'
import {dateLabel} from '../online'
import {type Entry,health} from '../source_center'
import {privacy} from '../privacy'

const props=defineProps<{
  shown:Entry[];selected:Set<string>;locked:boolean
  runs:Map<string,{phase:string;ms?:number;error?:string}>
}>()
const emit=defineEmits<{toggle:[key:string,event:MouseEvent];inspect:[entry:Entry];test:[entry:Entry]}>()
const expanded=ref('')
const current=computed(()=>props.shown.find(row=>row.key===expanded.value))
watch(current,row=>{if(!row)expanded.value=''})
const run=(item:Entry)=>props.runs.get(item.key)
const active=(s:Entry)=>run(s)?.phase
function stage(s:Entry){
  if(active(s))return active(s)==='检测中'?'正在核对结果':'等待执行'
  if(run(s)?.error)return run(s)?.error
  if(s.test)return s.test.error||s.test.sample||s.test.stage
  if(s.platform)return s.builtin?'只核对官网入口':'请手动打开官网核对'
  return s.enabled?'可按需检测':'已停用 · 检测后保持停用'
}
function outcome(s:Entry){
  if(active(s))return active(s)
  if(run(s)?.error)return '待复核'
  return health(s)
}
const warn=(s:Entry)=>!active(s)&&(!!run(s)?.error||!!s.test?.error||s.test?.level==='failed'||s.platform&&s.test?.state&&s.test.state!=='page')
const disabled=(s:Entry)=>props.locked||privacy.value.localOnly||s.rating==='adult'&&!s.enabled
function next(s:Entry){
  if(s.platform)return '官网入口不提供正文和离线服务，请在原站完成登录或验证。'
  if(s.test?.error&&/登录|验证码|付费|验证/.test(s.test.error))return '请在原站核对访问条件。不会代为登录或通过验证。'
  if(s.test?.error&&/超时|连接|网络/.test(s.test.error))return '请检查网络或稍后单独重试。原有收藏和进度不受影响。'
  if(warn(s))return s.builtin?'换用该来源能找到的作品名重新检测。':'检查规则中的搜索、目录和内容提取方式，核对后重试。'
  return '检测只说明本次样本的访问结果。其他章节、追更和离线能力需在作品中核对。'
}
</script>

<template>
  <section class="source-items health-list" aria-label="来源检测结果">
    <header class="health-row"><span></span><span>名称与站点</span><span>当前状态</span><span class="health-time">本轮耗时</span><span class="health-result">检测结果</span><span>操作</span></header>
    <template v-for="s in shown" :key="s.key">
      <article class="health-row source-item" :class="{selected:selected.has(s.key),expanded:expanded===s.key}">
        <input type="checkbox" class="source-check" :checked="selected.has(s.key)" :aria-label="'选择 '+s.name" @click="emit('toggle',s.key,$event)">
        <div class="health-name">
          <button class="source-name" :title="s.name" @click="emit('inspect',s)">{{s.name}}</button>
          <small>{{s.lan?'私人服务器':s.host}}</small>
        </div>
        <div class="health-status">
          <span :class="{warn:warn(s),confirmed:!warn(s)&&s.test,checking:active(s)==='检测中'}">{{outcome(s)}}</span>
          <small v-if="s.test?.checked">{{dateLabel(s.test.checked)}}</small>
        </div>
        <span class="health-time">{{run(s)?.ms===undefined?'—':run(s)?.ms+' ms'}}</span>
        <span class="health-result" :title="stage(s)">{{stage(s)}}</span>
        <div class="health-actions">
          <button class="link" :aria-expanded="expanded===s.key" @click="expanded=expanded===s.key?'':s.key">{{expanded===s.key?'收起':'详情'}}<ChevronDown/></button>
          <button v-if="!s.platform||s.builtin" class="link" :disabled="disabled(s)" @click="emit('test',s)">{{warn(s)?'重试':s.platform?'核对入口':'检测'}}</button>
        </div>
      </article>
      <div class="health-detail" v-if="expanded===s.key">
        <div><small>检测阶段</small><p>{{s.test?.stage||outcome(s)}}<span v-if="s.test?.code"> · HTTP {{s.test.code}}</span></p></div>
        <div><small>本次结果</small><p>{{stage(s)}}</p></div>
        <div><small>下一步</small><p>{{next(s)}}</p></div>
        <button class="link" @click="emit('inspect',s)">来源详情<ExternalLink aria-hidden="true"/></button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.health-list{border:1px solid var(--ui-line);border-radius:5px;background:var(--ui-control);overflow:clip}
.health-row{
  display:grid;grid-template-columns:18px minmax(150px,1fr) minmax(105px,.65fr) minmax(82px,.45fr) minmax(130px,1.4fr) minmax(136px,auto);
  align-items:center;gap:14px;padding:10px 16px;font-size:calc(14px * var(--font-scale));line-height:1.55
}
.health-row>*{min-width:0}
.health-list>header{
  position:sticky;top:0;z-index:2;background:var(--ui-surface);color:var(--ui-muted);font-size:calc(13px * var(--font-scale))
}
.health-list article{min-height:65px;border-top:1px solid var(--ui-line)}
.health-list article:is(:hover,:focus-within,.expanded){background:var(--ui-page)}
.health-list article.selected{background:var(--chosen)}
.health-list :is(.health-name,.health-status) small,.health-detail small{font-size:calc(12px * var(--font-scale));display:block;color:var(--ui-muted)}
.health-list .health-name .source-name{font-size:calc(16px * var(--font-scale));font-family:var(--ink-serif)}
.health-status>span{color:var(--ui-muted)}
.health-status .warn{color:var(--danger)}
.health-status :is(.confirmed,.checking){color:var(--ui-accent)}
.health-status>span::before{display:inline-block;width:5px;height:5px;border-radius:50%;background:currentColor;vertical-align:middle;margin-right:6px;content:""}
.health-name small,.health-result{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.health-result,.health-time{font-size:calc(13px * var(--font-scale));font-variant-numeric:tabular-nums;color:var(--ui-muted)}
.health-actions{display:flex;align-items:center;justify-content:flex-end;flex-wrap:wrap;gap:4px}
.health-actions .link{padding-inline:5px;font-size:calc(13px * var(--font-scale))}
.health-actions .link[aria-expanded=true] svg{transform:rotate(180deg)}
.health-detail{padding:13px 16px 16px 48px;display:grid;grid-template-columns:1fr 1.6fr 2fr auto;gap:14px;background:var(--ui-surface);border-top:1px solid var(--ui-line)}
.health-detail p{font-size:calc(14px * var(--font-scale));line-height:1.6;overflow-wrap:anywhere}
.health-detail button{align-self:start}
@container source-width (max-width:940px){
  .health-row{grid-template-columns:18px minmax(125px,1fr) minmax(100px,.6fr) minmax(110px,1fr) 136px;gap:10px;padding-inline:10px}
  .health-time{display:none}
}
@container source-width (max-width:650px){
  .health-row{grid-template-columns:18px minmax(115px,1fr) minmax(95px,.7fr) auto}
  .health-result{display:none}
  .health-detail{grid-template-columns:1fr 1.6fr;padding-left:20px}
}
@container source-width (max-width:465px){
  .health-row{grid-template-columns:18px minmax(0,1fr) minmax(70px,auto)}
  .health-list header{display:none}
  .health-actions{grid-column:2/-1}
}
</style>
