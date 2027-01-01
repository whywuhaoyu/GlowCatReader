<script setup lang="ts">
import {computed,nextTick,onMounted,ref,onBeforeUnmount,watch} from 'vue'
import {cycleDialogFocus} from '../shelf_layout'
import {api} from '../api'
import {defaultReaderSettings,type ReaderSettings,type BookFont} from '../book_types'
import {readerSystemFonts,storedReaderSystemFont,type ReaderSystemFont} from '../reader_fonts'
import {readerThemes} from '../reader_themes'
import {comicReaderPreferences,defaults,setComicMode,setComicFit,type Preferences,type Layout,type Fit} from '../comic_pages'
import {friendlyError} from '../online'
import AppSelect from './AppSelect.vue'
import ComicProof from './ComicProof.vue'
import {BookOpen,Check,Columns2,GalleryHorizontalEnd,GalleryVerticalEnd,RectangleVertical,RotateCcw,Undo2,PanelsTopLeft} from 'lucide-vue-next'

const props=defineProps<{generation:string;comicOnly?:boolean}>()
const emit=defineEmits<{status:[state:string];busy:[value:boolean]}>()
const book=ref<ReaderSettings>({...defaultReaderSettings}),comic=ref<Preferences>({...defaults})
const loaded=ref(false),saving=ref(false),error=ref('')
const fonts=ref<ReaderSystemFont[]>([])
const imported=ref<BookFont[]>([])
const selectedImport=computed(()=>imported.value.find(font=>font.id===book.value.font))
const fontName=ref(''),fontError=ref(''),fontLoading=ref(false)
const documentFonts=document.fonts as FontFaceSet & Pick<Set<FontFace>,'add'|'delete'>
watch(selectedImport,async(font,_,cleanup)=>{
  fontName.value=fontError.value=''
  fontLoading.value=!!font
  if(!font)return
  let active=true
  const face=new FontFace('InkDeskSample','url('+JSON.stringify(font.url)+')')
  cleanup(()=>{active=false;documentFonts.delete(face)})
  try{
    await face.load()
    if(!active)return
    documentFonts.add(face)
    fontName.value=face.family
  }catch{if(active)fontError.value='导入字体暂不可用，预览使用系统后备字体。'}
  finally{if(active)fontLoading.value=false}
})
const options=computed(()=>{
  const result=fonts.value.map(({value,label})=>({value,label}))
  if(!result.some(f=>f.value==='default'))result.unshift({value:'default',label:'宋体'})
  result.push(...imported.value.map(f=>({value:f.id,label:f.name+'（已导入）'})))
  if(!result.some(f=>f.value===book.value.font))result.unshift({value:book.value.font,label:storedReaderSystemFont(book.value.font)?.label||'保留已导入的字体'})
  return result
})
// 菜单和悬停提示保留系统全称。名称有歧义时，按钮同样保留全称。
const fontLabel=computed(()=>{
  const font=fonts.value.find(f=>f.value===book.value.font)
  if(!font)return
  const short=font.label.split('（')[0]
  if(short&&short!==font.label&&options.value.filter(f=>f.label.split('（')[0]===short).length===1)return short
})
const fontNotice=computed(()=>{
  if(fontLoading.value)return '正在读取导入字体…'
  if(fontError.value)return fontError.value
  const current=book.value.font
  if(current!=='default'&&!fonts.value.some(f=>f.value===current)&&!selectedImport.value)
    return '保存的字体暂不可用，预览使用系统后备字体。'
  return ''
})
const swatches=computed(()=>{
  const list=readerThemes.slice(1,6)
  const current=readerThemes.find(t=>t.id===book.value.theme)
  if(current&&!list.includes(current))list.splice(4,1,current)
  return list
})
const preview=ref<HTMLElement>(),gauge=ref<HTMLElement>(),room=ref(460),original=ref(true)
const scale=computed(()=>original.value?1:Math.min(1,room.value/book.value.width))
const paper=computed(()=>{
  const b=book.value,t=readerThemes.find(t=>t.id===b.theme)||readerThemes[0]
  return {color:b.inkColor||t.ink,backgroundColor:b.paperColor||t.paper,filter:'brightness('+b.brightness+'%)'}
})
const sample=computed(()=>{
  const b=book.value
  return {fontFamily:fonts.value.find(f=>f.value===b.font)?.family||storedReaderSystemFont(b.font)?.family||fontName.value||'"Songti SC",SimSun,STSong,serif',
    fontSize:b.fontSize+'px',fontWeight:b.fontWeight,lineHeight:b.lineHeight,textIndent:b.indent?'2em':'0',
    letterSpacing:b.letterSpacing+'px',textAlign:b.align==='default'?'start' as const:b.align,
    width:original.value?'100%':b.width+'px',maxWidth:b.width+'px',zoom:scale.value,
    '--paragraph-space':b.paragraphSpacing*b.lineHeight+'em'}
})
// 用相同字号、字体、缩进及版心一次排出候选短文，按真实行高选完整句子。
const excerpts=[
  ['天刚亮，渡船就从对岸来了。','水面浮着薄雾，岸边那家书店的木门还半掩着。','船上的人一个个走散，石阶上只剩下几枚潮湿的脚印。'],
  ['我在窗前坐下，翻到昨天读过的那一页。','窗外，海水沿旧堤缓缓退去，消失了一夜的小路重新露出了青灰的石面。'],
  ['店里的猫醒了。','它跳上窗台，把影子留在我的书页上。'],
  ['远处传来一声汽笛。','对岸的灯塔熄了灯，雾散了。']
]
const alternatives=excerpts.map(paragraph=>paragraph.map((_,i)=>paragraph.slice(0,i+1).join('')).reverse())
alternatives.push(['潮水退了。','潮起了。','潮汐'])
const candidates=alternatives.flat()
const passages=ref<string[]>([])
function fitSample(){
  if(!preview.value||!gauge.value)return
  const rects=Array.from(gauge.value.children,p=>p.getBoundingClientRect())
  const gap=rects[1].top-rects[0].bottom
  let left=preview.value.getBoundingClientRect().height,index=0
  const selected:string[]=[]
  for(const sentences of alternatives){
    if(selected.length&&sentences===alternatives.at(-1))break
    const i=sentences.findIndex((_,i)=>rects[index+i].height<=left+0.01)
    if(i>=0){
      selected.push(sentences[i])
      left-=rects[index+i].height+gap
    }
    index+=sentences.length
  }
  passages.value=selected
}
let observer:ResizeObserver|undefined
watch([preview,gauge],([box,probe])=>{
  observer?.disconnect()
  if(!box||!probe)return
  observer=new ResizeObserver(entries=>{
    for(const entry of entries)if(entry.target===box)room.value=Math.max(1,entry.contentRect.width)
    fitSample()
  })
  observer.observe(box)
  observer.observe(probe)
},{flush:'post'})
watch(sample,fitSample,{flush:'post'})
onBeforeUnmount(()=>observer?.disconnect())
let lastBook:Partial<ReaderSettings>={}, lastComic:Partial<Preferences>={}
function restore(){
  reset.value=undefined
  book.value={...defaultReaderSettings,...lastBook}
  comic.value=comicReaderPreferences(lastComic)
}
async function load(){
  try{
    error.value=''
    if(props.comicOnly)lastComic=(await api('/comics/settings')).reader||{}
    else{
      const [data,installed,list]=await Promise.all([
        api('/books/settings'),readerSystemFonts().catch(()=>[]),
        api<{items:BookFont[]}>('/books/fonts').catch(()=>({items:[]}))
      ])
      fonts.value=installed
      imported.value=list.items
      lastBook=data.global_settings||{}
      if(!lastBook.font&&installed.some(f=>f.value==='system:Noto Serif SC'))lastBook={...lastBook,font:'system:Noto Serif SC'}
    }
    restore()
    loaded.value=true
  }catch(e){error.value=friendlyError(e)}
}
let changedWhileSaving=false
let edited:HTMLElement|undefined
function focusEdited(){
  void nextTick(()=>{
    if(edited?.isConnected&&document.activeElement===document.body)edited.focus()
  })
}
const reset=ref<{book:ReaderSettings;comic:Preferences}>()
function resetDefaults(){
  if(reset.value){
    book.value=reset.value.book
    comic.value=reset.value.comic
    reset.value=undefined
  }else{
    reset.value={book:{...book.value},comic:{...comic.value}}
    // 仅重置本页展示的默认项，保留阅读器中的快捷键、拆页与原作样式等选择。
    const {mode,font,theme,paperColor,inkColor,fontSize,lineHeight,paragraphSpacing,width,indent}=defaultReaderSettings
    if(props.comicOnly)Object.assign(comic.value,{mode:defaults.mode,rtl:defaults.rtl,fit:defaults.fit,autoFit:defaults.autoFit,zoom:defaults.zoom})
    else Object.assign(book.value,{mode,font,theme,paperColor,inkColor,fontSize,lineHeight,paragraphSpacing,width,indent})
  }
  void save(props.comicOnly?'comic':'book',true)
}
async function save(type:'book'|'comic',preserveReset=false){
  if(!preserveReset)reset.value=undefined
  if(!loaded.value)return
  const active=document.activeElement
  if(active instanceof HTMLElement&&active.closest('.reading-defaults')){
    edited=active.closest('.app-select')?.querySelector<HTMLButtonElement>('[role=combobox]')||active
  }
  // 保留键盘焦点。请求按顺序写入，等待期间的连续调节只补写最后一次预览。
  if(saving.value){changedWhileSaving=true;return}
  emit('busy',true)
  emit('status','正在保存')
  saving.value=true
  error.value=''
  try{
    const generation=props.generation
    do{
      changedWhileSaving=false
      if(type==='book'){
        const settings={...book.value}
        await api('/books/settings',{generation,settings})
        lastBook=settings
      }else{
        const reader={...comic.value}
        await api('/comics/settings',{generation,reader})
        lastComic=reader
      }
    }while(changedWhileSaving)
    emit('status','已保存')
  }catch(e){
    error.value='未能保存，已保留当前预览。'+friendlyError(e)
    emit('status','未保存')
  }finally{
    saving.value=false
    emit('busy',false)
    if(active===edited&&edited?.matches('.pref-row button'))focusEdited()
  }
}
const modes: {value:Layout;label:string}[]=[
  {value:'auto',label:'智能'},{value:'strip',label:'纵向连续'},{value:'single',label:'单页'},
  {value:'spread',label:'双页'},{value:'horizontal',label:'横向连续'}
]
const glyphs={auto:PanelsTopLeft,strip:GalleryVerticalEnd,single:RectangleVertical,spread:Columns2,horizontal:GalleryHorizontalEnd}
function changeMode(value:Layout){
  setComicMode(comic.value,value)
  void save('comic')
}
const fits: {value:Fit;label:string}[]=[
  {value:'contain',label:'适应窗口'},{value:'width',label:'适应宽度'},
  {value:'height',label:'适应高度'},{value:'actual',label:'原始尺寸'}
]
const fitOptions=computed(()=>comic.value.mode==='auto'?[{value:'auto' as const,label:'随画面切换'},...fits]:fits)
const fit=computed(()=>comic.value.mode==='auto'&&comic.value.autoFit?'auto':comic.value.fit)
function changeFit(key:Fit|'auto'){
  if(key==='auto')setComicMode(comic.value,'auto')
  else setComicFit(comic.value,key)
}
const confirm=ref<HTMLDialogElement>()
let proceed:(()=>void)|undefined
function requestExit(next:()=>void){
  if(saving.value)return
  if(!loaded.value||!error.value){next();return}
  if(confirm.value?.open)return
  proceed=next
  confirm.value?.showModal()
}
function discard(){
  confirm.value?.close()
  const next=proceed
  proceed=undefined
  next?.()
}
defineExpose({requestExit})
function changePaper(){
  book.value.paperColor=book.value.inkColor=''
  void save('book')
}
onMounted(load)
</script>

<template>
  <div v-if="error" class="pref-error reading-error" role="alert">{{error}} <button v-if="!loaded" @click="load">重新读取</button>
    <template v-else><button :disabled="saving" @click="save(comicOnly?'comic':'book',true);focusEdited()">重试保存</button>
      <button :disabled="saving" @click="restore();error='';focusEdited();emit('status','已恢复上次设置')">放弃预览</button></template>
  </div>
  <dialog ref="confirm" class="ui" aria-label="排版尚未保存" @cancel.stop="proceed=undefined" @keydown.tab="cycleDialogFocus">
    <section class="sheet">
      <header class="sheet-top"><h2>排版尚未保存</h2></header>
      <p class="sheet-body">离开会放弃这次{{comicOnly?'漫画':'小说'}}排版预览。可以返回重试保存。</p>
      <footer class="sheet-actions"><button autofocus @click="confirm?.close();proceed=undefined">继续编辑</button><button @click="discard">放弃预览并离开</button></footer>
    </section>
  </dialog>
  <div v-if="loaded" class="reading-defaults">
    <div class="sample-layout" :class="{'comic-layout':comicOnly}">
      <section class="text-settings">
        <header class="pref-row">
          <div><h2>{{comicOnly?'漫画画面':'小说正文'}}</h2><p>只改默认排版，单本设置会保留。</p></div>
          <button class="reset" :disabled="saving" @click="resetDefaults">
            <Undo2 v-if="reset" aria-hidden="true"/><RotateCcw v-else aria-hidden="true"/>{{reset?'撤销恢复':'恢复默认排版'}}
          </button>
        </header>
        <fieldset v-if="!comicOnly" :aria-busy="saving" class="reading-fields text-options">
          <div class="font-option">
            <span>阅读主题</span>
            <AppSelect data-pref="paper" label="阅读主题" v-model="book.theme" :options="readerThemes.map(t=>({value:t.id,label:t.label}))" @change="changePaper"/>
          </div>
          <div class="proof-palette" role="group" aria-label="常用纸色">
            <button v-for="t in swatches" :key="t.id" :aria-pressed="!book.paperColor&&!book.inkColor&&t.id===book.theme" @click="book.theme=t.id;changePaper()">
              <span aria-hidden="true" :style="{background:t.paper,color:t.ink}">书<Check v-if="!book.paperColor&&!book.inkColor&&t.id===book.theme" aria-hidden="true"/></span>{{t.label}}
            </button>
          </div>
          <p v-if="book.paperColor||book.inkColor" class="mode-note">当前使用自定配色。选择主题后改用该主题的纸色和文字颜色。</p>
          <div class="font-option"><span>默认字体</span><AppSelect v-model="book.font" :trigger-label="fontLabel" label="默认字体" :options="options" searchable search-placeholder="搜索字体" @change="save('book')"/></div>
          <p v-if="fontNotice" role="status" class="mode-note">{{fontNotice}}</p>
          <div class="font-option">
            <span>翻页方式</span>
            <div class="choice-switch" role="group" aria-label="翻页方式">
              <button v-for="m in (['scroll','page'] as const)" :key="m" :data-pref="book.mode===m?'turn':undefined" :aria-pressed="book.mode===m" @click="book.mode=m;save('book')">{{m==='page'?'逐页翻阅':'上下滚动'}}</button>
            </div>
          </div>
          <h2>正文排版</h2>
          <label class="meter"><span>字号</span><input type="range" aria-label="默认字号" min="13" max="60" v-model.number="book.fontSize" @input="original=true" @change="save('book')"><output>{{book.fontSize}} px</output></label>
          <label class="meter"><span>行距</span><input type="range" min="1.2" max="2.6" step=".1" aria-label="默认行距" v-model.number="book.lineHeight" @change="save('book')"><output>{{book.lineHeight}} 倍</output></label>
          <label class="meter"><span>段距</span><input type="range" min="0" max="2" step=".1" aria-label="默认段距" v-model.number="book.paragraphSpacing" @change="save('book')"><output>{{book.paragraphSpacing}} 行</output></label>
          <label class="meter"><span>版心宽度</span><input type="range" min="480" max="960" step="20" aria-label="默认版心宽度" v-model.number="book.width" @input="original=false" @change="save('book')"><output>{{book.width}} px</output></label>
          <label class="tick">首行缩进两字<input type="checkbox" role="switch" data-pref="indent" v-model="book.indent" @change="save('book')"></label>
        </fieldset>
        <fieldset v-else :aria-busy="saving" class="reading-fields text-options">
          <div class="font-option">
            <span>阅读方向</span>
            <div class="choice-switch" role="group" aria-label="阅读方向">
              <button v-for="rtl in [false,true]" :key="String(rtl)" :data-pref="comic.rtl===rtl?'rtl':undefined" :aria-pressed="comic.rtl===rtl" @click="comic.rtl=rtl;save('comic')">{{rtl?'从右到左':'从左到右'}}</button>
            </div>
          </div>
          <div class="comic-modes">
            <h3>画面布局</h3>
            <div class="layout-strip" role="group" aria-label="画面布局">
              <button v-for="m in modes" :key="m.value" :data-pref="comic.mode===m.value?'mode':undefined" :aria-pressed="comic.mode===m.value" @click="changeMode(m.value)">
                <component :is="glyphs[m.value]" aria-hidden="true"/>{{m.label}}
              </button>
            </div>
            <p class="mode-note" v-if="comic.mode==='auto'">智能模式按画面选择单页或纵向连续。长条漫画从上到下阅读。</p>
            <p class="mode-note" v-else-if="comic.mode==='strip'">纵向连续从上到下阅读。切换到横向布局后，阅读方向才会生效。</p>
            <p class="mode-note" v-else-if="comic.mode==='spread'">{{comic.soloCover?'封面单独显示，正文两页并排。':'从封面开始两页并排。'}}切换阅读方向可调换左右页。</p>
            <p class="mode-note" v-else-if="comic.mode==='horizontal'">沿水平方向连续阅读。可在样张中横向滚动查看相邻页。</p>
            <p class="mode-note" v-else>一次阅读一页。阅读方向决定左右翻页键的顺序。</p>
          </div>
          <div class="font-option"><span>缩放</span><AppSelect data-pref="fit" label="缩放" :model-value="fit" @update:model-value="changeFit" :options="fitOptions" @change="save('comic')"/></div>
          <p class="mode-note">切换布局时会一并调整缩放。选好布局后，可以在这里改回喜欢的比例。</p>
        </fieldset>
      </section>
      <ComicProof v-if="comicOnly" :prefs="comic" :layout="modes.find(item=>item.value===comic.mode)?.label||''" :fit="fit==='auto'?'contain':fit"/>
      <div v-else class="preview-block">
        <header>
          <h3>实时书页预览</h3>
          <div class="choice-switch" role="group" aria-label="样张显示比例">
            <button :aria-pressed="original" @click="original=true">字号实样</button>
            <button :aria-pressed="!original" @click="original=false">版心缩览</button>
          </div>
        </header>
        <section class="sample-mat" aria-label="正文排版预览">
          <article class="reader-sample" :style="paper">
            <header><span>海岸手记</span><i aria-hidden="true"/><span>{{book.mode==='page'?'第 14 页':'上下滚动'}}</span></header>
            <h4>第三章　潮汐与盐</h4>
            <div ref="preview" class="proof-lines" :style="{minHeight:Math.ceil(2*book.fontSize*book.lineHeight*scale)+'px'}">
              <div class="proof-type sample-text" :style="sample">
                <p v-for="part in passages" :key="part">{{part}}</p>
              </div>
              <div class="sample-gauge" inert aria-hidden="true">
                <div ref="gauge" class="sample-text" :style="sample">
                  <p v-for="part in candidates" :key="part">{{part}}</p>
                </div>
              </div>
            </div>
            <footer><BookOpen aria-hidden="true"/>{{book.fontSize}} px　·　{{book.lineHeight}} 倍行距</footer>
          </article>
        </section>
        <p class="preview-note">{{original?'按实际字号换行':'版心 '+book.width+' px'}}　·　当前预览 {{Math.round(scale*100)}}%</p>
      </div>
    </div>
  </div>
  <p v-else-if="!error" role="status">正在读取默认排版…</p>
</template>

<style scoped>
.reading-defaults{container:reading / inline-size}
.reading-error{position:sticky;top:0;z-index:3;background:var(--ui-page);display:flex;align-items:center;gap:8px;padding-block:8px;flex-wrap:wrap}
.sample-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:clamp(24px,4cqi,48px);align-items:start}
.text-settings{min-width:0;container-type:inline-size}
.reading-defaults .text-settings>.pref-row{align-items:start;padding-bottom:14px;gap:8px}
.text-settings>.pref-row button{flex:none;white-space:nowrap}
.text-settings>.pref-row p{font-size:var(--desk-small)}
.reading-defaults .reading-fields{border:0;padding:0;margin:0;min-width:0;display:block;font-size:var(--desk-size)}
.text-options .font-option{
  display:grid;grid-template-columns:minmax(5em,1fr) minmax(14em,1.7fr);align-items:center;
  border-top:1px solid var(--ui-line);gap:10px;padding-block:10px
}
.text-options .font-option :deep(.app-select),.text-options .font-option :deep(.app-select-trigger){width:100%;min-width:0}
.reading-defaults .text-options label.meter{
  display:grid;grid-template-columns:4.6em minmax(0,1fr) 4em;align-items:center;
  min-height:44px;gap:14px;font:400 var(--desk-size)/1.55 var(--font-ui)
}
.reading-defaults .text-options h2{border-top:1px solid var(--ui-line);padding:18px 0 8px}
.reading-fields output{color:var(--ui-accent);font-size:var(--desk-size);text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.reading-fields input[type=range]{min-width:0;width:100%;cursor:pointer;padding:0;margin:0;background:none;border:none;height:36px}
.reading-defaults .text-options label.tick{flex-direction:row;min-height:44px;gap:8px;cursor:pointer}
.proof-palette,.layout-strip{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:clamp(5px,2.6cqi,12px);margin:2px 0 15px}
.reading-defaults .reading-fields .proof-palette button,.reading-defaults .reading-fields .layout-strip button{
  display:grid;grid-template-columns:minmax(0,1fr);align-content:center;justify-content:stretch;justify-items:center;gap:7px;min-width:0;line-height:1.55;padding:0 0 2px;
  font-size:var(--desk-small);white-space:nowrap
}
.reading-defaults .reading-fields .proof-palette button{border:0;background:transparent}
.proof-palette span{
  display:grid;place-items:center;width:100%;border-radius:5px;border:1px solid color-mix(in srgb,currentColor 28%,var(--ui-line));
  height:clamp(42px,6vh,58px);font:500 19px/1.2 var(--ink-serif);position:relative
}
.reading-defaults .reading-fields .proof-palette button:is(:hover,[aria-pressed=true]),.reading-defaults .reading-fields .layout-strip button[aria-pressed=true]{color:var(--ui-accent);font-weight:600}
.proof-palette button:is(:hover,[aria-pressed=true]) span,.reading-fields .layout-strip button[aria-pressed=true]{
  box-shadow:0 0 0 1px var(--ui-accent);border-color:var(--ui-accent)
}
.proof-palette span svg{position:absolute;right:3px;top:3px;width:14px;height:14px;stroke-width:2.5}
.comic-modes{border-top:1px solid var(--ui-line);padding:18px 0}
.comic-modes h3{margin-bottom:14px;font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.reading-defaults .reading-fields .layout-strip button{padding:14px 2px 10px}
.reading-fields .layout-strip button[aria-pressed=true]{color:var(--ui-accent);background:var(--ui-hover)}
.layout-strip button svg{width:24px;height:24px;stroke-width:1.5}
.mode-note,.preview-note{font-size:var(--desk-small);line-height:1.7;color:var(--ui-muted);text-wrap:pretty}
.mode-note{margin:0 0 10px}
.comic-modes .mode-note{min-height:3.4em;margin:0}
.preview-block{min-width:0;position:sticky;top:8px}
.preview-block>header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.preview-block h3{font:600 var(--desk-subtitle)/1.5 var(--ink-serif)}
.sample-mat{padding:clamp(12px,2cqi,26px);background:color-mix(in srgb,var(--ui-ink) 5%,var(--ui-page));border-radius:6px}
.reader-sample{
  padding:clamp(16px,3cqi,38px);border-radius:3px;box-shadow:0 2px 14px #332b2212;outline:1px solid #8d877722;overflow-wrap:anywhere
}
.reader-sample>header,.reader-sample>footer{
  font:400 var(--desk-small)/1.6 var(--font-ui);display:flex;align-items:center;gap:10px;letter-spacing:.05em
}
.reader-sample>header i{flex:1;border-top:1px solid color-mix(in srgb,currentColor 25%,transparent)}
.reader-sample>h4{font:600 calc(20px * var(--font-scale))/1.4 var(--ink-serif);margin:clamp(10px,2.2vh,24px) 0 14px;color:inherit}
.proof-lines{position:relative;height:clamp(180px,calc(100vh - 465px),390px)}
.sample-gauge{position:absolute;inset:0;contain:strict;visibility:hidden;overflow:clip;pointer-events:none}
.sample-text{margin:auto}
.reader-sample .sample-text p{
  margin:0;color:inherit;letter-spacing:inherit;font:inherit;text-indent:inherit;text-align:inherit;line-break:strict;text-wrap:pretty
}
.reader-sample .sample-text p+p{margin-top:var(--paragraph-space)}
.reader-sample>footer{margin-top:15px;padding-top:10px;border-top:1px solid color-mix(in srgb,currentColor 20%,transparent);justify-content:end}
.reader-sample>footer svg{width:15px;height:15px}
.preview-note{margin:8px 0 0;text-align:right;font-variant-numeric:tabular-nums}
/* 调字号和翻页方式时，保留相邻的实样。只有比窄窗更小的内容区才上下排列。 */
@container reading (max-width:58em){
  .sample-layout{grid-template-columns:minmax(0,1.06fr) minmax(0,1fr);gap:clamp(16px,2.6cqi,24px)}
  .reading-defaults .text-settings>.pref-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:4px 6px;padding-bottom:10px}
  .text-settings>.pref-row>div{display:contents}
  .text-settings>.pref-row p{grid-column:1/-1}
  .text-settings>.pref-row button{grid-column:2;grid-row:1}
  .reading-defaults .text-options .font-option{padding-block:7px;grid-template-columns:minmax(4.4em,1fr) minmax(11em,2.6fr)}
  .reading-defaults .text-options label.meter{grid-template-columns:4em minmax(0,1fr) 3.8em;gap:8px}
  .reading-defaults .text-options h2{padding-block:12px 4px}
  .proof-palette{gap:7px;margin-bottom:10px}
  .proof-palette span{height:38px}
  .reading-defaults .reading-fields .layout-strip button{padding:8px 0}
  .comic-modes{padding-block:10px}
  .reader-sample{padding:16px}
  .sample-mat{padding:12px}
  .reading-defaults .choice-switch button{padding-inline:6px}
}
@container (max-width:26em){
  .proof-palette span svg{width:12px;height:12px;right:1px;top:1px}
  .reading-fields .layout-strip{gap:6px}
  .reading-defaults .reading-fields .layout-strip button{font-size:calc(12px * var(--font-scale))}
}
@container (max-width:21em){
  .reading-fields .layout-strip{grid-template-columns:repeat(6,minmax(0,1fr))}
  .reading-fields .layout-strip button{grid-column:span 2}
  .reading-fields .layout-strip button:nth-last-child(-n+2){grid-column:span 3}
}
@container reading (max-width:548px){
  .sample-layout{grid-template-columns:minmax(0,1fr);gap:18px}
  .sample-layout .preview-block{position:static}
}
@media(max-height:750px){
  .reading-defaults .text-options label.meter{min-height:38px}
  .reading-defaults .text-options .font-option{padding-block:7px}
  .reading-defaults .text-options h2{padding-block:12px 4px}
  .proof-palette span{height:38px}
  .reader-sample{padding:18px}
  .sample-mat{padding:14px}
}
@media(forced-colors:active){
  .proof-palette [aria-pressed=true] span,.layout-strip [aria-pressed=true]{outline:2px solid Highlight;outline-offset:-2px}
}
</style>
