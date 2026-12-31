<script setup lang="ts">
import {nextTick,onMounted,ref} from 'vue'
import AppSelect from './AppSelect.vue'
import {ArrowUpRight,ShieldCheck} from 'lucide-vue-next'
import {api} from '../api'
import {privacyChoices,quietReading,privacy,updatePrivacy,shield,toggleShield,type Family,type Privacy} from '../privacy'
import {center,groups,familyName,setDefault,resolveScope,type CenterEntry} from '../source_center'
import {flushPreferences} from '../preferences_sync'
import {friendlyError} from '../online'
import {clearPlatforms} from '../platforms'
import {clearHistory} from '../discovery'

const props=defineProps<{generation:string;privacyOnly?:boolean}>()
const emit=defineEmits<{sources:[entry:CenterEntry];status:[state:string];busy:[value:boolean]}>()
const families:Family[]=['novel','comic']
const checking=ref({novel:false,comic:false}),scheduleLoaded=ref(false)
const error=ref(''),saving=ref(false),confirmAdult=ref<HTMLDialogElement>()
const checked=(e:Event)=>(e.target as HTMLInputElement).checked
const covers=[
  {value:'hide',label:'隐藏'},{value:'blur',label:'模糊'},{value:'show',label:'正常显示'}
] as const
function scopeOptions(family:Family){
  const id=center.value.defaults[family]
  const options:{label:string;value:string;disabled?:boolean}[]=[{value:'',label:'全部已启用来源'}]
  if(id&&!groups.value.some(g=>g.id===id))options.unshift({value:id,label:'组合已移除 · 请选择范围',disabled:true})
  for(const g of groups.value)options.push({value:g.id,label:g.name+' · '+eligible(g.id,family)+' 个可查'})
  return options
}
function eligible(id:string,family:Family){
  return resolveScope(family,{mode:'groups',keys:[id]},'search').sources.length
}
async function run(action:()=>Promise<void>){
  if(saving.value)return
  const active=document.activeElement
  const trigger=active instanceof HTMLElement?active.closest('.app-select')?.querySelector<HTMLButtonElement>('[role=combobox]')||active:null
  error.value=''
  saving.value=true
  emit('busy',true);emit('status','正在保存')
  try{await action();emit('status','已保存')}
  catch(e){error.value=friendlyError(e);emit('status','尚未同步')}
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
    if(patch.saveHistory===false)clearHistory()
    else if(patch.history===false)clearHistory(true)
    await updatePrivacy(patch)
  })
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
function schedule(family:Family,enabled:boolean){
  void run(async()=>{
    const generation=props.generation
    if(family==='novel')await api('/online-books/updates/schedule',{generation,enabled})
    else await api('/comics/activity',{generation,scheduled:enabled})
    checking.value[family]=enabled
  })
}
onMounted(async()=>{
  try{
    const [novel,comic]=await Promise.all([api('/online-books'),api('/comics/activity')])
    checking.value={novel:novel.scheduled,comic:comic.scheduled}
    scheduleLoaded.value=true
  }catch(e){error.value=friendlyError(e)}
})
</script>

<template>
  <div class="content-prefs">
    <template v-if="!privacyOnly">
    <header class="pref-row">
      <div><h2>默认搜索范围</h2><p>每次只查组合中已启用且符合分级的来源。临时选择优先，不会改动这里。</p></div>
      <button class="primary" @click="emit('sources',{})">来源中心<ArrowUpRight aria-hidden="true"/></button>
    </header>
    <div class="pref-twins">
      <div class="scope-field" v-for="family in families" :key="family">
        <span>{{familyName[family]}}来源组合</span>
        <AppSelect :label="familyName[family]+'来源组合'" :data-pref="'scope-'+family" :options="scopeOptions(family)"
          :model-value="center.defaults[family]" :disabled="saving" @update:model-value="id=>choose(family,id)"/>
      </div>
    </div>
    <button class="link" data-pref="manage-groups" @click="emit('sources',{section:'groups'})">{{groups.length?'管理我的组合':'创建第一个组合'}}<ArrowUpRight aria-hidden="true"/></button>
    <h2>联网与更新</h2>
    <div class="pref-row">
      <div><h3>仅本地阅读</h3><p>关闭官网标签，停止后续来源请求和订阅检查。已下载的内容仍可读。助手按单独配置运行。</p></div>
      <input type="checkbox" role="switch" aria-label="仅本地阅读" :disabled="saving" :checked="privacy.localOnly" @change="change({localOnly:checked($event)})">
    </div>
    <label v-for="family in families" :key="family" class="pref-row">
      <span>每 6 小时检查{{familyName[family]}}追更</span>
      <input type="checkbox" role="switch" :data-pref="'schedule-'+family" :disabled="!scheduleLoaded||saving||privacy.localOnly" :checked="checking[family]" @change="schedule(family,checked($event))">
    </label>
    <p class="note">光猫运行时才会检查。来源停用后暂停更新，保留逐书追更和阅读进度。</p>
    </template>
    <template v-else>
    <h2>阅读记录</h2>
    <div class="pref-row">
      <div><h3>本次无痕阅读</h3><p>本次运行中新打开的小说和漫画不更新最近阅读、进度、时长、跳转历史或已读状态。发现搜索不留新记录。重启或切换书库后关闭。</p>
        <p>主动保存的书签、笔记、设置和下载仍会保留。联网阅读可能产生设备缓存和站点访问记录。</p></div>
      <input type="checkbox" role="switch" aria-label="本次无痕阅读" v-model="quietReading">
    </div>
    <h2>内容分级与隐私</h2>
    <div class="pref-row">
      <div><h3>显示成人向来源</h3><p>默认隐藏。允许显示后，仍需在来源中心逐一启用。未标注分级的作品保留原状态。</p></div>
      <input type="checkbox" role="switch" aria-label="显示成人向来源" :checked="privacy.showAdult" :disabled="saving"
        @change="toggleRestricted" @keydown.enter.prevent="toggleRestricted">
    </div>
    <fieldset v-if="privacy.showAdult" :disabled="saving">
      <legend>成人向内容的显示范围</legend>
      <div class="pref-twins">
        <label class="tick" v-for="[k,title] in privacyChoices" :key="k">
          <input type="checkbox" :data-pref="'visibility-'+k" :checked="privacy[k]" :disabled="(k==='recent'&&!privacy.home)||(k==='history'&&!privacy.saveHistory)" @change="change({[k]:checked($event)})">{{title}}
        </label>
        <div class="scope-field"><span>相关封面</span>
          <AppSelect label="相关封面" data-pref="restricted-covers" :model-value="privacy.covers" :options="covers"
            :disabled="saving" @update:model-value="v=>change({covers:v})"/>
        </div>
      </div>
      <p>来源可能混合不同分级。只有站点或读者明确标注的条目才能按作品分级筛选。</p>
    </fieldset>
    <div class="pref-row">
      <div><h3>保存发现搜索历史</h3><p>仅保存在这份书库。关闭会清空历史，私密搜索始终不记入。</p></div>
      <input type="checkbox" role="switch" aria-label="保存发现搜索历史" :disabled="saving" :checked="privacy.saveHistory" @change="change({saveHistory:checked($event)})">
    </div>
    <div class="pref-row">
      <div><h3>临时隐藏私密内容</h3><p>也可按 Ctrl + Shift + H。阅读、写作和弹窗会遮住整个页面，再按可恢复。仅控制应用内展示，原文件与备份未加密，系统窗口预览由 Windows 管理。</p></div>
      <button data-pref="shield" @click="toggleShield"><ShieldCheck/>{{shield?'解除隐藏':'立即隐藏'}}</button>
    </div>
    </template>
    <div v-if="error" role="alert" class="pref-error">{{error}}</div>
  </div>
  <dialog class="ui" ref="confirmAdult" aria-label="确认内容偏好">
    <section class="sheet">
      <header class="sheet-top"><h2>显示受年龄限制的来源</h2></header>
      <p class="sheet-body">仅供符合所在地法律和原站年龄要求的成年用户选择。此操作只显示来源，不会开启站点、跳过验证或改变其他页面的显示范围。</p>
      <footer class="sheet-actions"><button autofocus @click="confirmAdult?.close()">保持隐藏</button><button class="primary" @click="confirm">我已成年，允许显示</button></footer>
    </section>
  </dialog>
</template>

<style scoped>
.content-prefs{display:grid;gap:16px;max-width:860px}
.content-prefs .pref-row:not(:first-child){border-bottom:1px solid var(--ui-line);padding-bottom:16px}
.content-prefs label.pref-row{cursor:pointer;min-height:42px;font-size:var(--desk-size);align-items:center;flex-direction:row}
.content-prefs>.note{margin:0}
.content-prefs .pref-row h3{font-size:calc(15px * var(--font-scale))}
.content-prefs>:is(header,div,label).pref-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center}
.content-prefs .scope-field{display:grid;gap:6px;min-width:0}
.content-prefs .scope-field :deep(.app-select){width:100%;color:var(--ui-ink)}
.content-prefs>h2{margin-top:10px;padding-top:10px}
.content-prefs>.link{justify-self:start;margin:-4px 0 0 -6px}
.content-prefs .pref-twins label.tick{display:flex;align-items:center;gap:9px}
.content-prefs .pref-twins label.tick input{margin:0;flex:none;width:16px;height:16px}
.content-prefs fieldset{border:1px solid var(--ui-line);min-width:0;margin:0;padding:20px;display:grid;gap:14px}
.content-prefs legend{padding:0 8px}
</style>
