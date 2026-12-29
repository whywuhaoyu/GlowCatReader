import {computed,nextTick,onBeforeUnmount,ref,watch,type Ref} from 'vue'
import {saveLibraryPreference,preferenceWarning} from './preferences_sync'
import {layoutAnchor,revealItem} from './shelf_layout'
import {quietReading,type Family} from './privacy'

export const rooms=['海岸书房','胡桃木私人藏书馆','白橡木自然书房','海上夜航','东方藏书阁','现代艺术书店','午后旧书店']
export const themeNames=['晨纸与松墨','黑胡桃与铜','白橡与雾蓝','靛海与月光','榆木与黛青','石灰与朱砂','榛木与砖红']
export const roomPalettes=[
 ['#f7f6f1','#e9efea','#1d342e','#53675f','#174d40','#ffffff','#d7e0d9','#9b4936'],
 ['#192d2a','#142623','#f3eee0','#becdc6','#e0c394','#1a2822','#31443d','#f1bc7e'],
 ['#f8f7f3','#eeefea','#25383d','#52666d','#356073','#ffffff','#d4e0e1','#84492b'],
 ['#101e31','#0e192a','#ecf1f5','#b4c6db','#ebcc9d','#1d2833','#243955','#f1bc7d'],
 ['#f2eee4','#e8e3d6','#26332f','#565c52','#304c46','#ffffff','#d5d9cb','#983f31'],
 ['#f5f5f3','#eeeeeb','#202326','#555957','#a9311d','#ffffff','#efe2dc','#ae3921'],
 ['#f3e9d9','#e7d8c1','#3b3028','#665140','#754131','#ffffff','#dfcab4','#873722']
]
export const directions=[
  {name:'海岸人文书房',room:0,style:'A',detail:'海岸版画 · 双排封面'},
  {name:'经典私人藏书馆',room:1,style:'B',detail:'胡桃书柜 · 右侧题录'},
  {name:'现代独立艺术书店',room:5,style:'C',detail:'单本展台 · 编号目录'},
] as const
export const arrangements={auto:'随书房',spine:'实体书脊',front:'正面展架',focus:'焦点陈列',series:'套书陈列',mix:'混合陈列'}
export type Arrangement=keyof typeof arrangements
export type Direction='A'|'B'|'C'
export const woodNames={auto:'随书房',nut:'胡桃木',oak:'白橡木',elm:'榆木',pine:'松木',stone:'浅色石材'}
export const roomDetails=()=>({wood:'auto' as keyof typeof woodNames,edge:'plain' as 'plain'|'brass'|'thin',light:100,warmth:0,lean:100,fronts:-1,plaque:true})
export type Study=ReturnType<typeof roomDetails>&{
  poses:boolean;
  style:Direction;room:number;palette?:number;layout:Arrangement;physical:boolean;spacing:'roomy'|'normal'|'dense'
  decorate:boolean;trace:boolean;remember:boolean;selected:string;sort:string;name:string
}
// 共享的只是陈列和材质。当前书、排序、书架名称、平面视图和手动摆放仍各自保存。
function roomLook({selected,sort,physical,poses,remember,name,...look}:Study){return {...look,palette:look.palette}}
type StudySettings={novel:Study;comic:Study;extend?:boolean;last:Family;shared:ReturnType<typeof roomLook>|null}
export const roomStyles:readonly Direction[]=['A','B','A','A','A','A','A']
export const roomIdeas=['双排封面','书柜与题录','向光双层','月下展台','格架与函套','阶梯展台','木箱与平铺']
export function roomMatch(room:number){
  return {...roomDetails(),style:roomStyles[room],room,palette:undefined,layout:'auto' as const}
}
const key='inkdesk.study.v1'
const defaults=():Study=>({...roomDetails(),poses:false,style:'A',room:0,physical:false,layout:'auto',spacing:'normal',
  decorate:true,trace:true,remember:true,selected:'',sort:'',name:''})
const initial=():StudySettings=>({novel:defaults(),comic:defaults(),last:'novel',shared:roomLook(defaults())})
export const study=ref(initial())
export function studyFor(family:Family):Study{
  const source=study.value[family]
  return study.value.shared?{...source,...study.value.shared}:source
}
export function shareStudy(link:boolean,family:Family){
  const state=study.value
  state.last=family
  state.shared=link?roomLook(state[family]):null
  persist()
}
export const studyImmersive=ref(false)
export const studyIssue=ref('')
function parse(row:Partial<Study>):Study{
  if(!row||typeof row!=='object'||Array.isArray(row))throw Error()
  const result=defaults()
  if(row.style==='B'||row.style==='C')result.style=row.style
  if(typeof row.room==='number'&&Number.isInteger(row.room)&&rooms[row.room])result.room=row.room
  if(typeof row.palette==='number'&&Number.isInteger(row.palette)&&roomPalettes[row.palette])result.palette=row.palette
  if(row.layout&&Object.hasOwn(arrangements,row.layout))result.layout=row.layout
  if(result.style==='C'&&result.layout!=='auto')result.style='A'
  if(row.spacing==='dense'||row.spacing==='roomy')result.spacing=row.spacing
  result.plaque=row.plaque!==false
  result.poses=row.poses===true
  if(row.wood&&Object.hasOwn(woodNames,row.wood))result.wood=row.wood
  if(row.edge==='brass'||row.edge==='thin')result.edge=row.edge
  for(const [k,min,max] of [['light',74,120],['warmth',-1,1],['lean',0,130],['fronts',-1,100]] as const){
    const v=row[k]
    if(typeof v==='number'&&Number.isInteger(v)&&v>=min&&v<=max)result[k]=v
  }
  result.remember=row.remember!==false
  result.physical=result.remember&&row.physical===true
  result.decorate=row.decorate!==false
  result.trace=row.trace!==false
  for(const k of ['selected','sort','name'] as const)if(typeof row[k]==='string')result[k]=row[k].slice(0,k==='name'?24:180)
  return result
}

export function hydrateStudy(fresh:boolean){
  studyIssue.value=''
  study.value=initial()
  studyImmersive.value=false
  try{
    const text=localStorage.getItem(key)
    if(text){
      const data=JSON.parse(text)
      const last:Family=data.last==='comic'?'comic':'novel'
      const shelves={novel:parse(data.novel),comic:parse(data.comic)}
      // 旧版默认只给实体书架上色。沿用最后选中的搭配，两份独立的原始设置不互相覆盖。
      const legacy=!Object.hasOwn(data,'shared')
      const source=shelves[last]
      const shared=legacy?roomLook(source):data.shared===null?null:roomLook(parse(data.shared))
      const extend=legacy?(data.extend===true||source.physical||undefined):typeof data.extend==='boolean'?data.extend:undefined
      study.value={...shelves,last,shared,extend}
    }else{
      // 旧版的场景记录只用来恢复房间，不覆盖原来的视图和列数。
      const previous=localStorage.getItem('inkdesk.shelf.room')
      const room=previous==='walnut'?1:previous==='oak'?2:previous==='tide'?3:0
      for(const family of ['novel','comic'] as const){
        const standard=localStorage.getItem(family==='novel'?'inkdesk.shelf.view':'inkdesk.comics.view')
        study.value[family]={...defaults(),room,style:room===1?'B':'A',physical:fresh&&!standard&&!previous}
      }
      study.value.shared=roomLook(study.value.novel)
      study.value.extend=fresh||!!previous||undefined
      if(fresh)persist()
    }
  }catch{studyIssue.value='书房设置无法读取，已保留原记录，本次调整仅在当前窗口生效。'}
}
function persist(){
  if(studyIssue.value){preferenceWarning.value=studyIssue.value;return}
  try{saveLibraryPreference(key,{...study.value,shared:study.value.shared&&{...study.value.shared},novel:{...study.value.novel},comic:{...study.value.comic}})}
  catch{preferenceWarning.value='书房选择没有保存，请检查本机可用空间。'}
}
export function updateStudy(family:Family,patch:Partial<Study>,choose=false){
  const state=study.value,prior=studyFor(family)
  if(choose){
    state.last=family
    // 第一次选书房默认联动。手动选择过软件主题后，只在明确挑选整窗配色时重新联动。
    if((patch.room!==undefined&&state.extend===undefined)||(patch.room===undefined&&'palette' in patch))state.extend=true
  }else if(Object.keys(patch).every(k=>prior[k as keyof Study]===patch[k as keyof Study]))return
  // 主书展台有自己的固定陈列，切换时同步更新两个选择器和视图菜单。
  if(patch.style==='C')patch={...patch,layout:'auto'}
  else if(prior.style==='C'&&patch.layout&&patch.layout!=='auto'&&!patch.style)patch={...patch,style:'A'}
  const arrange=patch.room!==undefined||patch.layout!==undefined
  const next={...prior,...(arrange?{poses:false}:{}),...patch}
  if(state.shared){
    const {physical,selected,sort,remember,poses,name}=next
    state[family]={...state[family],physical,selected,sort,remember,poses,name}
    if(Object.keys(patch).some(k=>Object.hasOwn(state.shared!,k)||k==='palette'))state.shared=roomLook(next)
    if(arrange)state[family==='novel'?'comic':'novel'].poses=false
  }else state[family]=next
  if(!next.physical)studyImmersive.value=false
  persist()
}
export function extendStudy(value:boolean,family:Family=study.value.last){
  study.value.last=family
  study.value.extend=value
  persist()
}
export function useStudyPalette(tab:Ref<string>,reading:Ref<boolean>){
  const active=computed(()=>{
    if(reading.value||!study.value.extend)return
    return studyFor(tab.value==='shelf'?'novel':tab.value==='comics'?'comic':study.value.last)
  })
  const palette=computed(()=>active.value?.palette??active.value?.room)
  watch([palette,()=>active.value?.style,()=>active.value?.room],([id,style,room])=>{
    const root=document.documentElement
    if(id===undefined){delete root.dataset.study;delete root.dataset.direction;delete root.dataset.room;return}
    root.dataset.study=String(id)
    root.dataset.direction=style
    root.dataset.room=String(room)
  },{immediate:true,flush:'sync'})
  watch([reading,tab],()=>{
    studyImmersive.value=false
    if(!reading.value&&!study.value.shared&&study.value.extend&&(tab.value==='shelf'||tab.value==='comics')){
      const family=tab.value==='shelf'?'novel':'comic'
      if(study.value.last!==family)extendStudy(true,family)
    }
  })
  // 给标签、在线卡片和编辑器提供与实际背景一致的明暗基调。
  return computed(()=>palette.value===undefined?undefined:palette.value===1||palette.value===3?'dark':'light')
}

export const trailFilters=['随机漫游','久未打开','尚未读过','曾经喜欢','相同主题','套书陈列'] as const
export type Trail={filter:typeof trailFilters[number];query:string;selected:string;series:string;seed:number;sort:'reading'|'printed'|'custom';top:number}
export function startTrail(filter:Trail['filter'],top=0):Trail{
  return {filter,query:'',selected:'',series:'',seed:Math.random(),sort:'reading',top}
}

/** 仅保存稳定 ID。搜索和临时筛选中的光标不改动未筛选时的位置。 */
export function useRoomWorkspace(family:Family,available:Ref<boolean>,narrowed:Ref<boolean>,
    items:Ref<readonly {id:string}[]>,gallery:Ref<HTMLElement|undefined>,mount?:(id:string)=>Promise<void>,trail?:Ref<Trail|undefined>){
  const current=computed(()=>study.value[family])
  const physical=computed(()=>available.value&&(current.value.physical||!!trail?.value))
  const selected=ref(current.value.selected),roomPane=ref<{preview:()=>void;focusBook:()=>void}>()
  const studyBar=ref<{focus:()=>void}>()
  const has=(id:string)=>id&&items.value.some(b=>b.id===id)
  function choose(id:string){
    if(!has(id)||!available.value||trail?.value)return
    selected.value=id
    if(!quietReading.value&&!narrowed.value)updateStudy(family,{selected:id})
  }
  async function reveal(id:string){
    if(!id||!has(id)||!gallery.value)return
    await mount?.(id)
    await nextTick()
    if(gallery.value)return revealItem(gallery.value,id,'nearest')
  }
  watch(physical,enabled=>{
    if(!enabled)studyImmersive.value=false
  },{immediate:true,flush:'sync'})
  if(trail)watch([available,trail],async([enabled,now],[,old])=>{
    if(!enabled&&now){trail.value=undefined;return}
    if(!now&&old&&enabled){
      await nextTick()
      if(physical.value)roomPane.value?.focusBook()
      else if(gallery.value){gallery.value.scrollTop=old.top;gallery.value.querySelector<HTMLElement>('[data-book],[data-comic]')?.focus({preventScroll:true})}
    }
  })
  watch(()=>current.value.physical,async enabled=>{
    if(!available.value)return
    if(enabled){
      const node=gallery.value
      const focused=node?.querySelector<HTMLElement>(':focus')?.closest<HTMLElement>('[data-book],[data-comic]')
      const id=focused?.dataset.book||focused?.dataset.comic||(node&&layoutAnchor(node))
      if(id)choose(id)
      await nextTick()
      if(document.activeElement?.matches('.study-toggle'))roomPane.value?.focusBook()
    }else{
      await nextTick()
      const row=await reveal(has(selected.value)?selected.value:items.value[0]?.id||'')
      // 等虚拟列表挂载后再转移焦点。期间若已离开菜单，不抢回用户刚选中的输入框。
      if(!row?.isConnected||!document.activeElement?.matches('.study-toggle'))return
      const target=row.matches('tr')?row:row.querySelector<HTMLElement>('.books-cover,.cm-cover')
      target?.focus({preventScroll:true})
    }
  })
  watch(()=>current.value.selected,id=>{if(id&&has(id)&&!narrowed.value)selected.value=id})
  watch(narrowed,limited=>{
    if(!limited&&current.value.selected)selected.value=current.value.selected
  })
  onBeforeUnmount(()=>{studyImmersive.value=false})
  return {physical,selected,choose,roomPane,studyBar,reveal}
}
