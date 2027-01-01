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
export const studyStyles=[{value:'A',label:'底部题录'},{value:'B',label:'右侧题录'},{value:'C',label:'主书展台'}] as const
export const studyEdges=[{value:'plain',label:'原样'},{value:'thin',label:'薄边'},{value:'brass',label:'黄铜细线'}] as const
export const studyLight=[{value:-1,label:'冷调'},{value:0,label:'自然'},{value:1,label:'暖调'}]
export const studyFronts=[-1,0,25,50,75,100].map(value=>({value,label:value===-1?'随书房':value+'%'}))
export const roomDetails=()=>({wood:'auto' as keyof typeof woodNames,edge:'plain' as 'plain'|'brass'|'thin',light:100,warmth:0,lean:100,fronts:-1,plaque:true})
export type Study=ReturnType<typeof roomDetails>&{
  poses:boolean;
  style:Direction;room:number;palette?:number;layout:Arrangement;physical:boolean;spacing:'roomy'|'normal'|'dense'
  decorate:boolean;trace:boolean;remember:boolean;selected:string;sort:string;name:string
}
// 共享的只是陈列和材质。当前书、排序、书架名称、平面视图和手动摆放仍各自保存。
function roomLook({selected,sort,physical,poses,remember,name,...look}:Study){return {...look,palette:look.palette}}
export type StudySettings={novel:Study;comic:Study;extend?:boolean;last:Family;shared:ReturnType<typeof roomLook>|null}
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
export function studyFor(family:Family,state:StudySettings=study.value):Study{
  const source=state[family]
  return state.shared?{...source,...state.shared}:source
}
export function shareStudy(state:StudySettings,link:boolean,family:Family):StudySettings{
  return {...state,last:family,shared:link?roomLook(state[family]):null}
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
function persist(state=study.value){
  if(studyIssue.value){preferenceWarning.value=studyIssue.value;return false}
  try{
    saveLibraryPreference(key,{...state,shared:state.shared&&{...state.shared},novel:{...state.novel},comic:{...state.comic}})
    return true
  }catch{preferenceWarning.value='书房选择没有保存，请检查本机可用空间。';return false}
}
// 组合预览和快捷切换遵循相同的互斥规则。手动姿态、书名和选书始终归各自书架。
export function reviseStudy(state:StudySettings,family:Family,patch:Partial<Study>,choose=false):StudySettings{
  const prior=studyFor(family,state)
  const result={...state}
  if(choose){
    result.last=family
    if((patch.room!==undefined&&state.extend===undefined)||(patch.room===undefined&&'palette' in patch))result.extend=true
  }
  if(patch.style==='C')patch={...patch,layout:'auto'}
  else if(prior.style==='C'&&patch.layout&&patch.layout!=='auto'&&!patch.style)patch={...patch,style:'A'}
  const next={...prior,...patch}
  // 主动换陈列才让出当前书架的手动姿态。换房与另一侧的共享选择不能停用摆放。
  if(patch.poses===undefined&&patch.room===undefined&&(patch.layout!==undefined||patch.style==='C'))next.poses=false
  if(state.shared){
    const {physical,selected,sort,remember,poses,name}=next
    result[family]={...state[family],physical,selected,sort,remember,poses,name}
    result.shared=roomLook(next)
  }else result[family]=next
  return result
}
export function commitStudy(next:StudySettings){
  if(!persist(next))return false
  study.value=next
  return true
}
export function updateStudy(family:Family,patch:Partial<Study>,choose=false){
  const prior=studyFor(family)
  if(!choose&&Object.keys(patch).every(k=>prior[k as keyof Study]===patch[k as keyof Study]))return true
  const next=reviseStudy(study.value,family,patch,choose)
  if(!next[family].physical)studyImmersive.value=false
  // 无法写入时仍保留当前窗口的浏览能力，并沿用偏好同步的错误提示。
  study.value=next
  return persist(next)
}
export function extendStudy(value:boolean,family:Family=study.value.last){
  study.value={...study.value,last:family,extend:value}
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
export function useRoomWorkspace(family:Family,available:Ref<boolean>,selecting:Ref<boolean>,narrowed:Ref<boolean>,
    items:Ref<readonly {id:string}[]>,gallery:Ref<HTMLElement|undefined>,mount?:(id:string)=>Promise<void>,trail?:Ref<Trail|undefined>){
  const current=computed(()=>study.value[family])
  const physical=computed(()=>available.value&&(current.value.physical||!!trail?.value))
  const selected=ref(current.value.selected),roomPane=ref<{preview:()=>void;focusBook:()=>void;batchBar?:HTMLElement}>()
  const organizeButton=ref<HTMLButtonElement>()
  const studyBar=ref<{focus:()=>void;finishBrowse:()=>void;organizeButton?:HTMLButtonElement;folderButton?:HTMLButtonElement;moreTrigger?:HTMLButtonElement;importButton?:HTMLButtonElement}>()
  // 方向键可继续逐册移动。按 Tab 从当前作品进入批量操作，Shift+Tab 回到同一册。
  let returnTo:WeakRef<HTMLElement>|undefined
  function batchTab(e:KeyboardEvent){
    const el=e.target,pane=gallery.value
    if(e.key!=='Tab'||e.altKey||e.metaKey||e.ctrlKey||!pane||!(el instanceof HTMLElement))return false
    const first=pane.closest('.books-space')?.querySelector<HTMLButtonElement>('.shelf-batch button:enabled')
    if(!first)return false
    let target:HTMLElement|undefined
    if(e.shiftKey&&el===first){
      const origin=returnTo?.deref()
      if(origin&&pane.contains(origin)&&!origin.matches(':disabled'))target=origin
      returnTo=undefined
    }else if(!e.shiftKey&&pane.contains(el)&&el.matches('.books-cover,.books-card-select input,.cm-cover,tr[data-book]')){
      returnTo=new WeakRef(el)
      target=first
    }
    if(!target)return false
    target.focus({preventScroll:true})
    if(document.activeElement!==target)return false
    e.preventDefault()
    return true
  }
  // 收起批量操作时只接住随之消失的焦点，避免把用户从输入框拉走。
  watch(selecting,async active=>{
    if(!active)returnTo=undefined
    const source=document.activeElement
    if(!source||!(source===organizeButton.value||source===studyBar.value?.organizeButton||source.closest('.shelf-batch')))return
    await nextTick()
    if(document.activeElement!==document.body||document.querySelector('dialog[open],:popover-open'))return
    if(!active&&physical.value&&roomPane.value&&items.value.length){
      roomPane.value.focusBook()
      return
    }
    const target=studyBar.value?.organizeButton||organizeButton.value
    const button=target?.disabled?studyBar.value?.folderButton:target
    button?.focus({preventScroll:true})
  })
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
      else if(gallery.value){
        const list=gallery.value,container=list.closest<HTMLElement>('.cm-main')??list
        container.scrollTop=old.top
        await nextTick()
        const id=layoutAnchor(list)||items.value[0]?.id
        if(id){
          const row=await reveal(id)
          const control=row?.matches('tr')?row:row?.querySelector<HTMLElement>('.books-cover,.cm-cover')
          control?.focus({preventScroll:true})
        }
      }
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
  return {physical,selected,choose,roomPane,studyBar,organizeButton,batchTab,reveal}
}
