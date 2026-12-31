<script setup lang="ts">
import {computed,ref,useId} from 'vue'
import {ChevronDown,RotateCcw,Trash2,X} from 'lucide-vue-next'
import {useShelfPopup} from '../shelf_layout'

const props=defineProps<{
  count:number;total:number;busy:boolean;trash:boolean;organizing:boolean
  online?:number;comic?:boolean;inGroup?:boolean
}>()
const emit=defineEmits<{
  all:[];category:[];group:[];status:[];cover:[];remove:[];restore:[];close:[]
}>()
const unavailable=computed(()=>props.busy||!props.count)
const end=computed(()=>props.organizing?'退出整理':'取消选择')
const id=useId(),panel=ref<HTMLElement>(),trigger=ref<HTMLButtonElement>()
const position=useShelfPopup()
function choose(event:MouseEvent){
  if(!(event.target as Element).closest('button:enabled'))return
  panel.value?.hidePopover()
  trigger.value?.focus({preventScroll:true})
}
</script>

<template>
  <div class="shelf-batch" :class="comic?'cm-batch':'books-batch-toolbar'" role="group"
    :aria-label="comic?'批量整理漫画':'批量整理书籍'">
    <strong aria-live="polite">已选 {{count}} {{comic?'部':'本'}}</strong>
    <button :disabled="busy||!total" @click="emit('all')">{{total&&count===total?'取消全选':online?'全选本地 '+total+' 本':'全选结果'}}</button>
    <span v-if="online" class="shelf-mixed-hint" :title="'网络 '+online+' 本单独管理'">网络 {{online}} 本单独管理</span>
    <button v-if="trash" class="primary" :disabled="unavailable" @click="emit('restore')"><RotateCcw/>恢复所选</button>
    <template v-else>
      <button :disabled="unavailable" @click="emit('category')">移动到分类</button>
      <template v-if="inGroup">
        <button ref="trigger" :disabled="unavailable" :popovertarget="id">分组操作<ChevronDown/></button>
        <div ref="panel" :id="id" popover="auto" class="batch-groups" @toggle="position" @click.capture="choose">
          <button :disabled="unavailable" @click="emit('group')">加入分组</button>
          <slot name="group"/>
        </div>
      </template>
      <button v-else :disabled="unavailable" @click="emit('group')">{{comic?'移至分组':'加入分组'}}</button>
      <button :disabled="unavailable" @click="emit('status')">阅读状态</button>
      <slot name="title"/>
      <button :disabled="unavailable" @click="emit('cover')">封面工坊</button>
      <slot name="favorite"/>
      <button class="batch-remove" aria-label="移入回收站" title="移入回收站" :disabled="unavailable" @click="emit('remove')">
        <Trash2/><span>移入回收站</span>
      </button>
    </template>
    <button class="batch-end" :aria-label="end" :title="end" :disabled="busy" @click="emit('close')"><X/></button>
  </div>
</template>
