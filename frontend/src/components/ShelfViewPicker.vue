<script setup lang="ts">
import {computed} from 'vue'
import {LayoutGrid, GalleryHorizontal, List, Table2} from 'lucide-vue-next'
import {columnOptions,type ShelfView} from '../shelf_layout'
import AppSelect from './AppSelect.vue'

const props=defineProps<{columns:number;comic?:boolean}>()
const view=defineModel<ShelfView>('view',{required:true})
const density=defineModel<string>('density',{required:true})
const modes=[
  {value:'grid',label:'宫格',icon:LayoutGrid},
  {value:'cover',label:'纯封面',icon:GalleryHorizontal},
  {value:'rows',label:'列表',icon:List},
  {value:'table',label:'表格',icon:Table2}
] as const
const options=computed(()=>modes.filter(m=>!props.comic||m.value!=='table'))
const limited=computed(()=>props.columns>0&&Number(density.value)>props.columns)
const autoBooks=computed(()=>!props.comic&&density.value==='standard'&&props.columns>0)
const widthHint=computed(()=>!props.columns?'选择每行数量，窄窗口会自动减列':limited.value
  ?'当前窗口可放 '+props.columns+' 列，拉宽后恢复 '+density.value+' 列'
  :(autoBooks.value?'自动适应窗口，':'')+'每行显示 '+props.columns+' '+(props.comic?'部漫画':'本书'))
</script>

<template>
  <div class="shelf-view-picker">
    <div v-if="view==='grid'||view==='cover'" class="shelf-cols" :title="widthHint">
      <AppSelect v-model="density" :options="columnOptions" :label="comic?'漫画列数':'书架列数'"
        :trigger-label="limited||autoBooks?columns+' 列':undefined" :menu-hint="widthHint"/>
    </div>
    <div class="shelf-modes" role="group" :aria-label="comic?'漫画视图':'书架视图'">
      <button v-for="m in options" :key="m.value" type="button"
        :title="m.label" :aria-label="'切换'+m.label" :aria-pressed="view===m.value" @click="view=m.value">
        <component :is="m.icon" aria-hidden="true"/><span>{{m.label}}</span>
      </button>
    </div>
  </div>
</template>
