<script setup lang="ts">
import {nextTick,ref,watch} from 'vue'
import {cycleDialogFocus} from '../shelf_layout'
import AppSelect from './AppSelect.vue'
import {ArrowUpRight,BookOpen,Image as Picture,ShieldCheck,History,RotateCw} from 'lucide-vue-next'
import {api} from '../api'
import {privacyChoices,quietReading,privacy,updatePrivacy,shield,toggleShield,type Family,type Privacy} from '../privacy'
import {center,groups,familyName,setDefault,resolveScope,type CenterEntry} from '../source_center'
import {flushPreferences,preferenceWarning} from '../preferences_sync'
import {friendlyError} from '../online'
import {clearPlatforms} from '../platforms'
import {disableHistory,history} from '../discovery'

const props=defineProps<{generation:string;privacyOnly?:boolean}>()
const emit=defineEmits<{sources:[entry:CenterEntry];status:[state:string];busy:[value:boolean]}>()
const families:Family[]=['novel','comic']
const checking=ref({novel:false,comic:false})
const state=ref<Record<Family,'loading'|'ready'|'failed'>>({novel:'loading',comic:'loading'})
const clearDialog=ref<HTMLDialogElement>()
const restrictedOnly=ref(false)
const error=ref(''),saving=ref(false),confirmAdult=ref<HTMLDialogElement>()
const checked=(e:Event)=>(e.target as HTMLInputElement).checked
const covers=[
  {value:'hide',label:'隐藏'},{value:'blur',label:'模糊'},{value:'show',label:'正常显示'}
] as const
function scopeOptions(family:Family){
  const id=center.value.defaults[family]
  const options:{label:string;value:string;description?:string;disabled?:boolean}[]=[{value:'',label:'全部已启用来源'}]
  if(id&&!groups.value.some(g=>g.id===id))options.unshift({value:id,label:'组合已移除 · 请选择范围',disabled:true})
  for(const g of groups.value)options.push({value:g.id,label:g.name,description:privacy.value.localOnly?'仅本地阅读期间暂停':eligible(g.id,family)+' 个可查'})
  return options
}
function eligible(id:string,family:Family){
  return resolveScope(family,{mode:'groups',keys:[id]},'search').sources.length
}
function scopeText(family:Family){
  const id=center.value.defaults[family]
  if(id&&!groups.value.some(group=>group.id===id))return '原组合已移除，请重新选择。'
  if(privacy.value.localOnly)return '保留选择，暂停联网搜索'
  const {sources,official}=resolveScope(family,{mode:'default',keys:[]},'search')
  return [sources.length?sources.length+' 个可直查':'',official.length?official.length+' 个官网入口':''].filter(Boolean).join('，')||'暂无可查来源'
}
watch(preferenceWarning,(message,old)=>{
  if(old&&!message&&error.value){error.value='';emit('status','已保存')}
})
async function run(action:()=>Promise<void>){
  if(saving.value)return
  const active=document.activeElement
  const trigger=active instanceof HTMLElement?active.closest('.app-select')?.querySelector<HTMLButtonElement>('[role=combobox]')||active:null
  error.value=''
  saving.value=true
  emit('busy',true);emit('status','正在保存')
  try{await action();emit('status','已保存')}
  catch(e){error.value=friendlyError(e);emit('status',preferenceWarning.value?'尚未同步':'保存未确认')}
  finally{
    saving.value=false
    emit('busy',false)
    await nextTick()
    if(trigger?.isConnected&&document.activeElement===document.body)trigger.focus({preventScroll:true})
  }
}
function change(patch:Partial<Privacy>){
  void run(async()=>{
    if(patch.localOnly||patch.showAdult===false)await clearPlatforms()
    if(patch.saveHistory===false||patch.history===false)await disableHistory(patch.history===false)
    else await updatePrivacy(patch)
  })
}
function toggleRecord(event:Event,key:'history'|'saveHistory'){
  const input=event.target as HTMLInputElement
  const enabled=input.checked
  input.checked=privacy.value[key]
  if(!enabled&&history.value.some(row=>key==='saveHistory'||row.restricted)){
    restrictedOnly.value=key==='history'
    clearDialog.value?.showModal()
    return
  }
  change({[key]:enabled})
}
function confirmClear(){
  clearDialog.value?.close()
  change(restrictedOnly.value?{history:false}:{saveHistory:false})
}
function toggleRestricted(event:Event){
  const input=event.target as HTMLInputElement
  if(privacy.value.showAdult)change({showAdult:false})
  else{
    input.checked=false
    confirmAdult.value?.showModal()
  }
}
function confirm(){
  confirmAdult.value?.close()
  change({showAdult:true})
}
function choose(family:Family,id:string){
  void run(async()=>{setDefault(family,id);await flushPreferences()})
}
let controller:AbortController
async function readSchedule(family:Family,restoreFocus=false){
  const signal=controller.signal
  const row=restoreFocus?document.activeElement?.closest('label'):null
  state.value[family]='loading'
  try{
    const data=await api(family==='novel'?'/online-books':'/comics/activity',undefined,signal)
    if(signal.aborted)return
    if(typeof data.scheduled!=='boolean')throw Error()
    checking.value[family]=data.scheduled
    state.value[family]='ready'
  }catch{
    if(!signal.aborted)state.value[family]='failed'
  }
  await nextTick()
  if(row?.isConnected&&document.activeElement===document.body)row.querySelector<HTMLElement>(':enabled')?.focus({preventScroll:true})
}
function schedule(family:Family,event:Event){
  const input=event.target as HTMLInputElement
  const enabled=input.checked
  input.checked=checking.value[family]
  void run(async()=>{
    const generation=props.generation
    try{
      if(family==='novel')await api('/online-books/updates/schedule',{generation,enabled})
      else await api('/comics/activity',{generation,scheduled:enabled})
      checking.value[family]=enabled
    }catch(e){
      // 响应丢失时，服务器可能已接受变更。回读真实状态再允许下一次操作。
      await readSchedule(family)
      throw e
    }
  })
}
watch(()=>[props.generation,props.privacyOnly],(_,__,cleanup)=>{
  if(props.privacyOnly)return
  controller=new AbortController()
  const current=controller
  cleanup(()=>current.abort())
  for(const family of families)void readSchedule(family)
},{immediate:true})
</script>

<template>
  <div class="content-prefs">
    <div v-if="error" role="alert" class="pref-error">{{error}}</div>
    <template v-if="!privacyOnly">
      <header class="network-heading">
        <h2>联网方式</h2>
        <div>
          <button :disabled="saving" data-pref="manage-groups" @click="emit('sources',{section:'groups'})">{{groups.length?'管理我的组合':'创建第一个组合'}}<ArrowUpRight aria-hidden="true"/></button>
          <button :disabled="saving" class="primary" @click="emit('sources',{})">来源中心<ArrowUpRight aria-hidden="true"/></button>
        </div>
      </header>
      <div class="pref-row mode-setting">
        <div>
          <h3>仅本地阅读</h3>
          <p>{{privacy.localOnly?'已暂停来源请求、订阅检查、自动追更和手机传书。已下载的内容仍可读。':'开启后会关闭官网标签，停止后续来源请求、订阅检查、自动追更和手机传书。'}}助手按单独配置运行。</p>
        </div>
        <input type="checkbox" role="switch" aria-label="仅本地阅读" :disabled="saving" :checked="privacy.localOnly" @change="change({localOnly:checked($event)})">
      </div>
      <section class="source-matrix" aria-label="搜索与追更">
        <h2>搜索与追更</h2>
        <div class="matrix-head" aria-hidden="true"><span>作品</span><span>默认搜索范围</span><span>自动追更</span></div>
        <div v-for="family in families" :key="family" class="family-row">
          <h3><component :is="family==='novel'?BookOpen:Picture" aria-hidden="true"/>{{familyName[family]}}</h3>
          <div class="scope-field">
            <span class="scope-caption">默认搜索范围</span>
            <AppSelect :label="familyName[family]+'来源组合'" :data-pref="'scope-'+family" :options="scopeOptions(family)"
              :model-value="center.defaults[family]" :disabled="saving" @update:model-value="id=>choose(family,id)"/>
            <small>{{scopeText(family)}}</small>
          </div>
          <label class="pref-row schedule">
            <span>
              每 6 小时检查{{familyName[family]}}追更
              <small role="status">{{state[family]==='failed'?'未能读取追更计划':state[family]==='loading'?'正在读取…':privacy.localOnly?'仅本地阅读期间暂停':checking[family]?'已开启':'未开启'}}</small>
            </span>
            <button v-if="state[family]==='failed'" :data-pref="'schedule-'+family" :aria-label="'重试读取'+familyName[family]+'追更'" :disabled="saving" @click="readSchedule(family,true)"><RotateCw aria-hidden="true"/>重试</button>
            <input v-else type="checkbox" role="switch" :aria-label="'每 6 小时检查'+familyName[family]+'追更'" :data-pref="'schedule-'+family"
              :disabled="state[family]!=='ready'||saving||privacy.localOnly" :checked="checking[family]" @change="schedule(family,$event)">
          </label>
        </div>
        <p>默认只查已启用且符合分级的来源。临时选择不影响这里的设置。</p>
        <p>自动追更只在光猫运行时检查。停用来源后，逐书追更和阅读进度仍会保留。</p>
      </section>
    </template>
    <div v-else class="privacy-desk">
      <section class="privacy-fields">
        <h2>阅读与搜索记录</h2>
        <div class="pref-row">
          <div><h3>本次无痕阅读</h3><p>新打开的小说和漫画不更新最近阅读、进度、时长、跳转历史或已读状态。发现页也不记录搜索。</p></div>
          <input type="checkbox" role="switch" aria-label="本次无痕阅读" :disabled="saving" v-model="quietReading" @change="emit('status','仅本次有效')">
        </div>
        <div class="pref-row">
          <div><h3>保存发现搜索历史</h3><p>仅保存在这份书库。关闭会清空已存的搜索历史。私密搜索始终不记录。</p></div>
          <input type="checkbox" role="switch" aria-label="保存发现搜索历史" :disabled="saving" :checked="privacy.saveHistory" @change="toggleRecord($event,'saveHistory')">
        </div>
        <h2>内容分级与隐私</h2>
        <div class="pref-row">
          <div><h3>显示成人向来源</h3><p>显示后仍需在来源中心逐一启用。未标注分级的作品保留原状态。</p></div>
          <input type="checkbox" role="switch" aria-label="显示成人向来源" :checked="privacy.showAdult" :disabled="saving"
            @change="toggleRestricted" @keydown.enter.prevent="toggleRestricted">
        </div>
        <fieldset v-if="privacy.showAdult" :disabled="saving">
          <legend>成人向内容的显示范围</legend>
          <div class="privacy-options">
            <label class="tick" v-for="[k,title] in privacyChoices" :key="k">
              <input type="checkbox" :data-pref="'visibility-'+k" :checked="privacy[k]" :disabled="(k==='recent'&&!privacy.home)||(k==='history'&&!privacy.saveHistory)"
                @change="k==='history'?toggleRecord($event,k):change({[k]:checked($event)})">{{title}}
            </label>
            <div class="scope-field cover-limit"><span>相关封面</span>
              <AppSelect label="相关封面" data-pref="restricted-covers" :model-value="privacy.covers" :options="covers"
                :disabled="saving" @update:model-value="v=>change({covers:v})"/>
            </div>
          </div>
          <small v-if="!privacy.home">启用「首页推荐」后，可选择是否显示在最近阅读。</small>
          <small v-if="!privacy.saveHistory">启用「保存发现搜索历史」后，才可保留相关搜索记录。</small>
          <small>仅按站点或读者明确标注的分级筛选。关闭「保留相关搜索记录」会清空这部分历史。</small>
        </fieldset>
        <div class="pref-row">
          <div><h3>临时隐藏私密内容</h3><p>按 <kbd>Ctrl + Shift + H</kbd> 隐藏，再按一次恢复。阅读、写作、备份、助手设置和弹窗会遮住整个窗口。</p></div>
          <button data-pref="shield" :aria-pressed="shield" @click="toggleShield"><ShieldCheck aria-hidden="true"/>{{shield?'解除隐藏':'立即隐藏'}}</button>
        </div>
      </section>
      <aside class="privacy-note">
        <h3><ShieldCheck aria-hidden="true"/>哪些记录会保留</h3>
        <dl>
          <dt>仅本次有效</dt>
          <dd>{{quietReading?'本次已开启无痕阅读。重启或切换书库后恢复正常记录。':'无痕阅读会在重启或切换书库后自动关闭。'}}</dd>
          <dt>始终保留</dt>
          <dd>主动保存的书签、笔记、设置和下载都会保留。联网阅读可能留下设备缓存和站点访问记录。</dd>
          <dt>临时隐藏</dt>
          <dd>只改变显示。原文件和备份不会加密，窗口预览由 Windows 管理。</dd>
        </dl>
        <div class="privacy-sample" :class="{concealed:shield}" aria-hidden="true">
          <div class="line-books"><i/><i/><i/><i/><i/></div>
          <div class="line-books"><i/><i/><i/><i/><i/></div>
          <ShieldCheck v-if="shield"/>
        </div>
        <small>{{shield?'私密内容已隐藏':'书架示意 · 未开启临时隐藏'}}</small>
      </aside>
    </div>
  </div>
  <dialog class="ui" ref="clearDialog" aria-labelledby="delete-history-prompt" aria-describedby="delete-history-body" @keydown.tab="cycleDialogFocus">
    <section class="sheet clear-sheet">
      <header class="sheet-top"><h2 id="delete-history-prompt"><History aria-hidden="true"/>{{restrictedOnly?'关闭并清空相关搜索记录？':'关闭并清空搜索历史？'}}</h2></header>
      <p class="sheet-body" id="delete-history-body">{{restrictedOnly?'仅清空发现页已标记为成人向的搜索记录，其他搜索历史会保留。':'此书库中发现页的小说和漫画搜索记录都会清空。'}}清空后无法撤销。阅读进度和笔记不受影响。</p>
      <footer class="sheet-actions"><button autofocus @click="clearDialog?.close()">取消</button><button class="primary" @click="confirmClear">关闭并清空</button></footer>
    </section>
  </dialog>
  <dialog class="ui" ref="confirmAdult" aria-label="确认内容偏好" @keydown.tab="cycleDialogFocus">
    <section class="sheet">
      <header class="sheet-top"><h2>显示受年龄限制的来源</h2></header>
      <p class="sheet-body">仅供符合所在地法律和原站年龄要求的成年用户选择。此操作只显示来源，不会开启站点、跳过验证或改变其他页面的显示范围。</p>
      <footer class="sheet-actions"><button autofocus @click="confirmAdult?.close()">保持隐藏</button><button class="primary" @click="confirm">我已成年，允许显示</button></footer>
    </section>
  </dialog>
</template>

<style scoped>
.content-prefs{container-type:inline-size;display:grid;grid-template-columns:minmax(0,1fr);gap:var(--pref-space)}
.content-prefs .pref-row:not(.schedule){display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center}
.content-prefs .pref-error{position:sticky;top:0;z-index:2;padding-block:8px;background:var(--ui-page)}
.content-prefs small,.privacy-note dd{display:block;color:var(--ui-muted);font:400 var(--desk-small)/1.7 var(--font-ui);text-wrap:pretty}
.content-prefs .pref-row p{max-width:48em;text-wrap:pretty}
.content-prefs kbd{font:500 var(--desk-small)/1.5 var(--font-ui);background:var(--ui-control);border:1px solid var(--ui-line);
  border-radius:4px;white-space:nowrap;padding:1px 6px;color:var(--ui-ink)}
.network-heading,.network-heading>div,.family-row h3,.privacy-note h3,.clear-sheet h2{display:flex;align-items:center;gap:10px}
.network-heading{justify-content:space-between;flex-wrap:wrap}
.network-heading>div{flex-wrap:wrap}
.content-prefs .mode-setting{border-bottom:1px solid var(--ui-line);padding:0 0 var(--pref-space)}
.source-matrix{min-width:0}
.source-matrix h2{margin-bottom:var(--pref-space)}
.family-row,.matrix-head{
  --columns:minmax(6em,.5fr) minmax(12em,1.45fr) minmax(17em,1fr);
  display:grid;grid-template-columns:var(--columns);align-items:center;gap:8px clamp(18px,4cqi,52px);border-bottom:1px solid var(--ui-line)
}
.matrix-head{padding:0 0 10px;color:var(--ui-muted);font-size:var(--desk-small)}
.family-row{padding:var(--pref-space) 0}
.family-row:last-of-type{margin-bottom:16px}
.family-row h3{font:600 calc(16px * var(--font-scale))/1.5 var(--font-ui)}
.family-row h3 svg,.privacy-note h3 svg,.clear-sheet svg{color:var(--ui-accent);height:20px;width:20px;flex:none}
.family-row .schedule{align-self:stretch;cursor:pointer;row-gap:4px}
.family-row .schedule:has(:disabled){cursor:default}
.schedule small{margin-top:5px}
.scope-field{display:grid;gap:6px;min-width:0}
.content-prefs .scope-field :deep(.app-select){width:100%;color:var(--ui-ink)}
.scope-caption{display:none}
.privacy-desk{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(16em,1fr);gap:clamp(24px,5cqi,62px);align-items:start}
.privacy-fields .pref-row{border-bottom:1px solid var(--ui-line);padding-block:var(--pref-space)}
.privacy-fields h2:not(:first-child){margin-top:calc(var(--pref-space) * 1.3)}
.privacy-fields h2{margin-bottom:-4px}
.privacy-note{
  background:color-mix(in srgb,var(--ui-accent) 5%,var(--ui-page));border:1px solid var(--ui-line);border-radius:8px;padding:var(--pref-space);
  position:sticky;top:8px;min-width:0
}
.privacy-note h3{font:600 calc(16px * var(--font-scale))/1.5 var(--font-ui);padding:0 0 14px;border-bottom:1px solid var(--ui-line)}
.privacy-note dl{margin:0}
.privacy-note dt{margin:16px 0 4px;font-weight:600}
.privacy-note dd{margin:0}
.privacy-sample{margin:24px auto 8px;position:relative;width:126px;color:var(--ui-accent);border:1px solid;border-top-width:3px;border-bottom-width:3px}
.line-books{display:flex;gap:3px;height:37px;padding:4px 10px 0;align-items:flex-end;border-bottom:1px solid}
.line-books i{height:22px;width:10px;border:1px solid;border-bottom:none;background:var(--ui-page)}
.line-books i:nth-child(even){width:12px;height:28px;background:color-mix(in srgb,currentColor 12%,var(--ui-page))}
.line-books i:nth-child(3){width:14px;height:25px;border-top:4px double}
.line-books:first-child i:last-child{transform-origin:center bottom;transform:rotate(14deg)}
.line-books:nth-child(2){transform:scaleX(-1)}
.concealed .line-books:nth-child(2) i{visibility:hidden}
.privacy-sample svg{position:absolute;width:21px;height:21px;left:calc(50% - 10px);bottom:7px}
.privacy-note small{text-align:center}
.privacy-options{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(13em,100%),1fr));gap:8px 18px}
.content-prefs .privacy-options label.tick{display:flex;flex-direction:row;align-items:center;gap:9px;min-height:36px;cursor:pointer}
.privacy-options .cover-limit{grid-column:1/-1;grid-template-columns:1fr minmax(9em,40%);align-items:center;border-top:1px solid var(--ui-line);padding-top:12px;margin-block:4px}
.privacy-options label.tick input{margin:0;flex:none;width:16px;height:16px}
.content-prefs .privacy-options .tick:has(:disabled){cursor:default;color:var(--ui-muted)}
.privacy-fields fieldset{border:1px solid var(--ui-line);min-width:0;margin:18px 0 0;padding:16px;display:grid;gap:8px}
.privacy-fields legend{padding:0 8px}
dialog.ui:has(.clear-sheet){width:min(460px,calc(100vw - 40px))}
.clear-sheet button[autofocus]:focus{outline:2px solid var(--ui-focus);outline-offset:2px}
@container(max-width:52em){
  .privacy-desk{grid-template-columns:minmax(0,1fr);gap:18px}
  .privacy-note{position:static}
  .privacy-note dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:10px 20px;margin-top:14px}
  .privacy-note dt{margin:0}
  .privacy-note .privacy-sample,.privacy-note small{display:none}
}
@container(max-width:44em){
  .matrix-head{display:none}
  .family-row{grid-template-columns:minmax(0,1fr);gap:12px}
  .family-row:first-of-type{padding-top:0}
  .family-row .scope-field{grid-template-columns:auto minmax(0,1fr);align-items:center;gap:4px 16px}
  .family-row .scope-field small{grid-column:2}
  .scope-caption{display:block}
  .schedule small{margin-top:2px}
}
@media(max-height:730px){.privacy-note{position:static}}
</style>
