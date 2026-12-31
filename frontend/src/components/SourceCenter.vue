<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {Activity,ArrowDown,ArrowDownUp,ArrowLeft,ArrowUp,ArrowRight,ArrowUpRight,BookOpen,Check,ChevronDown,Cloud,Compass,Copy,Download,FolderPlus,Globe2,Grid2X2,Heart,LibraryBig,List,PanelsTopLeft,PenLine,Pin,Plus,RefreshCw,Settings2,SlidersHorizontal,Stethoscope,TableProperties,Upload,X} from 'lucide-vue-next'
import SourceSearch from './SourceSearch.vue'
import {api,ApiError} from '../api'
import {supportsComicUpdates} from '../comic_pages'
import {flushPreferences} from '../preferences_sync'
import {canShow,privacy,ratingNames,showRestricted,updatePrivacy,type Family,type Rating} from '../privacy'
import {dateLabel,kindNames,friendlyError,sourceBase,type NetworkBook,type Source} from '../online'
import {accessName,center,centerError,centerLoading,changeSources,downloadJSON,diagnosticAction,entryMap,familyName,getGroup,groups,hasUpdates,health,joinGroup,loadCenter,markSource,memberships,moveSource,newGroup,offline,saveCenter,testSource,visibleEntries,type CenterEntry,type CenterFilter,type CenterSection,type DiscoverEntry,type Entry,type Group} from '../source_center'
import {openPlatform,openExternal,homeUrl,addPlatform,setSiteAccess} from '../platforms'
import SourceEmblem from './SourceEmblem.vue'
import GroupEditor from './GroupEditor.vue'
import SourceGroups from './SourceGroups.vue'
import SourceFeeds from './SourceFeeds.vue'
import SourceHealth from './SourceHealth.vue'
import SourceRegister from './SourceRegister.vue'
import RuleImport from './RuleImport.vue'
import ComicNetwork from './ComicNetwork.vue'
import ResultPager from './ResultPager.vue'

const props=defineProps<{generation:string;entry?:CenterEntry}>()
const emit=defineEmits<{back:[];discover:[entry:DiscoverEntry];settings:[]}>()
const sections:Record<CenterSection,string>={browse:'浏览来源',enabled:'已启用',groups:'我的组合',feeds:'来源订阅',health:'来源检测',custom:'自定义'}
const types:Record<CenterFilter,string>={all:'全部',novel:'小说',comic:'漫画',official:'官方平台',open:'开放文库',server:'私人书库'}
const section=ref<CenterSection>(props.entry?.section||'browse'),category=ref<CenterFilter>(props.entry?.filter||'all')
const prior=props.entry?.place
const query=ref(prior?.query??''),page=ref(prior?.page??1),filters=ref(prior?.filters??false),ordering=ref(prior?.ordering??'priority')
const chosen=ref(prior?.anchor??''),expanded=ref(prior?.expanded??'')
const groupPanel=ref<InstanceType<typeof SourceGroups>>(),sourceSettings=ref<HTMLButtonElement>()
const groupStart=ref(prior?.groups),feedStart=ref(prior?.feed)
const testWord=ref(''),checked=ref<string[]>([]),busy=ref(false),message=ref(''),error=ref('')
const work=ref<HTMLElement>(),top=ref<HTMLElement>(),detailBox=ref<HTMLDialogElement>(),confirm=ref<HTMLDialogElement>()
const selected=ref(''),groupEditor=ref<Group>(),importer=ref<Family>(),ruleImport=ref<InstanceType<typeof RuleImport>>()
const feedPanel=ref<InstanceType<typeof SourceFeeds>>(),editor=ref<InstanceType<typeof ComicNetwork>>()
const picker=ref<HTMLDialogElement>(),joinBox=ref<HTMLDialogElement>(),joining=ref<string[]>([]),newName=ref(''),targetGroup=ref('')
const siteBox=ref<HTMLDialogElement>(),platformName=ref(''),domain=ref(''),platformFamily=ref<Family>('novel')
const checkedSet=computed(()=>new Set(checked.value))
const empty=()=>({language:'',genre:'',access:'',state:'',origin:'',ability:'',rating:'',group:'',health:'',action:''})
const filter=ref({...empty(),group:props.entry?.group||'',...prior?.conditions})
const option=(items:(string|undefined)[])=>[...new Set(items.filter((x):x is string=>!!x))].sort((a,b)=>a.localeCompare(b,'zh-CN'))
const languageOptions=computed(()=>option(visibleEntries.value.map(s=>s.language)))
const genreOptions=computed(()=>option(visibleEntries.value.flatMap(s=>s.genres||[])))
const healthOptions=computed(()=>option(visibleEntries.value.map(health)))
const activeFilters=computed(()=>Object.values(filter.value).filter(Boolean).length)
const selectedGroup=computed(()=>filter.value.group?new Set(getGroup(filter.value.group)?.members||[]):null)
const isOpen=(s:Entry)=>!s.platform&&s.builtin&&s.access!=='server'
const people=computed(()=>visibleEntries.value.filter(s=>s.enabled))
const selectedItem=computed(()=>visibleEntries.value.find(s=>s.key===selected.value))
const selectedRows=computed(()=>visibleEntries.value.filter(s=>checkedSet.value.has(s.key)))
const reversed=ref(prior?.reversed??false)
const headers={name:'来源名称',language:'语言',family:'类型',access:'访问方式',tested:'最近检测状态'}
const orderBy={priority:'我的顺序',name:'名称',language:'语言',family:'类型',access:'访问方式',used:'最近使用',added:'最近加入',tested:'最近检测',available:'可用状态'}
const views={grid:{name:'宫格',icon:Grid2X2},list:{name:'列表',icon:List},manage:{name:'批量管理',icon:TableProperties}}
const runs=ref(new Map<string,{phase:string;ms?:number;error?:string;code?:number}>())
const phases={all:'全部',running:'检测中',pending:'待复核',ready:'已核对',failed:'异常'}
const phase=ref<keyof typeof phases>(prior?.phase??'all')
function classify(item:Entry){
  const run=runs.value.get(item.key)
  if(run?.phase==='检测中')return 'running'
  const result=item.test
  if(run?.error||result?.error||result?.level==='failed')return 'failed'
  if(run?.phase||!result)return 'pending'
  if(item.platform&&result.state!=='page'||result.level==='connected'&&!item.platform)return 'pending'
  return 'ready'
}
const actionFor=(s:Entry)=>diagnosticAction(s,runs.value.get(s.key)?.error)
const actionOptions=computed(()=>option([...visibleEntries.value.filter(s=>classify(s)==='failed').map(actionFor),filter.value.action]))
const results=computed(()=>{
  const f=filter.value,word=query.value.trim().toLocaleLowerCase()
  const list=visibleEntries.value.filter(s=>{
    if(section.value==='enabled'&&!s.enabled||section.value==='health'&&s.platform&&category.value!=='official'||section.value==='custom'&&s.builtin)return false
    if(section.value==='health'&&phase.value!=='all'&&classify(s)!==phase.value)return false
    if(f.action&&(classify(s)!=='failed'||actionFor(s)!==f.action))return false
    const kind=category.value
    if(kind==='official'&&!s.platform||kind==='server'&&s.access!=='server'||kind==='open'&&!isOpen(s))return false
    if((kind==='novel'||kind==='comic')&&s.family!==kind)return false
    if(word&&![s.name,s.host,s.note,s.language,s.feed,...s.genres||[]].join(' ').toLocaleLowerCase().includes(word))return false
    if(f.language&&f.language!==s.language||f.genre&&!s.genres?.includes(f.genre)||f.access&&f.access!==s.access)return false
    if(f.rating&&s.rating!==f.rating||f.health&&health(s)!==f.health||selectedGroup.value&&!selectedGroup.value.has(s.key))return false
    if(f.origin==='builtin'&&!s.builtin||f.origin==='import'&&(s.builtin||s.feed)||f.origin==='feed'&&!s.feed)return false
    if(f.state==='on'&&!s.enabled||f.state==='off'&&s.enabled||f.state==='favorite'&&!s.favorite||f.state==='error'&&classify(s)!=='failed')return false
    if(['search','catalog','fixed'].includes(f.ability)&&(s.platform||f.ability!==s.discovery)||f.ability==='offline'&&!offline(s)||f.ability==='update'&&!hasUpdates(s)||f.ability==='paged'&&!s.paged)return false
    return true
  })
  const compare=(a:Entry,b:Entry)=>{
    switch(ordering.value){
      case 'name':return a.name.localeCompare(b.name,'zh-CN')
      case 'language':return (a.language||'').localeCompare(b.language||'','zh-CN')
      case 'family':return familyName[a.family].localeCompare(familyName[b.family],'zh-CN')
      case 'access':return accessName[a.access].localeCompare(accessName[b.access],'zh-CN')
      case 'used':return (b.lastUsed||'').localeCompare(a.lastUsed||'')
      case 'added':return (b.added||0)-(a.added||0)
      case 'tested':return (b.test?.checked||'').localeCompare(a.test?.checked||'')
      case 'available':return Number(health(b)==='可阅读')-Number(health(a)==='可阅读')||Number(!!a.test?.error)-Number(!!b.test?.error)
      default:return 0
    }
  }
  return list.sort((a,b)=>compare(a,b)*(reversed.value?-1:1))
})
const catalogTotals=computed(()=>{
  const byAccess={official:0,volume:0,read:0,server:0}
  for(const item of results.value)byAccess[item.access]++
  const parts=[results.value.length+' 个来源']
  if(byAccess.read)parts.push(byAccess.read+' 个直读适配')
  if(byAccess.volume)parts.push(byAccess.volume+' 个整卷入口')
  if(byAccess.server)parts.push(byAccess.server+' 个私人书库')
  if(byAccess.official)parts.push(byAccess.official+' 个官网')
  return parts.join(' · ')
})
const shown=computed(()=>results.value.slice((page.value-1)*center.value.size,page.value*center.value.size))
const listMode=computed(()=>section.value==='health'?'list':center.value.view)
const retryable=computed(()=>section.value==='health'?results.value.filter(s=>classify(s)==='failed'&&s.rating!=='adult'&&(!s.platform||s.builtin)):[])
const pageSelection=computed(()=>shown.value.filter(s=>checkedSet.value.has(s.key)).length)
const allChecked=computed(()=>!!results.value.length&&results.value.every(r=>checkedSet.value.has(r.key)))
const blocked=computed(()=>busy.value||!!feedPanel.value?.busy||testing.value)
const noCatalog=computed(()=>section.value==='feeds'||section.value==='groups')
function summary(s:Entry){
  if(s.platform)return s.host+' · '+(s.platform.browser?'在系统浏览器打开':'在独立标签打开')
  if(s.access==='server')return (kindNames[s.kind]||'浏览个人藏书')+(s.kind==='webdav'?' · 图片目录可追更':' · 目录筛选')
  const items:string[]=[]
  if(s.discovery==='fixed')items.push('固定书目')
  else items.push(s.discovery==='catalog'?'目录筛选':'站内检索')
  if(s.categories?.length)items.push(s.categories.length+' 个分类')
  if(s.paged)items.push('原站翻页')
  if(hasUpdates(s))items.push('追更')
  if(s.feed)items.push('已订阅')
  return items.join(' · ')
}
const sortLabel=(s:Entry)=>s.test?.checked?dateLabel(s.test.checked):''
function switchTo(id:CenterSection,kind:CenterFilter='all',group=''){
  groupStart.value=feedStart.value=undefined
  chosen.value=expanded.value=''
  section.value=id;category.value=kind;query.value='';phase.value='all'
  filter.value={...empty(),group};filters.value=!!group;message.value=error.value=''
  checked.value=[];page.value=1;work.value?.scrollTo(0,0)
}
function turn(n:number){page.value=n;work.value?.scrollTo(0,0)}
function clear(){phase.value='all';category.value='all';filter.value=empty();query.value=''}
const inResults=computed(()=>results.value.filter(r=>checkedSet.value.has(r.key)))
const hiddenCount=computed(()=>selectedRows.value.length-inResults.value.length)
function toggleResults(){
  const next=new Set(checked.value),remove=allChecked.value
  for(const row of results.value)if(remove)next.delete(row.key);else next.add(row.key)
  checked.value=[...next]
  selectionFrom=''
}
watch(visibleEntries,entries=>{
  const keys=new Set(entries.map(s=>s.key))
  if(checked.value.some(k=>!keys.has(k)))checked.value=checked.value.filter(k=>keys.has(k))
})
let selectionFrom=''
watch([filter,category,query,phase],()=>{turn(1);selectionFrom=''},{deep:true})
watch(checked,keys=>{if(!keys.length)selectionFrom=''})
watch(ordering,()=>{reversed.value=false;turn(1);selectionFrom=''},{flush:'sync'})
function sortColumn(key:keyof typeof headers){
  if(key===ordering.value){reversed.value=!reversed.value;turn(1);selectionFrom=''}
  else ordering.value=key
}
function selectPage(){
  const next=new Set(checked.value),remove=pageSelection.value===shown.value.length
  for(const row of shown.value)if(remove)next.delete(row.key);else next.add(row.key)
  checked.value=[...next]
  selectionFrom=''
}
watch(()=>results.value.length,n=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(n/center.value.size)))})
function toggle(key:string,event:MouseEvent){
  const next=new Set(checked.value),rows=results.value
  const start=event.shiftKey&&selectionFrom?rows.findIndex(row=>row.key===selectionFrom):-1
  const end=rows.findIndex(row=>row.key===key)
  if(end<0)return
  const from=start<0?end:start
  const remove=next.has(key)
  for(let i=Math.min(from,end);i<=Math.max(from,end);i++){
    if(remove)next.delete(rows[i].key)
    else next.add(rows[i].key)
  }
  if(start<0)selectionFrom=key
  checked.value=[...next]
}
function clearNote(){message.value=error.value=''}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;clearNote()
  try{await action()}catch(e){error.value=friendlyError(e)}finally{busy.value=false}
}
function inspect(s:Entry){
  selected.value=s.key
  clearNote()
  detailBox.value?.showModal()
}
function leaveDetails(){selected.value='';detailBox.value?.close()}
function applyView(view:keyof typeof views){
  saveCenter({view})
  if(view!=='manage')checked.value=[]
}
function editGroup(g:Group){groupEditor.value=g}
function groupSaved(g:Group){
  groupEditor.value=undefined
  message.value='已保存「'+g.name+'」 · '+g.members.length+' 个成员。'
}
function askJoin(keys:string[]){
  joining.value=keys;newName.value='';targetGroup.value=groups.value[0]?.id||''
  clearNote();joinBox.value?.showModal()
}
function join(){
  try{
    if(!privacy.value.allowGroups&&joining.value.some(k=>entryMap.value.get(k)?.rating==='adult'))throw Error('当前偏好不允许将受限来源加入普通组合。')
    const group=joinGroup(targetGroup.value,joining.value,newName.value)
    message.value='已加入「'+group.name+'」，成员启用状态不变。'
    checked.value=[];joinBox.value?.close();leaveDetails()
  }catch(e){error.value=friendlyError(e)}
}
// 异步保存会临时禁用按钮，浏览器可能先清空焦点，再打开确认框。
let changeOrigin:HTMLElement|null=null
function restoreChangeFocus(){
  const from=changeOrigin
  changeOrigin=null
  const detail=detailBox.value
  if(detail?.open&&!selectedItem.value)leaveDetails()
  if(!top.value?.isConnected||document.activeElement!==document.body&&document.activeElement!==detail)return
  if(from?.isConnected&&!from.matches(':disabled'))from.focus()
  if(document.activeElement===document.body||document.activeElement===detail){
    const fallback=detail?.open?detail.querySelector('button:not(:disabled)'):top.value.querySelector('input,button[aria-current=true]')
    if(fallback instanceof HTMLElement)fallback.focus()
  }
}
async function confirmChange(){
  if(busy.value)return
  await run(applyChange)
  await nextTick()
  if(confirm.value?.open)confirm.value.querySelector<HTMLElement>('[role=alert]')?.focus()
}
const operation=ref<'enable'|'disable'|'permit'|'revoke'>('enable')
const planned=ref<Entry[]>([]),affected=ref<string[]>([]),related=ref<string[]>([]),excluded=ref(0)
async function reviewChange(items:Entry[],op:typeof operation.value,batch=false){
  if(blocked.value)return
  changeOrigin=document.activeElement instanceof HTMLElement?document.activeElement:null
  await run(async()=>{
    const targets=items.filter(item=>op==='enable'?!item.enabled&&(!batch||item.rating!=='adult'):op==='disable'?item.enabled:true)
    if(!targets.length)throw Error('没有符合条件的成员。成人向来源请单独确认。')
    planned.value=targets;operation.value=op
    const keys=new Set(targets.map(s=>s.key))
    excluded.value=items.length-targets.length
    related.value=groups.value.filter(g=>g.members.some(k=>keys.has(k))).map(g=>g.name)
    affected.value=[]
    if(op==='disable'||op==='revoke'){
      const [books,comics]=await Promise.all([api<{items:NetworkBook[]}>('/online-books'),api<{comic_id:string;source_id:string;mode:string;favorite:number;rating?:Rating;title:string}[]>('/comics/updates')])
      affected.value=[
        ...books.items.filter(b=>!b.removed&&b.follow&&keys.has('novel:'+b.source_id)).map(b=>canShow(b,'novel','notice')?b.title:'私密小说'),
        ...comics.filter(c=>c.favorite&&supportsComicUpdates(c.mode)&&keys.has('comic:'+c.source_id)).map(c=>canShow(c,'comic','notice')?c.title:'私密漫画')
      ]
    }
    if(op==='enable'&&!batch&&targets[0].rating!=='adult')await applyChange()
    else confirm.value?.showModal()
  })
  await nextTick()
  if(confirm.value?.open)confirm.value.querySelector<HTMLButtonElement>('button[autofocus]')?.focus()
  else restoreChangeFocus()
}
async function applyChange(){
  const op=operation.value,list=planned.value
  if(!list.length)return
  const action=op==='enable'||op==='disable'?{enabled:op==='enable',adult_confirmed:op==='enable'&&list.length===1&&list[0].rating==='adult'}:{allow_download:op==='permit'}
  await changeSources(props.generation,list,action)
  confirm.value?.close()
  checked.value=[]
  message.value=({enable:'已启用',disable:'已停用',permit:'已允许离线保存',revoke:'已撤回离线授权'})[op]+' · '+list.length+' 项'
  if(op==='disable'&&affected.value.length)message.value+='。逐书追更已保留。'
}
function change(s:Entry){void reviewChange([s],s.enabled?'disable':'enable')}
async function browse(s:Entry){
  if(!s.enabled){await reviewChange([s],'enable');return}
  if(s.platform){
    const site=s.platform
    // 直接打开官网需由用户点击，来源中心不加载站点脚本。
    leaveDetails()
    await run(async()=>{await openPlatform(site)})
    return
  }
  leaveDetails()
  emit('discover',{family:s.family,scope:{mode:'picked',keys:[s.key]},submit:true,purpose:s.rating==='adult'?'private':'discovery'})
}
async function rate(s:Entry,event:Event){
  const rating=(event.target as HTMLSelectElement).value as Rating
  await run(async()=>{
    await updatePrivacy({ratings:{...privacy.value.ratings,[s.key]:rating}})
    if(s.platform&&rating==='adult'){
      setSiteAccess(s.platform,false)
      await flushPreferences()
    }
    await loadCenter()
    if(!selectedItem.value)leaveDetails()
    message.value='已保存来源分级，作品的独立设置仍然保留。'
  })
}
function editSite(s?:Entry){
  leaveDetails()
  picker.value?.close()
  editor.value?.edit(s)
}
function beginImport(family:Family){picker.value?.close();importer.value=family}
async function imported(note=''){
  importer.value=undefined
  await loadCenter()
  message.value=note
}
async function exportSource(entry:Entry){
  await run(async()=>{
    const data=await api<unknown[]>(sourceBase(entry.family==='comic')+'/rules/export',{ids:[entry.id]})
    if(!data.length)throw Error('此来源不支持公开导出。')
    message.value=await downloadJSON('光猫'+familyName[entry.family]+'来源',data)?'已导出公开配置。':'已取消导出。'
  })
}
function savePlatform(){
  try{
    const id=addPlatform(platformName.value,domain.value,platformFamily.value==='comic')
    platformName.value=domain.value='';siteBox.value?.close()
    switchTo('custom','official')
    message.value='已添加官网。仅在主动打开时访问。'
    const row=entryMap.value.get('platform:'+id)
    if(row)inspect(row)
  }catch(e){error.value=friendlyError(e)}
}
const testing=ref(false),testCount=ref(0),testTotal=ref(0),testBox=ref<HTMLDialogElement>(),testQueue=ref<Entry[]>([])
let cancellation:AbortController|undefined
function planTest(rows:Entry[]){
  const targets=rows.filter(s=>(!s.platform||s.builtin)&&(s.rating!=='adult'||rows.length===1&&s.enabled))
  if(!targets.length){error.value='自定义官网请自行打开核对，成人向来源请启用后单独检测。';return}
  testWord.value=''
  testQueue.value=targets
  testBox.value?.showModal()
}
async function test(){
  if(testing.value)return
  testBox.value?.close()
  leaveDetails()
  clearNote()
  const jobs=[...testQueue.value]
  const stop=new AbortController()
  cancellation=stop
  testTotal.value=jobs.length;testCount.value=0;testing.value=true
  let passed=0,official=0,identified=0,failed=0,privateNote=''
  try{await flushPreferences()}catch(e){
    error.value=friendlyError(e)
    testing.value=false;cancellation=undefined
    return
  }
  runs.value=new Map(jobs.map(s=>[s.key,{phase:'已排队'}]))
  const runJob=async()=>{
    while(jobs.length&&!stop.signal.aborted){
      const item=jobs.shift()!
      const started=performance.now()
      let issue='',code:number|undefined
      runs.value.set(item.key,{phase:'检测中'})
      try{
        const result=await testSource(item,testWord.value.trim(),stop.signal,props.generation)
        if(stop.signal.aborted)break
        if(result.error||result.level==='failed')failed++
        if(item.platform){
          if(result.state==='page')identified++
          if(item.rating==='adult')privateNote=(result.sample||result.error)+'。'
        }
        if(result.level==='readable'&&!result.error)passed++
      }catch(e){
        if(stop.signal.aborted)break
        failed++
        issue=friendlyError(e)
        if(e instanceof ApiError)code=e.status??undefined
        if(item.rating==='adult')privateNote='该来源未完成检测，请稍后重试。'
      }
      if(stop.signal.aborted)break
      if(item.platform)official++
      if(item.rating==='adult')runs.value.delete(item.key)
      else runs.value.set(item.key,{phase:'',ms:Math.round(performance.now()-started),error:issue,code})
      testCount.value++
      if(jobs.length)await new Promise<void>(resolve=>setTimeout(resolve,350))
    }
  }
  await Promise.all(Array.from({length:Math.min(2,jobs.length)},runJob))
  if(cancellation!==stop)return
  for(const [key,result] of runs.value)if(result.phase)runs.value.delete(key)
  selectionFrom=''
  testing.value=false
  message.value=(stop.signal.aborted?'已停止后续检测。':'检测结束。')+'已完成 '+testCount.value+' 项。'+
    (failed?failed+' 项异常，请在来源检测中查看详情。':'')+
    (testCount.value>official?passed+' 个来源取得正文或图片。':'')+
    (official&&!privateNote?'已核对 '+identified+' / '+official+' 个官网入口。':'')+privateNote
  cancellation=undefined
}
function requestSourceLeave(next:()=>void){
  if(busy.value||feedPanel.value?.busy){error.value='正在处理本次操作，请稍候。';return}
  if(ruleImport.value){ruleImport.value.requestSourceLeave(next);return}
  if(groupEditor.value||feedPanel.value?.editing){error.value='请先结束当前编辑。';return}
  cancellation?.abort()
  if(editor.value)editor.value.requestSourceLeave(next)
  else next()
}
function sourcePlace():CenterEntry{
  const active=section.value==='health'?expanded.value:chosen.value
  const anchor=shown.value.find(s=>s.key===active)?.key??shown.value[0]?.key??''
  return {section:section.value,filter:category.value,place:{
    query:query.value,page:page.value,top:work.value?.scrollTop??0,ordering:ordering.value,reversed:reversed.value,
    filters:filters.value,conditions:{...filter.value},phase:phase.value==='running'?'all':phase.value,
    checked:[...checked.value],anchor,expanded:expanded.value,fromSettings:document.activeElement===sourceSettings.value,
    groups:groupPanel.value?.place(),feed:feedPanel.value?.place()
  }}
}
onMounted(async()=>{
  if(prior){
    if(!noCatalog.value){
      const visible=new Set(visibleEntries.value.map(s=>s.key))
      if(listMode.value==='manage'||section.value==='health')checked.value=prior.checked.filter(k=>visible.has(k))
      const at=results.value.findIndex(s=>s.key===prior.anchor)
      page.value=at>=0?Math.floor(at/center.value.size)+1:Math.min(prior.page,Math.max(1,Math.ceil(results.value.length/center.value.size)))
      if((prior.anchor&&at<0)||checked.value.length!==prior.checked.length)message.value='来源列表有变化，已保留仍可见的选择。'
    }
    await nextTick()
    work.value?.scrollTo(0,prior.top)
    if(prior.fromSettings&&document.activeElement===document.body)sourceSettings.value?.focus({preventScroll:true})
  }else if(props.entry?.id){
    const entry=visibleEntries.value.find(s=>s.key===props.entry?.id)
    if(entry){await nextTick();inspect(entry)}
  }
})
onBeforeUnmount(()=>{cancellation?.abort();cancellation=undefined})
defineExpose({sourcePlace,requestSourceLeave,flush:async()=>{if(busy.value)throw Error('来源设置正在保存。')}})
</script>
<template>
  <RuleImport v-if="importer" ref="ruleImport" :generation="generation" :comic="importer==='comic'" @back="imported"/>
  <main v-else class="ui panel harbor source-center">
    <div ref="top" class="center-controls">
      <header class="center-top">
        <button class="compact center-back" aria-label="返回上一页" title="返回上一页　Alt + ←" @click="emit('back')"><ArrowLeft/></button>
        <h1 class="harbor-primary">来源中心<span v-if="listMode==='list'&&!noCatalog&&section!=='health'"> · 可用性与范围</span></h1>
        <div class="center-tools">
          <SourceSearch v-if="section!=='feeds'" v-model="query" :label="section==='groups'?'搜索组合':'搜索来源'"
            :hint="section==='groups'?'搜索组合':'名称、域名或题材'"/>
          <button ref="sourceSettings" class="compact" aria-label="来源与网络设置" title="来源与网络设置" @click="emit('settings')"><Settings2/></button>
          <button :class="{primary:!noCatalog}" :disabled="blocked" @click="picker?.showModal()"><Plus/>添加来源</button>
        </div>
      </header>
      <nav class="top-tabs" aria-label="来源中心分区">
        <button v-for="(title,id) in sections" :key="id" :aria-current="section===id?'page':undefined" @click="switchTo(id)">
          {{title}}<small v-if="id==='enabled'">{{people.length}}</small><small v-if="id==='groups'&&groups.length">{{groups.length}}</small>
        </button>
      </nav>
      <template v-if="!noCatalog">
        <div class="center-options">
          <div class="type-options" role="group" aria-label="来源种类">
            <button v-for="(title,id) in types" :key="id" :aria-pressed="category===id" @click="category=id">{{title}}</button>
          </div>
          <div class="center-tools">
            <button class="filter-toggle" :aria-expanded="filters" @click="filters=!filters"><SlidersHorizontal/>筛选{{activeFilters?' '+activeFilters:''}}</button>
            <select aria-label="来源排序" v-model="ordering"><option v-for="(label,key) in orderBy" :value="key" :key="key">{{label}}</option></select>
            <div v-if="section!=='health'" class="view-switch" role="group" aria-label="来源视图">
              <button v-for="(v,id) in views" :key="id" :aria-pressed="listMode===id" :aria-label="v.name" :title="v.name" @click="applyView(id)"><component :is="v.icon"/></button>
            </div>
          </div>
        </div>
        <div class="source-filters" v-if="filters">
          <select aria-label="语言" v-model="filter.language"><option value="">全部语言</option><option v-for="v in languageOptions" :key="v">{{v}}</option></select>
          <select aria-label="题材" v-model="filter.genre"><option value="">全部题材</option><option v-for="v in genreOptions" :key="v">{{v}}</option></select>
          <select aria-label="访问方式" v-model="filter.access"><option value="">访问方式</option><option v-for="(v,k) in accessName" :key="k" :value="k">{{v}}</option></select>
          <select aria-label="启用状态" v-model="filter.state"><option value="">全部状态</option><option value="on">已启用</option><option value="off">已停用</option><option value="favorite">已收藏</option><option value="error">有异常</option></select>
          <select aria-label="添加方式" v-model="filter.origin"><option value="">添加方式</option><option value="builtin">内置</option><option value="import">自定义</option><option value="feed">订阅</option></select>
          <select aria-label="来源能力" v-model="filter.ability"><option value="">支持能力</option><option value="search">站内检索</option><option value="catalog">目录筛选</option><option value="fixed">固定书目</option><option value="update">追更</option><option value="paged">远程分页</option><option value="offline">可离线</option></select>
          <select aria-label="分级" v-model="filter.rating"><option value="">内容分级</option><template v-for="(v,k) in ratingNames" :key="k"><option v-if="k!=='adult'||showRestricted" :value="k">{{v}}</option></template></select>
          <select aria-label="所属组合" v-model="filter.group"><option value="">全部组合</option><option v-for="g in groups" :key="g.id" :value="g.id">{{g.name}}</option></select>
          <select aria-label="检测状态" v-model="filter.health"><option value="">检测状态</option><option v-for="v in healthOptions" :key="v">{{v}}</option></select>
          <select v-if="section==='health'&&actionOptions.length" v-model="filter.action" aria-label="异常处理建议"><option value="">全部处理建议</option><option v-for="v in actionOptions" :key="v">{{v}}</option></select>
          <button class="link" @click="filter=empty()" title="保留关键词、类型、检测进度、排序和选择">重置筛选</button>
        </div>
        <p role="status" v-if="hiddenCount">批量操作已暂停。请先排除筛选外的选择，或清除全部条件后核对。</p>
        <div class="catalog-summary" :class="{batching:checked.length}">
          <label v-if="listMode==='manage'||section==='health'">
            <input type="checkbox" aria-label="全选筛选结果" :checked="allChecked" :indeterminate="!!inResults.length&&!allChecked" :disabled="!results.length" @change="toggleResults">
            {{checked.length?'已选 '+checked.length+' 个来源':'全选结果'}}
          </label>
          <span v-if="!checked.length">{{catalogTotals}}</span>
          <small v-if="listMode==='manage'&&!checked.length" class="shift-hint">按住 Shift 可连续选择</small>
          <template v-if="checked.length">
            <small role="status">本页已选 {{pageSelection}} · 结果 {{results.length}} 个 · 已选 {{selectedRows.length}} 个</small>
            <button v-if="hiddenCount" class="link" @click="checked=inResults.map(s=>s.key)">排除筛选外 {{hiddenCount}} 个</button>
            <button class="link" :disabled="blocked||!!hiddenCount" @click="reviewChange(selectedRows,'enable',true)">启用</button>
            <button class="link" :disabled="blocked||!!hiddenCount" @click="reviewChange(selectedRows,'disable',true)">全局停用</button>
            <button class="link" :disabled="blocked||!!hiddenCount" @click="askJoin(checked)">加入组合</button>
            <button class="link" :disabled="blocked||privacy.localOnly||!!hiddenCount" @click="planTest(selectedRows)">检测所选</button>
            <button class="link" @click="checked=[]">取消选择</button>
          </template>
          <button v-else-if="section==='health'" class="link" :disabled="blocked||privacy.localOnly||!results.length" @click="planTest(results)">检测当前范围</button>
          <button v-if="retryable.length&&!checked.length" class="link" :disabled="blocked||privacy.localOnly" @click="planTest(retryable)">重试异常 {{retryable.length}}</button>
          <button class="link reset" v-if="activeFilters||query||phase!=='all'||category!=='all'" @click="clear">清除全部条件</button>
          <div class="type-options health-phases" v-if="section==='health'" role="group" aria-label="检测进度筛选">
            <button v-for="(text,key) in phases" :key="key" :aria-pressed="phase===key" @click="phase=key">{{text}}</button>
          </div>
        </div>
      </template>
      <div class="center-status" role="status" v-if="testing||message||error||centerError||privacy.localOnly">
        <template v-if="testing"><Activity/>检测中 {{testCount}} / {{testTotal}}<progress :value="testCount" :max="testTotal" aria-label="检测进度"/><button class="link" @click="cancellation?.abort()">停止检测</button></template>
        <template v-else-if="centerError"><span class="harbor-error">{{centerError}}</span><button class="link" @click="loadCenter">重新读取</button></template>
        <template v-else-if="error||message"><span class="source-feedback" :class="{'harbor-error':error}">{{error||message}}</span><button class="compact" aria-label="关闭消息" @click="clearNote"><X/></button></template>
        <template v-else>仅本地阅读已开启，在线访问已暂停。<button class="link" @click="emit('settings')">调整</button></template>
      </div>
    </div>
    <div ref="work" class="center-scroll">
      <div class="center-inner">
        <SourceGroups ref="groupPanel" :initial="groupStart" v-if="section==='groups'" :query="query" :busy="blocked" @edit="editGroup" @show="g=>switchTo('browse','all',g.id)"
          @top="work?.scrollTo(0,0)" @pick="switchTo('browse');applyView('manage')"
          @test="planTest" @message="message=$event" @disable="reviewChange($event,'disable',true)" @discover="emit('discover',$event)"/>
        <SourceFeeds :initial="feedStart" v-else-if="section==='feeds'" ref="feedPanel" :generation="generation"/>
        <SourceHealth v-model:expanded="expanded" v-else-if="section==='health'&&shown.length" :shown="shown" :selected="checkedSet" :locked="blocked" :runs="runs"
          @toggle="toggle" @inspect="inspect" @test="planTest([$event])"/>
        <div v-else-if="!shown.length" class="harbor-empty">
          <LibraryBig/><h2>{{centerLoading?'正在读取来源':section==='enabled'?'还没有匹配的已启用来源':'没有符合条件的来源'}}</h2>
          <p>{{section==='custom'?'可以导入静态小说或漫画规则，添加官网，或连接个人书库。':'可以调整筛选条件，或从浏览来源中选择可信的站点。'}}</p>
          <button v-if="section==='custom'" @click="picker?.showModal()">添加来源</button>
          <button v-else-if="section==='health'&&phase!=='all'" @click="phase='all'">查看所有状态</button>
          <button v-else @click="switchTo('browse')">浏览全部</button>
        </div>
        <SourceRegister v-model:chosen="chosen" v-else-if="listMode==='list'" :shown="shown" :locked="blocked" :runs="runs"
          @inspect="inspect" @test="planTest([$event])" @toggle="change" @browse="browse"/>
        <div v-else class="source-items" :class="'source-'+listMode">
          <div v-if="listMode==='manage'" class="manage-header">
            <input type="checkbox" aria-label="全选当前页" :checked="pageSelection===shown.length" :indeterminate="!!pageSelection&&pageSelection<shown.length" @change="selectPage">
            <button v-for="(label,key) in headers" :key="key" class="link" :class="'col-'+key" :title="'按'+label+'排序'"
              :aria-pressed="ordering===key" @click="sortColumn(key)">{{label}}
              <ArrowDownUp v-if="ordering!==key"/><ArrowDown v-else-if="reversed!==(key==='tested')"/><ArrowUp v-else/>
            </button>
            <span>操作</span>
          </div>
          <article v-for="(s,index) in shown" :key="s.key" class="source-item" :class="{selected:checkedSet.has(s.key)}">
            <input v-if="listMode==='manage'" class="source-check" type="checkbox" :aria-label="'选择 '+s.name" :checked="checkedSet.has(s.key)" @click="toggle(s.key,$event)">
            <button v-if="listMode!=='manage'" class="source-symbol" :class="'symbol-'+(s.platform?'site':s.access==='server'?'server':s.family)" :aria-label="'查看 '+s.name+' 详情'" @click="inspect(s)">
              <SourceEmblem :site="s"/>
            </button>
            <div class="source-copy">
              <div><button class="source-name" :title="s.name" @click="inspect(s)">{{s.name}}</button><Pin v-if="s.pin"/><Heart v-if="s.favorite"/></div>
              <small v-if="listMode!=='manage'">{{[familyName[s.family],s.language,accessName[s.access]].filter(Boolean).join(' · ')}}</small>
              <small v-else-if="s.host" :title="s.host">{{s.host}}</small>
            </div>
            <button v-if="listMode==='grid'" class="source-toggle tile-toggle" role="switch" :aria-checked="s.enabled" :disabled="blocked"
              :aria-label="(s.enabled?'停用 ':'启用 ')+s.name" :title="s.enabled?'已启用，点击停用':'点击启用'" @click="change(s)"><span/></button>
            <template v-if="listMode==='manage'">
              <span class="col-language" :title="s.language">{{s.language||'未标注'}}</span>
              <span class="col-family">{{familyName[s.family]}}<small v-if="s.rating==='adult'" class="restricted"> · 成人向</small></span>
              <span class="col-access" :title="summary(s)">{{accessName[s.access]}}<small v-if="offline(s)"> · 可离线</small></span>
            </template>
            <div v-else class="source-info">
              <span v-if="s.rating==='adult'" class="restricted">成人向</span>
              <span v-else-if="s.access==='server'">{{kindNames[s.kind]||s.kind}}</span>
              <span v-else :title="s.note">{{[s.genres?.slice(0,2).join('、'),listMode==='grid'?summary(s):''].filter(Boolean).join(' · ')||s.host}}</span>
              <span v-if="offline(s)">可离线</span>
            </div>
            <div class="source-state" :title="s.test?.error||s.test?.stage">
              <span :class="{'has-error':s.test?.error,verified:health(s)==='可阅读'}">{{health(s)}}</span>
              <small v-if="s.test?.checked">{{sortLabel(s)}}</small>
              <small v-else-if="s.platform">{{s.platform.browser?'系统浏览器':'独立标签'}}</small>
            </div>
            <div class="source-row-actions">
              <template v-if="listMode==='manage'&&ordering==='priority'">
                <button class="compact" title="上移" aria-label="上移来源" :disabled="!index&&page===1" @click="moveSource(s,results[(page-1)*center.size+index-1])"><ArrowUp/></button>
                <button class="compact" title="下移" aria-label="下移来源" :disabled="(page-1)*center.size+index>=results.length-1" @click="moveSource(s,results[(page-1)*center.size+index+1])"><ArrowDown/></button>
              </template>
              <button v-if="s.enabled" class="link" :disabled="busy||privacy.localOnly" @click="browse(s)">{{s.platform?'打开官网':'浏览作品'}}<ArrowUpRight v-if="s.platform"/><ArrowRight v-else/></button>
              <button v-else class="link" @click="inspect(s)">查看详情<ArrowRight v-if="listMode==='grid'"/></button>
              <button v-if="listMode==='manage'" class="source-toggle tile-toggle" role="switch" :aria-checked="s.enabled" :disabled="blocked"
                :aria-label="(s.enabled?'停用 ':'启用 ')+s.name" :title="s.enabled?'已启用，点击停用':'点击启用'" @click="change(s)"><span/></button>
            </div>
          </article>
        </div>
        <ResultPager v-if="!noCatalog&&results.length" :total="results.length" :page="page" :size="center.size" @page="turn" @size="saveCenter({size:$event});turn(1)"/>
      </div>
    </div>
    <dialog ref="detailBox" class="ui source-details" aria-label="来源详情" @click.self="leaveDetails" @cancel="selected=''">
      <section class="sheet" v-if="selectedItem">
        <div class="sheet-body">
          <header class="plate-heading">
            <div class="plate-print" :data-type="selectedItem.access"><SourceEmblem :site="selectedItem"/></div>
            <div>
              <h2>{{selectedItem.name}}</h2>
              <small>{{selectedItem.lan?'私人服务器':selectedItem.host}}</small>
              <p>{{familyName[selectedItem.family]}} · {{selectedItem.language||'语言未标注'}} · {{ratingNames[selectedItem.rating]}}</p>
            </div>
            <button class="compact" aria-label="关闭详情" @click="leaveDetails"><X/></button>
          </header>
          <div class="harbor-actions plate-main">
          <button v-if="selectedItem.enabled" :disabled="blocked||privacy.localOnly" class="primary" @click="browse(selectedItem)">{{selectedItem.platform?'打开官网':'浏览作品'}}</button>
            <button :aria-pressed="selectedItem.favorite" @click="markSource(selectedItem,'favorites')"><Heart/>{{selectedItem.favorite?'取消收藏':'收藏'}}</button>
          <button :class="{primary:!selectedItem.enabled}" :disabled="blocked" @click="change(selectedItem)">{{selectedItem.enabled?'停用来源':'启用来源'}}</button>
          </div>
          <dl class="plate-ability">
            <div>
              <dt>应用内检索</dt>
              <dd>{{selectedItem.platform?'仅官网':selectedItem.discovery==='fixed'?'固定书目':selectedItem.discovery==='catalog'?'目录筛选':'站内检索'}}</dd>
              <dd>{{selectedItem.platform?'在官网使用原站提供的搜索功能，不参加光猫聚合检索。':selectedItem.discovery==='fixed'?'仅在已收录的作品和版本内查找。':selectedItem.discovery==='catalog'?'先浏览作品目录，再用关键词筛选。':'可向原站提交关键词，搜索范围以原站返回为准。'}}{{selectedItem.paged?'可继续加载后续结果。':''}}</dd>
            </div>
            <div>
              <dt>光猫直读</dt>
              <dd>{{selectedItem.platform?'不支持':selectedItem.access==='volume'?'整卷获取':selectedItem.access==='server'?'依目录而定':'支持'}}</dd>
              <dd>{{selectedItem.platform?(selectedItem.platform.browser?'在系统浏览器打开。':'使用独立的官网标签。')+'登录、验证和付费均在原站完成。':selectedItem.access==='volume'?'先核对文件与许可，整卷下载并入架后阅读。':selectedItem.access==='server'?'文件需先下载，WebDAV 图片目录支持直接翻阅。凭据仅在本机使用。':selectedItem.family==='comic'?'在光猫中按话翻阅，保留各版本的阅读位置。':'在光猫中试读正文，入架后按章节续读。'}}{{selectedItem.kind==='webdav'?'仅图片目录可追更。':hasUpdates(selectedItem)?'可检查目录更新。':''}}</dd>
            </div>
            <div>
              <dt>{{selectedItem.access==='volume'?'整卷离线':selectedItem.family==='comic'?'分话离线':'分章离线'}}</dt>
              <dd>{{selectedItem.platform?'仅官网':offline(selectedItem)?'支持':selectedItem.builtin?'仅在线阅读':'尚未确认许可'}}</dd>
              <dd>{{selectedItem.platform?'下载和离线能力以原站服务为准。':offline(selectedItem)?'仅限原站许可的内容，下载完成后可在本机阅读。':'仅在原站明确允许时保存内容。'}}
                <button v-if="!selectedItem.platform&&!selectedItem.builtin" class="link" :disabled="busy" @click="reviewChange([selectedItem],selectedItem.allow_download?'revoke':'permit')">{{selectedItem.allow_download?'撤回授权':'核对授权'}}</button>
              </dd>
            </div>
            <div>
              <dt>来源与许可</dt><dd>{{accessName[selectedItem.access]}}</dd>
              <dd>{{selectedItem.note||selectedItem.genres?.join('、')||'请遵守原站使用条件。'}}</dd>
            </div>
            <div>
              <dt>最近一次检测</dt><dd>{{health(selectedItem)}}</dd>
              <dd v-if="selectedItem.test">{{dateLabel(selectedItem.test.checked)}} · {{selectedItem.test.stage}} <template v-if="selectedItem.test.code"> · HTTP {{selectedItem.test.code}}</template> {{selectedItem.test.error||selectedItem.test.sample}}</dd>
              <dd v-else>仅在你发起检测时访问来源。检测结果以实际返回的内容为准。</dd>
            </div>
          </dl>
          <dl class="plate-manage">
            <dt>内容</dt><dd>{{[selectedItem.genres?.join('、'),selectedItem.categories?.length?selectedItem.categories.length+' 个分类':''].filter(Boolean).join(' · ')||'题材未标注'}}</dd>
            <dt>分级</dt><dd>
              <select aria-label="来源内容分级" :value="selectedItem.rating" :disabled="selectedItem.declared_rating==='adult'||busy" @change="rate(selectedItem,$event)">
                <option v-for="(v,k) in ratingNames" :value="k" :key="k">{{v}}</option>
              </select>
              <small>来源标注为{{ratingNames[selectedItem.declared_rating||'unknown']}}。未明确分级不代表全年龄。</small>
            </dd>
            <dt>来源归属</dt><dd>{{selectedItem.feed?'订阅 · '+selectedItem.feed:selectedItem.builtin?'随应用提供':'自行添加'}}</dd>
            <dt>我的组合</dt><dd>{{memberships(selectedItem.key).map(g=>g.name).join('、')||'未加入'}} <button class="link" @click="askJoin([selectedItem.key])"><FolderPlus/>加入组合</button></dd>
          </dl>
          <div class="harbor-actions">
            <button :aria-pressed="selectedItem.pin" @click="markSource(selectedItem,'pins')"><Pin/>{{selectedItem.pin?'取消置顶':'置顶'}}</button>
            <button v-if="!selectedItem.platform||selectedItem.builtin" :disabled="blocked||privacy.localOnly||selectedItem.rating==='adult'&&!selectedItem.enabled"
              @click="planTest([selectedItem])"><Stethoscope/>{{selectedItem.platform?'核对官网入口':'检测'}}</button>
            <button v-if="selectedItem.exportable" :disabled="blocked" @click="exportSource(selectedItem)"><Download/>导出</button>
            <button v-if="!selectedItem.builtin&&!selectedItem.platform&&selectedItem.kind!=='legado'" @click="editSite(selectedItem)"><PenLine/>编辑</button>
            <button v-if="!selectedItem.builtin&&selectedItem.kind==='legado'" @click="beginImport(selectedItem.family)">导入更新</button>
          </div>
        </div>
        <p v-if="error||message" class="plate-status" :class="{'harbor-error':error}" role="status">{{error||message}}</p>
      </section>
    </dialog>
    <dialog ref="confirm" class="ui source-change" aria-label="确认来源变更" :aria-busy="busy" @cancel="busy&&$event.preventDefault()" @close="restoreChangeFocus">
      <section class="sheet">
        <header class="sheet-top"><h2>{{({enable:'启用来源',disable:'全局停用来源',permit:'确认离线许可',revoke:'撤回离线许可'})[operation]}}</h2></header>
        <div class="sheet-body">
          <p>{{planned.length}} 个来源 · {{planned.map(s=>s.name).join('、')}}</p>
          <p v-if="excluded">跳过 {{excluded}} 项，包括状态无需修改或需单独确认的来源。</p>
          <template v-if="operation==='disable'||operation==='revoke'">
            <p v-if="related.length">涉及组合 · {{related.join('、')}}</p>
            <p>{{operation==='disable'?'所有组合都将跳过已停用的来源。':'保留在线阅读与逐书追更。'}}相关下载暂停，漫画自动下载关闭，已有内容、组合和进度会保留。</p>
            <p v-if="affected.length">关联追更 {{affected.length}} 部 · {{affected.join('、')}}</p>
          </template>
          <p v-else-if="operation==='permit'">仅在你已取得原站许可时允许保存。规则、账号或访问范围变化时需要重新确认。</p>
          <p v-else-if="planned.some(s=>s.rating==='adult')">本次只启用已选中的成人向来源。请确认你符合原站与所在地的年龄及访问要求。普通页面仍按分级偏好过滤。</p>
          <p v-else>启用后，来源可在你选定的范围内参与发现、检索与追更。官网需要手动打开。</p>
          <p v-if="error" tabindex="-1" role="alert" class="harbor-error">{{error}}</p>
        </div>
        <footer class="sheet-actions"><button autofocus :disabled="busy" @click="confirm?.close()">取消</button><button class="primary" :disabled="busy" @click="confirmChange">{{({enable:'确认启用',disable:'确认停用',permit:'我已获准，允许离线',revoke:'确认撤回'})[operation]}}</button></footer>
      </section>
    </dialog>
    <dialog ref="testBox" class="ui" aria-label="检测来源">
      <section class="sheet">
        <header class="sheet-top"><h2>检测 {{testQueue.length}} 个来源</h2></header>
        <div class="sheet-body">
          <p>会访问下面列出的站点，每次最多检测两个。未启用的来源不会自动开启。</p>
          <p v-if="testQueue.some(s=>!!s.platform)">官网只核对入口和页面标识，不提交关键词、登录信息或浏览记录。受限官网仅核对响应头，不记录检测历史。</p>
          <p v-if="testQueue.some(s=>!s.platform)">可供应用读取的来源会依次核对目录、作品和可读取内容。</p>
          <p>{{testQueue.map(s=>s.name).join('、')}}</p>
          <label v-if="testQueue.some(s=>!s.platform)">检测关键词（选填）<input maxlength="160" v-model="testWord" placeholder="使用站内确定收录的作品名"></label>
          <p>检测不会入架，也不代表所有章节、更新与离线都可用。</p>
        </div>
        <footer class="sheet-actions"><button autofocus @click="testBox?.close()">取消</button><button class="primary" :disabled="blocked||privacy.localOnly" @click="test">开始检测</button></footer>
      </section>
    </dialog>
    <dialog ref="joinBox" class="ui" aria-label="加入来源组合">
      <form class="sheet" @submit.prevent="join">
        <header class="sheet-top"><h2>将 {{joining.length}} 个来源加入组合</h2></header>
        <div class="sheet-body">
          <label>选择组合<select aria-label="目标组合" v-model="targetGroup"><option value="">新建组合</option><option v-for="g in groups" :key="g.id" :value="g.id">{{g.name}}</option></select></label>
          <label v-if="!targetGroup">名称<input maxlength="48" v-model.trim="newName" required></label>
          <p>已在组合中的成员不会重复添加。来源的全局启用状态不变。</p>
          <p v-if="error" class="harbor-error">{{error}}</p>
        </div>
        <footer class="sheet-actions"><button type="button" @click="joinBox?.close()">取消</button><button class="primary">确认加入</button></footer>
      </form>
    </dialog>
    <dialog ref="picker" class="ui" aria-label="添加来源">
      <section class="sheet">
        <header class="sheet-top"><h2>添加来源</h2><button class="compact" aria-label="关闭" @click="picker?.close()"><X/></button></header>
        <div class="sheet-body add-methods">
          <button @click="beginImport('novel')"><BookOpen/>导入小说书源<small>文件、粘贴 JSON 或公开链接</small></button>
          <button @click="beginImport('comic')"><PanelsTopLeft/>导入漫画图源<small>光猫、阅读 3 静态图片规则</small></button>
          <button @click="editSite()"><Cloud/>连接私人书库<small>OPDS、WebDAV、直链与站点规则</small></button>
          <button @click="picker?.close();clearNote();siteBox?.showModal()"><Globe2/>添加官网<small>登录与阅读由原站处理</small></button>
          <button @click="picker?.close();switchTo('feeds')"><RefreshCw/>订阅来源<small>核对变化，选择采用</small></button>
          <button @click="picker?.close();switchTo('groups')"><LibraryBig/>导入或创建组合<small>组合只保存成员关系</small></button>
        </div>
      </section>
    </dialog>
    <dialog ref="siteBox" class="ui" aria-label="添加官网">
      <form class="sheet" @submit.prevent="savePlatform">
        <header class="sheet-top"><h2>添加官网</h2></header>
        <div class="sheet-body">
          <label>名称<input v-model.trim="platformName" maxlength="40" required></label>
          <label>官网域名<input v-model.trim="domain" required placeholder="example.org" autocomplete="off"></label>
          <label>类型<select v-model="platformFamily"><option value="novel">小说</option><option value="comic">漫画</option></select></label>
          <p>仅保存公开 HTTPS 域名。自定义官网在系统浏览器中打开。</p>
          <p v-if="error" class="harbor-error">{{error}}</p>
        </div>
        <footer class="sheet-actions"><button type="button" @click="siteBox?.close()">取消</button><button class="primary">添加</button></footer>
      </form>
    </dialog>
    <GroupEditor v-if="groupEditor" :group="groupEditor" :creating="!getGroup(groupEditor.id)" @close="groupEditor=undefined" @saved="groupSaved"/>
    <ComicNetwork ref="editor" :generation="generation" tab="editor" @refresh="loadCenter"/>
  </main>
</template>

<style src="../source-center.css"></style>
