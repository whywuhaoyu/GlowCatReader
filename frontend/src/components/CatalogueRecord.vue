<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {Star} from 'lucide-vue-next'
import {fields,profile,saveProfile,workFormat,workKey,workProgress,workState,type Profile,type Work} from '../catalogue'
import {bookSeries} from '../book_series'
import {desk,toggleFixed} from '../desk'
import RecentCover from './RecentCover.vue'
import AppSelect from './AppSelect.vue'
const props=defineProps<{work:Work;works:Work[];series:boolean;ready:boolean}>()
const emit=defineEmits<{dirty:[v:boolean];visit:[w:Work,detail?:boolean];select:[w:Work];list:[w:Work]}>()
const info=ref<Profile>({...profile(props.work)}),message=ref('')
const dirty=computed(()=>JSON.stringify(info.value)!==JSON.stringify(profile(props.work)))
watch(dirty,value=>{emit('dirty',value);if(value)message.value=''})
const pinned=computed(()=>desk.value.fixed.includes(workKey(props.work)))
const basic=['original','translator','publisher','published','isbn','language','tags','source','edition','collected','stamp','impression'] as const
const notes=['intro','keepsake','memo'] as const
const keepsake=['firstRead','recommend','again'] as const
const reflection=['favoriteLine','afterword'] as const
const orders={reading:'推荐顺序',printed:'出版顺序',custom:'自定顺序'} as const
const by=ref<keyof typeof orders>('reading')
const orderOptions=Object.entries(orders).map(([value,label])=>({value:value as keyof typeof orders,label}))
const choices=(values:string[])=>['',...values].map(value=>({value,label:value||'未指定'}))
const kinds=choices(['正传','外传','番外','附录']),follows=choices(['追更中','等待完结','已追平','已完结','暂缓'])
const guess=computed(()=>bookSeries(props.work.title))
const matches=(key:'group'|'series')=>info.value[key]?.trim()?props.works.filter(w=>w===props.work||profile(w)[key]===info.value[key]?.trim()):[]
const draft=(w:Work)=>w===props.work?info.value:profile(w)
const volumes=computed(()=>matches('series').sort((a,b)=>
 (Number(draft(a)[by.value])||Number(draft(a).volume)||Infinity)-(Number(draft(b)[by.value])||Number(draft(b).volume)||Infinity)))
const versions=computed(()=>matches('group').sort((a,b)=>Number(!!draft(b).preferred)-Number(!!draft(a).preferred)))
const missing=computed(()=>{
 const known=volumes.value.filter(w=>!draft(w).kind||draft(w).kind==='正传').map(w=>Number(draft(w).volume)).filter(n=>n>0).sort((a,b)=>a-b)
 const gaps:number[]=[]
 for(let i=1;i<known.length&&gaps.length<4;i++)for(let n=known[i-1]+1;n<known[i]&&gaps.length<4;n++)gaps.push(n)
 return gaps.slice(0,4).join('、')
})
const names=(k:'group'|'series')=>[...new Set(props.works.map(w=>profile(w)[k]).filter(Boolean))]
const seriesNames=computed(()=>names('series')),editionNames=computed(()=>names('group'))
const progress=computed(()=>Math.round(volumes.value.reduce((n,w)=>n+workProgress(w),0)/Math.max(1,volumes.value.length)))
const next=computed(()=>volumes.value.find(w=>workState(w)!=='已读'&&workProgress(w)<100))
function save(){
 const v=info.value
 if(!v.series?.trim()&&(v.main||v.volume||v.part||v.kind||v.reading||v.custom||v.printed||v.follow)){message.value='请先填写系列名称，或解除系列关系。';return}
 if(!v.group?.trim()&&v.preferred){message.value='请先填写版本组名。';return}
 if(!props.ready&&(v.main||v.preferred)){message.value='藏书列表尚未加载完整，暂时不能指定主作品或默认版本。';return}
 if(!saveProfile(props.work,v,props.works)){message.value='资料未保存。请检查填写范围与可用空间。';return}
 info.value={...profile(props.work)}
 emit('dirty',false)
 message.value='藏书卡已保存'
}
function clearSeries(){
 const {series,kind,follow,volume,reading,printed,custom,part,main,...remaining}=info.value
 info.value=remaining
}
function setPin(){message.value=toggleFixed(props.work)?'已更新书桌':'书桌可固定四部可在最近显示的作品。'}
</script>
<template>
 <form class="cat-record cat-scroll" @submit.prevent="save">
  <header class="cat-hero">
   <RecentCover :item="work" local-only/>
   <div><small>{{workFormat(work)}} · {{workState(work)}} {{workProgress(work)}}%</small>
    <h3>{{work.title}}</h3><p>{{[work.author,work.category,work.source_name].filter(Boolean).join(' · ')||'作者未详'}}</p>
    <div class="cat-actions">
     <button type="button" @click="emit('visit',work,true)">作品详情</button>
     <button type="button" @click="setPin">{{pinned?'取消固定':'固定在书桌'}}</button>
     <button type="button" @click="emit('list',work)">选择清单</button>
    </div>
   </div>
  </header>
  <template v-if="!series">
   <div class="cat-actions">
    <span>我的评分</span>
    <button v-for="v in 5" :key="v" type="button" class="cat-star" :aria-label="v+' 星'" :aria-pressed="v===(info.stars||0)" @click="info.stars=info.stars===v?0:v">
     <Star :fill="v<=(info.stars||0)?'currentColor':'none'"/>
    </button>
    <label><input type="checkbox" v-model="info.precious">收入典藏</label>
   </div>
   <div class="cat-form">
    <label v-for="f in basic" :key="f">{{fields[f]}}<input :type="f==='collected'?'date':'text'" v-model="info[f]" maxlength="240"></label>
    <template v-if="info.precious">
     <label v-for="f in keepsake" :key="f">{{fields[f]}}<input v-model="info[f]" maxlength="240"/></label>
     <label v-for="f in reflection" :key="f" class="cat-wide">{{fields[f]}}<textarea v-model="info[f]" maxlength="4000" rows="3"/></label>
    </template>
    <label v-for="f in notes" :key="f" class="cat-wide">{{fields[f]}}<textarea v-model="info[f]" :placeholder="f==='intro'&&'format' in work?work.description:undefined" rows="3" maxlength="4000"/></label>
   </div>
  </template>
  <template v-else>
   <div class="cat-actions">
    <h4>系列</h4>
    <button v-if="guess.numbered&&!info.series" type="button" @click="info.series=guess.name;info.volume=guess.number">采用题名建议 · {{guess.name}} 第 {{guess.number}} 卷</button>
    <button v-if="info.series" type="button" @click="clearSeries">解除系列关系</button>
   </div>
   <div class="cat-form">
    <label>系列名称<input v-model="info.series" maxlength="160" list="cat-series" placeholder="输入名称或选择已有系列"></label>
    <datalist id="cat-series"><option v-for="v in seriesNames" :key="v" :value="v"/></datalist>
    <label>卷号<input v-model.number="info.volume" type="number" min="1" max="9999"></label>
    <label>分册名称<input v-model="info.part" maxlength="100" placeholder="如上册、下册"></label>
    <div>分册类型<AppSelect :model-value="info.kind||''" label="分册类型" :options="kinds" @update:model-value="v=>info.kind=v"/></div>
    <label v-for="(name,k) in orders" :key="k">{{name}}<input v-model.number="info[k]" type="number" min="1" max="9999"></label>
    <div>追更状态<AppSelect :model-value="info.follow||''" label="追更状态" :options="follows" @update:model-value="v=>info.follow=v"/></div>
   </div>
   <label><input v-model="info.main" type="checkbox">作为主作品，以本册封面展示系列</label>
   <details v-if="volumes.length" open>
    <summary>{{info.series}}　{{volumes.length}} 部 · 整体进度 {{progress}}%</summary>
    <div class="cat-actions">
     <AppSelect v-model="by" label="分册排序" :options="orderOptions"/>
     <button v-if="next" type="button" @click="emit('visit',next)">接着读 · {{next.title}}</button>
    </div>
    <p v-if="missing">可能缺少第 {{missing}} 卷，请核对卷号与顺序。</p>
    <button v-for="v in volumes" :key="workKey(v)" class="cat-line" type="button" @click="emit('select',v)">
     <RecentCover :item="v" local-only/><span>{{draft(v).main?'主作品 · ':''}}{{draft(v).volume||''}} {{draft(v).kind}} {{draft(v).part}}　{{v.title}}</span><small>{{workProgress(v)}}%</small>
    </button>
   </details>
   <h4>同作的其他版本</h4>
   <div class="cat-form">
    <label>版本组名<input v-model="info.group" maxlength="160" list="cat-editions" placeholder="使用相同组名关联"></label>
    <datalist id="cat-editions"><option v-for="v in editionNames" :key="v" :value="v"/></datalist>
    <label>版本说明<input v-model="info.edition" maxlength="240"></label>
   </div>
   <label><input type="checkbox" v-model="info.preferred">作为组内默认版本</label>
   <p>各版本保留自己的进度和笔记。清空版本组名并取消默认，即可解除关联。</p>
   <button v-for="v in versions" :key="workKey(v)" class="cat-line" type="button" @click="emit('visit',v)">
    <span>{{draft(v).preferred?'默认 · ':''}}{{v.title}} · {{workFormat(v)}}　{{draft(v).edition}}</span><small>打开 {{workProgress(v)}}%</small>
   </button>
  </template>
  <footer><span role="status">{{message}}</span><button type="button" :disabled="!dirty" @click="info={...profile(work)};message=''">还原</button><button class="cat-main" type="submit" :disabled="!dirty">保存藏书卡</button></footer>
 </form>
</template>
