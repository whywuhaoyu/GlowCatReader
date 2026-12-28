<script setup lang="ts">
import {computed,ref,shallowRef,watch} from 'vue'
import {ArrowDown,ArrowUp,Plus,Search,X} from 'lucide-vue-next'
import type {Family} from '../privacy'
import {catalogue,familyOf,members,workFormat,workProgress,workKey,profile,ruleNames,updateCollection,workState,type Collection,type Rule,type Work} from '../catalogue'
import RecentCover from './RecentCover.vue'
const props=defineProps<{works:Work[];family:Family;smart:boolean;current?:Work;ready:boolean}>()
const emit=defineEmits<{dirty:[value:boolean];apply:[id:string];visit:[w:Work]}>()
const existing=computed(()=>catalogue.value.lists.filter(c=>!!c.rules.length===props.smart))
const empty=():Collection=>({id:crypto.randomUUID(),name:'',note:'',items:[],any:false,rules:props.smart?[{test:'added',value:'30',exclude:false}]:[]})
const copy=(c:Collection):Collection=>JSON.parse(JSON.stringify(c))
const original=shallowRef(existing.value[0]||empty())
const item=ref(copy(original.value)),query=ref(''),message=ref(''),remove=ref(false)
const dirty=computed(()=>JSON.stringify(original.value)!==JSON.stringify(item.value))
const persisted=computed(()=>existing.value.some(c=>c.id===item.value.id))
watch(dirty,v=>{emit('dirty',v);if(v){message.value='';remove.value=false}})
const choices:Partial<Record<Rule['test'],string[]>>={
 state:['未读','在读','已读'],format:['小说','漫画','TXT','EPUB','PDF','本地漫画','在线漫画','在线小说']
}
const numeric=(k:Rule['test'])=>['added','away','score','short'].includes(k)
function resetValue(r:Rule){r.value=choices[r.test]?.[0]??(r.test==='score'?'4':numeric(r.test)?'30':'')}
function choose(c=empty()){
 original.value=c;item.value=copy(c);remove.value=false;message.value='';query.value='';limit.value=60
}
const output=computed(()=>members(props.works,item.value))
const amount=computed(()=>output.value.filter(w=>familyOf(w)===props.family).length)
const next=computed(()=>output.value.find(w=>workProgress(w)<100&&workState(w)!=='已读'))
const selected=computed(()=>new Set(item.value.items))
const suggestions=computed(()=>{
 if(props.smart)return []
 const q=query.value.toLocaleLowerCase().trim()
 const items=q?props.works.filter(w=>[w.title,w.author,profile(w).tags,profile(w).series].some(v=>v?.toLocaleLowerCase().includes(q))):
  props.current?[props.current,...props.works.filter(w=>w!==props.current)]:props.works
 return items.filter(w=>!selected.value.has(workKey(w))).slice(0,40)
})
const limit=ref(60)
function shift(i:number,diff:number){
 const a=item.value.items,j=a.indexOf(workKey(output.value[i])),k=a.indexOf(workKey(output.value[i+diff]))
 ;[a[j],a[k]]=[a[k],a[j]]
}
function save(){
 const name=item.value.name.trim()
 if(!name){message.value='请填写名称。';return}
 if(catalogue.value.lists.some(c=>c.id!==item.value.id&&c.name===name)){message.value='这个名称已经使用。';return}
 if(item.value.rules.some(r=>r.test==='words'&&!r.value.trim())){message.value='请填写关键词。';return}
 const c=copy({...item.value,name})
 if(!updateCollection(c)){message.value='未能保存，请检查本机存储空间。';return}
 choose(c)
 emit('dirty',false)
 message.value='已保存'
}
function erase(){
 if(updateCollection(original.value,true)){choose(existing.value[0]||empty());emit('dirty',false)}
 else message.value='未能移除清单。'
}
</script>
<template>
 <form class="cat-lists cat-scroll" @submit.prevent="save">
  <div class="cat-actions">
   <h3>{{smart?'智能书架':'收藏与清单'}}</h3>
   <select v-if="existing.length" :disabled="dirty" :value="item.id" aria-label="选择已保存的清单" @change="choose(existing.find(c=>c.id===($event.target as HTMLSelectElement).value))">
    <option v-if="!persisted" :value="item.id">新建</option>
    <option v-for="c in existing" :key="c.id" :value="c.id">{{c.name}}</option>
   </select>
   <button type="button" @click="choose()" :disabled="dirty"><Plus/>新建</button>
  </div>
  <div class="cat-form">
   <label>名称<input required maxlength="60" v-model="item.name" :placeholder="smart?'近一个月的未读书':'我的阅读清单'"></label>
   <label>备注<input maxlength="1000" v-model="item.note"></label>
  </div>
  <template v-if="smart">
   <div class="cat-actions">
    <select v-model="item.any" aria-label="组合条件"><option :value="false">全部满足</option><option :value="true">任一满足</option></select>
    <button type="button" :disabled="item.rules.length>=20" @click="item.rules.push({test:'state',value:'未读',exclude:false})"><Plus/>加条件</button>
    <small>排除条件始终生效</small>
   </div>
   <div class="cat-actions cat-rule" v-for="(r,i) in item.rules" :key="i">
    <label><input type="checkbox" v-model="r.exclude">排除</label>
    <select v-model="r.test" :aria-label="'条件 '+(i+1)" @change="resetValue(r)">
     <option v-for="(name,k) in ruleNames" :key="k" :value="k">{{name}}</option>
    </select>
    <select v-if="choices[r.test]" v-model="r.value" :aria-label="'条件值 '+(i+1)"><option v-for="v in choices[r.test]" :key="v">{{v}}</option></select>
    <input v-else-if="numeric(r.test)" type="number" required :min="r.test==='score'||r.test==='short'?1:0" :max="r.test==='score'?5:999999" :aria-label="'条件值 '+(i+1)" :value="r.value" @input="r.value=($event.target as HTMLInputElement).value">
    <input v-else-if="r.test==='words'" v-model="r.value" aria-label="关键词" required maxlength="160">
    <button type="button" :disabled="item.rules.length===1" :aria-label="'移除条件 '+(i+1)" @click="item.rules.splice(i,1)"><X/></button>
   </div>
  </template>
  <template v-else>
   <label class="cat-query"><Search/><input type="search" aria-label="添加到清单" v-model="query" placeholder="同时搜索小说和漫画，可输入作者或系列"></label>
   <div class="cat-suggestions">
    <button type="button" v-for="w in suggestions" :key="workKey(w)" :title="w.title" @click="item.items.push(workKey(w))"><Plus/><span>{{w.title}}</span><small>{{workFormat(w)}}</small></button>
    <p v-if="!suggestions.length">{{query?'没有其他符合条件的作品。':'当前可见的作品均已加入。'}}</p>
   </div>
  </template>
  <div class="cat-actions">
   <h4>{{ready?'共':'已载入'}} {{output.length}} 部 · 本架 {{amount}} 部</h4>
   <button v-if="next" type="button" :disabled="dirty" @click="emit('visit',next)">接着读 · {{next.title}}</button>
  </div>
  <p v-if="!output.length">{{smart?'目前没有匹配项。书库有变化时会自动更新。':'选择想读的作品，排出自己的阅读顺序。'}}</p>
  <div v-for="(w,i) in output.slice(0,limit)" :key="workKey(w)" class="cat-line">
   <span class="cat-num">{{String(i+1).padStart(2,'0')}}</span>
   <RecentCover :item="w" local-only/>
   <button type="button" class="cat-name" :title="w.title" @click="emit('visit',w)">{{w.title}}</button><small>{{workFormat(w)}} · {{workProgress(w)}}%</small>
   <template v-if="!smart">
    <button type="button" aria-label="上移" :disabled="i===0" @click="shift(i,-1)"><ArrowUp/></button>
    <button type="button" aria-label="下移" :disabled="i===output.length-1" @click="shift(i,1)"><ArrowDown/></button>
    <button type="button" aria-label="从清单移除" @click="item.items=item.items.filter(k=>k!==workKey(w))"><X/></button>
   </template>
  </div>
  <button v-if="output.length>limit" type="button" @click="limit+=60">继续展开</button>
  <footer v-if="!remove">
   <span role="status">{{message}}</span>
   <button v-if="persisted" type="button" @click="remove=true">移除</button>
   <button v-if="dirty" type="button" @click="choose(original)">还原</button>
   <button type="submit" :disabled="!dirty" class="cat-main">{{smart?'保存规则':'保存清单'}}</button>
   <button type="button" :disabled="dirty||!persisted||!ready" @click="emit('apply',item.id)">在{{family==='novel'?'书架':'漫画架'}}查看</button>
  </footer>
  <footer v-else><span>仅移除清单，作品和阅读记录均保留。</span><button type="button" @click="remove=false">取消</button><button type="button" @click="erase">确认移除</button></footer>
 </form>
</template>
