<script setup lang="ts">
import {computed,nextTick,onMounted,ref,shallowRef,watch} from 'vue'
import {ChevronLeft,ChevronRight,X,ArrowUpRight} from 'lucide-vue-next'
import {api} from '../api'
import {familyOf,keyFor,workKey,workState,workFormat,catalogue,members,type Work} from '../catalogue'
import {canShow,privacy,workRating,type Family} from '../privacy'
import type {Book} from '../book_types'
import type {Comic} from '../comic_pages'
import type {ReviewPlace} from '../notebook'
import AppSelect from './AppSelect.vue'
import {searchText} from '../search_text'

const props=defineProps<{books:Book[];comics:Comic[];generation:string;initial?:ReviewPlace}>()
const emit=defineEmits<{open:[tab:'shelf'|'comics',id:string,place:ReviewPlace];close:[]}>()
const panel=ref<HTMLDialogElement>(),dates=ref<HTMLElement>(),ledger=ref<HTMLElement>()
const initial=props.initial
onMounted(()=>panel.value?.showModal())

type Entry={family:Family;id:string;day:string;seconds:number;notes:number;reviews:number;rereads:number;visits:number}
const records=shallowRef<Entry[]>([]),loading=ref(true),failed=ref(false),retry=ref(0)
const available=computed(()=>([...props.books,...props.comics] as Work[]).filter(w=>{
 const family=familyOf(w)
 return !('format' in w?w.removed:w.trashed)&&canShow(w,family,'recent')&&(workRating(w,family)!=='adult'||privacy.value.history)
}))
watch([available,()=>props.generation,retry],async([works,generation],_,onCleanup)=>{
 const controller=new AbortController()
 onCleanup(()=>controller.abort())
 records.value=[];loading.value=true;failed.value=false
 const book_ids:string[]=[],comic_ids:string[]=[]
 for(const w of works)('format' in w?book_ids:comic_ids).push(w.id)
 try{
  const data=await api<{items:Entry[]}>('/books/almanac',{generation,book_ids,comic_ids},controller.signal)
  if(!controller.signal.aborted)records.value=data.items
 }catch{if(!controller.signal.aborted)failed.value=true}
 finally{if(!controller.signal.aborted)loading.value=false}
},{immediate:true})
const collection=ref(initial?.collection??''),term=ref(initial?.term??'')
const collections=computed(()=>[{value:'',label:'全部藏书'},...catalogue.value.lists.map(c=>({value:c.id,label:c.name}))])
const index=computed(()=>{
 const list=catalogue.value.lists.find(c=>c.id===collection.value)
 const works=list?members(available.value,list):available.value
 const query=searchText(term.value)
 return new Map(works.filter(w=>!query||[w.title,w.author].some(s=>searchText(s||'').includes(query))).map(w=>[workKey(w),w]))
})
// 所有日期基于本机日历，避免 UTC 截断把深夜的记录移到另一天。
const pad=(n:number)=>String(n).padStart(2,'0')
const day=(d:Date)=>[d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join('-')
const today=new Date(),now=day(today),cursor=ref(initial?.cursor??today)
const period=ref<ReviewPlace['period']>(initial?.period??'月')
const ranges=['日','周','月','年'] as const
function bounds(d:Date,by=period.value){
 const y=d.getFullYear(),m=d.getMonth(),n=d.getDate()
 const mon=n-(d.getDay()+6)%7
 if(by==='年')return [y+'-01-01',y+'-12-31']
 if(by==='月')return [day(new Date(y,m,1)),day(new Date(y,m+1,0))]
 if(by==='周')return [day(new Date(y,m,mon)),day(new Date(y,m,mon+6))]
 return [day(d),day(d)]
}
const range=computed(()=>bounds(cursor.value))
const inRange=(s:string)=>s>=range.value[0]&&s<=range.value[1]
const heading=computed(()=>{
 const [start,end]=range.value
 const date=cursor.value
 if(period.value==='年')return date.getFullYear()+' 年'
 if(period.value==='周')return start.replaceAll('-','.')+' — '+end.slice(start.slice(0,4)===end.slice(0,4)?5:0).replaceAll('-','.')
 return date.getFullYear()+' 年 '+(date.getMonth()+1)+' 月'+(period.value==='日'?' '+date.getDate()+' 日':'')
})
function shift(step:number){
 const d=cursor.value,y=d.getFullYear(),m=d.getMonth()
 const next=period.value==='年'?new Date(y+step,0,1):period.value==='月'?new Date(y,m+step,1):
  new Date(y,m,d.getDate()+step*(period.value==='周'?7:1))
 cursor.value=day(next)>now?today:next
}
const choose=(d:Date,by:typeof period.value)=>{cursor.value=d;period.value=by}
const duration=(n:number)=>n>=3600?Math.floor(n/3600)+' 小时 '+Math.floor(n/60)%60+' 分钟':n>=60?Math.floor(n/60)+' 分钟':n+' 秒'
const history=computed(()=>records.value.filter(r=>index.value.has(keyFor(r.family,r.id))))
const changes=computed(()=>(catalogue.value.changes||[]).filter(c=>index.value.has(c.key)&&inRange(day(new Date(c.stamp)))))
const calendar=computed(()=>{
 const amounts=new Map<string,number>()
 for(const r of history.value)amounts.set(r.day,(amounts.get(r.day)||0)+r.seconds)
 const year=cursor.value.getFullYear()
 const month=(m:number)=>Array.from({length:new Date(year,m+1,0).getDate()},(_,i)=>{
  const date=new Date(year,m,i+1),id=day(date),n=amounts.get(id)
  return {id,date,offset:(date.getDay()+6)%7+1,num:i+1,level:n===undefined?0:n===0?1:n<900?2:n<3600?3:4,
    tip:id+'　'+(n===undefined?'无记录':n?duration(n):'有足迹，未计时')}
 })
 return period.value==='年'?Array.from({length:12},(_,i)=>month(i)):[month(cursor.value.getMonth())]
})
const summary=computed(()=>{
 const entries=new Map<string,{work:Work;seconds:number;last:string;days:Set<string>;notes:number;visits:number}>()
 const formats=new Map<string,number>(),authors=new Map<string,number>(),days=new Set<string>()
 let seconds=0,notes=0,rereads=0,reviews=0
 for(const r of history.value){
  if(!inRange(r.day))continue
  const k=keyFor(r.family,r.id),work=index.value.get(k)!
  const item=entries.get(k)||{work,seconds:0,last:r.day,days:new Set<string>(),notes:0,visits:0}
  item.seconds+=r.seconds;item.notes+=r.notes;item.visits+=r.visits;item.days.add(r.day)
  if(r.day>item.last)item.last=r.day
  entries.set(k,item);days.add(r.day)
  seconds+=r.seconds;notes+=r.notes;rereads+=r.rereads;reviews+=r.reviews
  if(work.author&&r.seconds)authors.set(work.author,(authors.get(work.author)||0)+r.seconds)
 }
 for(const {work} of entries.values()){
  const type=workFormat(work)
  formats.set(type,(formats.get(type)||0)+1)
 }
 const favorite=[...authors].sort((a,b)=>b[1]-a[1]).slice(0,3)
 const works=[...entries.values()].sort((a,b)=>b.last.localeCompare(a.last)||b.seconds-a.seconds)
 return {works,formats,favorite,seconds,notes,reviews,rereads,days:days.size}
})
const status=ref(initial?.status??'全部')
const states=['全部','在读','已读','未读'].map(value=>({value,label:value==='全部'?'全部状态':value}))
const visible=computed(()=>summary.value.works.filter(it=>status.value==='全部'||workState(it.work)===status.value))
let restore=!!initial
const missing=ref(false)
watch(loading,async pending=>{
 if(!initial||!restore||pending||failed.value)return
 await nextTick()
 if(loading.value||!ledger.value||!dates.value)return
 restore=false
 dates.value.scrollTop=initial.calendarTop
 ledger.value.scrollTop=initial.ledgerTop
 const target=Array.from(ledger.value.querySelectorAll<HTMLButtonElement>('[data-record]')).find(el=>el.dataset.record===initial.focus)
 missing.value=!target
 if(target){target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'})}
 else ledger.value.focus({preventScroll:true})
})
watch([period,cursor,term,collection,status],()=>{missing.value=false;ledger.value?.scrollTo(0,0)})
function resume(work:Work,focus=workKey(work)){
 if(index.value.has(workKey(work)))emit('open','format' in work?'shelf':'comics',work.id,{
   period:period.value,cursor:cursor.value,collection:collection.value,term:term.value,status:status.value,focus,
   calendarTop:dates.value?.scrollTop??0,ledgerTop:ledger.value?.scrollTop??0
 })
}
</script>

<template>
 <dialog ref="panel" class="almanac" aria-labelledby="review-title" @cancel.prevent="emit('close')" @keydown.stop>
  <header>
   <h2 id="review-title">阅读回顾</h2>
   <AppSelect label="回顾范围" v-model="collection" :options="collections" :searchable="collections.length>8" search-placeholder="查找清单"/>
   <input v-model="term" type="search" placeholder="搜索书名或作者" aria-label="回顾作品"/>
   <button class="plain" aria-label="关闭阅读回顾" @click="emit('close')"><X/></button>
  </header>
  <div v-if="failed||loading" class="review-loading" role="status">{{failed?'暂时读不到足迹，原记录还在。':'正在整理阅读足迹…'}}
   <button v-if="failed" @click="retry++">重试</button>
  </div>
  <div v-else class="review-spread">
   <section ref="dates">
    <nav aria-label="回顾时间">
     <button v-for="(p,i) in ranges" :key="p" class="plain" :aria-pressed="period===p" @click="choose(today,p)">{{['今天','本周','月历','年鉴'][i]}}</button>
     <button class="plain" :aria-label="'上一'+period" :disabled="cursor.getFullYear()<=1900" @click="shift(-1)"><ChevronLeft/></button>
     <button class="plain" :aria-label="'下一'+period" :disabled="inRange(now)" @click="shift(1)"><ChevronRight/></button>
    </nav>
    <h3 aria-live="polite">{{heading}}</h3>
    <div class="review-calendar" :class="{'full-year':period==='年'}" aria-label="阅读日历">
     <div v-for="(month,i) in calendar" :key="i">
      <button v-if="period==='年'" :disabled="month[0].id>now" class="plain month-name" @click="choose(month[0].date,'月')">{{i+1}} 月</button>
      <div class="review-days">
       <template v-if="period!=='年'"><small v-for="t in '一二三四五六日'" :key="t">{{t}}</small></template>
       <button v-for="d in month" :key="d.id" :title="d.tip" :aria-pressed="period!=='月'&&period!=='年'&&inRange(d.id)" :aria-label="d.tip" :disabled="d.id>now" :data-level="d.level"
        :style="{gridColumn:d.offset}" :aria-current="d.id===now?'date':undefined" :class="{active:period!=='月'&&period!=='年'&&inRange(d.id)}"
        @click="choose(d.date,'日')">{{period==='年'?'':d.num}}</button>
      </div>
     </div>
    </div>
    <p class="review-caption">颜色越深，阅读时间越长。浅色圆点表示仅有足迹。</p>
    <p class="review-caption" v-if="history.length">最早可查至 {{history.at(-1)?.day}}。时长按实际记录汇总，旧漫画只保留最近到访的章节日期。</p>
    <p v-else class="review-caption">这个范围还没有阅读足迹。导入日期不会计作阅读时间。</p>
   </section>
   <section ref="ledger" class="review-ledger" tabindex="-1" aria-label="回顾明细">
    <p v-if="missing" role="status">原作品不在当前结果中，已保留回顾周期与条件。</p>
    <h3>{{summary.seconds?duration(summary.seconds):summary.days?'留有足迹':'尚无阅读记录'}}</h3>
    <p v-if="summary.days">{{summary.days}} 天 · {{summary.works.length}} 部作品 · {{summary.notes}} 条摘录与笔记</p>
    <p v-if="summary.reviews||summary.rereads">重读 {{summary.rereads}} 次　回顾 {{summary.reviews}} 次</p>
    <header><h4>阅读足迹</h4><AppSelect label="按当前状态查看足迹" v-model="status" :options="states"/></header>
    <button v-for="r in visible" :key="workKey(r.work)" class="plain review-row" :data-record="workKey(r.work)" :title="'继续阅读《'+r.work.title+'》'" @click="resume(r.work)">
     <span><strong class="clip">{{r.work.title}}</strong><small class="clip">{{r.last.slice(5).replace('-',' 月 ')}} 日　{{r.work.author||workFormat(r.work)}} · {{workState(r.work)}}</small></span>
     <small>{{r.seconds?duration(r.seconds):r.notes?r.notes+' 条笔记':'有足迹，未计时'}}<ArrowUpRight/></small>
    </button>
    <p v-if="!visible.length" class="review-empty">{{summary.days?'没有符合当前状态的作品。':'换个日期，回看读过的作品。'}}</p>
    <p v-if="summary.formats.size" class="review-formats"><span v-for="[type,count] in summary.formats" :key="type">{{type}} · {{count}}</span></p>
    <template v-if="summary.favorite.length"><h4>读得最多的作者</h4>
     <button class="plain review-row" v-for="[author,n] in summary.favorite" :key="author" @click="term=author"><span class="clip">{{author}}</span><small>{{duration(n)}}</small></button>
    </template>
    <template v-if="changes.length"><h4>典藏变化</h4>
     <button class="plain review-row" v-for="c in changes" :key="c.key+c.stamp" :data-record="c.key+c.stamp" @click="resume(index.get(c.key)!,c.key+c.stamp)"><span class="clip">{{index.get(c.key)?.title}}</span><small>{{day(new Date(c.stamp)).slice(5)}}　{{c.added?'收入':'移出'}}</small></button>
    </template>
   </section>
  </div>
 </dialog>
</template>

<style scoped>
dialog.almanac{padding:0;margin:auto;border:1px solid var(--ui-line);border-radius:7px;background:var(--ui-page);color:var(--ui-ink);width:min(1096px,96vw);height:min(810px,94vh);max-height:none;max-width:none;overflow:hidden;box-shadow:0 20px 80px #00151342;font:400 var(--desk-size)/1.6 var(--font-ui);font-variant-numeric:tabular-nums}
.almanac[open]{display:grid;grid-template-rows:auto minmax(0,1fr)}
.almanac::backdrop{background:#09171280}
.almanac :is(h2,h3,h4,p){margin:0}
.almanac header,.almanac nav,.review-row{display:flex;align-items:center;gap:10px}
.almanac>header{padding:16px 3%;border-bottom:1px solid var(--ui-line)}
.almanac :is(h2,h3,h4){font:600 23px/1.45 var(--ink-serif);letter-spacing:.05em}
.almanac header :is(h2,h4),.almanac nav button:nth-child(4){margin-right:auto}
.almanac>header>input{font:inherit;min-width:0;min-height:36px;padding:5px 10px;color:var(--ui-ink);background:var(--ui-control);border:1px solid var(--ui-line);border-radius:var(--radius-control);max-width:25vw}
.almanac>header>.app-select{width:clamp(125px,19vw,230px)}
.almanac>header>.plain{min-width:36px;min-height:36px}
.almanac nav{flex-wrap:wrap}
.almanac nav button{padding:5px 9px;border-radius:3px}
.almanac nav button[aria-pressed=true]{background:var(--chosen);color:var(--ui-ink)}
.review-spread{display:grid;grid-template-columns:49% minmax(0,1fr);min-height:0}
.review-spread>section{min-width:0;overflow:auto;overscroll-behavior:contain;padding:clamp(22px,3.2vw,43px)}
.review-spread>section:first-child{background:color-mix(in srgb,var(--nav-bg) 42%,transparent);box-shadow:inset -13px 0 20px -21px #19241a59}
.review-spread h3{font-size:clamp(23px,2.25vw,34px);font-weight:500;letter-spacing:.035em;color:var(--ui-accent);margin:4px 0 7px}
.review-spread section:first-child h3{margin:clamp(18px,3.4vh,42px) 0 20px}
.review-days{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;text-align:center}
.review-days small{padding-bottom:8px}
.review-days button{position:relative;min-height:0;height:clamp(34px,5.4vh,52px);padding:0;justify-content:center;min-width:0;font-family:Georgia,var(--ink-serif);font-size:17px;border:0;box-shadow:none;border-radius:3px;background:transparent;color:var(--ui-ink)}
.review-days button:hover,.review-days button.active{outline:1px solid var(--ui-accent);outline-offset:1px}
.review-days button[aria-current]{box-shadow:inset 0 -2px var(--folio-rust)}
.review-days button[data-level="1"]::after{content:'';height:4px;width:4px;border-radius:50%;position:absolute;bottom:4px;background:var(--ui-accent)}
.review-days button[data-level="2"]{background:var(--chosen)}
.review-days button[data-level="3"]{background:color-mix(in srgb,var(--ui-accent) 29%,var(--ui-page));color:var(--ui-ink)}
.review-days button[data-level="4"]{background:var(--ui-accent);color:var(--ui-on-accent)}
.review-calendar.full-year{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px 5%}
.full-year .review-days{gap:3px}
.full-year button.month-name{font-size:13px;padding:0 0 4px;min-height:0}
.full-year .review-days button{height:auto;aspect-ratio:1.22;max-height:14px;border-radius:1px}
.full-year .review-days button[data-level="0"]{background:color-mix(in srgb,var(--ui-ink) 7%,transparent)}
.full-year button[data-level="1"]::after{bottom:calc(50% - 2px)}
.review-spread :is(small,p){color:var(--ui-muted)}
.review-spread .review-caption{font-size:13px;line-height:1.8;margin-top:15px}
.review-spread h4{font-size:18px;margin:26px 0 10px}
.review-spread header .app-select{font-size:var(--desk-small);margin:16px 0 0;min-width:7.5em}
.review-ledger header{flex-wrap:wrap}
.review-row>small{white-space:nowrap}
.review-days button:focus-visible,.review-row:focus-visible{outline:2px solid var(--ui-focus);outline-offset:1px}
.review-ledger .review-row{justify-content:space-between;text-align:left;min-width:0;width:100%;border-radius:0;padding:12px 0;border-top:1px solid var(--ui-line);font-size:15px}
.review-row>span{min-width:0}
.review-row :is(strong,span small){display:block;overflow:hidden}
.review-row>small{flex:none;display:flex;align-items:center;gap:5px}
.review-row svg{width:16px}
.review-formats{display:flex;flex-wrap:wrap;gap:0 14px;font-size:13px}
.review-formats,.review-empty{padding-top:12px;border-top:1px solid var(--ui-line)}
.review-loading{margin:auto}
@media(max-width:920px){.review-spread>section{padding:19px}.almanac nav{gap:4px}.almanac nav button{padding:5px 7px}}
@media(max-width:680px){.review-spread{display:block;overflow:auto}.almanac>header{flex-wrap:wrap}.review-spread>section{overflow:visible}}
</style>
