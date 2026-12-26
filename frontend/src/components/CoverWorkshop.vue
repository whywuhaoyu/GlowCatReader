<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,shallowRef} from 'vue'
import {Check,ChevronLeft,ChevronRight,GalleryHorizontal,ImagePlus,Library,RotateCcw,Shuffle,X} from 'lucide-vue-next'
import {api,native} from '../api'
import type {Book} from '../book_types'
import {
  allSeries,allTones,bindingFor,commitCovers,coverDesign,coverProblem,savedChoice,seriesNames,
  tones,usePicture,type CoverBook,type CoverChoice,type Series,type Tone,
} from '../cover_design'
import {cycleDialogFocus} from '../shelf_layout'
import {coverMode} from '../privacy'
import Cover from './Cover.vue'

type Uploaded={preview:string;sha256:string;width:number;height:number;path:string}
const props=defineProps<{books?:Book[];generation?:string;samples?:CoverBook[];demo?:boolean;draft?:{title:string;author:string}}>()
const emit=defineEmits<{close:[];busy:[value:boolean];saved:[message:string,updated?:Book]}>()
// 保存前只操作草稿。批量永远跳过已有图片的作品，单书选择生成封面也仅暂时隐藏图片。
const global=!!props.samples
const books=props.books||[]
const single=books.length===1?books[0]:undefined
const permitted=books.filter(book=>coverMode(book,'novel')==='show')
const protectedCount=books.length-permitted.length
const target=single?permitted:permitted.filter(book=>!book.cover_url&&!book.cover_sha256)
const collection:CoverBook[]=props.samples||(single&&target.length&&props.draft?[{...single,...props.draft}]:target)
const skipped=permitted.length-target.length
const privateHint=protectedCount?'跳过 '+protectedCount+' 本受隐私设置保护的图书':''
const skipNote=[skipped?'保留 '+skipped+' 张图片封面':'',privateHint].filter(Boolean).join(' · ')
const originals=target.filter(book=>Object.hasOwn(coverDesign.value.books,book.id)).length
const selected=ref(0),page=ref(0),pageSize=24
const pages=Math.ceil(collection.length/pageSize)
const screen=computed(()=>collection.slice(page.value*pageSize,(page.value+1)*pageSize))
const sample=computed(()=>collection[selected.value])
const proof=computed(()=>({...sample.value,cover_url:null}))
const initial=single?savedChoice(single):{}
const scope=ref<Series[]>([...coverDesign.value.favorites])
const series=ref(initial.series),tone=ref(initial.tone)
const source=ref<'art'|'original'|'upload'|'embedded'|'keep'>(single?
  usePicture(single,initial)?'original':'art':global?'art':'keep')
const upload=shallowRef<Uploaded>()
const embedded=single?.format==='epub'?'/api/books/'+encodeURIComponent(single.id)+'/embedded-cover':''
const remix=ref(0),variant=ref(initial.variant)
const comparing=ref(false)
const comparisons=[
  {series:'woodcut',tone:'stone',title:'蓝绿海岸木刻',note:'海盐青与深蓝交错，白线勾出浪头与远处的帆影。'},
  {series:'wash',tone:'jade',title:'松针绿山水套印',note:'远山用浅墨叠出层次，松枝和屋脊落在近岸。'},
  {series:'quay',tone:'stone',title:'锈红几何构成',note:'锈红色面与细直线交叠，把书名留在纸白处。'},
  {series:'stitched',tone:'night',title:'黛蓝线装',note:'靛蓝书衣衬出米色题签，书角钤一枚朱印。'},
  {series:'reeds',tone:'stone',title:'米黄植物铜版',note:'芦穗与细叶用褐色细线刻画，底色接近本色棉纸。'},
  {series:'horizon',tone:'soot',title:'黑色现代字排',note:'浅色书名与墨黑底拉开明暗，细线在海平线交汇。'},
] as const
const selectedComparison=computed(()=>source.value==='art'&&!variant.value&&!remix.value?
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
const opted=computed(()=>global?!scope.value.length:source.value==='art'&&!series.value&&!remix.value)
const status=computed(()=>{
  if(global)return !scope.value.length?'自动搭配':scope.value.length===1?seriesNames[scope.value[0]]:'混合 '+scope.value.length+' 款'
  if(!target.length)return '没有可调整的封面'
  if(single)return sample.value.title
  return '批量装帧 · '+target.length+' 本'
})
const caption=computed(()=>{
  if(global)return (props.demo?'示例书架。':'')+'原图和单书装帧保持不变。'
  if(!target.length)return protectedCount?'如需调整，请先在隐私设置中允许显示封面。':'批量操作保留图片封面。可单独选书，预览其他装帧。'
  if(!single)return [skipNote,originals?'将调整 '+originals+' 本已单独选款的图书':'',
    source.value==='keep'?'选款后可预览整批效果。':'只改变装帧，原书文件保持不变。'].filter(Boolean).join(' · ')
  if(comparing.value)return selectedComparison.value?(single.cover_url?'仅应用于当前书籍，原图会保留。':'仅应用于当前书籍。'):'选择一款封面，保存前不会改变书架。'
  if(source.value==='upload'||source.value==='embedded')return single.cover_url?
    '确认后替换当前图片，原书文件保持不变。':'只保存封面副本，不改动原书。'
  return single.cover_url&&source.value==='art'?'原图会保留，随时可切回。':
    props.draft&&(single.title!==sample.value.title||single.author!==sample.value.author)?'按填写的资料预览。书名和作者需在编辑页另行保存。':'只在本机生成封面。'
})
function choice(book:CoverBook):CoverChoice{
  if(source.value==='keep'||global)return savedChoice(book)
  if(source.value!=='art')return {}
  const override:CoverChoice={series:series.value,tone:tone.value,variant:variant.value}
  if(single?.cover_sha256)override.insteadOf=single.cover_sha256
  if(remix.value){
    const previous=savedChoice(book)
    const current=bindingFor(book,previous).series
    const pool=coverDesign.value.favorites.length?coverDesign.value.favorites:allSeries
    const index=pool.indexOf(current)
    override.series=pool[((index<0?bindingFor(book).seed:index)+remix.value)%pool.length]
    override.variant=(previous.variant||0)+remix.value
  }
  return override
}
const canSave=computed(()=>{
  if(busy.value||coverProblem.value||comparing.value&&!selectedComparison.value)return false
  if(global)return scope.value.join('|')!==coverDesign.value.favorites.join('|')
  if(!target.length||source.value==='keep')return false
  if(!single||source.value==='upload'||source.value==='embedded')return true
  const next=choice(single)
  return next.series!==initial.series||next.tone!==initial.tone||
    next.variant!==initial.variant||next.insteadOf!==initial.insteadOf
})
function startArt(){
  error.value=''
  source.value='art'
  upload.value=undefined
}
function pickSeries(item:Series){
  if(global){
    if(scope.value.includes(item))scope.value=scope.value.filter(s=>s!==item)
    else scope.value.push(item)
    return
  }
  startArt()
  remix.value=0
  series.value=item
  variant.value=undefined
}
function tint(color?:Tone){
  startArt()
  tone.value=color
}
function reset(){
  startArt()
  scope.value=[]
  variant.value=series.value=tone.value=undefined
  remix.value=0
}
function shuffle(){
  const now=single?bindingFor(sample.value,choice(single)).series:undefined
  startArt()
  if(now){
    series.value=allSeries[(allSeries.indexOf(now)+1)%allSeries.length]
    variant.value=undefined
  }else{
    series.value=undefined
    remix.value++
  }
}
function working(value:boolean){
  busy.value=value
  emit('busy',value)
}
function goTo(index:number){
  selected.value=(index+collection.length)%collection.length
  page.value=Math.floor(selected.value/pageSize)
}
function showWall(value:boolean){
  wall.value=value
  void nextTick(()=>{if(scroll.value)scroll.value.scrollTop=0})
}
function leave(){
  if(busy.value)return
  if(comparing.value)showComparison(false)
  else if(wall.value)showWall(false)
  else emit('close')
}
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
async function save(){
  if(!canSave.value)return
  working(true)
  error.value=''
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
    const synced=updated&&!originals||await commitCovers(global?{favorites:scope.value}:{items:target,choice})
    const message=!synced?'封面已应用到本机，书库同步待重试。':global?'默认封面已保存。':
      single?'封面已保存。':'已为 '+target.length+' 本书保存装帧。'+(skipped?'保留 '+skipped+' 张图片。':'')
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
    <dialog ref="dialog" class="ui cover-workshop" :class="{wall,comparing}" aria-modal="true" aria-labelledby="binding-heading"
      @cancel.prevent="leave" @keydown.tab="cycleDialogFocus">
      <header>
        <h2 id="binding-heading">{{global?'默认封面':comparing?'封面工坊 · 版本比较':'封面工坊'}}</h2>
        <span class="binding-title" :title="status">{{status}}<template v-if="comparing&&sample?.author"> · {{sample.author}}</template></span>
        <button v-if="single&&collection.length" ref="compareTrigger" class="link" :disabled="busy" @click="showComparison(!comparing)">
          <ChevronLeft v-if="comparing"/><GalleryHorizontal v-else/>{{comparing?'返回选款':'版本比较'}}
        </button>
        <button v-if="!single&&collection.length" class="link" :disabled="busy" @click="showWall(!wall)">
          <ChevronLeft v-if="wall"/><Library v-else/>{{wall?'返回选款':'书架预览'}}
        </button>
        <button class="compact" :disabled="busy" aria-label="关闭封面工坊" @click="emit('close')"><X/></button>
      </header>
      <main v-if="!collection.length" class="binding-empty">
        <Library aria-hidden="true"/>
        <strong>{{skipNote}}</strong>
      </main>
      <main v-else ref="scroll" class="binding-scroll">
        <div v-if="comparing" class="binding-comparison" role="group" aria-label="本书六款封面">
          <button v-for="(item,index) in comparisons" :key="item.series" :disabled="busy"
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
            <div v-if="single" class="binding-images">
              <button :disabled="busy" :aria-pressed="source==='upload'" @click="previewImage()"><ImagePlus/>使用本地图片</button>
              <button v-if="single.cover_url" :disabled="busy" :aria-pressed="source==='original'" @click="source='original';error='';upload=undefined">使用原有图片</button>
              <button v-if="embedded" :disabled="busy" :aria-pressed="source==='embedded'" @click="previewImage(true)">恢复书内封面</button>
            </div>
          </div>
          <section class="binding-options" aria-label="选择装帧">
            <div class="binding-tools">
              <button :disabled="busy" :aria-pressed="opted" @click="reset"><RotateCcw/>自动搭配</button>
              <small v-if="global">可以多选，再点一次取消。</small>
              <button v-else :disabled="busy" @click="shuffle"><Shuffle/>{{single?'换一款':'重新搭配'}}</button>
            </div>
            <div v-if="!global" class="binding-tones" role="group" aria-label="封面配色">
              <span>配色</span>
              <button class="ink-auto" :aria-pressed="!tone" :disabled="busy" @click="tint()">随款</button>
              <button v-for="id in allTones" :key="id" class="ink-swatch" :aria-label="tones[id].name" :title="tones[id].name"
                :style="{'--tone':tones[id].colors[0],'--contrast':tones[id].colors[1]}" :disabled="busy" :aria-pressed="tone===id" @click="tint(id)">
                <Check v-if="tone===id"/>
              </button>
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
      <footer>
        <p v-if="error||coverProblem" role="alert">{{error||coverProblem}}</p>
        <p v-else role="status">{{caption}}</p>
        <div v-if="wall&&pages>1" class="binding-pagination">
          <button class="compact" aria-label="上一页" :disabled="busy||page===0" @click="page--;scroll?.scrollTo(0,0)"><ChevronLeft/></button>
          <span>{{page+1}} / {{pages}}</span>
          <button class="compact" aria-label="下一页" :disabled="busy||page+1===pages" @click="page++;scroll?.scrollTo(0,0)"><ChevronRight/></button>
        </div>
        <button :disabled="busy" @click="emit('close')">取消</button>
        <button v-if="collection.length" class="primary" :disabled="!canSave" @click="save">
          {{busy?'正在处理…':global?'保存默认封面':single?'保存封面':'应用到 '+target.length+' 本'}}
        </button>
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
.binding-tones{font-size:13px;margin:0 0 12px;gap:6px}
.binding-tones>span{margin-right:4px;color:var(--ui-muted)}
.binding-tones button.ink-auto{padding:3px 7px;margin-right:5px}
.binding-tones button.ink-swatch{
  display:grid;place-items:center;padding:0;height:25px;width:25px;border:3px solid var(--ui-page);
  border-radius:50%;background:var(--tone);color:var(--contrast);box-shadow:inset 0 0 0 1px #151d1825
}
.binding-tones button.ink-swatch:hover:enabled{background:var(--tone);border-color:var(--ui-page);color:var(--contrast);outline:1px solid var(--ui-muted)}
.binding-tones button.ink-swatch[aria-pressed=true]{outline:1.5px solid var(--ui-accent)}
.binding-tones button.ink-swatch svg,.binding-catalog i svg{width:14px;height:14px;stroke-width:2.5}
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
