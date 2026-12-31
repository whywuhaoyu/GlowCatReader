<script setup lang="ts">
import {computed,nextTick,onMounted,ref,onBeforeUnmount,watch} from 'vue'
import {api} from '../api'
import {defaultReaderSettings,type ReaderSettings} from '../book_types'
import {readerSystemFonts,storedReaderSystemFont,type ReaderSystemFont} from '../reader_fonts'
import {readerThemes} from '../reader_themes'
import {comicReaderPreferences,defaults,setComicMode,setComicFit,type Preferences,type Layout,type Fit} from '../comic_pages'
import {friendlyError} from '../online'
import AppSelect from './AppSelect.vue'

const props=defineProps<{generation:string;comicOnly?:boolean}>()
const emit=defineEmits<{status:[state:string];busy:[value:boolean]}>()
const book=ref<ReaderSettings>({...defaultReaderSettings}),comic=ref<Preferences>({...defaults})
const loaded=ref(false),saving=ref(false),error=ref('')
const fonts=ref<ReaderSystemFont[]>([])
const options=computed(()=>{
  const result=fonts.value.map(({value,label})=>({value,label}))
  if(!result.some(f=>f.value==='default'))result.unshift({value:'default',label:'宋体'})
  if(!result.some(f=>f.value===book.value.font))result.unshift({value:book.value.font,label:storedReaderSystemFont(book.value.font)?.label||'保留已导入的字体'})
  return result
})
const preview=ref<HTMLElement>(),room=ref(460),original=ref(false)
const scale=computed(()=>original.value?1:Math.min(1,room.value/book.value.width))
let observer:ResizeObserver|undefined
watch(preview,el=>{
  observer?.disconnect()
  if(!el)return
  observer=new ResizeObserver(rows=>{room.value=Math.max(1,rows[0].contentRect.width)})
  observer.observe(el)
},{flush:'post'})
onBeforeUnmount(()=>observer?.disconnect())
const sample=computed(()=>{
  const b=book.value,paper=readerThemes.find(t=>t.id===b.theme)||readerThemes[0]
  return {fontFamily:fonts.value.find(f=>f.value===b.font)?.family||storedReaderSystemFont(b.font)?.family||'SimSun, serif',
    fontSize:b.fontSize+'px',lineHeight:b.lineHeight,textIndent:b.indent?'2em':'0',letterSpacing:b.letterSpacing+'px',
    color:b.inkColor||paper.ink,backgroundColor:b.paperColor||paper.paper,width:b.width+'px',zoom:scale.value}
})
let lastBook:Partial<ReaderSettings>={}, lastComic:Partial<Preferences>={}
function restore(){
  book.value={...defaultReaderSettings,...lastBook}
  comic.value=comicReaderPreferences(lastComic)
}
async function load(){
  try{
    error.value=''
    if(props.comicOnly)lastComic=(await api('/comics/settings')).reader||{}
    else lastBook=(await api('/books/settings')).global_settings||{}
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
async function save(type:'book'|'comic'){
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
onMounted(async()=>{
  void load()
  try{fonts.value=await readerSystemFonts()}catch{ /* 字体目录不可用时保留已选字体。 */ }
})
</script>

<template>
  <div v-if="error" class="pref-error" role="alert">{{error}} <button v-if="!loaded" @click="load">重新读取</button>
    <template v-else><button :disabled="saving" @click="save(comicOnly?'comic':'book');focusEdited()">重试保存</button>
      <button :disabled="saving" @click="restore();error='';focusEdited();emit('status','已恢复上次设置')">放弃预览</button></template>
  </div>
  <dialog ref="confirm" class="ui" aria-label="排版尚未保存" @cancel.stop="proceed=undefined">
    <section class="sheet">
      <header class="sheet-top"><h2>排版尚未保存</h2></header>
      <p class="sheet-body">离开会放弃这次{{comicOnly?'漫画':'小说'}}排版预览。可以返回重试保存。</p>
      <footer class="sheet-actions"><button autofocus @click="confirm?.close();proceed=undefined">继续编辑</button><button @click="discard">放弃预览并离开</button></footer>
    </section>
  </dialog>
  <div v-if="loaded" class="reading-defaults">
    <div v-if="!comicOnly" class="sample-layout">
      <section class="text-settings">
        <header class="pref-row">
          <div><h2>小说正文</h2><p>对沿用默认排版的图书生效。单书设置会保留。</p></div>
          <button class="link" :disabled="saving" @click="book={...defaultReaderSettings};save('book')">恢复默认排版</button>
        </header>
        <fieldset :aria-busy="saving" class="reading-fields text-options">
          <div class="font-option"><span>阅读主题</span><AppSelect data-pref="paper" label="阅读主题" v-model="book.theme" :options="readerThemes.map(t=>({value:t.id,label:t.label}))" @change="changePaper"/></div>
          <div class="font-option"><span>默认字体</span><AppSelect v-model="book.font" label="默认字体" :options="options" searchable search-placeholder="搜索字体" @change="save('book')"/></div>
          <div class="font-option"><span>翻页方式</span><AppSelect data-pref="turn" label="翻页方式" v-model="book.mode" :options="[{value:'scroll',label:'上下滚动'},{value:'page',label:'逐页翻阅'}]" @change="save('book')"/></div>
          <label><span>字号 <output>{{book.fontSize}} px</output></span><input type="range" aria-label="默认字号" min="13" max="60" v-model.number="book.fontSize" @change="save('book')"></label>
          <label><span>行距 <output>{{book.lineHeight}} 倍</output></span><input type="range" min="1.2" max="2.6" step=".1" aria-label="默认行距" v-model.number="book.lineHeight" @change="save('book')"></label>
          <label><span>段距 <output>{{book.paragraphSpacing}} 行</output></span><input type="range" min="0" max="2" step=".1" aria-label="默认段距" v-model.number="book.paragraphSpacing" @change="save('book')"></label>
          <label class="measure"><span>版心宽度 <output>{{book.width}} px</output></span><input type="range" min="480" max="960" step="20" aria-label="默认版心宽度" v-model.number="book.width" @change="save('book')"></label>
          <label class="tick">首行缩进两字<input type="checkbox" role="switch" data-pref="indent" v-model="book.indent" @change="save('book')"></label>
        </fieldset>
      </section>
      <div class="preview-block">
        <header>
          <h3>实时书页预览</h3>
          <button class="link" :aria-pressed="original" @click="original=!original">{{original?'适合预览区':'查看原尺寸'}}</button>
        </header>
        <section ref="preview" class="sample-mat" :class="{original}" tabindex="0" aria-label="正文排版预览">
          <article class="reader-sample" :style="sample">
            <header>第三章　潮汐与盐</header>
            <div :style="{'--paragraph-space':book.paragraphSpacing*book.lineHeight+'em'}">
              <p>天刚亮，渡船就从对岸来了。水面浮着薄雾，岸边那家书店的木门还半掩着。船上的人一个个走散，石阶上只剩下几枚潮湿的脚印。</p>
              <p>我在窗前坐下，把昨天没看完的那一页轻轻翻了过去。窗外，海水沿旧堤缓缓退去，消失了一夜的小路重新露出了青灰的石面。</p>
              <p>等到街上有了推车的声音，店里的猫才醒。它跳上窗台，把影子留在我的书页上。</p>
            </div>
            <footer>海岸手记　·　第 14 页</footer>
          </article>
        </section>
        <p class="preview-note">版心 {{book.width}} px　·　当前预览 {{Math.round(scale*100)}}%</p>
      </div>
    </div>
    <header v-if="comicOnly" class="pref-row">
      <div><h2>漫画默认排版</h2><p>预览阅读顺序、页面组合和缩放方式，单部漫画的设置会保留。</p></div>
      <button class="link" :disabled="saving" @click="comic={...defaults};save('comic')">恢复默认排版</button>
    </header>
    <fieldset v-if="comicOnly" :aria-busy="saving" class="reading-fields">
      <div class="font-option"><span>阅读方向</span><AppSelect data-pref="rtl" label="阅读方向" :model-value="comic.rtl?'rtl':'ltr'" @update:model-value="comic.rtl=$event==='rtl'" :options="[{value:'ltr',label:'从左到右'},{value:'rtl',label:'从右到左'}]" @change="save('comic')"/></div>
      <div class="font-option"><span>画面布局</span><AppSelect data-pref="mode" label="画面布局" :model-value="comic.mode" @update:model-value="v=>setComicMode(comic,v)" :options="modes" @change="save('comic')"/></div>
      <div class="font-option"><span>缩放</span><AppSelect data-pref="fit" label="缩放" :model-value="fit" @update:model-value="changeFit" :options="fitOptions" @change="save('comic')"/></div>
    </fieldset>
    <figure v-if="comicOnly" class="comic-proof">
      <div class="comic-pages" :data-mode="comic.mode" :data-fit="fit==='auto'?'contain':fit" :dir="comic.rtl?'rtl':'ltr'">
        <svg v-for="page in (comic.mode==='single'||comic.mode==='auto'?1:comic.mode==='strip'||comic.mode==='horizontal'?3:2)" :key="page" viewBox="0 0 220 300" aria-hidden="true">
          <rect width="220" height="300" fill="#fffcf3"/>
          <svg x="9" y="9" width="202" height="156" viewBox="0 0 202 156">
            <rect width="202" height="156" :fill="['#d2e1da','#e6d8bd','#a8c1c6'][page-1]"/>
            <circle :cx="page*50" :cy="page===2?42:66" r="22" fill="#fcf5dd"/>
            <path d="M0 105 Q40 72 82 103 T202 93V156H0Z" fill="#51736f"/>
            <path d="M0 129 Q50 100 110 137 T202 120V156H0Z" fill="#284943"/>
            <path d="M14 144H126M42 135H91M166 144H198" stroke="#d6e2da" stroke-width="2"/>
          </svg>
          <path d="M9 174H86V275H9Z M94 174H211V275H94Z" fill="#263d3c"/>
          <path d="M15 264L79 190V264Z M115 254Q142 221 203 237V264H115Z" fill="#71938d"/>
          <text x="110" y="292" text-anchor="middle" font-size="14" font-weight="600" fill="#213c37">{{page}}</text>
        </svg>
      </div>
      <figcaption>示例分镜　·　{{comic.mode==='strip'?'从上到下':comic.rtl?'从右到左':'从左到右'}}{{comic.mode==='auto'?'　·　智能模式按画面选择单页或纵向连续':''}}</figcaption>
    </figure>
  </div>
  <p v-else-if="!error">正在读取默认排版…</p>
</template>

<style scoped>
.reading-defaults{display:grid;gap:20px}
.sample-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.06fr);gap:clamp(22px,3vw,42px);align-items:start}
.sample-layout .pref-row{align-items:start;padding-bottom:18px}
.text-settings>.pref-row button{flex:none}
.reading-fields{border:0;padding:0;margin:0;min-width:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px 26px}
.reading-defaults .reading-fields.text-options{display:block}
.reading-defaults .text-options :is(.font-option,label){
  display:grid;grid-template-columns:minmax(7em,1fr) minmax(136px,1.4fr);align-items:center;min-width:0;
  border-top:1px solid var(--ui-line);gap:12px;padding:10px 0;min-height:53px;font-size:var(--desk-size)
}
.reading-fields:not(.text-options) .font-option{display:grid;gap:8px;min-width:0}
.reading-fields :deep(.app-select-trigger){width:100%;justify-content:space-between}
.text-options :is(.font-option,label)>span{display:flex;justify-content:space-between;gap:5px;flex-wrap:wrap}
.reading-fields output{color:var(--ui-accent);font-variant-numeric:tabular-nums;font-size:13px}
.reading-fields input[type=range]{min-width:0;width:100%;accent-color:var(--ui-accent);cursor:pointer;padding:0;background:none;border:none;height:22px}
.reading-defaults .text-options .tick{display:flex;justify-content:space-between;gap:8px}
.preview-block{min-width:0;position:sticky;top:8px}
.preview-block>header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px}
.preview-block h3{font-size:var(--desk-size);font-weight:550}
.sample-mat{
  padding:clamp(16px,2.2vw,26px);background:color-mix(in srgb,var(--ui-ink) 4%,var(--ui-page));
  border-radius:5px;max-height:clamp(320px,56vh,510px);overflow:auto;scrollbar-gutter:stable
}
.reader-sample{
  margin:auto;max-width:none;padding:6% 0 4%;border-radius:3px;box-shadow:0 2px 16px #332b2212;
  overflow-wrap:anywhere;min-height:360px;outline:1px solid #8d877719
}
.reader-sample>header,.reader-sample>footer{font:400 17px/1.6 var(--font-ui);letter-spacing:.06em;text-indent:0;opacity:.8}
.reader-sample>header{padding-bottom:1.1em;border-bottom:1px solid color-mix(in srgb,currentColor 18%,transparent);margin:0 7% 1.8em}
.reader-sample p{margin:0 8%;color:inherit;line-height:inherit;letter-spacing:inherit;font:inherit;text-indent:inherit}
.reader-sample p+p{margin-top:var(--paragraph-space)}
.reader-sample>footer{text-align:right;padding:2.2em 8% .6em}
.preview-note{margin:8px 0 0;text-align:right;color:var(--ui-muted);font-size:12px;font-variant-numeric:tabular-nums}
.reading-defaults>h2{border-top:1px solid var(--ui-line);padding-top:18px}
.reading-defaults{container-type:inline-size}
.reading-fields output{white-space:nowrap}
.comic-proof{margin:0}
.comic-proof figcaption{text-align:center;font-size:13px;color:var(--ui-muted);margin-top:8px}
.comic-pages{display:flex;gap:4px;background:var(--chosen);padding:16px;height:clamp(210px,40vh,380px);overflow:auto;overscroll-behavior:contain}
.comic-pages>svg{flex:none;max-width:none;height:100%;width:auto;box-shadow:0 2px 5px #10252022}
.comic-pages>svg:first-child{margin-inline-start:auto}
.comic-pages>svg:last-child{margin-inline-end:auto}
.comic-pages[data-mode=strip]{flex-direction:column;align-items:center}
.comic-pages[data-mode=strip]>svg{margin-inline:0}
.comic-pages[data-fit=width]>svg{width:100%;height:auto}
.comic-pages[data-mode=spread][data-fit=width]>svg{width:calc(50% - 2px)}
.comic-pages[data-fit=actual]>svg{width:220px;height:300px}
.comic-pages[data-fit=contain]>svg{max-width:100%}
.comic-pages[data-mode=spread][data-fit=contain]>svg{max-width:calc(50% - 2px)}
@container (max-width:720px){
  .sample-layout{grid-template-columns:1fr;gap:15px}
  .preview-block{position:static}
  .reading-fields{gap:16px}
  .sample-mat{padding:15px}
}
@container (max-width:31em){
  .reading-fields{grid-template-columns:minmax(0,1fr)}
}
</style>
