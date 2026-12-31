<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Check, ChevronRight, Sun, Undo2, X } from 'lucide-vue-next'
import type { ReaderSettings } from '../book_types'
import type { ReaderTheme } from '../reader_themes'
import AppSelect from './AppSelect.vue'

const props=defineProps<{
  temporarySize:boolean
  settings:ReaderSettings
  scope:'global'|'book'
  busy:boolean
  canRestore:boolean
  hasBookStyle:boolean
  themes:readonly {id:ReaderTheme; label:string; paper:string; ink:string}[]
  palette:{paper:string; ink:string}
  colorNotice:string
  capacity?:number
}>()
const emit=defineEmits<{
  enlarge:[]
  close:[]
  scope:[scope:'book'|'global']
  adjust:[change:Partial<ReaderSettings>]
  theme:[id:ReaderTheme]
  follow:[]
  restore:[]
  reset:[]
}>()

const primaryThemes:ReaderTheme[]=['paper','day','green','dark']
const common=computed(()=>primaryThemes.map(id=>props.themes.find(item=>item.id===id)!))
const more=computed(()=>props.themes.filter(item=>!primaryThemes.includes(item.id)))
const extraTheme=computed(()=>props.settings.paperColor||props.settings.inkColor?'自选颜色':
  more.value.find(item=>item.id===props.settings.theme)?.label)
const colorsOpen=ref(false)
const confirmFollow=ref(false)
const paperChoices=[['白色','#ffffff'],['浅灰','#eeefed'],['夜色','#232624'],['暖黄','#ebd9bb'],['浅绿','#c6e6cf']]
const inkChoices=[['墨黑','#191919'],['灰白','#f1f2ed'],['褐色','#55412f'],['深绿','#254335'],['藏青','#233954']]
const alignment=[{value:'default',label:'书籍默认'},{value:'left',label:'左对齐'},{value:'justify',label:'两端对齐'}] as const
function themeSelected(id:ReaderTheme){
  return props.settings.theme===id&&!props.settings.paperColor&&!props.settings.inkColor
}
function rangeValue(event:Event){return (event.target as HTMLInputElement).valueAsNumber}
function changeScope(scope:'book'|'global'){
  confirmFollow.value=false
  emit('scope',scope)
}

const formats=[
 {name:'小说',values:{fontSize:24,lineHeight:1.8,width:880,fontWeight:500,paragraphSpacing:.2,indent:true}},
 {name:'精读',values:{fontSize:20,lineHeight:1.7,width:700,fontWeight:500,paragraphSpacing:.4,indent:true}},
 {name:'大字',values:{fontSize:30,lineHeight:1.7,width:880,fontWeight:600,paragraphSpacing:.3,indent:true}},
] as const
const lineHeights=[1.5,1.6,1.7,1.8,1.9,2.2]
const spacings=[{id:'compact',label:'紧凑'},{id:'standard',label:'标准'},{id:'wide',label:'宽松'}] as const
const weights=[{id:400,label:'常规'},{id:500,label:'中等'},{id:600,label:'半粗'},{id:700,label:'粗体'}] as const
const panel=ref<HTMLElement>(),body=ref<HTMLElement>()
const basics=ref<HTMLElement>(),extras=ref<HTMLElement>(),colors=ref<HTMLElement>()
const follow=ref<HTMLButtonElement>(),confirmation=ref<HTMLElement>()
const scrolled=ref(false)

// 只移动选项区，阅读正文的滚动位置由阅读器维护。
function reveal(target?:HTMLElement) {
  const host=body.value
  if(!host||!target)return
  const rect=target.getBoundingClientRect(),view=host.getBoundingClientRect()
  host.scrollTop+=Math.max(0,Math.min(rect.top-view.top-8,rect.bottom-view.bottom+8))
}
function showDisclosure(event:Event){
  const element=event.target
  if(element instanceof HTMLDetailsElement&&element.open)reveal(element)
}
// 用常用项之间的空隙容纳首屏末行，放不下的完整行留在下一屏。只在面板重排时量取，不拦截滚动。
function fitOptionRows(host:HTMLElement){
  const main=basics.value
  if(!main)return
  main.style.removeProperty('row-gap')
  const edge=host.getBoundingClientRect().bottom-host.scrollTop
  const style=getComputedStyle(main)
  const gaps=style.gridTemplateRows.split(' ').length-1
  if(gaps<1)return
  const gap=parseFloat(style.rowGap)
  for(const row of Array.from(host.querySelectorAll<HTMLElement>('.reader-compose,.reader-font-choice > .app-select,.reader-width-choice,.reader-mode-option,.reader-option-more > details:not([open]),.reader-option-more > .book-check'))){
    const rect=row.getBoundingClientRect()
    if(!rect.height||rect.top>=edge||rect.bottom<=edge-3)continue
    const compact=gap-(rect.bottom-edge+5)/gaps
    main.style.rowGap=(compact>=8?compact:gap+(edge-rect.top+1)/gaps)+'px'
    break
  }
}
// 从侧栏切到底栏时保持刚才操作的字段可见，避免重新布局后只剩预览样张。
watch(body,(host,_,cleanup)=>{
  if(!host)return
  let width=0,height=0
  const observer=new ResizeObserver(()=>{
    if(width===host.clientWidth&&height===host.clientHeight)return
    width=host.clientWidth;height=host.clientHeight
    fitOptionRows(host)
    const active=document.activeElement
    if(!(active instanceof HTMLElement)||!host.contains(active))return
    const rect=active.getBoundingClientRect(),view=host.getBoundingClientRect()
    if(rect.top<view.top||rect.bottom>view.bottom)host.scrollTop+=rect.top-view.top-8
  })
  observer.observe(host)
  cleanup(()=>observer.disconnect())
})
async function toggleColors(event:MouseEvent){
  const keyboard=event.detail===0
  colorsOpen.value=!colorsOpen.value
  await nextTick()
  if(colorsOpen.value){
    reveal(colors.value)
    if(keyboard)colors.value?.querySelector('button')?.focus({preventScroll:true})
  }else if(body.value)body.value.scrollTop=0
}
async function toggleFollow(){
  confirmFollow.value=!confirmFollow.value
  await nextTick()
  reveal(confirmation.value)
  confirmation.value?.querySelector('button')?.focus({preventScroll:true})
}
function cancelFollow(){
  confirmFollow.value=false
  follow.value?.focus({preventScroll:true})
}
function readScroll(){
  const host=body.value
  if(host)scrolled.value=host.scrollTop>host.clientHeight/2
}
function jumpSettings(){
  const host=body.value,target=scrolled.value?basics.value:extras.value
  if(!host||!target)return
  if(scrolled.value)colorsOpen.value=false
  const control=target.querySelector<HTMLElement>(scrolled.value?'.reader-option-scope [aria-pressed=true]':'input[type=range]')
  host.scrollTop=scrolled.value?0:target.offsetTop-8
  control?.focus({preventScroll:true})
}

// 切换作用范围时内容区会暂时 inert。键盘焦点如已移走，不再抢回。
let pendingFocus:HTMLElement|undefined
watch(()=>props.busy,async busy=>{
  if(busy){
    const active=document.activeElement
    pendingFocus=active instanceof HTMLElement&&panel.value?.contains(active)?active:undefined
    return
  }
  const target=pendingFocus
  pendingFocus=undefined
  await nextTick()
  if(!target||!panel.value||document.activeElement!==document.body)return
  if(target.isConnected&&!target.matches(':disabled'))target.focus({preventScroll:true})
  else panel.value.querySelector<HTMLElement>('.reader-option-close')?.focus({preventScroll:true})
})
</script>

<template>
  <div ref="panel" class="reader-option-panel">
    <header>
      <div class="reader-caption">
        <strong>阅读排版</strong>
        <small class="reader-save-state" role="status">
          {{busy?'正在读取排版…':scope==='book'?'仅本书 · 自动保存':'全部书籍 · 自动保存'}}
          <span v-if="!busy&&scope==='global'&&hasBookStyle">收起后，本书仍用专属排版。</span>
        </small>
      </div>
      <button class="reader-option-close" aria-label="收起排版" title="收起排版（Esc）" @click="emit('close')"><X/></button>
    </header>
    <small v-if="colorNotice" class="book-settings-help reader-contrast" role="status">{{colorNotice}}</small>
    <div ref="body" class="book-settings-content" :aria-busy="busy" :inert="busy" @scroll="readScroll">
      <div ref="basics" class="reader-basics">
        <section class="reader-option-scope">
          <span class="reader-scope-label">范围</span>
          <div class="books-segments" role="group" aria-label="应用范围">
            <button :class="{active:scope==='global'}" :aria-pressed="scope==='global'" @click="changeScope('global')">全部书籍</button>
            <button :class="{active:scope==='book'}" :aria-pressed="scope==='book'" @click="changeScope('book')">仅本书</button>
          </div>
        </section>
        <section class="reader-compose">
          <div class="book-setting-label"><label>排版预设</label>
            <button @click="emit('enlarge')" :aria-pressed="temporarySize" title="仅在本次打开时有效" aria-keyshortcuts="F9">{{temporarySize?'恢复字号':'临时放大'}} · F9</button>
          </div>
          <div class="books-segments" role="group" aria-label="排版预设">
            <button v-for="f in formats" :key="f.name" :aria-pressed="Object.entries(f.values).every(([k,v])=>settings[k as keyof ReaderSettings]===v)" @click="emit('adjust',{...f.values,style:'custom'})">{{f.name}}</button>
          </div>
        </section>
        <section class="reader-themes">
          <span class="reader-theme-summary">主题<span v-if="extraTheme"> · {{extraTheme}}</span></span>
          <div class="reader-preset-grid reader-quick-themes" role="group" aria-label="常用主题">
            <button v-for="theme in common" :key="theme.id" :style="{'--swatch-paper':theme.paper,'--swatch-ink':theme.ink}"
              :aria-pressed="themeSelected(theme.id)" @click="emit('theme',theme.id)">
              <span class="reader-theme-swatch" aria-hidden="true">
                <Check v-if="themeSelected(theme.id)"/>
              </span>
              <span>{{theme.label}}</span>
            </button>
          </div>
          <button class="reader-color-toggle" aria-label="更多主题与颜色" :aria-expanded="colorsOpen"
            :title="colorsOpen?'收起主题与颜色':'更多主题与颜色'" @click="toggleColors">
            {{colorsOpen?'收起':'更多'}}<ChevronRight aria-hidden="true"/>
          </button>
        </section>
        <div v-if="colorsOpen" ref="colors" class="reader-more-colors">
          <div class="reader-preset-grid" role="group" aria-label="更多主题">
            <button v-for="theme in more" :key="theme.id" :style="{'--swatch-paper':theme.paper,'--swatch-ink':theme.ink}"
              :aria-pressed="themeSelected(theme.id)" @click="emit('theme',theme.id)">
              <Check v-if="themeSelected(theme.id)" aria-hidden="true"/>{{theme.label}}
            </button>
          </div>
          <section>
            <div class="book-setting-label"><label>背景颜色</label><button v-if="settings.paperColor" @click="emit('adjust',{paperColor:''})">恢复底色</button></div>
            <div class="reader-color-row" role="group" aria-label="背景颜色">
              <button v-for="[name,color] in paperChoices" :key="color" class="reader-color-dot" :style="{backgroundColor:color}"
                :aria-label="'背景颜色：'+name" :aria-pressed="palette.paper===color" :title="name" @click="emit('adjust',{paperColor:color})"></button>
              <label class="reader-color-picker" title="自选背景颜色">＋<input type="color" aria-label="自选背景颜色" :value="palette.paper" @change="emit('adjust',{paperColor:($event.target as HTMLInputElement).value})"></label>
            </div>
          </section>
          <section>
            <div class="book-setting-label"><label>文字颜色</label><button v-if="settings.inkColor" @click="emit('adjust',{inkColor:''})">恢复墨色</button></div>
            <div class="reader-color-row" role="group" aria-label="文字颜色">
              <button v-for="[name,color] in inkChoices" :key="color" class="reader-color-dot" :style="{backgroundColor:color}"
                :aria-label="'文字颜色：'+name" :aria-pressed="palette.ink===color" :title="name" @click="emit('adjust',{inkColor:color})"></button>
              <label class="reader-color-picker" title="自选文字颜色">＋<input type="color" aria-label="自选文字颜色" :value="palette.ink" @change="emit('adjust',{inkColor:($event.target as HTMLInputElement).value})"></label>
            </div>
          </section>
        </div>
        <div class="reader-inline-option reader-size-option">
          <span>字号</span>
          <div class="book-stepper" role="group" aria-label="阅读字号">
            <button aria-label="减小字号" :disabled="settings.fontSize<=13" @click="emit('adjust',{fontSize:Math.max(13,settings.fontSize-1)})">A−</button>
            <span aria-live="polite">{{settings.fontSize}} px</span>
            <button aria-label="增大字号" :disabled="settings.fontSize>=60" @click="emit('adjust',{fontSize:Math.min(60,settings.fontSize+1)})">A＋</button>
          </div>
        </div>
        <div class="reader-inline-option reader-leading-option">
          <span>行距 <small v-if="!lineHeights.includes(settings.lineHeight)">{{settings.lineHeight}}</small></span>
          <div class="book-choice" role="group" aria-label="行间距">
            <button v-for="n in lineHeights" :key="n" :class="{active:settings.lineHeight===n}" :aria-pressed="settings.lineHeight===n"
              @click="emit('adjust',{lineHeight:n})">{{n}}</button>
          </div>
        </div>
        <label class="reader-inline-option reader-light-option" for="reader-brightness">
          <span>亮度</span>
          <span class="reader-option-range"><Sun aria-hidden="true"/>
            <input id="reader-brightness" aria-label="阅读亮度" :aria-valuetext="settings.brightness+'%'" :value="settings.brightness" type="range" min="30" max="100" step="1"
              @input="emit('adjust',{brightness:rangeValue($event)})">
            <output for="reader-brightness">{{settings.brightness}}%</output>
          </span>
        </label>
        <section class="reader-font-choice"><slot name="font"/></section>
      </div>
      <div ref="extras" class="reader-extras">
        <section class="reader-width-choice">
          <div class="book-setting-label">
            <label for="reader-width">版芯宽度</label>
            <span>上限 {{settings.width}} px<template v-if="capacity"> · 当前约 {{capacity}} 字/行</template></span>
          </div>
          <input id="reader-width" :aria-valuetext="settings.width+' 像素'+(capacity?'，每行约 '+capacity+' 字':'')" :value="settings.width" type="range" min="480" max="960" step="20" @input="emit('adjust',{width:rangeValue($event)})">
        </section>
        <div class="reader-inline-option reader-mode-option">
          <span>翻页</span>
          <div class="books-segments" role="group" aria-label="阅读翻页方式">
            <button :class="{active:settings.mode==='scroll'}" :aria-pressed="settings.mode==='scroll'" @click="emit('adjust',{mode:'scroll'})">滚动阅读</button>
            <button :class="{active:settings.mode==='page'}" :aria-pressed="settings.mode==='page'" @click="emit('adjust',{mode:'page'})">分页翻页</button>
          </div>
        </div>
        <div class="reader-option-more" @toggle.capture="showDisclosure">
          <details>
            <summary>高级排版<ChevronRight aria-hidden="true"/></summary>
            <div class="reader-option-fields reader-typography">
              <div>
                <span>排版来源</span>
                <div class="books-segments" role="group" aria-label="排版来源">
                  <button :class="{active:settings.style==='original'}" :aria-pressed="settings.style==='original'" @click="emit('adjust',{style:'original'})">尊重原书</button>
                  <button :class="{active:settings.style==='custom'}" :aria-pressed="settings.style==='custom'" @click="emit('adjust',{style:'custom'})">使用我的排版</button>
                </div>
              </div>
              <div>
                <span>字重 <small>效果取决于字体支持</small></span>
                <div class="books-segments" role="group" aria-label="正文字重">
                  <button v-for="weight in weights" :key="weight.id" :style="{fontWeight:weight.id}"
                    :class="{active:settings.fontWeight===weight.id}" :aria-pressed="settings.fontWeight===weight.id"
                    @click="emit('adjust',{fontWeight:weight.id})">{{weight.label}}</button>
                </div>
              </div>
              <div>
                <div class="book-setting-label"><label for="reader-paragraph">段间距</label><span>{{settings.paragraphSpacing}} 行</span></div>
                <input id="reader-paragraph" :aria-valuetext="settings.paragraphSpacing+' 行'" :value="settings.paragraphSpacing" type="range" min="0" max="2" step="0.1" @input="emit('adjust',{paragraphSpacing:rangeValue($event)})">
              </div>
              <div>
                <div class="book-setting-label"><label for="reader-letter">字距</label><span>{{settings.letterSpacing}} px</span></div>
                <input id="reader-letter" :aria-valuetext="settings.letterSpacing+' 像素'" :value="settings.letterSpacing" type="range" min="0" max="10" step="1" @input="emit('adjust',{letterSpacing:rangeValue($event)})">
              </div>
              <div>
                <span>左右留白</span>
                <div class="books-segments" role="group" aria-label="页边留白">
                  <button v-for="choice in spacings" :key="choice.id"
                    :class="{active:settings.margin===choice.id}" :aria-pressed="settings.margin===choice.id" @click="emit('adjust',{margin:choice.id})">{{choice.label}}</button>
                </div>
              </div>
              <div>
                <span>上下留白</span>
                <div class="books-segments" role="group" aria-label="上下留白">
                  <button v-for="choice in spacings" :key="choice.id" :class="{active:settings.verticalMargin===choice.id}"
                    :aria-pressed="settings.verticalMargin===choice.id" @click="emit('adjust',{verticalMargin:choice.id})">{{choice.label}}</button>
                </div>
              </div>
              <div class="reader-inline-option"><span>对齐</span><AppSelect :model-value="settings.align" label="文字对齐" :options="alignment" @update:model-value="emit('adjust',{align:$event})"/></div>
              <label class="book-check"><span>首行缩进 <small>段落开头空出 2 个字符</small></span><input :checked="settings.indent" type="checkbox" @change="emit('adjust',{indent:!settings.indent})"></label>
              <slot name="sample"/>
            </div>
          </details>
          <details><summary>我的排版方案<ChevronRight aria-hidden="true"/></summary><div class="reader-option-fields"><slot name="layouts"/></div></details>
          <details><summary>通用显示偏好<ChevronRight aria-hidden="true"/></summary><div class="reader-option-fields"><slot name="display"/></div></details>
          <label class="book-check"><span>书页阴影</span><input type="checkbox" :checked="settings.paperShadow" @change="emit('adjust',{paperShadow:!settings.paperShadow})"></label>
          <button v-if="scope==='book'&&hasBookStyle" ref="follow" class="reader-follow" :aria-expanded="confirmFollow" @click="toggleFollow">跟随全局</button>
          <div v-if="scope==='book'&&hasBookStyle&&confirmFollow" ref="confirmation" class="reader-follow-confirm">
            <span>清除本书的专属排版，改用全部书籍的设置？</span>
            <button @click="cancelFollow">取消</button>
            <button @click="cancelFollow();emit('follow')">确认跟随</button>
          </div>
        </div>
      </div>
    </div>
    <footer class="reader-reset-actions">
      <button :disabled="busy||!canRestore" aria-label="恢复本次调整"
        :title="scope==='book'?'恢复本次打开面板前的单书排版':'恢复本次打开面板前的全局排版'" @click="emit('restore')"><Undo2 aria-hidden="true"/>撤销调整</button>
      <button :disabled="busy" :title="scope==='book'?'仅将本书恢复为默认排版':'将全部书籍的全局偏好恢复为默认排版'" @click="emit('reset')">恢复默认</button>
      <button class="reader-more-jump" :disabled="busy" @click="jumpSettings">
        {{scrolled?'常用排版':'更多排版'}}<ChevronRight :class="{up:scrolled}" aria-hidden="true"/>
      </button>
    </footer>
  </div>
</template>
