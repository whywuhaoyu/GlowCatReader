<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ChevronLeft,ChevronRight,ChevronsLeft,ChevronsRight} from 'lucide-vue-next'
const props=defineProps<{total:number;page:number;size:number;more?:boolean;canLoad?:boolean;label?:string;fixed?:boolean}>()
const emit=defineEmits<{page:[number];size:[number];load:[]}>()
const jump=ref('')
const pages=computed(()=>Math.max(1,Math.ceil(props.total/props.size)))
const current=computed(()=>Math.max(1,Math.min(pages.value,props.page)))
const start=computed(()=>(current.value-1)*props.size)
const numbers=computed(()=>{
  const first=Math.max(1,Math.min(pages.value-4,current.value-2))
  return Array.from({length:Math.min(5,pages.value)},(_,i)=>first+i)
})
watch(()=>props.page,()=>{jump.value=''})
function go(n:number){
  if(!Number.isFinite(n))return
  const page=Math.max(1,Math.min(pages.value,Math.trunc(n)))
  if(page!==props.page)emit('page',page)
  jump.value=''
}
</script>

<template>
  <nav v-if="total" class="ui result-pager" :aria-label="label||'分页'">
    <span class="pager-count" aria-live="polite">{{start+1}}–{{Math.min(total,start+size)}} <span>{{more?'已载入':'共'}} {{total}} 项</span></span>
    <select v-if="!fixed" aria-label="每页数量" :value="size" @change="emit('size',Number(($event.target as HTMLSelectElement).value))">
      <option v-for="num in [12,24,36,48,60]" :value="num" :key="num">每页 {{num}} 项</option>
    </select>
    <div class="pager-numbers">
      <button aria-label="首页" title="已取得内容的第一页" :disabled="current===1" @click="go(1)"><ChevronsLeft/></button>
      <button aria-label="上一页" :disabled="current===1" @click="go(current-1)"><ChevronLeft/></button>
      <button v-for="n in numbers" :key="n" class="pager-digit" :aria-label="'第 '+n+' 页'" :aria-current="current===n?'page':undefined" @click="go(n)">{{n}}</button>
      <span class="pager-position">{{current}}{{more?'':' / '+pages}}</span>
      <button aria-label="下一页" :title="current===pages&&canLoad?'继续查询所选来源':'下一页'" :disabled="current===pages&&!canLoad" @click="current<pages?go(current+1):emit('load')"><ChevronRight/></button>
      <button v-if="!more" aria-label="末页" :disabled="current===pages" @click="go(pages)"><ChevronsRight/></button>
    </div>
    <span v-if="!more" class="pager-total">共 {{pages}} 页</span>
    <form v-if="pages>1" @submit.prevent="go(Number(jump))">
      <input type="number" min="1" :max="pages" step="1" :placeholder="String(current)" v-model="jump" required aria-label="跳转页码">
      <button type="submit" class="link">跳转</button>
    </form>
  </nav>
</template>

<style scoped>
.ui.result-pager{
  display:flex;align-items:center;justify-content:center;gap:12px;flex-wrap:wrap;
  border-top:1px solid var(--ui-line);padding:12px 0;min-width:0;font:400 calc(13px * var(--font-scale))/1.5 var(--font-ui);
  color:var(--ui-muted);font-variant-numeric:tabular-nums;container:result-nav / inline-size
}
.result-pager .pager-count{margin-right:auto;color:var(--ui-ink);white-space:nowrap}
.pager-count span{margin-left:6px;color:var(--ui-muted)}
.pager-numbers,.result-pager form{display:flex;align-items:center;gap:2px}
.result-pager .pager-numbers button,.result-pager form button{padding:4px;min-width:30px;height:32px;background:transparent;border-color:transparent;color:var(--ui-ink)}
.result-pager .pager-numbers button[aria-current=page]{background:var(--chosen);color:var(--ui-accent);font-weight:700}
.result-pager button:disabled{opacity:.35}
.result-pager svg{width:17px;height:17px}
.result-pager select,.result-pager input{padding:4px 7px;width:auto;height:32px;border:1px solid var(--ui-line);color:var(--ui-ink);background-color:transparent}
.result-pager input[type=number]{text-align:center;width:3.8em;appearance:textfield}
.result-pager input::-webkit-inner-spin-button{display:none}
.pager-position{display:none;padding-inline:5px;color:var(--ui-ink)}
@container result-nav (max-width:760px){
  .pager-digit,.pager-total{display:none!important}.pager-position{display:inline}
}
@container result-nav (max-width:550px){
  .pager-count span{display:none}
}
@media(max-height:650px){.ui.result-pager{padding-block:6px}}
</style>
