<script setup lang="ts">
import {computed,nextTick,ref} from 'vue'
import {ChevronRight,Folder,Layers,ListTree,Pencil,Plus,X} from 'lucide-vue-next'
import {api} from '../api'
import type {Category} from '../material_types'
import type {BookGroup} from '../book_types'
import {normalize} from '../book_shelf'
import AppSelect from './AppSelect.vue'
import ShelfFolders from './ShelfFolders.vue'
const props=defineProps<{generation:string;categories:Category[];groups:BookGroup[];selectedCategory:string;selectedGroup:string;counts:Map<string,number>;ungrouped:number;ancestors:(id:string|null)=>Category[];path:(id:string|null)=>string;disabled:boolean}>()
const emit=defineEmits<{category:[id:string];group:[id:string];manage:[group:BookGroup|null];changed:[deleted?:string];error:[message:string]}>()
const query=ref(''),folded=ref<string[]>([]),dialog=ref(false),editing=ref<Category|null>(null),name=ref(''),parent=ref(''),confirm=ref(false),error=ref(''),busy=ref(false),input=ref<HTMLInputElement>()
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
  editing.value=c;name.value=c?.name||'';parent.value=c?.parent_id||under;error.value='';confirm.value=false;dialog.value=true
  void nextTick(()=>input.value?.focus())
}
const validParent=(id:string,target:string)=>!props.ancestors(target).some(c=>c.id===id)
const parents=computed(()=>[{value:'',label:'顶级分类'},...props.categories.filter(c=>!editing.value||validParent(editing.value.id,c.id)).map(c=>({value:c.id,label:props.path(c.id)}))])
async function change(path:string,data:object,deleted?:string){
  if(busy.value||props.disabled)return
  busy.value=true;error.value=''
  try{
    await api('/books/'+path,{generation:props.generation,...data})
    dialog.value=false;expand(parent.value);emit('changed',deleted)
  }catch(e){
    const message=e instanceof Error?e.message:'保存失败，请重试。'
    if(dialog.value)error.value=message
    else emit('error',message)
  }finally{busy.value=false}
}
function save(){
  const id=editing.value?.id
  if(id&&confirm.value)return change('categories/'+id+'/delete',{},id)
  if(name.value.trim())return change('categories'+(id?'/'+id+'/update':''),{name:name.value.trim(),parent_id:parent.value||null})
}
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
function shift(kind:string,id:string,offset:number){
  const pid=props.categories.find(c=>c.id===id)?.parent_id
  const list=kind==='group'?props.groups:props.categories.filter(c=>c.parent_id===pid)
  const target=list[list.findIndex(c=>c.id===id)+offset]
  if(target)return reorder(kind,id,target.id,offset<0?'before':'after')
}
function start(event:DragEvent,kind:string,id:string){
  if(props.disabled||!event.dataTransfer){event.preventDefault();return}
  event.dataTransfer.setData('application/x-inkdesk-'+kind,id)
  event.dataTransfer.effectAllowed='move'
}
defineExpose({expand,reorder,shift,dialog,busy,validParent})
</script>
<template>
  <ShelfFolders v-model="query">
    <template #categoriesActions>
      <button v-if="!query.trim()&&categories.some(c=>c.parent_id)" aria-label="展开或收起全部分类" title="展开或收起全部分类" @click="folded=folded.length?[]:categories.map(c=>c.id)"><ListTree/></button>
      <button aria-label="新建分类" title="新建分类" @click="open()"><Plus/></button>
    </template>
    <template #categories>
      <div v-for="{c,level,branch} in nodes" :key="c.id" class="shelf-node" :data-drop="'cat:'+c.id"
        :style="{'--indent':Math.min(4,level)*13+'px'}" draggable="true" @dragstart="start($event,'category',c.id)">
        <button v-if="branch" class="shelf-fold" :aria-expanded="!folded.includes(c.id)" :aria-label="'展开或收起 '+c.name" @click="toggle(c.id)"><ChevronRight/></button>
        <button class="books-category" :aria-pressed="selectedCategory===c.id" :title="path(c.id)" @click="emit('category',c.id)">
          <Folder v-if="!branch"/><span>{{c.name}}</span><small>{{counts.get(c.id)||0}}</small>
        </button>
        <button class="books-group-edit" :aria-label="'管理分类 '+c.name" title="管理分类" @click="open(c)"><Pencil/></button>
      </div>
      <button v-if="match('未分类')" class="books-category" data-drop="cat:unclassified" :aria-pressed="selectedCategory==='unclassified'" @click="emit('category','unclassified')">
        <Folder/><span>未分类</span><small>{{counts.get('unclassified')||0}}</small>
      </button>
    </template>
    <template #groupsActions>
      <button aria-label="新建书籍分组" title="新建分组" @click="emit('manage',null)"><Plus/></button>
    </template>
    <template #groups>
      <div v-for="g in groups.filter(g=>match(g.name))" :key="g.id" class="shelf-node" :data-drop="'group:'+g.id" draggable="true" @dragstart="start($event,'group',g.id)">
        <button class="books-category" :aria-pressed="selectedGroup===g.id" :title="g.name" @click="emit('group',g.id)"><Layers/><span>{{g.name}}</span><small>{{g.count}}</small></button>
        <button class="books-group-edit" :aria-label="'管理分组 '+g.name" title="管理分组" @click="emit('manage',g)"><Pencil/></button>
      </div>
      <button v-if="match('未分组')" class="books-category" data-drop="group:ungrouped" :aria-pressed="selectedGroup==='ungrouped'" @click="emit('group','ungrouped')">
        <Layers/><span>未分组</span><small>{{ungrouped}}</small>
      </button>
      <p v-if="!groups.length&&!query" class="books-groups-hint">一本书可加入多个分组。</p>
    </template>
  </ShelfFolders>
  <Teleport v-if="dialog" to=".shelf-space">
  <div class="books-modal-backdrop" @click.self="!busy&&(dialog=false)" @keydown.esc.stop="!busy&&(dialog=false)">
    <section class="books-modal books-category-dialog" role="dialog" aria-modal="true" aria-labelledby="books-category-heading">
      <header><div><h2 id="books-category-heading">{{editing?'管理分类':'新建分类'}}</h2><p>{{confirm?'仅能删除没有书籍与子分类的空分类。':'分类可分层管理，每本书有一个主分类。'}}</p></div><button aria-label="关闭" :disabled="busy" @click="dialog=false"><X/></button></header>
      <form @submit.prevent="save">
        <template v-if="!confirm">
          <label>分类名称<input ref="input" v-model="name" maxlength="100" :disabled="busy"></label>
          <label>上级分类<AppSelect v-model="parent" label="上级分类" :options="parents" searchable/></label>
          <div v-if="editing" class="shelf-options"><button type="button" @click="open(null,editing.id)">新建子分类</button><button v-for="n in [-1,1]" :key="n" type="button" @click="shift('category',editing.id,n)">{{n<0?'上移':'下移'}}</button></div>
        </template>
        <strong v-else>确认删除“{{editing?.name}}”？</strong>
        <p v-if="error" class="books-error" role="alert">{{error}}</p>
        <footer><button v-if="editing&&!confirm" type="button" :disabled="busy" @click="confirm=true">删除分类</button><span class="books-grow"></span><button type="button" :disabled="busy" @click="dialog=false">取消</button><button class="primary" :disabled="busy||!name.trim()">{{confirm?'确认删除':editing?'保存分类':'创建分类'}}</button></footer>
      </form>
    </section>
  </div>
  </Teleport>
</template>
