<script setup lang="ts">
import {computed,onMounted,ref,onBeforeUnmount,watch} from 'vue'
import {api} from '../api'
import {defaultReaderSettings,type ReaderSettings} from '../book_types'
import {readerSystemFonts,storedReaderSystemFont,type ReaderSystemFont} from '../reader_fonts'
import {readerThemes} from '../reader_themes'
import {defaults,type Preferences} from '../comic_pages'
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
  comic.value={...defaults,bg:'#181b19',...lastComic}
}
async function load(){
  try{
    error.value=''
    const [text,pics]=await Promise.all([api('/books/settings'),api('/comics/settings')])
    lastBook=text.global_settings||{}
    lastComic=pics.reader||{}
    restore()
    loaded.value=true
  }catch(e){error.value=friendlyError(e)}
}
async function save(type:'book'|'comic'){
  if(!loaded.value||saving.value)return
  emit('busy',true)
  emit('status','正在保存')
  saving.value=true
  error.value=''
  try{
    const generation=props.generation
    if(type==='book'){
      const settings={...book.value}
      await api('/books/settings',{generation,settings})
      lastBook=settings
    }else{
      const reader={...comic.value}
      await api('/comics/settings',{generation,reader})
      lastComic=reader
    }
    emit('status','已保存')
  }catch(e){
    restore()
    error.value='未能保存，已恢复上次设置。'+friendlyError(e)
    emit('status','未保存')
  }finally{saving.value=false;emit('busy',false)}
}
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
  <div v-if="error" class="pref-error" role="alert">{{error}} <button v-if="!loaded" @click="load">重新读取</button></div>
  <div v-if="loaded" class="reading-defaults">
    <div v-if="!comicOnly" class="sample-layout">
      <section class="text-settings">
        <header class="pref-row">
          <div><h2>小说正文</h2><p>对沿用默认排版的图书生效。单书设置会保留。</p></div>
          <button class="link" :disabled="saving" @click="book={...defaultReaderSettings};save('book')">恢复默认排版</button>
        </header>
        <fieldset :disabled="saving" class="reading-fields text-options">
          <label>阅读主题<select v-model="book.theme" @change="changePaper">
            <option v-for="t in readerThemes" :value="t.id" :key="t.id">{{t.label}}</option>
          </select></label>
          <div class="font-option"><span>默认字体</span><AppSelect v-model="book.font" label="默认字体" :options="options" searchable search-placeholder="搜索字体" :disabled="saving" @change="save('book')"/></div>
          <label>翻页方式<select v-model="book.mode" @change="save('book')"><option value="scroll">上下滚动</option><option value="page">逐页翻阅</option></select></label>
          <label><span>字号 <output>{{book.fontSize}} px</output></span><input type="range" aria-label="默认字号" min="13" max="60" v-model.number="book.fontSize" @change="save('book')"></label>
          <label><span>行距 <output>{{book.lineHeight}} 倍</output></span><input type="range" min="1.2" max="2.6" step=".1" aria-label="默认行距" v-model.number="book.lineHeight" @change="save('book')"></label>
          <label><span>段距 <output>{{book.paragraphSpacing}} 行</output></span><input type="range" min="0" max="2" step=".1" aria-label="默认段距" v-model.number="book.paragraphSpacing" @change="save('book')"></label>
          <label class="measure"><span>版心宽度 <output>{{book.width}} px</output></span><input type="range" min="480" max="960" step="20" aria-label="默认版心宽度" v-model.number="book.width" @change="save('book')"></label>
          <label class="tick">首行缩进两字<input type="checkbox" role="switch" v-model="book.indent" @change="save('book')"></label>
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
    <h2 v-if="comicOnly">漫画默认排版</h2>
    <fieldset v-if="comicOnly" :disabled="saving" class="reading-fields">
      <label>阅读方向<select v-model="comic.rtl" @change="save('comic')"><option :value="false">从左到右</option><option :value="true">从右到左</option></select></label>
      <label>画面布局<select v-model="comic.mode" @change="save('comic')">
        <option value="auto">自动适配</option><option value="strip">条漫</option><option value="single">单页</option><option value="spread">双页</option><option value="horizontal">横向连续</option>
      </select></label>
      <label>缩放<select v-model="comic.fit" @change="save('comic')">
        <option value="contain">完整显示</option><option value="width">适应宽度</option><option value="height">适应高度</option><option value="actual">原始尺寸</option>
      </select></label>
    </fieldset>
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
@media(max-width:820px){
  .sample-layout{grid-template-columns:1fr;gap:15px}
  .preview-block{position:static}
  .reading-fields{grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
  .sample-mat{padding:15px}
}
</style>
