/** 资料和清单只引用当前书库的作品。原件、阅读记录与笔记始终由原始版本管理。 */
import {reactive,shallowRef} from 'vue'
import {preferenceWarning,saveLibraryPreference} from './preferences_sync'
import {bookSeries} from './book_series'
import type {Family} from './privacy'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'

export type Work=Book|Comic
export const familyOf=(work:Work):Family=>'format' in work?'novel':'comic'
export const workKey=(work:Work)=>keyFor(familyOf(work),work.id)
export const keyFor=(family:Family,id:string)=>(family==='novel'?'book-':'comic-')+id
export const workProgress=(work:Work)=>Math.max(0,Math.min(100,Math.round('format' in work?work.progress:
  work.status==='done'?100:work.count?100*work.read_count/work.count:0)))
export const workState=(work:Work)=>work.status==='read'||work.status==='done'?'已读':work.status==='reading'?'在读':'未读'
export const workFormat=(work:Work)=>'format' in work?work.format==='web'?'在线小说':work.format.toUpperCase():work.source==='network'?'在线漫画':'本地漫画'
export const workRecent=(work:Work)=>'format' in work?work.last_opened_at:work.last_read

export const fields={
 original:'原名',translator:'译者',publisher:'出版社',published:'出版时间',isbn:'ISBN',language:'语言',tags:'标签',
 source:'来源说明',edition:'版本说明',intro:'简介',memo:'私人备注',impression:'印象与关键词',collected:'收藏日期',
 series:'系列名称',part:'分册名称',kind:'分册类型',follow:'追更状态',group:'同一作品的版本组',keepsake:'收藏缘由',stamp:'藏书印',firstRead:'初读时间',afterword:'读完的感受',favoriteLine:'最喜欢的一段话',recommend:'想推荐给谁',again:'重读计划'
}
export type Profile=Partial<Record<keyof typeof fields,string>>&{
 stars?:number;volume?:number;reading?:number;printed?:number;custom?:number;main?:boolean;preferred?:boolean;precious?:boolean;ignore?:string[]
}
export const ruleNames={
 added:'入库天数不超过',away:'停读天数至少',state:'阅读状态',format:'作品类型',offline:'本地或已完整离线',notes:'有笔记',plain:'小说暂无原图',
 score:'评分不低于',words:'书名、作者或标签含有',series:'属于套书',update:'有新章节',finished:'已经完结',treasure:'已典藏',short:'章节数不超过'
}
export type Rule={test:keyof typeof ruleNames;value:string;exclude:boolean}
export type Collection={id:string;name:string;note:string;items:string[];rules:Rule[];any:boolean}
export type Pose='front'|'spine'|'stack'
type Placement={manual:boolean;order:string[];fixed:string[];pose:Record<string,Pose>}
type CollectionChange={key:string;stamp:string;added:boolean}
type Library={changes?:CollectionChange[];profiles:Record<string,Profile>;lists:Collection[];novel:Placement;comic:Placement}
export const pages=['藏书卡','系列与版本','收藏与清单','智能书架','手动摆放','我的典藏','只带三本书','藏书检查'] as const
export type PageName=typeof pages[number]
export const studio=shallowRef<{family:Family;id:string;page:PageName}>()
export function showStudio(family:Family,id='',page:PageName='藏书卡'){studio.value={family,id,page}}
const empty=():Placement=>({manual:false,order:[],fixed:[],pose:{}})
const initial=():Library=>({profiles:{},lists:[],novel:empty(),comic:empty()})
export const catalogue=shallowRef<Library>(initial())
export const currentList=reactive({novel:'',comic:''})
export const activeList=(family:Family)=>catalogue.value.lists.find(row=>row.id===currentList[family])
const key='inkdesk.catalogue.v1'
const previous=reactive<Partial<Record<Family,Placement>>>({})
let broken=false
const validKey=(v:unknown)=>typeof v==='string'&&/^(?:book|comic)-[^\s]{1,200}$/.test(v)
const keys=(a:unknown)=>Array.isArray(a)&&a.every(validKey)&&new Set(a).size===a.length
function validProfile(p:Profile){
 if(!p||typeof p!=='object'||Array.isArray(p))return false
 return Object.entries(p).every(([k,v])=>{
  if(Object.hasOwn(fields,k))return typeof v==='string'&&v.length<=4000
  if(['volume','reading','printed','custom','stars'].includes(k))return typeof v==='number'&&Number.isInteger(v)&&v>=0&&v<=(k==='stars'?5:9999)
  if(['main','preferred','precious'].includes(k))return typeof v==='boolean'
  return k==='ignore'&&Array.isArray(v)&&v.every(i=>typeof i==='string'&&i.length<120)
 })
}
function valid(data:Library){
 if(data?.changes!==undefined&&(!Array.isArray(data.changes)||!data.changes.every(c=>c&&validKey(c.key)&&
   typeof c.added==='boolean'&&typeof c.stamp==='string'&&Number.isFinite(Date.parse(c.stamp)))))return false
 if(!Array.isArray(data?.lists)||new Set(data.lists.map(v=>v.id)).size!==data.lists.length)return false
 if(!data.profiles||Array.isArray(data.profiles)||typeof data.profiles!=='object'||
  !Object.entries(data.profiles).every(([k,p])=>validKey(k)&&validProfile(p)))return false
 for(const p of [data.novel,data.comic]){
  if(!p||!keys(p.order)||!keys(p.fixed)||typeof p.manual!=='boolean'||!p.pose||typeof p.pose!=='object'||Array.isArray(p.pose)||
   !Object.entries(p.pose).every(([k,v])=>validKey(k)&&['front','spine','stack'].includes(v)))return false
 }
 return data.lists.every(c=>typeof c?.id==='string'&&!!c.id&&typeof c.name==='string'&&!!c.name.trim()&&c.name.length<=60&&
  typeof c.note==='string'&&c.note.length<=1000&&keys(c.items)&&typeof c.any==='boolean'&&Array.isArray(c.rules)&&c.rules.length<=20&&
  c.rules.every(r=>r&&Object.hasOwn(ruleNames,r.test)&&typeof r.value==='string'&&r.value.length<=160&&typeof r.exclude==='boolean'))
}
export function hydrateCatalogue(){
 studio.value=undefined
 currentList.novel=currentList.comic=''
 delete previous.novel
 delete previous.comic
 catalogue.value=initial()
 broken=false
 try{
  const raw=localStorage.getItem(key)
  if(!raw)return
  const data=JSON.parse(raw)
  if(!valid(data))throw Error()
  catalogue.value=data
 }catch{broken=true;preferenceWarning.value='藏书卡与清单读取失败，原记录已保留。'}
}
function save(patch:Partial<Library>){
 if(broken){preferenceWarning.value='藏书卡格式异常，未覆盖原记录。';return false}
 try{
  const next={...catalogue.value,...patch}
  if(!valid(next))throw Error()
  saveLibraryPreference(key,next)
  catalogue.value=next
  return true
 }catch{preferenceWarning.value='藏书偏好未保存，请检查字段长度与本机存储空间。';return false}
}
export function profile(work:Work):Profile{return catalogue.value.profiles[workKey(work)]||{}}
export function seriesFor(book:{id?:string;format?:string;title:string}){
 const item=book.id&&catalogue.value.profiles[keyFor(book.format==='漫画'?'comic':'novel',book.id)]
 return item&&item.series?{name:item.series,number:item.volume||0,numbered:!!item.volume}:bookSeries(book.title)
}
export function saveProfile(work:Work,profile:Profile,related:Work[]=[]){
 const id=workKey(work),profiles={...catalogue.value.profiles}
 const data:Profile=JSON.parse(JSON.stringify(profile,(_,v)=>typeof v==='string'?v.trim()||undefined:v==null?undefined:v))
 for(const other of related){
  const k=workKey(other),p=profiles[k]
  if(k===id||!p)continue
  if(data.group&&data.preferred&&p.group===data.group&&p.preferred)profiles[k]={...p,preferred:false}
  if(data.series&&data.main&&p.series===data.series&&p.main)profiles[k]={...profiles[k],main:false}
 }
 if(Object.keys(data).length)profiles[id]=data
 else delete profiles[id]
 if(!!catalogue.value.profiles[id]?.precious===!!data.precious)return save({profiles})
 const changes=[{key:id,stamp:new Date().toISOString(),added:!!data.precious},...catalogue.value.changes||[]]
 return save({profiles,changes})
}
export function updateCollection(c:Collection,remove=false){
 const lists=catalogue.value.lists.filter(i=>i.id!==c.id)
 if(!remove)lists.push(c)
 if(!save({lists}))return false
 if(remove)for(const f of ['novel','comic'] as const)if(currentList[f]===c.id)currentList[f]=''
 return true
}
function recentDays(raw:string){const d=Date.parse(raw);return Number.isFinite(d)?Math.floor((Date.now()-d)/86400000):-1}
function check(w:Work,r:Rule){
 const isBook='format' in w,v=Number(r.value)
 switch(r.test){
  case 'state':return workState(w)===r.value
  case 'added':{const days=recentDays(w.created_at);return days>=0&&days<=v}
  case 'away':return recentDays(workRecent(w))>=v&&workState(w)==='在读'
  case 'format':return r.value==='小说'?isBook:r.value==='漫画'?!isBook:workFormat(w)===r.value
  case 'offline':return isBook?!w.source_id&&w.format!=='web'||w.chapter_count>0&&(w.downloaded||0)>=w.chapter_count:
   w.source!=='network'&&!w.mixed_source||w.count>0&&w.downloads>=w.count
  case 'plain':return isBook&&!w.cover_url
  case 'notes':return isBook&&!!w.note_count
  case 'score':return (profile(w).stars||0)>=v
  case 'series':return !!profile(w).series
  case 'treasure':return !!profile(w).precious
  case 'short':{const count=isBook?w.chapter_count:w.count;return count>0&&count<=v}
  case 'update':return isBook?!!w.fresh:!!w.new_count
  case 'finished':return isBook?w.finished===true:w.completed===1
  case 'words':return [w.title,w.author,profile(w).tags,w.category,!isBook?w.tags:''].some(t=>t?.toLocaleLowerCase().includes(r.value.trim().toLocaleLowerCase()))
 }
}
export function members<T extends Work>(works:T[],c:Collection){
 if(c.rules.length){
  const yes=c.rules.filter(r=>!r.exclude),no=c.rules.filter(r=>r.exclude)
  return works.filter(w=>!no.some(r=>check(w,r))&&(!yes.length||(c.any?yes.some(r=>check(w,r)):yes.every(r=>check(w,r)))))
 }
 const byId=new Map(works.map(w=>[workKey(w),w]))
 return c.items.flatMap(id=>byId.has(id)?[byId.get(id)!]:[])
}
export function arranged<T extends Work>(works:T[],family:Family,skip:boolean){
 if(skip)return works
 const shelf=activeList(family),p=catalogue.value[family]
 if(shelf)works=members(works,shelf)
 if(!p.manual||shelf&&!shelf.rules.length)return works
 const index=new Map(p.order.map((id,i)=>[id,i]))
 return works.slice().sort((a,b)=>(index.get(workKey(a))??Infinity)-(index.get(workKey(b))??Infinity))
}
export function automaticSort(family:Family){
 const p=catalogue.value[family]
 if(activeList(family)&&!activeList(family)?.rules.length)currentList[family]=''
 if(!p.manual)return true
 if(!save({[family]:{...p,manual:false}}))return false
 previous[family]=p
 return true
}
export function canUndo(family:Family){return !!previous[family]}
export function undoLayout(family:Family){
 const p=previous[family]
 if(!p||!save({[family]:p}))return false
 delete previous[family]
 return true
}
export function placeWorks(family:Family,works:Work[],ids:string[],change:{pose?:Pose;at?:number;fixed?:boolean;auto?:boolean}){
 const p=catalogue.value[family],selected=new Set(ids)
 let order=[...new Set([...p.order,...works.map(workKey)])]
 if(change.at!==undefined){
  // 固定槽位与被隐私策略隐藏的条目保留原位，用户输入的序号只相对可见作品。
  const shown=new Set(works.map(workKey)),pins=new Set(p.fixed)
  const movable=order.filter(k=>shown.has(k)&&!pins.has(k)),picked=movable.filter(k=>selected.has(k))
  const rest=movable.filter(k=>!selected.has(k))
  const visible=order.filter(k=>shown.has(k))
  const at=visible.slice(0,Math.max(0,change.at-1)).filter(k=>!pins.has(k)).length
  rest.splice(at,0,...picked)
  let i=0
  order=order.map(k=>shown.has(k)&&!pins.has(k)?rest[i++]:k)
 }
 const pose={...p.pose}
 if(change.pose)for(const id of ids)pose[id]=change.pose
 const fixed=change.fixed===undefined?p.fixed:change.fixed?[...new Set([...p.fixed,...ids])]:p.fixed.filter(id=>!selected.has(id))
 const next=change.auto?empty():{manual:true,order,fixed,pose}
 if(JSON.stringify(p)===JSON.stringify(next))return true
 if(!save({[family]:next}))return false
 previous[family]=p
 return true
}
