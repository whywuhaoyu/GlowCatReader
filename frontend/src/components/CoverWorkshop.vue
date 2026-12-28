<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef,watch} from 'vue'
import {Check,ChevronLeft,ChevronRight,GalleryHorizontal,ImagePlus,Library,RotateCcw,Shuffle,X,Undo2} from 'lucide-vue-next'
import {api,native} from '../api'
import type {Book} from '../book_types'
import {
  adoptPicture,allSeries,bindingFor,commitCovers,coverDesign,coverKey,coverProblem,savedChoice,hasDesign,seriesNames,
  usePicture,validChoice,type CoverBook,type WorkshopBook,type CoverChoice,type Series,type Tone,
} from '../cover_design'
import {editionPrints} from '../edition_art'
import {cycleDialogFocus} from '../shelf_layout'
import {canShow,coverMode,curtainOpen,shield,workRating} from '../privacy'
import Cover from './Cover.vue'
import BindingOptions from './BindingOptions.vue'
import BindingPreview from './BindingPreview.vue'

type Uploaded={preview:string;sha256:string;width:number;height:number;path:string}
const props=defineProps<{books?:WorkshopBook[];generation?:string;neighbours?:WorkshopBook[];
  samples?:CoverBook[];demo?:boolean;draft?:{title:string;author:string}}>()
const emit=defineEmits<{close:[];busy:[value:boolean];saved:[message:string,updated?:Book]}>()
const global=!!props.samples
const books=props.books||[]
const single=books.length===1?books[0]:undefined
const batch=!global&&!single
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
const collection=computed<CoverBook[]>(()=>props.samples||(single&&target.value.length&&props.draft?[{...single,...props.draft}]:target.value))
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
const scope=ref<Series[]>([...coverDesign.value.favorites])
const draft=ref<CoverChoice>({...initial})
const tone=computed(()=>draft.value.tone),series=computed(()=>draft.value.series),variant=computed(()=>draft.value.variant)
const source=ref<'art'|'original'|'upload'|'embedded'|'keep'>(single?
  usePicture(single,initial)?'original':'art':global?'art':'keep')
const upload=shallowRef<Uploaded>()
const embedded=single?.format==='epub'?'/api/books/'+encodeURIComponent(single.id)+'/embedded-cover':''
const remix=ref(0)
const comparing=ref(false),paired=ref(false),moreSamples=ref(false)
const spreadSamples=[
  [2,'纯白极简'],[1,'海岸版画'],[3,'墨绿精装'],[4,'摄影版'],[5,'线装版'],[8,'私人藏书票'],[6,'联景套书'],[7,'漫画刊']
] as const
const sampleStyle=(edition:number):CoverChoice=>edition===1?{series:'woodcut'}:{edition,print:edition===7?3:0}
const facing=computed(()=>moreSamples.value?spreadSamples.slice(2):spreadSamples.slice(0,6))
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
function showComparison(value:boolean){
  comparing.value=value
  void nextTick(()=>{
    if(scroll.value)scroll.value.scrollTop=0
    const controls=scroll.value?.querySelector('.binding-comparison')
    const button=value?controls?.querySelector<HTMLButtonElement>('[aria-pressed=true]')||controls?.querySelector('button'):compareTrigger.value
    button?.focus({preventScroll:true})
  })
}
const wall=ref(false),busy=ref(false),error=ref('')
const dialog=ref<HTMLDialogElement>(),scroll=ref<HTMLElement>()
const mix=computed(()=>global?scope.value:undefined)

const opted=computed(()=>!scope.value.length)
const status=computed(()=>{
  if(global)return !scope.value.length?'自动搭配':scope.value.length===1?seriesNames[scope.value[0]]:'混合 '+scope.value.length+' 款'
  if(!target.value.length)return '暂无可调整的作品'
  if(single)return sample.value.title
  return '批量装帧 · '+target.value.length+' 本'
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
  const hidden=books.length-permitted.value.length
  return [images?'保留 '+images+' 张图片封面':'',manual?'保留手选 '+manual+' 本':'',
    locks?'已锁定 '+locks+' 本':'',hidden?'隐私保护 '+hidden+' 本':''].filter(Boolean).join(' · ')
})
const caption=computed(()=>{
  if(global)return (props.demo?'示例书架。':'')+'原图和单书装帧保持不变。'
  if(batch)return ['已选 '+books.length+' 本',skipNote.value,'将修改 '+target.value.length+' 本'].filter(Boolean).join(' · ')
  if(!sample.value)return '作品受隐私设置保护。'
  if(editingLocked.value)return '这本书的装帧已锁定，解锁后可修改。'
  if(source.value==='upload'||source.value==='embedded')return '仅替换书库内的封面副本，可恢复上一步图片。'
  if(props.draft&&(single!.title!==sample.value.title||single!.author!==sample.value.author))return '按填写的资料预览。书名和作者需在编辑页另行保存。'
  return single?.cover_url&&source.value==='art'?'原图保留，可随时切回。':''
})
function keyOf(choice:CoverChoice){return JSON.stringify(choice,Object.keys(choice).sort())}
function choice(book:CoverBook):CoverChoice{
  if(source.value==='keep'||global)return savedChoice(book)
  const result:CoverChoice=source.value==='art'?{...draft.value}:{}
  if(source.value==='art'&&book.cover_sha256)result.insteadOf=book.cover_sha256
  if(remix.value){
    const prior=savedChoice(book)
    const pool=coverDesign.value.favorites.length?coverDesign.value.favorites:allSeries
    const index=pool.indexOf(bindingFor(book,prior).series)
    result.series=pool[((index<0?bindingFor(book).seed:index)+remix.value)%pool.length]
    result.variant=(prior.variant||0)+remix.value
  }
  if(batch&&savedChoice(book).volume)result.volume=savedChoice(book).volume
  if(locked.value){
    if(!result.edition&&!result.series&&source.value==='art'){
      const fixed=bindingFor(book,result)
      result.series=fixed.series
    }
    result.locked=true
  }else delete result.locked
  return result
}
const canSave=computed(()=>{
  if(busy.value||coverProblem.value||editingLocked.value||comparing.value&&!selectedComparison.value||protection.value)return false
  if(global)return scope.value.join('|')!==coverDesign.value.favorites.join('|')
  if(!target.value.length||source.value==='keep')return false
  if(!validChoice(choice(sample.value)))return false
  if(source.value==='upload'||source.value==='embedded')return true
  return target.value.some(b=>keyOf(choice(b))!==keyOf(savedChoice(b)))
})
function setArt(value:CoverChoice){
  if(editingLocked.value)return
  draft.value={...draft.value,...value};source.value='art'
  error.value='';upload.value=undefined;remix.value=0
}
function applyArt(value:CoverChoice){
  if(editingLocked.value)return
  draft.value={volume:draft.value.volume}
  setArt(value)
}
function pickSeries(item:Series){
  if(global){
    if(scope.value.includes(item))scope.value=scope.value.filter(s=>s!==item)
    else scope.value.push(item)
  }else applyArt({series:item,tone:tone.value})
}
function tint(color?:Tone){setArt({tone:color})}
function reset(){
  if(global)scope.value=[]
  else{draft.value={};setArt({})}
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
function leave(){
  if(busy.value)return
  if(comparing.value)showComparison(false)
  else if(wall.value||protection.value)showWall(false)
  else if(paired.value)paired.value=false
  else emit('close')
}
watch(target,()=>{if(selected.value>=collection.value.length){selected.value=page.value=0}})
watch([shield,curtainOpen],([a,b])=>{if((a||b)&&!busy.value)emit('close')})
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

async function restoreImage(action:'custom'|'original'|'page'|'restore'){
  if(!single||busy.value||editingLocked.value||!allowed(single))return
  working(true);error.value=''
  const generation=props.generation
  try{
    let result:Book|undefined
    if(comic)await api('/comics/edit',{generation,ids:[single.id],cover_action:action,expected_cover_revision:single.cover_revision})
    else result=await api<Book>('/books/'+encodeURIComponent(single.id)+'/cover/restore',{generation,expected_cover_sha256:single.cover_sha256})
    const warning=await adoptPicture([single])
    emit('saved',warning||(result?'已恢复上次图片。':'图片来源已切换。'),result)
  }catch(e){error.value=(e as Error).message}
  finally{working(false)}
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
  let updated:Book|undefined
  try{
    const generation=props.generation
    if(single&&source.value==='upload'&&upload.value){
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
    const synced=await commitCovers(global?{favorites:scope.value}:{items:affected,choice,batch,image:!!updated})
    const message=!synced?'封面已应用到本机，书库同步待重试。':global?'默认封面已保存。':
      single?'封面已保存。':'已为 '+affected.length+' 本书保存装帧。'
    emit('saved',message,updated)
  }catch(e){
    if(updated)emit('saved','图片已保存，旧装帧偏好未能重置，请重新核对。',updated)
    else error.value=e instanceof Error?e.message:'没有保存成功，请重试。'
  }finally{working(false)}
}
onMounted(()=>dialog.value?.showModal())
onBeforeUnmount(()=>dialog.value?.close())
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="ui cover-workshop" :class="{wall,comparing,atelier:!global}" aria-modal="true"
      aria-labelledby="binding-heading" @cancel.prevent="leave" @keydown.tab="cycleDialogFocus">
      <header>
        <button v-if="!global" class="link press-back" :disabled="busy" @click="leave">
          <ChevronLeft/>{{wall||protection||comparing||paired?'返回选款':'返回书架'}}
        </button>
        <h2 id="binding-heading">{{global?'默认封面':comparing?'封面工坊 · 版本比较':'封面工坊'}}</h2>
        <span class="binding-title" :title="status">{{status}}<template v-if="comparing&&sample?.author"> · {{sample.author}}</template></span>
        <button v-if="previous.length" class="link" :disabled="busy||editingLocked" @click="undo" :title="'撤销或恢复上一次装帧，共 '+previous.length+' 本'">
          <Undo2/>撤销{{batch?' '+previous.length+' 本':''}}
        </button>
        <button v-if="batch&&protectedBooks.length" class="link" :disabled="busy" @click="wall=false;protection=!protection">{{protection?'继续设计':'保护明细'}}</button>
        <button v-if="!single&&collection.length&&!protection" class="link" :disabled="busy" @click="showWall(!wall)">
          <ChevronLeft v-if="wall"/><Library v-else/>{{wall?'返回选款':'书架预览'}}
        </button>
        <button :class="global?'compact':'link'" :disabled="busy" :aria-label="global?'关闭封面工坊':'取消'" @click="emit('close')"><X/><span v-if="!global">取消</span></button>
        <button v-if="collection.length&&!global" class="primary" :disabled="!canSave" @click="save">
          {{busy?'正在处理…':single?'保存封面':wall?'应用到 '+target.length+' 本':'预览 '+target.length+' 本'}}
        </button>
      </header>
      <main v-if="protection||!collection.length" class="binding-empty" :class="{audit:batch}">
        <Library v-if="!batch" aria-hidden="true"/>
        <strong>{{skipNote||'当前没有可调整的作品'}}</strong>
        <template v-if="batch&&protectedBooks.length">
          <p>只有勾选的作品会加入本次设计。原图保留，已锁定的作品需先逐本解锁。</p>
          <div class="press-audit">
            <label v-for="b in protectedBooks.slice(auditPage*40,(auditPage+1)*40)" :key="b.id">
              <input type="checkbox" :value="b.id" v-model="explicit" @change="protection=true" :disabled="busy||savedChoice(b).locked">
              <span>{{b.title}}</span>
              <small>{{savedChoice(b).locked?'已锁定':b.cover_source==='page'?'漫画指定内页':b.cover_source==='custom'?'上传图':
                hasDesign(b)?'单独选款':'原有图片'}}</small>
            </label>
          </div>
          <div v-if="protectedBooks.length>40">
            <button :disabled="!auditPage" @click="auditPage--">上一页</button>
            {{auditPage+1}} / {{Math.ceil(protectedBooks.length/40)}}
            <button :disabled="(auditPage+1)*40>=protectedBooks.length" @click="auditPage++">下一页</button>
          </div>
          <button v-if="protection||!target.length" class="primary" :disabled="!target.length" @click="protection=false">继续设计 {{target.length}} 本</button>
        </template>
      </main>
      <main v-else ref="scroll" class="binding-scroll" :class="{'work-layout':!global&&!comparing&&!wall}">
        <div v-if="comparing" class="binding-comparison" role="group" aria-label="本书六款封面">
          <button v-for="(item,index) in comparisons" :key="item.series" :disabled="busy||editingLocked"
            :aria-label="item.title" :aria-pressed="selectedComparison===item" @click="pickSeries(item.series);tint(item.tone)">
            <Cover :book="proof" :preview="{series:item.series,tone:item.tone}"/>
            <span class="binding-description">
              <small>方案 0{{index+1}}<template v-if="selectedComparison===item"> · 当前选中</template></small>
              <strong>{{item.title}}</strong>
              <span>{{item.note}}</span>
              <small :title="[sample.title,sample.author].filter(Boolean).join(' · ')">{{sample.title}}<template v-if="sample.author"> · {{sample.author}}</template></small>
            </span>
          </button>
        </div>
        <template v-else-if="wall">
          <div class="binding-wall">
            <button v-for="(book,n) in screen" :key="book.id||n" :title="book.title" :aria-label="'以《'+book.title+'》试款'"
              :disabled="busy" @click="goTo(page*pageSize+n);showWall(false)">
              <Cover :book="book" :preview="choice(book)" :mix="mix"/>
              <span>{{book.title}}</span>
            </button>
          </div>
        </template>

        <div v-else-if="!global" class="press-layout" :class="{'bench-pair':paired}">
          <div v-if="source==='upload'&&upload||source==='embedded'" class="press-picture">
            <img v-if="source==='upload'&&upload" :src="upload.preview" alt="所选本地图片预览"/>
            <img v-else :src="embedded" alt="EPUB 书内封面预览"/>
            <span v-if="upload">{{upload.width}} × {{upload.height}} 像素</span>
          </div>
          <BindingPreview v-else :book="example" :collection="target" :neighbours="neighbours"
            :index="selected" :busy="busy" :proof="choice" :compare="paired"
            @compare="paired=$event" @step="goTo(selected+$event)" @use="applyArt"/>
          <section class="press-panel" aria-label="选择装帧">
            <template v-if="paired">
              <div class="press-range"><span>八种装帧</span><button :disabled="busy" @click="moreSamples=!moreSamples"><Shuffle/>换一组</button></div>
              <div class="press-editions">
                <button v-for="[c,name] in facing" :key="c" :disabled="editingLocked||busy"
                  :aria-pressed="source==='art'&&(c===1?draft.series==='woodcut':draft.edition===c)"
                  @click="applyArt(sampleStyle(c))">
                  <Cover :book="proof" :preview="sampleStyle(c)"/>
                  <span>{{name}}</span>
                </button>
              </div>
            </template>
            <fieldset v-else :disabled="busy||editingLocked">
              <BindingOptions :book="example" :choice="choice(example)" :art="source==='art'" :solo="!!single" :busy="busy"
                @set="setArt" @apply="applyArt" @shuffle="shuffle" @reset="reset" @busy="working">
                <div v-if="single" class="press-row press-images">
                  <button v-if="!comic&&single.format!=='web'" :aria-pressed="source==='upload'" @click="previewImage()"><ImagePlus/>使用本地图片</button>
                  <button v-if="single.cover_url" :aria-pressed="source==='original'" @click="source='original';error='';upload=undefined">使用原有图片</button>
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
            <label v-if="single" class="press-switch lock">锁定单本<input type="checkbox" v-model="locked" :disabled="busy"></label>
            <button class="press-pair" :disabled="busy" @click="paired=!paired">{{paired?'返回属性编辑':'当前与候选对照'}}</button>
            <button v-if="single" ref="compareTrigger" class="press-pair" :disabled="busy" @click="showComparison(true)"><GalleryHorizontal/>版本比较</button>
          </section>
        </div>
        <div v-else class="binding-layout">
          <div class="binding-proof">
            <div class="binding-preview">
              <img v-if="source==='upload'&&upload" :src="upload.preview" alt="所选本地图片预览"/>
              <img v-else-if="source==='embedded'" :src="embedded" alt="EPUB 书内封面预览"/>
              <Cover v-else :book="sample" :preview="choice(sample)" :mix="mix"/>
            </div>
            <div class="binding-caption">
              <button v-if="collection.length>1" class="compact" aria-label="上一本预览" :disabled="busy" @click="goTo(selected-1)"><ChevronLeft/></button>
              <div>
                <strong :title="sample.title">{{sample.title}}</strong>
                <small v-if="!single">{{demo?'示例 · ':''}}{{selected+1}} / {{collection.length}}</small>
                <small v-else-if="source==='upload'&&upload">{{upload.width}} × {{upload.height}} 像素</small>
                <small v-else :title="sample.author">{{sample.author}}</small>
              </div>
              <button v-if="collection.length>1" class="compact" aria-label="下一本预览" :disabled="busy" @click="goTo(selected+1)"><ChevronRight/></button>
            </div>
          </div>
          <section class="binding-options" aria-label="选择装帧">
            <div class="binding-tools">
              <button :disabled="busy" :aria-pressed="opted" @click="reset"><RotateCcw/>自动搭配</button>
              <small v-if="global">可以多选，再点一次取消。</small>
            </div>
            <div class="binding-catalog" role="group" aria-label="装帧系列">
              <button v-for="id in allSeries" :key="id" :aria-label="seriesNames[id]" :disabled="busy"
                :aria-pressed="global?scope.includes(id):source==='art'&&series===id" @click="pickSeries(id)">
                <Cover :book="proof" :preview="{series:id,tone}"/>
                <span>{{seriesNames[id]}}</span>
                <i v-if="global?scope.includes(id):source==='art'&&series===id"><Check/></i>
              </button>
            </div>
          </section>
        </div>

      </main>
      <footer v-if="global||batch||caption||error||coverProblem">
        <p v-if="error||coverProblem" role="alert">{{error||coverProblem}}</p>
        <p v-else role="status">{{caption}}</p>
        <div v-if="wall&&pages>1" class="binding-pagination">
          <button class="compact" aria-label="上一页" :disabled="busy||page===0" @click="page--;scroll?.scrollTo(0,0)"><ChevronLeft/></button>
          <span>{{page+1}} / {{pages}}</span>
          <button class="compact" aria-label="下一页" :disabled="busy||page+1===pages" @click="page++;scroll?.scrollTo(0,0)"><ChevronRight/></button>
        </div>
        <template v-if="global">
          <button :disabled="busy" @click="emit('close')">取消</button>
          <button class="primary" :disabled="!canSave" @click="save">{{busy?'正在处理…':'保存默认封面'}}</button>
        </template>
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
.cover-workshop.wall{width:min(1430px,calc(100vw - 52px));height:calc(100dvh - 46px)}
.cover-workshop.comparing{width:min(1280px,calc(100vw - 52px));height:min(704px,calc(100dvh - 46px))}
.comparing :is(header,footer){background:color-mix(in srgb,var(--nav-bg) 67%,var(--ui-page))}
.binding-comparison{
  display:grid;grid-template-columns:repeat(3,minmax(0,1fr));align-content:safe center;
  gap:clamp(12px,1.6vw,22px);padding:clamp(16px,2.2vw,32px) var(--inset);min-height:100%
}
.cover-workshop .binding-comparison>button{
  display:grid;grid-template-columns:clamp(96px,9vw,140px) minmax(0,1fr);
  align-items:center;gap:clamp(14px,1.5vw,24px);padding:clamp(13px,1.28vw,20px);
  text-align:left;white-space:normal;border:2px solid transparent;min-width:0;
  background:color-mix(in srgb,var(--nav-bg) 70%,var(--ui-page))
}
.cover-workshop .binding-comparison>button:enabled:not([aria-pressed=true]):hover{background:var(--ui-hover);border-color:var(--ui-line)}
.cover-workshop .binding-comparison>button[aria-pressed=true]{background:var(--ui-control);border-color:var(--ui-accent)}
.binding-description{align-self:stretch;display:flex;flex-direction:column;min-width:0;gap:8px;line-height:1.55;color:var(--ui-muted)}
.binding-description strong{color:var(--ui-ink);font:650 1.14em/1.5 var(--ink-serif)}
.binding-description small{font-size:.92em}
.binding-description small:last-child{margin-top:auto;text-overflow:ellipsis;overflow:hidden;white-space:nowrap}
[aria-pressed=true] .binding-description small:first-child{color:var(--ui-accent);font-weight:600}
@media(max-width:1119px){
  .binding-comparison{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
}
@media(max-width:760px){
  .cover-workshop.comparing{--inset:16px;width:calc(100vw - 24px);height:calc(100dvh - 22px)}
  .cover-workshop .binding-comparison>button{gap:12px;grid-template-columns:88px minmax(0,1fr);padding:12px}
  .binding-description{font-size:13px;gap:6px}
}
@media(max-width:580px){.binding-comparison{grid-template-columns:1fr}}
header,footer,.binding-caption,.binding-tools,.binding-tones,.binding-pagination,.binding-images{
  display:flex;align-items:center;gap:10px;min-width:0
}
header,footer{padding:13px var(--inset);background:var(--ui-page)}
header{border-bottom:1px solid var(--ui-line)}
header h2{font:600 21px/1.55 var(--ink-serif);flex:none}
.binding-title{color:var(--ui-muted);margin-right:auto;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.binding-scroll{overflow:auto;scrollbar-gutter:stable;overscroll-behavior:contain}
.binding-layout{
  display:grid;grid-template-columns:minmax(192px,28%) minmax(0,1fr);gap:clamp(18px,3.5vw,46px);
  padding:24px var(--inset);align-items:start;min-height:100%
}
.binding-proof{position:sticky;top:22px;display:grid;gap:16px;justify-items:center;min-width:0;align-self:start;padding-top:12px}
.binding-preview{
  display:grid;width:min(89%,clamp(145px,26vh,237px));aspect-ratio:172/248;
  background:var(--ui-surface);border-radius:2px;box-shadow:0 4px 10px #0a1e1415,0 14px 30px #0a1e1414
}
.binding-preview>img{width:100%;height:100%;min-height:0;object-fit:contain}
.binding-caption{gap:5px;width:100%;justify-content:center}
.binding-caption>div{width:100%;text-align:center;min-width:0}
.binding-caption strong{font:600 16px/1.5 var(--ink-serif);display:-webkit-box;overflow:hidden;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow-wrap:anywhere}
.binding-caption small{display:block;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;margin-top:4px}
.binding-images,.binding-tools,.binding-tones{flex-wrap:wrap}
.binding-images{flex-direction:column;gap:5px;width:100%}
.binding-images button{width:min(184px,100%);min-height:34px;font-size:13px}
.binding-options{min-width:0;border-left:1px solid var(--ui-line);padding-left:clamp(15px,2.6vw,38px)}
.binding-tools{justify-content:space-between;margin-bottom:15px}
.binding-catalog i svg{width:14px;height:14px;stroke-width:2.5}
.cover-workshop :is(.binding-images,.binding-tools,.binding-tones) button:not(.ink-swatch)[aria-pressed=true]{
  color:var(--ui-accent);border-color:var(--ui-accent);background:var(--chosen);font-weight:600
}
.binding-catalog,.binding-wall{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px clamp(10px,1.4vw,20px)}
.cover-workshop :is(.binding-catalog,.binding-wall)>button{
  position:relative;display:grid;grid-template-columns:minmax(0,1fr);align-content:start;gap:8px;
  padding:6px 6px 4px;border:1px solid transparent;background:transparent;min-width:0;font-size:13px;line-height:1.45
}
.cover-workshop .binding-catalog button[aria-pressed=true]{border-color:var(--ui-accent);color:var(--ui-accent);font-weight:600}
.binding-catalog i{position:absolute;right:0;top:0;display:grid;place-items:center;width:23px;height:23px;background:var(--ui-accent);color:var(--ui-on-accent);border-radius:0 3px 0 3px}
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
@media(max-width:940px){
  .binding-catalog{grid-template-columns:repeat(4,minmax(0,1fr));gap:12px 6px}
  .cover-workshop{width:calc(100vw - 36px);height:calc(100dvh - 32px)}
  .binding-layout{gap:12px;padding-right:10px}
}
@media(max-height:690px){
  .binding-layout{padding-top:15px}
  .binding-proof{gap:10px;top:10px;padding-top:6px}
  .binding-preview{width:clamp(112px,22vh,150px)}
  header,footer{padding-block:9px}
}
@media(max-height:570px){.binding-proof{position:static}}
@media(max-width:715px){
  .binding-catalog{grid-template-columns:repeat(3,minmax(0,1fr))}
  .binding-layout{grid-template-columns:minmax(138px,27%) minmax(0,1fr)}
  .binding-options{padding-left:10px}
  .binding-images button{padding-inline:5px}
  .binding-tones{gap:4px}
  footer{gap:7px;flex-wrap:wrap}
  footer p{min-width:140px}
}
@media(max-width:520px){
  .binding-layout{grid-template-columns:1fr}
  .binding-proof{position:static}
  .binding-options{border-top:1px solid var(--ui-line);border-left:0;padding:12px 0 0}
  header,footer{flex-wrap:wrap;gap:6px}
  header .binding-title{display:none}
  header>button:first-of-type{margin-left:auto}
  .binding-wall{grid-template-columns:repeat(2,minmax(0,1fr));padding:15px}
}
</style>

<style src="../workshop.css"></style>
