<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {ArrowLeftRight,Columns2,ChevronLeft,Grid2x2,Link2,Search,X} from 'lucide-vue-next'
import type {Book,BookNote} from '../book_types'
import CompareLeaf from './CompareLeaf.vue'
import Cover from './Cover.vue'
import {searchText} from '../search_text'

const props=defineProps<{generation:string;books:Book[];initial?:string}>()
const emit=defineEmits<{close:[]}>()
const eligible=computed(()=>new Map(props.books.map(b=>[b.id,b])))
const first=eligible.value.get(props.initial||'')||props.books[0]
const other=props.books.find(b=>b!==first&&b.title===first.title)||props.books.find(b=>b!==first)
const a=ref(first?.id||''),b=ref(other?.id||'')
const pane=ref<HTMLDialogElement>(),workspace=ref<HTMLElement>()
const left=shallowRef<InstanceType<typeof CompareLeaf>>(),right=shallowRef<InstanceType<typeof CompareLeaf>>()
const sides=computed(()=>[eligible.value.get(a.value),eligible.value.get(b.value)])
const ratio=ref(50),swap=ref(false),sync=ref(false),focus=ref(-1),pick=ref(-1),query=ref(''),limit=ref(60)
const added=shallowRef<BookNote[]>([])
// 键盘顺序跟随屏幕上的左右栏，序号用作稳定键，交换时保留各栏阅读位置。
const panes=computed(()=>(swap.value?[1,0]:[0,1]).map(i=>({i,book:sides.value[i]})))
const saving=computed(()=>!!left.value?.saving||!!right.value?.saving)
const results=computed(()=>{
 const q=searchText(query.value)
 return props.books.filter(w=>!q||searchText(w.title+' '+w.author+' '+w.format).includes(q))
})
const canSync=computed(()=>sides.value.every(book=>book&&book.format!=='pdf')&&focus.value===-1)
watch(canSync,value=>{if(!value)sync.value=false})
function move(side:number,position:number){
 if(sync.value&&canSync.value)(side?left:right).value?.syncTo(position)
}
let trigger:HTMLElement|null=null
function dismissPicker(){
 const side=pick.value
 pick.value=-1
 const origin=trigger
 trigger=null
 void nextTick(()=>{
  const target=origin?.isConnected?origin:workspace.value?.querySelectorAll<HTMLElement>('.paired-page')[side]?.querySelector<HTMLElement>('.leaf-name')
  target?.focus({preventScroll:true})
 })
}
function choose(side:number){
 if(saving.value)return
 trigger=document.activeElement instanceof HTMLElement?document.activeElement:null
 pick.value=side;query.value='';limit.value=60
 void nextTick(()=>pane.value?.querySelector<HTMLInputElement>('.pair-picker input')?.focus())
}
function select(book:Book){
 if(!eligible.value.has(book.id)||pick.value<0||saving.value)return
 if(pick.value===0)a.value=book.id
 else b.value=book.id
 sync.value=false;dismissPicker()
}
function enlarge(side:number){focus.value=focus.value===side?-1:side}
function close(){
 if(saving.value)return
 pane.value?.close()
 emit('close')
}
function back(){
 if(pick.value!==-1)dismissPicker()
 else if(focus.value!==-1)focus.value=-1
 else close()
}
function size(n:number){ratio.value=Math.max(27,Math.min(73,Math.round(n)))}
function resize(event:PointerEvent){
 const rect=workspace.value?.getBoundingClientRect()
 if(rect&&(event.target as HTMLElement).hasPointerCapture(event.pointerId))size((event.clientX-rect.left)*100/rect.width)
}
onMounted(()=>pane.value?.showModal())
onBeforeUnmount(()=>pane.value?.close())
defineExpose({saving})
</script>
<template>
 <dialog class="ui dual-desk" ref="pane" aria-label="双书对照" @keydown.stop @cancel.prevent="back">
  <header :inert="pick>=0">
   <button :disabled="saving" @click="close"><ChevronLeft/>返回书架</button>
   <span/>
   <button @click="choose(focus<0?Number(!swap):focus)" :disabled="saving" title="选择要对照的另一本书"><Grid2x2/>选择对照书</button>
   <button :disabled="focus!==-1" @click="swap=!swap;ratio=100-ratio"><ArrowLeftRight/>交换位置</button>
   <button aria-label="同步滚动" :aria-pressed="sync" :disabled="!canSync" :title="canSync?'按两侧当前章节的滚动比例联动，不自动翻章':'文本双栏可启用同步滚动'" @click="sync=!sync">
    <component :is="sync?Link2:Columns2"/>{{sync?'同步滚动中':'同步滚动'}}
   </button>
   <button :disabled="saving" @click="close"><X/>结束对照</button>
  </header>
  <main :inert="pick>=0" ref="workspace" :style="{'--split':ratio+'%'}" :class="{expanded:focus!==-1}">
   <template v-for="{book,i} of panes" :key="i">
    <section v-show="focus===-1||focus===i" class="paired-page" :class="{'is-left':i===Number(swap)}" :aria-label="i===Number(swap)?'左侧书籍':'右侧书籍'" :style="{order:i===Number(swap)?0:2}">
     <CompareLeaf v-if="book" :key="book.id" :ref="el=>{if(!i)left=el as InstanceType<typeof CompareLeaf>;else right=el as InstanceType<typeof CompareLeaf>}"
       :book="book" :generation="generation" :expanded="focus===i" :added="added" :pending="saving"
       @annotated="added=[...added,$event]" @choose="choose(i)" @enlarge="enlarge(i)" @move="move(i,$event)"/>
     <div v-else class="pair-blank">
       <p>{{books.length?'选择另一本书，或对照同一本书的不同章节。':'导入本地 TXT、EPUB 或 PDF 后即可开始对照。'}}</p>
       <button v-if="books.length" @click="choose(i)">选择对照书籍</button>
     </div>
    </section>
   </template>
   <div v-if="focus===-1" role="separator" aria-label="调整对照比例" aria-orientation="vertical" :aria-valuenow="ratio" :aria-valuemin="27" :aria-valuemax="73" tabindex="0"
     @pointerdown="($event.currentTarget as HTMLElement).setPointerCapture($event.pointerId)" @pointermove="resize" @dblclick="ratio=50"
     @keydown.left.prevent="size(ratio-3)" @keydown.right.prevent="size(ratio+3)" @keydown.home.prevent="ratio=50"/>
  </main>
  <div class="pair-picker" v-if="pick>=0" @click.self="dismissPicker">
   <section>
    <header><h2>选择{{pick===Number(swap)?'左':'右'}}侧书籍</h2><button aria-label="取消换书" @click="dismissPicker"><X/></button></header>
    <label><Search/><input v-model="query" @input="limit=60" type="search" aria-label="在本地书籍中查找" placeholder="书名、作者、格式"></label>
    <div>
     <button v-for="item of results.slice(0,limit)" :key="item.id" :aria-pressed="sides[pick]?.id===item.id" @click="select(item)">
      <Cover :book="item"/><span>{{item.title}}<small>{{item.author||'作者未详'}} · {{item.format.toUpperCase()}}</small></span>
     </button>
     <button v-if="results.length>limit" @click="limit+=60">继续显示</button>
     <p v-if="!results.length">未找到相符的本地书籍。</p>
    </div>
    <small>对照不会改写原阅读进度。书签和摘录会保存到各自的书中。</small>
   </section>
  </div>
 </dialog>
</template>
<style src="../duplex.css"></style>
