<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {X} from 'lucide-vue-next'
import {type Work} from '../discovery_results'
import {type Family,type WorkPolicy,privacy,ratingNames,ratingOptions,setWork,sourceRating} from '../privacy'
import {friendlyError} from '../online'
const props=defineProps<{book:Work;family:Family}>()
const emit=defineEmits<{close:[];saved:[]}>()
const box=ref<HTMLDialogElement>()
const form=ref<WorkPolicy>({...privacy.value.works[props.book.id]})
const rating=computed(()=>sourceRating(props.family+':'+(props.book.source_id||''),props.book.rating))
const error=ref(''),busy=ref(false)
async function save(){
  busy.value=true
  try{
    await setWork(props.book.id,form.value)
    emit('saved')
  }catch(e){error.value=friendlyError(e)}
  finally{busy.value=false}
}
onMounted(()=>box.value?.showModal())
onBeforeUnmount(()=>box.value?.close())
</script>
<template>
  <dialog ref="box" class="ui work-privacy" aria-label="作品隐私" @cancel.prevent="!busy&&emit('close')" @click.self="!busy&&emit('close')">
    <section class="sheet">
      <header class="sheet-top"><h2>作品隐私</h2><button class="compact" :disabled="busy" aria-label="关闭隐私设置" @click="emit('close')"><X/></button></header>
      <div class="sheet-body">
        <h3>{{book.title}}</h3>
        <label v-if="rating==='adult'">分级 <span>成人向 · 保留来源限制</span></label>
        <label v-else>分级
          <select aria-label="单本作品分级" v-model="form.rating">
            <option :value="undefined">随来源 · {{ratingNames[rating]}}</option>
            <option v-for="opt in ratingOptions" :key="opt.value" :value="opt.value">{{opt.label}}</option>
          </select>
        </label>
        <label>只在私密书架显示<input type="checkbox" role="switch" v-model="form.private"></label>
        <label>隐藏封面<input type="checkbox" role="switch" v-model="form.hideCover"></label>
        <label>从最近和首页隐藏<input type="checkbox" role="switch" v-model="form.hideRecent"></label>
        <label>在公开列表隐藏标题和作品<input type="checkbox" role="switch" v-model="form.hideTitle"></label>
        <p v-if="form.rating==='adult'&&!privacy.showAdult">保存后此书将隐藏。在「设置 → 隐私与记录」开启「显示成人向来源」后，可以在私密书架找到它。</p>
        <p v-else>私密作品仅在主动打开私密书架时显示。设置只改变光猫中的可见范围，原始文件、下载和阅读进度保留，备份仍包含这些数据。</p>
        <p v-if="error" role="alert" class="harbor-error">{{error}}</p>
      </div>
      <footer class="sheet-actions">
        <button class="link" :disabled="busy" @click="form={}">恢复默认</button>
        <button :disabled="busy" @click="emit('close')">取消</button><button class="primary" :disabled="busy" @click="save">保存</button>
      </footer>
    </section>
  </dialog>
</template>
<style scoped>
.ui.work-privacy{width:min(480px,94vw)}
.work-privacy .sheet-body{display:block;overflow:auto}
.work-privacy h3{font:600 19px/1.5 var(--ink-serif);overflow-wrap:anywhere}
.work-privacy label{display:flex;align-items:center;justify-content:space-between;min-height:46px;gap:16px;border-bottom:1px solid var(--ui-line)}
.work-privacy label :is(select,span){width:auto;color:var(--ui-muted)}
.work-privacy p{line-height:1.8;margin:16px 0 0;color:var(--ui-muted);font-size:13px}
.work-privacy .sheet-actions .link{margin-right:auto}
</style>
