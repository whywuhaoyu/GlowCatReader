<script setup lang="ts">
import {computed,ref} from 'vue'
import {ChevronRight,Folder,Layers,ListTree,Pencil,Plus} from 'lucide-vue-next'
import {api} from '../api'
import type {Category} from '../material_types'
import type {BookGroup} from '../book_types'
import {normalize} from '../book_shelf'
import AppSelect from './AppSelect.vue'
import ShelfFolders from './ShelfFolders.vue'
import FolderEditor from './FolderEditor.vue'
const props=defineProps<{generation:string;categories:Category[];groups:BookGroup[];selectedCategory:string;selectedGroup:string;counts:Map<string,number>;ungrouped:number;ancestors:(id:string|null)=>Category[];path:(id:string|null)=>string;disabled:boolean}>()
const emit=defineEmits<{category:[id:string];group:[id:string];manage:[group:BookGroup|null];changed:[deleted?:string,created?:string];error:[message:string]}>()
const query=ref(''),folded=ref<string[]>([]),dialog=ref(false),editing=ref<Category|null>(null),name=ref(''),parent=ref(''),error=ref(''),busy=ref(false)
const browser=ref<InstanceType<typeof ShelfFolders>>()
const dirty=computed(()=>editing.value&&(editing.value.name!==name.value.trim()||(editing.value.parent_id||'')!==parent.value))
const match=(s:string)=>normalize(s).includes(normalize(query.value))
const nodes=computed(()=>{
  const children=new Map<string|null,Category[]>()
  for(const c of props.categories){
    if(!children.has(c.parent_id))children.set(c.parent_id,[])
    children.get(c.parent_id)!.push(c)
  }
  const result:{c:Category;level:number;branch:boolean}[]=[]
  function walk(id:string|null,level:number){
    for(const c of children.get(id)||[]){
      if(match(props.path(c.id)))result.push({c,level,branch:children.has(c.id)&&!query.value.trim()})
      if(query.value.trim()||!folded.value.includes(c.id))walk(c.id,level+1)
    }
  }
  walk(null,0)
  return result
})
function expand(id:string){folded.value=folded.value.filter(key=>key!==id)}
function toggle(id:string){if(folded.value.includes(id))expand(id);else folded.value.push(id)}
function open(c:Category|null=null,under=''){
  editing.value=c;name.value=c?.name||'';parent.value=c?.parent_id||under;error.value='';dialog.value=true
}
const validParent=(id:string,target:string)=>!props.ancestors(target).some(c=>c.id===id)
const parents=computed(()=>[{value:'',label:'顶级分类'},...props.categories.filter(c=>!editing.value||validParent(editing.value.id,c.id)).map(c=>({value:c.id,label:props.path(c.id)}))])
async function change(path:string,data:object,deleted?:string){
  if(busy.value||props.disabled)return
  busy.value=true;error.value=''
  try{
    const result=await api<{id?:string}>('/books/'+path,{generation:props.generation,...data})
    if(dialog.value&&!deleted){
      browser.value?.reveal('categories')
      if(parent.value)for(const c of props.ancestors(parent.value))expand(c.id)
    }
    dialog.value=false
    expand(parent.value)
    emit('changed',deleted,path==='categories'?result.id:undefined)
  }catch(e){
    const message=e instanceof Error?e.message:'保存失败，请重试。'
    if(dialog.value)error.value=message
    else emit('error',message)
  }finally{busy.value=false}
}
function save(){
  const id=editing.value?.id
  if(name.value.trim())return change('categories'+(id?'/'+id+'/update':''),{name:name.value.trim(),parent_id:parent.value||null})
}
function removeCategory(){
  const id=editing.value?.id
  if(id)return change('categories/'+id+'/delete',{},id)
}
function revealGroup(){browser.value?.reveal('groups')}
function reorder(kind:string,source:string,target:string,where:string){
  if(source===target)return
  if(kind==='group'){
    const ids=props.groups.map(g=>g.id).filter(id=>id!==source)
    if(!ids.includes(target))return
    ids.splice(ids.indexOf(target)+Number(where==='after'),0,source)
    return change('groups/reorder',{ids})
  }
  const node=props.categories.find(c=>c.id===source),dest=props.categories.find(c=>c.id===target)
  if(!node||(!dest&&target!=='root')||!validParent(source,target))return
  const newParent=where==='inside'?dest?.id||null:dest?.parent_id||null
  if(newParent!==node.parent_id){
    if(where!=='inside')return
    parent.value=newParent||''
    return change('categories/'+source+'/update',{name:node.name,parent_id:newParent})
  }
  if(where==='inside')return
  const ids=props.categories.filter(c=>c.parent_id===newParent&&c.id!==source).map(c=>c.id)
  ids.splice(ids.indexOf(target)+Number(where==='after'),0,source)
  return change('categories/reorder',{ids,parent_id:newParent})
}
function sibling(kind:string,id:string,offset:number){
  const pid=props.categories.find(c=>c.id===id)?.parent_id
  const list=kind==='group'?props.groups:props.categories.filter(c=>c.parent_id===pid)
  const index=list.findIndex(c=>c.id===id)
  return index<0?undefined:list[index+offset]
}
function shift(kind:string,id:string,offset:number){
  const target=sibling(kind,id,offset)
  if(target)return reorder(kind,id,target.id,offset<0?'before':'after')
}
function start(event:DragEvent,kind:string,id:string){
  if(props.disabled||!event.dataTransfer){event.preventDefault();return}
  event.dataTransfer.setData('application/x-inkdesk-'+kind,id)
  event.dataTransfer.effectAllowed='move'
}
defineExpose({open,expand,reorder,sibling,shift,revealGroup,dialog,busy,validParent})
</script>
<template>
  <ShelfFolders ref="browser" v-model="query">
    <template #categoriesActions>
      <button v-if="!query.trim()&&categories.some(c=>c.parent_id)" aria-label="展开或收起全部分类" title="展开或收起全部分类" @click="folded=folded.length?[]:categories.map(c=>c.id)"><ListTree/></button>
      <button :disabled="disabled" aria-label="新建分类" title="新建分类" @click="open()"><Plus/></button>
    </template>
    <template #categories>
      <div v-for="{c,level,branch} in nodes" :key="c.id" class="shelf-node" :class="{child:level>0}" :data-drop="'cat:'+c.id"
        :style="{'--indent':Math.min(4,level)*11+'px'}" draggable="true" @dragstart="start($event,'category',c.id)">
        <button v-if="branch" class="shelf-fold" :aria-expanded="!folded.includes(c.id)" :aria-label="'展开或收起 '+c.name" @click="toggle(c.id)"><ChevronRight/></button>
        <button class="books-category" :aria-pressed="selectedCategory===c.id" :title="path(c.id)" @click="emit('category',c.id)">
          <Folder v-if="!branch&&!level"/><span>{{c.name}}</span><small>{{counts.get(c.id)||0}}</small>
        </button>
        <button class="books-group-edit" :disabled="disabled" :aria-label="'管理分类 '+c.name" title="管理分类" @click="open(c)"><Pencil/></button>
      </div>
      <button v-if="match('未分类')" class="books-category" data-drop="cat:unclassified" :aria-pressed="selectedCategory==='unclassified'" @click="emit('category','unclassified')">
        <Folder/><span>未分类</span><small>{{counts.get('unclassified')||0}}</small>
      </button>
    </template>
    <template #groupsActions>
      <button :disabled="disabled" aria-label="新建书籍分组" title="新建分组" @click="emit('manage',null)"><Plus/></button>
    </template>
    <template #groups>
      <div v-for="g in groups.filter(g=>match(g.name))" :key="g.id" class="shelf-node" :data-drop="'group:'+g.id" draggable="true" @dragstart="start($event,'group',g.id)">
        <button class="books-category" :aria-pressed="selectedGroup===g.id" :title="g.name" @click="emit('group',g.id)"><Layers/><span>{{g.name}}</span><small>{{g.count}}</small></button>
        <button class="books-group-edit" :disabled="disabled" :aria-label="'管理分组 '+g.name" title="管理分组" @click="emit('manage',g)"><Pencil/></button>
      </div>
      <button v-if="match('未分组')" class="books-category" data-drop="group:ungrouped" :aria-pressed="selectedGroup==='ungrouped'" @click="emit('group','ungrouped')">
        <Layers/><span>未分组</span><small>{{ungrouped}}</small>
      </button>
      <p v-if="!groups.length&&!query.trim()" class="books-groups-hint">点「＋」新建分组，再拖入图书。一本书可加入多个分组。</p>
    </template>
  </ShelfFolders>
  <Teleport v-if="dialog" to=".shelf-space">
    <FolderEditor :key="editing?.id||'new'" v-model="name" kind="分类" :original="editing?.name"
      hint="每本书有一个主分类，可以在分类下继续细分。" removal="只能删除没有书籍和子分类的空分类。"
      :busy="busy" :error="error" :save-label="editing?'保存分类':'创建分类'"
      @close="dialog=false" @remove="removeCategory" @save="save">
      <label>上级分类<AppSelect v-model="parent" label="上级分类" :options="parents" :disabled="busy" searchable/></label>
      <div v-if="editing" class="folder-order">
        <button type="button" :disabled="busy||!!dirty" @click="open(null,editing.id)">新建子分类</button>
        <button v-for="n in [-1,1]" :key="n" type="button"
          :disabled="busy||!!dirty||!sibling('category',editing.id,n)" @click="shift('category',editing.id,n)">
          {{n<0?'上移':'下移'}}
        </button>
        <span v-if="dirty">请先保存更改</span>
      </div>
    </FolderEditor>
  </Teleport>
</template>
