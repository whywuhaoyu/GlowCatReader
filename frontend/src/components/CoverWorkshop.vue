<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {ChevronLeft,ChevronRight,GalleryHorizontal,ImagePlus,Library,X,Undo2} from 'lucide-vue-next'
import {api,native} from '../api'
import type {Book} from '../book_types'
import {
  allSeries,bindingFor,commitCovers,coverDesign,coverKey,coverProblem,savedChoice,hasDesign,effectiveChoice,defaultChoices,defaultFor,
  validChoice,type CoverBook,type WorkshopBook,type CoverChoice,
} from '../cover_design'
import {editionNames,editionPrints,representative} from '../edition_art'
import {cycleDialogFocus} from '../shelf_layout'
import {canShow,coverMode,curtainOpen,shield,workRating} from '../privacy'
import Cover from './Cover.vue'
import BindingOptions from './BindingOptions.vue'
import BindingPreview from './BindingPreview.vue'

type Uploaded={preview:string;sha256:string;width:number;height:number;path:string}
const props=defineProps<{books:WorkshopBook[];generation:string;neighbours?:WorkshopBook[];draft?:{title:string;author:string}}>()
const emit=defineEmits<{close:[];busy:[value:boolean];saved:[message:string,updated?:Book]}>()
const books=props.books
const single=books.length===1?books[0]:undefined
const batch=!single
const comic=books[0]?.format==='漫画'
const family=comic?'comic':'novel'
const initial=single?savedChoice(single):{}
const locked=ref(!!initial.locked)
const editingLocked=computed(()=>!!initial.locked&&locked.value)
const allowed=(book:WorkshopBook)=>!shield.value&&!curtainOpen.value&&canShow(book,family,'library')&&
  coverMode(book,family)==='show'&&(!batch||workRating(book,family)!=='adult')
const permitted=computed(()=>books.filter(allowed))
const explicit=ref(new Set<string>()),protection=ref(false)
const protectedBooks=computed(()=>permitted.value.filter(b=>hasDesign(b)||b.cover_url||b.cover_sha256))
const target=computed(()=>single?permitted.value:permitted.value.filter(b=>!savedChoice(b).locked&&
  ((!hasDesign(b)&&!b.cover_url&&!b.cover_sha256)||explicit.value.has(b.id))))
const neighbours=computed(()=>(props.neighbours||books).filter(allowed))
const auditPage=ref(0),selected=ref(0),page=ref(0),pageSize=24
const collection=computed<WorkshopBook[]>(()=>single&&target.value.length&&props.draft?[{...single,...props.draft}]:target.value)
const pages=computed(()=>Math.ceil(collection.value.length/pageSize))
const screen=computed(()=>collection.value.slice(page.value*pageSize,(page.value+1)*pageSize))
const sample=computed(()=>collection.value[selected.value])
const example=computed(()=>sample.value as WorkshopBook)
const proof=computed(()=>({...sample.value,cover_url:null}))
const previous=computed(()=>{
  const {previous:history={},batchIds}=coverDesign.value
  const group=batch&&new Set(batchIds||[])
  return permitted.value.filter(b=>Object.hasOwn(history,coverKey(b))&&
    (!group||group.has(coverKey(b))&&!savedChoice(b).locked))
})
const startingStyle=single?effectiveChoice(single):{}
const draft=ref<CoverChoice>({...startingStyle})
type RestoreAction='custom'|'original'|'page'|'restore'
const restoreLabels={custom:'恢复上传图',original:'恢复首图',page:'恢复指定内页',restore:'恢复上次图片'}
const restore=ref<RestoreAction>()
const savedStyles=new Map<number,CoverChoice>()
const tone=computed(()=>draft.value.tone),series=computed(()=>draft.value.series),variant=computed(()=>draft.value.variant)
const initialSource=single?(single.cover_url||single.cover_sha256)&&(!single.cover_sha256||single.cover_sha256!==initial.insteadOf)?'original':'art':'keep'
const source=ref<'art'|'original'|'upload'|'embedded'|'keep'|'restore'>(initialSource)
let priorSource:typeof source.value=source.value
const upload=shallowRef<Uploaded>()
const embedded=single?.format==='epub'?'/api/books/'+encodeURIComponent(single.id)+'/embedded-cover':''
const remix=ref(0)
const paired=ref(false)
const confirm=ref<HTMLDialogElement>()
type ExitAction='leave'|'undo'|(()=>void)
const pending=ref<ExitAction>('leave')
const comparisons=[
  {series:'woodcut',tone:'stone',title:'蓝绿海岸木刻',note:'海盐青与深蓝交错，白线勾出浪头与远处的帆影。'},
  {series:'wash',tone:'jade',title:'松针绿山水套印',note:'远山用浅墨叠出层次，松枝和屋脊落在近岸。'},
  {series:'quay',tone:'stone',title:'锈红几何构成',note:'锈红色面与细直线交叠，把书名留在纸白处。'},
  {series:'stitched',tone:'night',title:'黛蓝线装',note:'靛蓝书衣衬出米色题签，书角钤一枚朱印。'},
  {series:'reeds',tone:'stone',title:'米黄植物铜版',note:'芦穗与细叶用褐色细线刻画，底色接近本色棉纸。'},
  {series:'horizon',tone:'soot',title:'黑色现代字排',note:'浅色书名与墨黑底拉开明暗，细线在海平线交汇。'},
] as const
const selectedComparison=computed(()=>source.value==='art'&&(!draft.value.edition||draft.value.edition===1)&&!variant.value&&!remix.value?
  comparisons.find(item=>item.series===series.value&&item.tone===tone.value):undefined)
const compareTrigger=ref<HTMLButtonElement>()
let editTop=0
function showComparison(value:boolean){
  if(value===paired.value)return
  if(value)editTop=scroll.value?.querySelector('.press-panel')?.scrollTop||0
  paired.value=value
  void nextTick(()=>{
    const panel=scroll.value?.querySelector<HTMLElement>('.press-panel')
    panel?.scrollTo(0,value?0:editTop)
    const button=value?panel?.querySelector<HTMLButtonElement>('[aria-pressed=true]')||panel?.querySelector('button'):compareTrigger.value
    button?.focus({preventScroll:!value})
  })
}
const wall=ref(false),busy=ref(false),error=ref('')
const dialog=ref<HTMLDialogElement>(),scroll=ref<HTMLElement>()
const status=computed(()=>{
  if(!target.value.length)return '暂无可调整的作品'
  return (single?'单本':'批量 '+target.value.length+' 本')+' · '+(sample.value?.title||'')
})
const skipNote=computed(()=>{
  let images=0,manual=0,locks=0
  for(const b of protectedBooks.value){
    if(savedChoice(b).locked)locks++
    else if(!explicit.value.has(b.id)){
      if(b.cover_url||b.cover_sha256)images++
      else manual++
    }
  }
  return [images?'保留 '+images+' 张图片封面':'',manual?'保留手选 '+manual+' 本':'',
    locks?'已锁定 '+locks+' 本':''].filter(Boolean).join(' · ')
})
const caption=computed(()=>{
  if(batch)return ['已选 '+permitted.value.length+' 本',skipNote.value,'本次可调整 '+target.value.length+' 本'].filter(Boolean).join(' · ')
  if(!sample.value)return '作品受隐私设置保护。'
  if(editingLocked.value)return '这本书的装帧已锁定，解锁后可修改。'
  if(source.value==='restore'&&restore.value)return '待'+restoreLabels[restore.value]+'，保存后切换图片来源。'
  if(source.value==='upload'||source.value==='embedded')return '仅替换书库内的封面副本，可恢复上一步图片。'
  if(source.value==='art'&&!draft.value.photo&&[...savedStyles.values()].some(c=>c.photo)){
    return '当前版式不使用原图，切回原取景类别可找回本次裁切。'
  }
  if(props.draft&&single&&(single.title!==sample.value.title||single.author!==sample.value.author))return '按填写的资料预览。书名和作者需在编辑页另行保存。'
  return single?.cover_url&&source.value==='art'?'原图保留，可随时切回。':''
})
function keyOf(choice:CoverChoice){return JSON.stringify(choice,Object.keys(choice).sort())}
function choice(book:CoverBook):CoverChoice{
  if(source.value==='keep')return savedChoice(book)
  if(single&&source.value===initialSource&&locked.value===!!initial.locked&&!remix.value&&keyOf(draft.value)===keyOf(startingStyle))return initial
  const result:CoverChoice=source.value==='art'?{...draft.value}:{}
  if(source.value==='art'&&book.cover_sha256)result.insteadOf=book.cover_sha256
  if(remix.value){
    const prior=savedChoice(book)
    const pool=coverDesign.value.favorites.length?coverDesign.value.favorites:allSeries
    const index=pool.indexOf(bindingFor(book,prior).series)
    result.series=pool[((index<0?bindingFor(book).seed:index)+remix.value)%pool.length]
    result.variant=(prior.variant||0)+remix.value
  }
  if(batch){
    const {volume,spine,imprint,memo,belt}=savedChoice(book)
    Object.assign(result,{volume,spine,imprint,memo,belt})
  }
  if(locked.value){
    if(!result.edition&&!result.series&&source.value==='art'){
      Object.assign(result,defaultFor(book,defaultChoices(family)))
    }
    result.locked=true
  }else delete result.locked
  return result
}
function previewChoice(book:CoverBook):CoverChoice{
  if(source.value==='keep')return effectiveChoice(book)
  const selected=choice(book)
  if(source.value==='art'&&keyOf(selected)==='{}')return defaultFor(book,defaultChoices(family))
  return selected
}
const dirty=computed(()=>source.value==='upload'||source.value==='embedded'||source.value==='restore'||
  source.value!=='keep'&&target.value.some(b=>keyOf(choice(b))!==keyOf(savedChoice(b))))
const unavailable=computed(()=>{
  if(busy.value)return '正在处理…'
  if(coverProblem.value||editingLocked.value)return coverProblem.value||'单本装帧已锁定，请先解锁。'
  if(protection.value)return '请先确认保护明细。'
  if(!target.value.length)return '没有可调整的作品。'
  if(!validChoice(choice(sample.value)))return '请核对卷号、题字和装帧参数。'
  if(!dirty.value){
    if(source.value==='keep')return '请选择装帧。'
    return single?'当前没有改动。全局默认装帧在「设置 → 封面与装帧」。':'当前没有需要保存的更改。'
  }
  return ''
})
const canSave=computed(()=>!unavailable.value)
function setArt(value:CoverChoice){
  if(editingLocked.value)return
  draft.value={...draft.value,...value};source.value='art'
  error.value='';restore.value=undefined;remix.value=0
}
function personalFields(c:CoverChoice):CoverChoice{
  const {volume,spine,imprint,belt,memo,thickness,ribbon}=c
  return {volume,spine,imprint,belt,memo,thickness,ribbon}
}
function applyArt(value:CoverChoice){
  if(editingLocked.value||busy.value)return
  const old=draft.value
  savedStyles.set(old.edition||1,{...old})
  draft.value=personalFields(old)
  setArt(value)
}
function switchEdition(id:number){
  if((draft.value.edition||1)===id){
    // 图片预览只是临时切换观察对象，返回本类要接着编辑最新稿。
    if(source.value!=='art')setArt(draft.value.edition||draft.value.series?{}:representative(id))
    return
  }
  const old=savedStyles.get(id)
  const {font,authorFont,tracking,scale}=draft.value
  applyArt({...(old||{...representative(id),font,authorFont,tracking,scale}),...personalFields(draft.value)})
}
function reset(){
  applyArt({})
}
function shuffle(){
  const c=draft.value.edition
  if(c&&c!==1){setArt({print:((draft.value.print||0)+1)%editionPrints[c].length});return}
  const now=single?bindingFor(sample.value,choice(single)).series:undefined
  if(now)setArt({series:allSeries[(allSeries.indexOf(now)+1)%allSeries.length],variant:undefined})
  else{
    const next=remix.value+1
    setArt({series:undefined});remix.value=next
  }
}
function working(value:boolean){busy.value=value;emit('busy',value)}
function goTo(index:number){
  selected.value=(index+collection.value.length)%collection.value.length
  page.value=Math.floor(selected.value/pageSize)
}
function showWall(value:boolean){
  wall.value=value;protection.value=false
  void nextTick(()=>{if(scroll.value)scroll.value.scrollTop=0})
}
function completeExit(action:ExitAction){
  if(action==='undo'){void undo();return}
  emit('close')
  // 退出程序还要让父页核对仍在编辑的书目信息。Esc 和取消只返回原书架。
  if(typeof action==='function')void nextTick(action)
}
function exit(action:ExitAction='leave'){
  if(busy.value||confirm.value?.open)return
  if(dirty.value){
    pending.value=action
    confirm.value?.showModal()
  }else completeExit(action)
}
function discard(){
  confirm.value?.close()
  completeExit(pending.value)
}
function leave(){
  if(busy.value)return
  if(confirm.value?.open)confirm.value.close()
  else if(wall.value||protection.value)showWall(false)
  else if(paired.value)showComparison(false)
  else exit()
}
defineExpose({leave,requestExit:(next:()=>void)=>exit(next)})
watch(target,()=>{if(selected.value>=collection.value.length){selected.value=page.value=0}})
watch([shield,curtainOpen,busy],([a,b,saving])=>{if(a||b){confirm.value?.close();dialog.value?.close();if(!saving)emit('close')}})
async function previewImage(original=false){
  if(!single||busy.value)return
  working(true)
  error.value=''
  try{
    if(original){
      const image=new Image()
      image.src=embedded
      try{await image.decode()}catch{throw new Error('这本 EPUB 没有可读取的书内封面。')}
      source.value='embedded'
      upload.value=undefined
    }else{
      const path=await native<string|null>('pick_book_cover')
      if(!path)return
      const result=await api<Omit<Uploaded,'path'>>('/books/'+encodeURIComponent(single.id)+'/cover/preview',
        {generation:props.generation,path})
      upload.value={...result,path}
      source.value='upload'
    }
  }catch(e){error.value=e instanceof Error?e.message:'无法预览图片，请重新选择。'}
  finally{working(false)}
}

function restoreImage(action:RestoreAction){
  if(!single||busy.value||editingLocked.value||!allowed(single))return
  error.value=''
  if(source.value!=='restore')priorSource=source.value
  restore.value=action
  source.value='restore'
}
async function undo(){
  if(!previous.value.length||busy.value||editingLocked.value)return
  working(true)
  try{
    const synced=await commitCovers({items:previous.value,undo:true,batch})
    emit('saved',synced?'装帧已还原。':'装帧已在本机还原，书库同步待重试。')
  }catch(e){error.value=(e as Error).message}
  finally{working(false)}
}
async function save(){
  if(!canSave.value)return
  if(batch&&!wall.value){showWall(true);return}
  working(true);error.value=''
  let updated:Book|undefined,comicRestored=false
  try{
    const generation=props.generation
    if(single&&source.value==='restore'&&restore.value){
      if(comic){
        await api('/comics/edit',{generation,ids:[single.id],cover_action:restore.value,expected_cover_revision:single.cover_revision})
        comicRestored=true
      }else updated=await api<Book>('/books/'+encodeURIComponent(single.id)+'/cover/restore',{generation,expected_cover_sha256:single.cover_sha256})
    }else if(single&&source.value==='upload'&&upload.value){
      const {path,sha256}=upload.value
      updated=await api<Book>('/books/'+encodeURIComponent(single.id)+'/cover',
        {generation,path,sha256,expected_cover_sha256:single.cover_sha256})
    }else if(single&&source.value==='embedded'){
      const {id,title,author,cover_sha256}=single
      const result=await api<{items:Book[]}>('/books/metadata/apply',{generation,items:[{
        id,title,author,expected_title:title,expected_author:author,expected_cover_sha256:cover_sha256,apply_cover:true
      }]})
      updated=result.items[0]
    }

    const affected=target.value
    const synced=await commitCovers({items:affected,choice,batch,image:!!updated||source.value==='restore'})
    const message=!synced?'封面已应用到本机，书库同步待重试。':
      single?'封面已保存。':'已为 '+affected.length+' 本书保存装帧。'
    emit('saved',message,updated)
  }catch(e){
    if(updated||comicRestored)emit('saved','图片已保存，旧装帧偏好未能重置，请重新核对。',updated)
    else error.value=e instanceof Error?e.message:'没有保存成功，请重试。'
  }finally{working(false)}
}
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>{confirm.value?.close();dialog.value?.close()})
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="ui cover-workshop atelier" :class="{wall}" aria-modal="true"
      aria-labelledby="binding-heading" @cancel.prevent="leave" @keydown.tab="cycleDialogFocus">
      <header>
        <button v-if="!wall&&!paired" class="link press-back" :class="{'audit-return':protection}" :disabled="busy" @click="leave">
          <ChevronLeft/>{{protection?'返回选款':'返回'}}
        </button>
        <h2 id="binding-heading">封面工坊</h2>
        <span class="binding-title" :title="status">{{status}}</span>
        <button v-if="previous.length" class="link" :disabled="busy||editingLocked" @click="exit('undo')" :title="'撤销或恢复上一次装帧，共 '+previous.length+' 本'">
          <Undo2/>撤销{{batch?' '+previous.length+' 本':''}}
        </button>
        <button v-if="batch&&protectedBooks.length&&collection.length&&!protection" class="link" :disabled="busy" @click="wall=false;protection=true">保护明细</button>
        <button v-if="batch&&collection.length&&!protection" class="link" :disabled="busy" @click="showWall(!wall)">
          <ChevronLeft v-if="wall"/><Library v-else/>{{wall?'返回选款':'书架预览'}}
        </button>
        <button class="link" :disabled="busy" @click="exit()"><X/>取消</button>
      </header>
      <main v-if="protection||!collection.length" class="binding-empty" :class="{audit:batch}">
        <Library v-if="!batch" aria-hidden="true"/>
        <strong v-if="!batch||!protectedBooks.length">{{skipNote||'当前没有可调整的作品'}}</strong>
        <template v-if="batch&&protectedBooks.length">
          <aside class="audit-scope" aria-label="本次设计范围">
            <h3>本次调整 {{target.length}} 本</h3>
            <p>{{skipNote||'已将可调整的作品全部纳入。'}}</p>
            <div v-if="target.length" class="audit-samples">
              <div v-for="b in target.slice(0,4)" :key="b.id">
                <Cover :book="b"/><span :title="b.title">{{b.title}}</span>
              </div>
            </div>
            <small v-if="target.length>4">另有 {{target.length-4}} 本，选款后可在书架预览中核对。</small>
            <p v-if="!target.length">当前没有可调整的作品。</p>
          </aside>
          <section class="audit-protected">
          <h3>核对保留的封面</h3>
          <p>下列作品默认保留现有装帧。勾选后才会加入本次设计，原图仍会保留。已锁定的作品需先逐本解锁。</p>
          <div class="press-audit">
            <label v-for="b in protectedBooks.slice(auditPage*40,(auditPage+1)*40)" :key="b.id">
              <input type="checkbox" :value="b.id" v-model="explicit" @change="protection=true" :disabled="busy||savedChoice(b).locked">
              <Cover :book="b"/>
              <span :title="b.title">{{b.title}}</span>
              <small>{{savedChoice(b).locked?'已锁定':b.cover_source==='page'?'漫画指定内页':b.cover_source==='custom'?'上传图':
                hasDesign(b)?'单独选款':'原有图片'}}</small>
            </label>
          </div>
          <div v-if="protectedBooks.length>40">
            <button :disabled="!auditPage" @click="auditPage--">上一页</button>
            {{auditPage+1}} / {{Math.ceil(protectedBooks.length/40)}}
            <button :disabled="(auditPage+1)*40>=protectedBooks.length" @click="auditPage++">下一页</button>
          </div>
          </section>
        </template>
      </main>
      <main v-else ref="scroll" class="binding-scroll" :class="{'work-layout':!wall}">
        <template v-if="wall">
          <section class="wall-intro">
            <h3>核对试装效果</h3>
            <p>共 {{collection.length}} 本，点选任一本可返回工坊试款。应用后才会更新书架。</p>
          </section>
          <div class="binding-wall" :class="{'short-run':screen.length<=4}">
            <button v-for="(book,n) in screen" :key="book.id||n" :title="book.title" :aria-label="'以《'+book.title+'》试款'"
              :disabled="busy" @click="goTo(page*pageSize+n);showWall(false)">
              <span v-if="screen.length<=4" class="wall-pair">
                <span><Cover :book="book"/>当前</span>
                <span><Cover :book="book" :preview="previewChoice(book)"/>试装</span>
              </span>
              <Cover v-else :book="book" :preview="previewChoice(book)"/>
              <span>{{book.title}}</span>
            </button>
          </div>
        </template>

        <div v-else class="press-layout" :class="{'bench-pair':paired}">
          <div v-if="source==='restore'&&restore" class="press-picture">
            <strong>{{restoreLabels[restore]}}</strong>
            <p>图片将在保存时读取。当前封面尚未改变。</p>
            <button @click="source=priorSource;restore=undefined">取消切换图片</button>
          </div>
          <div v-else-if="source==='upload'&&upload||source==='embedded'" class="press-picture">
            <img v-if="source==='upload'&&upload" :src="upload.preview" alt="所选本地图片预览"/>
            <img v-else :src="embedded" alt="EPUB 书内封面预览"/>
            <span v-if="upload">{{upload.width}} × {{upload.height}} 像素</span>
          </div>
          <BindingPreview v-else :book="example" :collection="target" :neighbours="neighbours"
            :index="selected" :busy="busy" :proof="previewChoice" :compare="paired"
            @compare="showComparison" @step="goTo(selected+$event)" @use="applyArt"/>
          <section class="press-panel" aria-label="选择装帧">
            <template v-if="paired">
              <h3>对比装帧</h3>
              <small>点选样书替换草稿。固定候选仅保留在本次工坊。</small>
              <div class="press-editions" role="group" aria-label="八类装帧">
                <button v-for="(name,i) in editionNames.slice(1)" :key="name" :disabled="editingLocked||busy"
                  :aria-pressed="source==='art'&&(draft.edition||1)===i+1" @click="switchEdition(i+1)">
                  <Cover :book="proof" :preview="representative(i+1)"/><span>{{name}}</span>
                </button>
              </div>
              <h3>经典参考</h3>
              <div class="binding-comparison" role="group" aria-label="本书六款封面">
                <button v-for="item in comparisons" :key="item.series" :disabled="busy||editingLocked"
                  :aria-label="item.title" :title="item.note" :aria-pressed="selectedComparison===item"
                  @click="applyArt({series:item.series,tone:item.tone})">
                  <Cover :book="proof" :preview="{series:item.series,tone:item.tone}"/>
                  <span>{{item.title}}</span>
                  <small v-if="selectedComparison===item">当前选中</small>
                </button>
              </div>
            </template>
            <fieldset v-show="!paired" :disabled="busy||editingLocked">
              <BindingOptions :book="example" :choice="draft" :art="source==='art'" :solo="!!single" :busy="busy"
                @set="setArt" @browse="switchEdition" @apply="applyArt" @shuffle="shuffle" @reset="reset" @busy="working">
                <div v-if="single" class="press-row press-images">
                  <button v-if="!comic&&single.format!=='web'" :aria-pressed="source==='upload'" @click="previewImage()"><ImagePlus/>使用本地图片</button>
                  <button v-if="upload&&source!=='upload'" @click="source='upload'">再次预览所选图片</button>
                  <button v-if="single.cover_url||single.cover_sha256" :aria-pressed="source==='original'" @click="source='original';error='';remix=0">使用原有图片</button>
                  <button v-if="embedded" :aria-pressed="source==='embedded'" @click="previewImage(true)">恢复书内封面</button>
                  <button v-if="single.cover_previous" @click="restoreImage('restore')">恢复上次图片</button>
                  <template v-if="comic">
                    <button v-if="single.has_custom&&single.cover_source!=='custom'" @click="restoreImage('custom')">恢复上传图</button>
                    <button v-if="single.has_cover_page&&single.cover_source!=='page'" @click="restoreImage('page')">恢复指定内页</button>
                    <button v-if="single.cover_source!=='original'" @click="restoreImage('original')">恢复首图</button>
                  </template>
                </div>
              </BindingOptions>
            </fieldset>
            <label v-if="single&&!paired" class="press-switch lock">锁定单本<input type="checkbox" v-model="locked" :disabled="busy"></label>
          </section>
        </div>
      </main>
      <footer>
        <p v-if="error||coverProblem" role="alert">{{error||coverProblem}}</p>
        <p v-else role="status">{{[caption,unavailable].filter(Boolean).join(' · ')||'正在预览，尚未保存。'}}</p>
        <button v-if="collection.length&&!wall&&!protection" ref="compareTrigger" class="link" :disabled="busy||['upload','embedded','restore'].includes(source)" @click="showComparison(!paired)">
          <GalleryHorizontal/>{{paired?'返回选款':'对比装帧'}}
        </button>
        <div v-if="wall&&pages>1" class="binding-pagination">
          <button class="compact" aria-label="上一页" :disabled="busy||page===0" @click="page--;scroll?.scrollTo(0,0)"><ChevronLeft/></button>
          <span>{{page+1}} / {{pages}}</span>
          <button class="compact" aria-label="下一页" :disabled="busy||page+1===pages" @click="page++;scroll?.scrollTo(0,0)"><ChevronRight/></button>
        </div>
        <button v-if="batch&&(protection||!collection.length)&&protectedBooks.length" class="primary" :disabled="busy||!target.length" @click="protection=false">继续设计 {{target.length}} 本</button>
        <button v-else-if="collection.length" class="primary" :disabled="!canSave" :title="unavailable" @click="save">
          {{busy?'正在处理…':single?'保存封面':wall?'应用到 '+target.length+' 本':'预览 '+target.length+' 本'}}
        </button>
      </footer>
    </dialog>
    <dialog ref="confirm" class="ui binding-discard" aria-labelledby="binding-discard-title" @keydown.tab="cycleDialogFocus">
      <h2 id="binding-discard-title">{{typeof pending==='function'?'放弃未保存的装帧并退出光猫阅读？':'放弃未保存的装帧？'}}</h2>
      <p>{{pending==='undo'?'将放弃本次草稿并还原上一次装帧。':'离开后，本次试选的版式、题字和图片都不会保存。'}}</p>
      <footer>
        <button autofocus @click="confirm?.close()">继续编辑</button>
        <button @click="discard">{{pending==='undo'?'放弃并还原':typeof pending==='function'?'放弃并退出':'放弃更改'}}</button>
      </footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
.cover-workshop{
  --inset:clamp(18px,2.7vw,32px);
  width:min(1072px,calc(100vw - 68px));height:min(808px,calc(100dvh - 62px));max-width:none;max-height:none;
  padding:0;margin:auto;background:var(--ui-page);color:var(--ui-ink);font:calc(14px * var(--font-scale,1))/1.5 var(--font-ui);
  border:1px solid var(--ui-line);border-radius:8px;overflow:hidden;box-shadow:0 12px 48px #15221c24
}
.cover-workshop::backdrop{background:var(--folio-scrim)}
.cover-workshop[open]{display:grid;grid-template-rows:auto minmax(0,1fr) auto}
.binding-discard{max-width:min(90vw,440px);padding:24px;border:1px solid var(--ui-line);border-radius:8px;background:var(--ui-page);color:var(--ui-ink)}
.binding-discard::backdrop{background:var(--folio-scrim)}
.binding-discard p{margin:12px 0 18px;line-height:1.7}
.binding-discard footer{padding:14px 0 0}
.binding-comparison{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding-block:8px 20px}
.binding-comparison button{display:flex;flex-direction:column;gap:6px;justify-content:flex-start;white-space:normal;font-size:var(--desk-small);border:1px solid transparent;background:transparent}
.binding-comparison button[aria-pressed=true]{border-color:var(--ui-accent);background:var(--chosen)}
.binding-comparison button>.ink-book-cover{width:min(100%,110px)}
@media(max-width:950px){.binding-comparison{grid-template-columns:repeat(2,minmax(0,1fr))}}
header,footer,.binding-pagination{display:flex;align-items:center;gap:10px;min-width:0}
header,footer{padding:13px var(--inset);background:var(--ui-page)}
header{border-bottom:1px solid var(--ui-line)}
header h2{font:600 21px/1.55 var(--ink-serif);flex:none}
.binding-title{color:var(--ui-muted);margin-right:auto;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.binding-scroll{overflow:auto;scrollbar-gutter:stable;overscroll-behavior:contain}
.cover-workshop .binding-wall>button{
  position:relative;display:grid;grid-template-columns:minmax(0,1fr);align-content:start;gap:8px;
  padding:6px 6px 4px;border:1px solid transparent;background:transparent;min-width:0;font-size:13px;line-height:1.45
}
.wall-intro{padding:clamp(20px,5vh,48px) var(--inset) 0;text-align:center}
.wall-intro h3,.binding-empty.audit h3{font:600 var(--desk-title)/1.4 var(--ink-serif);color:var(--ui-ink)}
.wall-intro p{margin:8px 0;color:var(--ui-muted)}
.binding-wall{display:grid}
.cover-workshop .binding-wall.short-run{grid-template-columns:repeat(auto-fit,minmax(min(100%,clamp(260px,32vw,424px)),1fr));max-width:1160px;margin:auto}
.cover-workshop .short-run>button{width:100%;max-width:512px;justify-self:center;border:1px solid var(--ui-line);padding:clamp(12px,2.5vw,28px);gap:16px;border-radius:var(--radius-control);font-size:var(--desk-size);background:var(--ui-control)}
.cover-workshop .binding-wall>button:hover{border-color:var(--ui-accent);background:var(--ui-hover)}
.wall-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.wall-pair>span{display:grid;gap:12px;justify-items:center;color:var(--ui-muted);font-size:var(--desk-small)}
.wall-pair .ink-book-cover{width:100%;max-width:min(184px,27vh);box-shadow:2px 5px 9px #161e241f}
.binding-wall{grid-template-columns:repeat(auto-fill,minmax(132px,1fr));padding:21px var(--inset);gap:clamp(16px,2vw,26px)}
.binding-wall button>span:last-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.binding-empty{display:grid;place-content:center;justify-items:center;gap:18px;color:var(--ui-muted)}
.binding-empty svg{height:54px;width:54px}
.cover-workshop:has(.binding-empty){height:min(360px,calc(100dvh - 40px));width:min(560px,calc(100vw - 40px))}
footer{border-top:1px solid var(--ui-line);justify-content:flex-end}
footer p{margin-right:auto;color:var(--ui-muted);font-size:13px;line-height:1.6;flex:1;overflow-wrap:anywhere}
footer button{min-width:78px}
footer p[role=alert]{color:var(--danger)}
.binding-pagination{gap:4px;margin-right:8px;white-space:nowrap;font-variant-numeric:tabular-nums}
@media(max-width:920px){footer{gap:6px;flex-wrap:wrap}footer p{min-width:150px}}
</style>

<style src="../workshop.css"></style>
