<script setup lang="ts">
import {computed,ref} from 'vue'
import {BookmarkPlus,BookOpen,ChevronDown,Ellipsis,EyeOff,Layers,RefreshCw} from 'lucide-vue-next'
import Cover from './Cover.vue'
import {type Family} from '../privacy'
import {followsComic} from '../comic_pages'
import {entryMap,health} from '../source_center'
import {type Mode,type Hit,type Card} from '../discovery'
import {chapterCount,itemId,shelved,sourceFacts,workCover,type Work} from '../discovery_results'

const props=defineProps<{card:Card;mode:Mode;inspect?:boolean;highlighted?:boolean;family:Family;library:Map<string,Work>;busy?:boolean;random?:boolean;canIgnore?:boolean;compare?:boolean;switching?:boolean;single?:boolean;picked?:boolean;canRotate?:boolean}>()
const emit=defineEmits<{select:[row:Hit];detail:[row:Hit];later:[row:Hit];read:[id:string];compare:[];author:[name:string];genre:[name:string];ignore:[row:Hit];another:[]}>()
const row=computed(()=>props.card.main)
const comic=props.family==='comic'
const id=computed(()=>itemId(row.value))
const site=computed(()=>entryMap.value.get(row.value.ref))
const book=computed(()=>props.library.get(id.value||''))
const active=computed(()=>shelved(row.value,props.library))
const count=computed(()=>chapterCount(book.value)||row.value.chapters||(!['file','stream'].includes(row.value.mode||'')&&row.value.count))
const label=computed(()=>id.value?active.value?'已入架':'回收站':row.value.mode==='folder'?'目录':row.value.mode==='file'?'整卷':row.value.fresh?'有更新':'')
const followed=computed(()=>!!book.value&&('favorite' in book.value?followsComic(book.value):!!book.value.follow))
const version=computed(()=>sourceFacts(row.value,site.value))
const details=computed(()=>[row.value.title,row.value.author,row.value.source_name,version.value].filter(Boolean).join(' · '))
const cover=computed(()=>workCover(row.value,book.value,comic))
const description=computed(()=>row.value.description||(book.value&&'description' in book.value?book.value.description:''))
const available=computed(()=>!id.value&&!['folder','file'].includes(row.value.mode||''))
const menu=ref(false)
function open(){menu.value=false;emit('detail',row.value)}
function focusOut(e:FocusEvent){if(!(e.currentTarget as HTMLElement).contains(e.relatedTarget as Node))menu.value=false}
</script>
<template>
  <article class="find-work" :data-layout="mode" :class="{'find-highlighted':highlighted}" :aria-label="row.title" @focusout="focusOut" @keydown.esc="menu=false">
    <button v-if="mode!=='compact'" class="find-cover" :aria-label="'查看《'+row.title+'》'" :title="details" :aria-pressed="inspect?!!highlighted:undefined" @click="inspect?emit('select',row):open()" @dblclick="inspect&&open()" @keydown.enter.prevent="open">
      <Cover :book="cover"/>
      <span v-if="!inspect&&label&&mode!=='covers'" class="find-label">{{label}}</span>
    </button>
    <div class="find-info">
      <button class="find-title" :title="row.title" @click="open">{{row.title}}</button>
      <div class="find-by">
        <span v-if="row.author&&!row.source_name?.split(' · ').includes(row.author)" :title="row.author">{{row.author}}</span>
        <span :title="row.source_name">{{row.source_name}}</span>
      </div>
      <template v-if="mode==='list'&&!compare">
        <small v-if="followed" class="find-subscription">追更中</small>
        <small>{{[version,count?count+(comic?' 话':' 章'):'',row.genres?.join('、'),compare&&site?health(site):''].filter(Boolean).join(' · ')}}</small>
        <p v-if="description">{{description}}</p>
        <small v-if="row.latest||row.updated||book?.current_title">{{[book?.current_title?'读至 '+book.current_title:'',row.latest?'最新 '+row.latest:'',row.updated].filter(Boolean).join(' · ')}}</small>
      </template>
      <span class="find-minor" v-if="mode==='compact'">{{label||version}}</span>
      <button v-if="card.variants.length>1" class="link find-multi" @click="emit('compare')"><Layers/>{{card.variants.length}} 个版本<ChevronDown/></button>
    </div>
    <template v-if="compare">
      <div class="edition-fact">
        <span>{{[row.version||row.edition,row.volume,row.translator,row.language].filter(Boolean).join(' · ')||'版本未标注'}}</span>
        <small v-if="count">{{count}}{{comic?' 话':' 章'}}</small>
        <small v-if="followed" class="find-subscription">追更中</small>
      </div>
      <div class="edition-fact">
        <span>{{row.latest||book?.current_title||'未提供最新章节'}}</span>
        <small v-if="book?.current_title&&row.latest">读至 {{book.current_title}}</small>
        <small v-else-if="row.updated">{{row.updated}}</small>
      </div>
      <div class="edition-fact">
        <span>{{site?health(site):'尚未检测'}}</span>
        <small>{{site?.allow_download?'允许离线':'仅在线阅读'}}</small>
      </div>
    </template>
    <div class="find-quick">
      <button v-if="active&&switching" class="link" :title="'对照《'+row.title+'》的阅读位置'" @click="open"><Layers/>对照进度</button>
      <button v-else-if="active&&id" class="link" :title="'继续阅读《'+row.title+'》'" aria-label="继续阅读" @click="emit('read',id)"><BookOpen/><span>继续阅读</span></button>
      <button v-else-if="available" class="link" :disabled="busy" :title="comic?'收藏并加入想看':'入架并加入待读'" :aria-label="comic?'加入想看':'稍后读'" @click="emit('later',row)"><BookmarkPlus/><span>{{comic?'加入想看':'稍后读'}}</span></button>
      <button v-if="(mode==='list'||picked)&&!(active&&switching)" :class="(single||picked)&&!active?'primary':'link'" @click="open">{{id?active?'已入架 · 查看':'回收站 · 查看':row.mode==='folder'?'打开目录':row.mode==='file'?'查看下载':'预览'}}</button>
      <button v-if="single&&canRotate" class="link" @click="emit('another')"><RefreshCw/>换一{{comic?'部':'本'}}</button>
      <button v-if="!compare" class="link" :aria-expanded="menu" :aria-label="row.title+' 的更多操作'" title="更多操作" @click="menu=!menu"><Ellipsis/></button>
    </div>
    <div class="find-options" v-if="menu">
      <button @click="open">查看作品</button>
      <button v-if="row.author&&row.author!==row.source_name" @click="menu=false;emit('author',row.author)">同一作者</button>
      <button v-if="row.genres?.length" @click="menu=false;emit('genre',row.genres[0])">同类 · {{row.genres[0]}}</button>
      <button v-if="random||canIgnore" @click="menu=false;emit('ignore',row)"><EyeOff/>不再推荐</button>
      <button @click="menu=false">收起</button>
    </div>
  </article>
</template>
