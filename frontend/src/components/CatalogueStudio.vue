<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {Bookmark,Backpack,Stamp,CheckCircle,Files,LibraryBig,ListFilter,Move,Search,X} from 'lucide-vue-next'
import {activeList,familyOf,keyFor,workKey,pages,profile,workFormat,workProgress,type Work,type PageName} from '../catalogue'
import type {Family} from '../privacy'
import type {useLibraryList} from '../library_list'
import CatalogueLists from './CatalogueLists.vue'
import CataloguePlacement from './CataloguePlacement.vue'
import CollectionWall from './CollectionWall.vue'
import TravelBooks from './TravelBooks.vue'
import CatalogueHealth from './CatalogueHealth.vue'
import CatalogueRecord from './CatalogueRecord.vue'
import RecentCover from './RecentCover.vue'
import LibraryListStatus from './LibraryListStatus.vue'

const props=defineProps<{request:{family:Family;id:string;page:PageName};generation:string;works:Work[];lists:ReturnType<typeof useLibraryList>[]}>()
const emit=defineEmits<{close:[];apply:[id:string];visit:[w:Work,detail?:boolean]}>()
const panel=ref<HTMLDialogElement>(),page=ref(props.request.page),seed=ref(keyFor(props.request.family,props.request.id))
const icons=[Bookmark,Files,LibraryBig,ListFilter,Move,Stamp,Backpack,CheckCircle]
const dirty=ref(false),action=shallowRef<()=>void>()
function guard(fn:()=>void){
 if(dirty.value)action.value=fn
 else fn()
}
function discard(){const go=action.value;dirty.value=false;action.value=undefined;go?.()}
function close(){guard(()=>emit('close'))}
function visit(w:Work,detail=false){guard(()=>emit('visit',w,detail))}
function switchPage(p:PageName,w?:Work){
 if(page.value===p&&!w)return
 guard(()=>{if(w)seed.value=workKey(w);page.value=p;query.value='';limit.value=80})
}
const ready=computed(()=>props.lists.every(l=>l.state.value==='ready'))
const loading=computed(()=>props.lists.some(l=>l.state.value==='loading'))
const family=computed(()=>props.request.family)
const all=computed(()=>props.works.filter(w=>familyOf(w)===family.value))
const current=computed(()=>props.works.find(w=>workKey(w)===seed.value)||all.value[0]||props.works[0])
const query=ref(''),limit=ref(80)
const results=computed(()=>{
 const term=query.value.trim().toLocaleLowerCase()
 return !term?props.works:props.works.filter(w=>[w.title,w.author,profile(w).group,profile(w).series,profile(w).tags].some(v=>v?.toLocaleLowerCase().includes(term)))
})
watch(query,()=>limit.value=80)
function apply(id:string){guard(()=>emit('apply',id))}
defineExpose({requestExit:guard})
onMounted(()=>panel.value?.showModal())
onBeforeUnmount(()=>panel.value?.close())
</script>
<template>
 <dialog class="ui catalogue-studio" ref="panel" aria-label="私人藏书" @cancel.prevent="action?action=undefined:close()" @click.self="close" @keydown.stop>
  <article class="catalogue-layout">
   <header><h2>私人藏书</h2><span>{{works.length}} 部作品</span><button aria-label="关闭私人藏书" @click="close"><X/></button></header>
   <nav aria-label="藏书管理">
    <button v-for="(name,i) in pages" :key="name" :aria-pressed="page===name" @click="switchPage(name)"><component :is="icons[i]"/>{{name}}</button>
    <button v-if="activeList(family)" @click="apply('')">返回全部藏书</button>
   </nav>
   <main>
    <LibraryListStatus v-if="!dirty" :lists="lists"/>
    <p v-if="loading&&!dirty" role="status">正在核对藏书…</p>
    <template v-else-if="page==='藏书卡'||page==='系列与版本'">
     <div v-if="current" class="cat-split">
      <div class="cat-index">
       <label class="cat-query"><Search/><input v-model="query" type="search" placeholder="书名、作者、套书" aria-label="查找藏书卡"></label>
       <div class="cat-scroll">
        <button v-for="w in results.slice(0,limit)" :key="workKey(w)" :aria-pressed="workKey(current)===workKey(w)" :title="w.title" @click="workKey(w)!==workKey(current)&&switchPage(page,w)">
         <RecentCover :item="w" local-only/><span>{{w.title}}<small>{{workFormat(w)}} · {{workProgress(w)}}%</small></span>
        </button>
        <button v-if="results.length>limit" @click="limit+=80">再看 80 部</button>
        <p v-if="!results.length">没有找到相符的作品。</p>
       </div>
      </div>
      <CatalogueRecord :key="workKey(current)+page" :work="current" :works="works" :series="page==='系列与版本'" :ready="ready"
       @dirty="dirty=$event" @visit="visit" @select="switchPage(page,$event)" @list="switchPage('收藏与清单',$event)"/>
     </div>
     <p v-else>还没有可以显示的藏书。导入书籍或漫画后，就可以在这里整理资料。</p>
    </template>
    <CatalogueLists v-else-if="page==='收藏与清单'||page==='智能书架'" :key="page" :works="works" :smart="page==='智能书架'" :current="current" :family="family" :ready="ready"
      @dirty="dirty=$event" @visit="visit" @apply="apply"/>
    <CataloguePlacement v-else-if="page==='手动摆放'" :works="all" :family="family" :current="current" :ready="ready" @apply="apply"/>
    <CollectionWall v-else-if="page==='我的典藏'" :works="works" @visit="visit" @select="switchPage('藏书卡',$event)"/>
    <TravelBooks v-else-if="page==='只带三本书'" :works="works" :generation="generation" :ready="ready"
      @dirty="dirty=$event" @visit="visit"/>
    <CatalogueHealth v-else :works="works" :generation="generation" :ready="ready" @visit="visit" @select="switchPage('藏书卡',$event)"/>
   </main>
   <div v-if="action" class="cat-confirm" role="alert"><strong>有尚未保存的更改</strong><button autofocus @click="action=undefined">继续编辑</button><button @click="discard">放弃更改</button></div>
  </article>
 </dialog>
</template>
<style src="../catalogue.css"></style>
