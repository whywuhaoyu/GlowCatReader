<script setup lang="ts">
import {computed,ref} from 'vue'
import {catalogue,profile,saveProfile,workKey,workState,type Work} from '../catalogue'
import {deskCover} from '../desk'
import BoundVolume from './BoundVolume.vue'

const props=defineProps<{works:Work[];ready:boolean}>()
const emit=defineEmits<{select:[w?:Work];visit:[w:Work,detail?:boolean]}>()
const focus=ref(''),limit=ref(12),removed=ref(''),message=ref('')
const restorable=computed(()=>props.works.find(w=>workKey(w)===removed.value&&!profile(w).precious))
function setPrecious(restore=false){
 const work=restore?restorable.value:current.value
 if(!props.ready||!work)return
 if(!saveProfile(work,{...profile(work),precious:restore})){message.value='典藏未更新，请检查本机存储空间后重试。';return}
 removed.value=restore?'':workKey(work)
 focus.value=restore?workKey(work):''
 message.value=restore?'已恢复典藏。':'已从典藏撤下，作品和藏书卡仍保留。'
}
const wall=computed(()=>{
 const stamps=new Map<string,string>()
 for(const item of catalogue.value.changes||[])if(item.added&&!stamps.has(item.key))stamps.set(item.key,item.stamp)
 return props.works.filter(w=>profile(w).precious).sort((a,b)=>(stamps.get(workKey(b))||'').localeCompare(stamps.get(workKey(a))||''))
})
const current=computed(()=>wall.value.find(w=>workKey(w)===focus.value)||wall.value[0])
const record=computed(()=>current.value?profile(current.value):{})
const memories=[['firstRead','初读'],['afterword','读后'],['recommend','想推荐给'],['again','重读计划']] as const
</script>
<template>
 <section class="cat-scroll wall">
  <div class="cat-actions"><h3>我的典藏</h3><span>{{wall.length}} 部</span><button @click="emit('select')">去藏书卡挑选</button></div>
  <div v-if="message" class="cat-actions" role="status"><span>{{message}}</span><button v-if="restorable" :disabled="!ready" @click="setPrecious(true)">撤销撤下</button></div>
  <p v-if="!current">在藏书卡勾选「收入典藏」，就能把特别喜欢的作品陈列在这里。</p>
  <template v-else>
   <div class="cabinet">
    <button v-for="w in wall.slice(0,limit)" :key="workKey(w)" :title="w.title" :aria-label="w.title" :aria-pressed="w===current" @click="focus=workKey(w)">
     <div class="case"><BoundVolume :book="deskCover(w)" :height="149" :turn="w===current?24:13" :tilt="-4"/></div>
     <span>{{profile(w).stamp||w.title}}</span>
    </button>
   </div>
   <button v-if="wall.length>limit" @click="limit+=12">再看十二部</button>
   <div class="memories" aria-live="polite">
    <div><h4>{{current.title}}</h4><p>{{[current.author,workState(current)].filter(Boolean).join(' · ')}}</p>
     <div class="cat-actions"><button class="cat-main" @click="emit('visit',current)">翻开</button><button @click="emit('select',current)">编辑藏书卡</button><button :disabled="!ready" @click="setPrecious()">撤下典藏</button></div>
    </div>
    <section>
     <blockquote v-if="record.favoriteLine">{{record.favoriteLine}}</blockquote>
     <p v-if="record.keepsake">{{record.keepsake}}</p>
     <p v-if="!record.favoriteLine&&!record.keepsake&&!memories.some(([k])=>record[k])">在藏书卡写下喜欢它的理由，或留一段想再读的话。</p>
     <template v-for="[key,name] in memories" :key="key"><p v-if="record[key]"><b>{{name}}</b>{{record[key]}}</p></template>
    </section>
   </div>
  </template>
 </section>
</template>
<style scoped>
.wall{padding-bottom:32px}
.wall>.cat-actions{margin-top:0}
.cabinet{display:grid;grid-template-columns:repeat(auto-fit,minmax(136px,1fr));align-items:end;background:radial-gradient(ellipse at 45% 0,#f6cf8d30,transparent 70%),linear-gradient(#24171072,#29180e92),url('../grain-nut.jpg') center/cover;padding:0 12px;border-radius:3px;box-shadow:inset 0 0 25px #0d0606a1}
.cabinet button,.cabinet button:is(:enabled:hover,[aria-pressed=true]){width:100%;min-width:0;display:grid;grid-template-rows:177px 35px;grid-template-columns:100%;align-items:end;justify-items:center;border:0;gap:0;padding:0;border-radius:0;background:linear-gradient(transparent 80%,#12090391 83.5%,#9a6944 83.6%,#694121 84.5%,#0002 86%,#23170fa0 99%,#21150d 100%),linear-gradient(transparent 84%,#503018 84%),transparent}
.cabinet .case{position:relative;width:100%;height:149px;margin-bottom:5px;filter:drop-shadow(8px 3px 4px #180c06a0);perspective:1300px}
.cabinet button span{margin-bottom:5px;max-width:90%;padding:2px 10px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;color:#eddfbd;border:1px solid #a6905e91;box-shadow:0 2px 3px #12090388,inset 0 0 0 2px #3b291644;background:#38291d;font:500 13px/1.35 var(--ink-serif);letter-spacing:.035em}
.cabinet button:is(:hover,[aria-pressed=true]) span{color:#38291d;background:linear-gradient(115deg,#ab854f,#e4cea4,#b99360)}
.cabinet .case{isolation:isolate}
.cabinet button:only-child{background-image:radial-gradient(ellipse at 46% 0,#ffe1a72e,transparent 60%),linear-gradient(transparent 79%,#211509a8 83%,#b58153 83.6%,#845836 85%,#472a19 99%)}
.memories{display:grid;grid-template-columns:35% 1fr;gap:18px;margin-top:32px}
.memories>div{border-right:1px solid var(--ui-line);padding-right:14px}
.memories blockquote{font:500 17px/1.85 var(--ink-serif);color:var(--ui-accent);margin:0 0 16px;white-space:pre-line;overflow-wrap:anywhere}
.memories p{white-space:pre-line;line-height:1.75;margin-bottom:9px}
.memories b{color:var(--ui-ink);margin-right:15px}
@media(prefers-reduced-motion:no-preference){
 .cabinet .case{transition:translate .24s ease}
 .cabinet button:is(:hover,[aria-pressed=true]) .case{translate:0 -5px}
}
</style>
