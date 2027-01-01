<script setup lang="ts">
import {computed,ref,useId,onBeforeUnmount,watch,nextTick} from 'vue'
import {ArrowUpDown,Check,ChevronDown,Ellipsis,FolderInput,Minimize2,Search,SlidersHorizontal,X} from 'lucide-vue-next'
import {studyFor,studyImmersive} from '../study'
import {useShelfPopup,type ShelfView} from '../shelf_layout'
import ShelfViewPicker from './ShelfViewPicker.vue'
const props=defineProps<{heading:string;comic?:boolean;organizing?:boolean;selection?:string;columns:number;folders:boolean;busy:boolean;canImport:boolean;canOrganize:boolean;count:number}>()
const view=defineModel<ShelfView>('view',{required:true})
const density=defineModel<string>('density',{required:true})
const query=defineModel<string>('query',{required:true})
const emit=defineEmits<{folders:[];import:[];organize:[];preview:[];settings:[]}>()
const input=ref<HTMLInputElement>(),more=ref<HTMLElement>(),sort=ref<HTMLElement>(),uid=useId()
const current=computed(()=>studyFor(props.comic?'comic':'novel'))
const organizeButton=ref<HTMLButtonElement>()
const imports=ref<HTMLElement>()
const folderButton=ref<HTMLButtonElement>(),moreTrigger=ref<HTMLButtonElement>(),importButton=ref<HTMLButtonElement>()
function focus(){
  input.value?.focus()
  input.value?.select()
}
const shown=useShelfPopup()
const flatTools=computed(()=>!props.organizing||!current.value.physical)
function keyboard(e:KeyboardEvent){
  if(e.defaultPrevented||e.isComposing||!studyImmersive.value||e.key!=='Escape'||document.querySelector('dialog[open],:popover-open'))return
  e.preventDefault()
  studyImmersive.value=false
}
watch(studyImmersive,v=>{if(v)window.addEventListener('keydown',keyboard);else window.removeEventListener('keydown',keyboard)},{immediate:true})
onBeforeUnmount(()=>{studyImmersive.value=false;window.removeEventListener('keydown',keyboard)})
function drawerReturn(){
  const id=folderButton.value?.getAttribute('aria-controls')
  const target=id&&document.getElementById(id)?.querySelector<HTMLButtonElement>('.folder-return')
  return target&&target.getClientRects().length?target:undefined
}
// 遮住书的浮层在选定后退回标题。常驻栏、平面分栏和拖放目标保持原状。
function finishBrowse(){
  if(props.folders&&drawerReturn())emit('folders')
}
// 窄窗的分类抽屉会盖住打开它的标题。打开时让键盘从抽屉顶部开始。
watch(()=>props.folders,async open=>{
  if(!open)return
  // 小说与漫画的目录和标题挂载顺序不同。等同帧 v-show 提交后再判断可见性。
  await nextTick()
  const trigger=folderButton.value
  if(!props.folders||!trigger||document.activeElement!==trigger)return
  drawerReturn()?.focus({preventScroll:true})
})
defineExpose({focus,finishBrowse,moreTrigger,importButton,folderButton,organizeButton})
</script>
<template>
  <button v-if="studyImmersive" class="leave-room" title="退出沉浸浏览（Esc）" aria-label="退出沉浸浏览" @click="studyImmersive=false"><Minimize2/></button>
  <header v-show="!studyImmersive" class="study-bar" :data-layout="current.physical?current.style:''">
    <slot name="back"/>
    <button ref="folderButton" class="study-title" :aria-expanded="folders" :aria-controls="comic?'cm-organizer':'book-folders'" :aria-label="comic?'漫画分类与分组':'分类与分组'"
      :title="heading+' · '+count+(comic?' 部':' 本')+'，管理分类与分组'" @click="emit('folders')"><span>{{heading}}</span><ChevronDown/></button>
    <div class="study-search">
      <Search/><input ref="input" type="search" v-model="query" :placeholder="comic?'漫画或作者':'书名或作者'" :title="comic?'搜索漫画或作者':'搜索书名或作者'" :aria-label="comic?'搜索漫画':'搜索书架'" aria-keyshortcuts="Control+f" @keydown.enter="!organizing&&!$event.isComposing&&$event.keyCode!==229&&emit('preview')" @keydown.esc.stop="!$event.isComposing&&$event.keyCode!==229&&(query='')">
      <button v-if="query" aria-label="清空搜索" @click="query='';focus()"><X/></button>
    </div>
    <slot name="filter"/>
    <span v-if="organizing&&current.physical" class="room-pick-summary" :title="selection||'点按封面选择，按住 Shift 连选。也可用方向键移到另一本，按空格勾选。'">
      <span class="pick-keys">方向键换书，空格勾选</span>
      <span class="pick-names">{{selection?'已选 · '+selection:'点按封面选择，按住 Shift 连选'}}</span>
    </span>
    <button v-if="flatTools" class="study-tool" aria-label="排序" :popovertarget="uid+'-sort'"><ArrowUpDown/><span>排序</span></button>
    <div popover="auto" class="study-small-menu study-order" @toggle="shown" ref="sort" :id="uid+'-sort'" @click="($event.target as Element).closest('button')&&sort?.hidePopover()"><slot name="sort"/></div>
    <ShelfViewPicker v-if="flatTools" :ordinary="organizing" @settings="emit('settings')" v-model:view="view" v-model:density="density" :columns="columns" :comic="comic"/>
    <div class="study-import" :class="{'batch-import':organizing}">
      <button ref="importButton" class="study-tool" :aria-label="comic?'导入漫画':'导入书籍'"
        :title="busy?'正在处理书架操作':!canImport?'书目尚未就绪，暂不能导入':comic?'导入漫画':'选择文件导入书籍'"
        :aria-busy="busy" :disabled="busy||!canImport" @click="emit('import')"><FolderInput/><span>导入</span></button>
      <template v-if="$slots.imports">
        <button class="study-tool study-import-toggle" aria-label="更多导入方式" title="更多导入方式"
          :disabled="busy||!canImport" :popovertarget="uid+'-imports'"><ChevronDown/></button>
        <div popover="auto" class="study-small-menu study-import-menu" :id="uid+'-imports'" ref="imports" @toggle="shown"
          @click="($event.target as Element).closest('button')&&!($event.target as Element).closest('.app-select')&&imports?.hidePopover()">
          <slot name="imports"/>
        </div>
      </template>
    </div>
    <button ref="organizeButton" class="study-tool" :class="{'room-pick-done':organizing}" :aria-pressed="!!organizing"
      :aria-label="organizing?'完成整理':comic?'整理漫画':'整理书架'"
      :title="busy?'正在处理书架操作':organizing?'完成整理':!canImport?'书目尚未就绪，暂不能整理':!canOrganize?'当前没有可整理的作品':undefined"
      :aria-busy="busy" :disabled="busy||!organizing&&!canOrganize" @click="emit('organize')">
      <Check v-if="organizing"/><SlidersHorizontal v-else/><span>{{organizing?'完成整理':'整理'}}</span>
    </button>
    <button v-if="flatTools" ref="moreTrigger" class="study-tool" title="更多操作" aria-label="更多操作" :popovertarget="uid+'-more'"><Ellipsis/></button>
    <div popover="auto" class="study-small-menu" @toggle="shown" :id="uid+'-more'" ref="more" @click="($event.target as Element).closest('button')&&!($event.target as Element).closest('.app-select')&&more?.hidePopover()">
      <slot v-if="organizing" name="quick"/>
      <slot v-else name="more"/>
    </div>
  </header>
</template>
