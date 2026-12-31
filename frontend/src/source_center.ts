/** 组合只保存带类型的稳定引用。筛选、发现、批量检测和设置读取同一份来源。 */
import {computed,ref,shallowRef} from 'vue'
import {api,native} from './api'
import {friendlyError,siteStates,sourceBase,type Source,type SourceTest} from './online'
import {allPlatforms,siteFamily,siteEnabled,siteRating,setSiteAccess,recordSiteCheck,platformNotes,platformPrefs,toggleSite,type Platform} from './platforms'
import {declared,permitted,privacy,showRestricted,sourceRating,type Family,type Purpose,type Rating} from './privacy'
import {saveLibraryPreference} from './preferences_sync'

export const familyName={novel:'小说',comic:'漫画'}
export const icons=['library','book','moon','leaf','planet','flame','compass','cloud'] as const
export const colors=['pine','ocean','clay','moss','iris','ink'] as const
export interface Group{
  id:string;name:string;description:string;icon:typeof icons[number];color:typeof colors[number]
  members:string[];pin:boolean;favorite:boolean
}
export interface Entry extends Source{
  key:string;family:Family;rating:Rating;platform?:Platform
  access:'official'|'volume'|'read'|'server'
  favorite:boolean;pin:boolean;lastUsed?:string;priority:number
}
export const accessName={official:'官网阅读',volume:'整卷获取',read:'应用内阅读',server:'私人书库'}
export type Scope={mode:'default'|'groups'|'picked'|'all';keys:string[]}
export const defaultScope=():Scope=>({mode:'default',keys:[]})
export type CenterSection='browse'|'enabled'|'groups'|'feeds'|'health'|'custom'
export type CenterFilter=Family|'all'|'official'|'open'|'server'
// 只随当前窗口的返回栈传递，不写入偏好，不携带规则、地址、诊断正文或编辑草稿。
export type CenterPlace={
  query:string;page:number;top:number;ordering:string;reversed:boolean;filters:boolean;conditions:Record<string,string>
  phase:'all'|'running'|'pending'|'ready'|'failed';checked:string[];anchor:string;expanded:string;fromSettings:boolean
  groups?:{page:number;size:number;kind:string;order:string}
  feed?:{id:string;revision:string;filter:string;chosen:string[];page:number;size:number;top:number}
}
export type CenterEntry={section?:CenterSection;filter?:CenterFilter;id?:string;group?:string;place?:CenterPlace}
export type DiscoverEntry={family:Family;scope?:Scope;query?:string;submit?:boolean;purpose?:Purpose}
type Preferences={
  groups:Group[];priority:string[];favorites:string[];pins:string[];used:Record<string,string>
  defaults:Record<Family,string>;view:'grid'|'list'|'manage';size:number
}
const prefKey='inkdesk.sources'
const fresh=():Preferences=>({groups:[],priority:[],favorites:[],pins:[],used:{},defaults:{novel:'',comic:''},view:'list',size:24})
export const center=ref<Preferences>(fresh())
const catalog=shallowRef<Record<Family,Source[]>>({novel:[],comic:[]})
export const centerError=ref('')
export const centerLoading=ref(false)
export const centerVersion=ref(0)
let epoch=0
export const validKey=(v:unknown):v is string=>typeof v==='string'&&/^(novel|comic|platform):[\w.-]{1,180}$/.test(v)
const keys=(values:unknown)=>Array.isArray(values)?Array.from(new Set(values.filter(validKey))):[]
const clean=(v:unknown,n:number)=>typeof v==='string'?v.replace(/[\u0000-\u001f]/g,' ').trim().slice(0,n):''
function sanitize(raw:Partial<Group>):Group{
  return {
    id:clean(raw.id,80),name:clean(raw.name,48),description:clean(raw.description,240),
    icon:icons.find(v=>v===raw.icon)||'library',color:colors.find(v=>v===raw.color)||'pine',
    members:keys(raw.members),pin:raw.pin===true,favorite:raw.favorite===true
  }
}
export function hydrateCenter(){
  epoch++
  centerLoading.value=false
  catalog.value={novel:[],comic:[]}
  centerError.value=''
  const data=fresh()
  try{
    const raw=JSON.parse(localStorage.getItem(prefKey)||'{}')
    if(!raw||typeof raw!=='object'||Array.isArray(raw)||raw.defaults!==undefined&&
      (!raw.defaults||typeof raw.defaults!=='object'||Array.isArray(raw.defaults)))throw Error()
    const ids=new Set<string>()
    for(const value of Array.isArray(raw.groups)?raw.groups:[]){
      if(!value||typeof value!=='object')continue
      const group=sanitize(value)
      if(/^[\w-]{1,80}$/.test(group.id)&&!ids.has(group.id)&&group.name){
        data.groups.push(group)
        ids.add(group.id)
      }
    }
    // 默认组合丢失时保留失效引用，不能在下一次发现时改查全部来源。
    for(const family of ['novel','comic'] as const){
      const id=raw.defaults?.[family]
      if(id!==undefined&&id!=='')data.defaults[family]=typeof id==='string'&&/^[\w-]{1,80}$/.test(id)?id:'!missing'
    }
    for(const name of ['priority','favorites','pins'] as const)data[name]=keys(raw[name])
    for(const [id,stamp] of Object.entries(raw.used||{}))if(validKey(id)&&typeof stamp==='string')data.used[id]=stamp
    if(['grid','list','manage'].includes(raw.view))data.view=raw.view
    if([12,24,36,48,60].includes(raw.size))data.size=raw.size
  }catch{
    data.defaults={novel:'!missing',comic:'!missing'}
    centerError.value='来源偏好暂时无法读取，请重新选择搜索范围。'
  }
  center.value=data
  centerVersion.value++
}
export function saveCenter(changes:Partial<Preferences>){
  const next={...center.value,...changes}
  saveLibraryPreference(prefKey,next)
  center.value=next
}
function updateCatalog(family:Family,rows:Source[]){
  catalog.value={...catalog.value,[family]:rows}
  const ratings={...declared.value}
  for(const s of rows)ratings[family+':'+s.id]=s.declared_rating||s.rating||'unknown'
  declared.value=ratings
}
export async function loadCenter(){
  const tick=++epoch
  centerLoading.value=true
  const errors:string[]=[]
  await Promise.all((['novel','comic'] as const).map(async family=>{
    try{
      const rows=await api<Source[]>(family==='novel'?'/novel-sources':'/comics/sources/rules')
      if(tick===epoch)updateCatalog(family,rows)
    }catch(e){
      if(tick===epoch)errors.push(familyName[family]+'来源未读到。'+friendlyError(e))
    }
  }))
  if(tick===epoch){
    centerLoading.value=false
    centerError.value=errors.join(' ')
    centerVersion.value++
  }
}
export function accessType(src:Source):Entry['access']{
  if(['opds','webdav'].includes(src.kind))return 'server'
  if(['direct','wolf','densho','open-volumes'].includes(src.kind))return 'volume'
  return 'read'
}
export const hasUpdates=(s:Entry)=>s.access==='read'||s.kind==='webdav'
export const isPlatform=(s:Entry)=>!!s.platform
export const direct=(s:Entry)=>!s.platform
export const offline=(s:Entry)=>!s.platform&&!!s.allow_download
export const entries=computed<Entry[]>(()=>{
  const data=center.value
  const rank=new Map(data.priority.map((key,i)=>[key,i]))
  const favorites=new Set(data.favorites),pins=new Set(data.pins)
  const result:Entry[]=[]
  for(const family of ['novel','comic'] as const){
    for(const s of catalog.value[family]){
      const key=family+':'+s.id
      const rating=sourceRating(key,s.declared_rating||s.rating)
      const enabled=s.enabled&&(rating!=='adult'||s.adult_confirmed===true)
      result.push({...s,key,family,enabled,rating,access:accessType(s),priority:rank.get(key)??rank.size+result.length,
        favorite:favorites.has(key),pin:pins.has(key),lastUsed:data.used[key]})
    }
  }
  for(const site of allPlatforms.value){
    const key='platform:'+site.id
    result.push({...site,key,url:'',kind:'platform',family:siteFamily(site),platform:site,rating:siteRating(site),
      declared_rating:site.rating||'unknown',builtin:!site.id.startsWith('custom-'),exportable:false,
      test:siteRating(site)==='adult'?undefined:platformPrefs.value.checks[site.id],enabled:siteEnabled(site),access:'official',note:platformNotes[site.id]||site.group,
      priority:rank.get(key)??rank.size+result.length,favorite:platformPrefs.value.favorites.includes(site.id),
      pin:platformPrefs.value.pins.includes(site.id),lastUsed:data.used[key]})
  }
  return result.sort((a,b)=>Number(b.pin)-Number(a.pin)||a.priority-b.priority)
})
export const visibleEntries=computed(()=>entries.value.filter(s=>s.rating!=='adult'||showRestricted.value))
export const entryMap=computed(()=>new Map(entries.value.map(s=>[s.key,s])))
export const groups=computed(()=>[...center.value.groups].sort((a,b)=>Number(b.pin)-Number(a.pin)||Number(b.favorite)-Number(a.favorite)))
export function memberships(key:string){return groups.value.filter(group=>group.members.includes(key))}
export function getGroup(id:string){return center.value.groups.find(g=>g.id===id)}
export function newGroup(members:string[]=[],name=''):Group{
  return sanitize({id:crypto.randomUUID(),members,name})
}
/** 老组合保留隐藏引用。复制、导入和保存搜索范围都须遵守当前的入组选择。 */
export function mayJoinGroup(key:string){
  const rating=entryMap.value.get(key)?.rating||sourceRating(key)
  return rating!=='adult'||showRestricted.value&&privacy.value.allowGroups
}
export function putGroup(input:Group){
  const group=sanitize(input)
  if(!group.name)throw Error('请填写组合名称。')
  const next=[...center.value.groups]
  if(next.some(g=>g.id!==group.id&&g.name===group.name))throw Error('已有同名组合，请换个名称。')
  const index=next.findIndex(g=>g.id===group.id)
  const retained=new Set(next[index]?.members||[])
  if(group.members.some(key=>!retained.has(key)&&!mayJoinGroup(key)))throw Error('当前分级设置不允许加入这些来源，请调整成员或隐私设置。')
  if(index<0)next.push(group)
  else next[index]=group
  saveCenter({groups:next})
  return group
}
export function deleteGroup(id:string){
  saveCenter({groups:center.value.groups.filter(g=>g.id!==id)})
}
export function setDefault(family:Family,id:string){
  if(id&&!getGroup(id))throw Error('此组合已不存在。')
  saveCenter({defaults:{...center.value.defaults,[family]:id}})
}
export function joinGroup(id:string,members:string[],name=''){
  const group=id?getGroup(id):newGroup([],name)
  if(!group)throw Error('该组合已移除，来源仍在。')
  return putGroup({...group,members:[...new Set([...group.members,...members])]})
}
export function actualScope(family:Family,scope:Scope):Scope{
  if(scope.mode!=='default')return scope
  const id=center.value.defaults[family]
  return id?{mode:'groups',keys:[id]}:{mode:'all',keys:[]}
}
export function scopeName(family:Family,scope:Scope){
  const resolved=actualScope(family,scope)
  if(resolved.mode==='groups')return resolved.keys.map(id=>getGroup(id)?.name||'组合已移除').join('、')||'未选择组合'
  return resolved.mode==='picked'?'本次选择':'全部已启用'
}
export function resolveScope(family:Family,scope:Scope,purpose:Purpose,exclude?:string){
  const active=actualScope(family,scope),index=entryMap.value
  const requested=active.mode==='groups'?active.keys.flatMap(id=>getGroup(id)?.members||[]):
    active.mode==='picked'?active.keys:entries.value.map(s=>s.key)
  const members=[...new Set(requested)].map(k=>index.get(k)).filter((s):s is Entry=>!!s&&s.family===family&&s.id!==exclude)
  const allowed=members.filter(s=>s.enabled&&permitted(s.rating,purpose,active.mode==='groups'))
  return {members,active,sources:allowed.filter(direct),official:allowed.filter(isPlatform)}
}
export function recordUse(members:string[]){
  if(!members.length)return
  const used={...center.value.used},now=new Date().toISOString()
  for(const key of members)if(entryMap.value.get(key)?.rating!=='adult')used[key]=now
  saveCenter({used})
}
export function markSource(item:Entry,field:'pins'|'favorites'){
  if(item.platform)return toggleSite(field,item.id)
  const list=center.value[field]
  saveCenter({[field]:list.includes(item.key)?list.filter(key=>key!==item.key):[...list,item.key]})
}
export function moveSource(item:Entry,other:Entry){
  const order=entries.value.map(s=>s.key)
  const a=order.indexOf(item.key),b=order.indexOf(other.key)
  if(a<0||b<0||item.pin!==other.pin)return
  order.splice(a,1)
  order.splice(b,0,item.key)
  saveCenter({priority:order})
}
export async function changeSources(generation:string,items:Entry[],action:{enabled?:boolean;allow_download?:boolean;adult_confirmed?:boolean}){
  if(action.enabled&&items.some(s=>s.rating==='adult')&&(!action.adult_confirmed||items.length!==1||!showRestricted.value)){
    throw Error('请单独选择并确认要启用的成人向来源。')
  }
  const saved:string[]=[]
  try{
    for(const family of ['novel','comic'] as const){
      const ids=items.filter(s=>s.family===family&&!s.platform).map(s=>s.id)
      for(let i=0;i<ids.length;i+=500){
        const batch=ids.slice(i,i+500)
        const fresh=await api<Source[]>(sourceBase(family==='comic')+'/rules/change',{generation,ids:batch,...action})
        saved.push(...batch)
        updateCatalog(family,fresh)
      }
    }
    if(action.enabled!==undefined)for(const s of items)if(s.platform){setSiteAccess(s.platform,action.enabled,action.adult_confirmed);saved.push(s.id)}
  }catch(e){
    await loadCenter()
    throw Error((saved.length?'已更改 '+saved.length+' 项，其余请核对。':'')+friendlyError(e))
  }
  centerVersion.value++
}
export function diagnosticAction(item:Entry,issue?:string){
  const error=issue||item.test?.error||''
  if(/登录|账号|验证|付费|访问受限/.test(error))return '核对访问条件'
  if(/超时|连接|网络|证书|域名/.test(error))return '检查连接'
  if(issue)return '重试检测'
  if(item.platform)return '核对官网入口'
  if(item.access==='server')return '检查书库设置'
  return item.builtin?'更换检测关键词':'核对来源规则'
}
export function health(item:Entry){
  if(item.platform)return item.test?.state?siteStates[item.test.state]:'仅限官网'
  const test=item.test
  if(!test)return '尚未检测'
  if(test.level==='readable'&&!test.error)return '可阅读'
  if(/登录|账号/.test(test.error))return '需要登录'
  if(/验证|验证码/.test(test.error))return '需原站验证'
  if(/超时/.test(test.error))return '访问超时'
  if(/网络|连接|地址|证书|域名/.test(test.error))return '网络受限'
  if(!test.error&&test.level==='connected')return '可浏览'
  return test.level==='connected'?'部分可用':'检测失败'
}
export async function testSource(item:Entry,query:string,signal:AbortSignal,generation:string){
  if(item.platform){
    const result=await api<SourceTest>('/platforms/check',{generation,id:item.id},signal)
    if(!signal.aborted)recordSiteCheck(item.platform,result)
    return result
  }
  const result=await api<SourceTest>(sourceBase(item.family==='comic')+'/rules/test',{source:item.id,query},signal)
  const active=catalog.value[item.family].find(s=>s.id===item.id)
  if(active&&!signal.aborted){
    const test={...result,checked:result.checked||new Date().toISOString()}
    catalog.value={...catalog.value,[item.family]:catalog.value[item.family].map(s=>s===active?{...s,test}:s)}
  }
  return result
}
export function shareGroup(group:Group){
  // 只发布应用已知的公开编号。排除地址、手写规则、私人服务器及受限项。
  const members=group.members.filter(k=>{
    const s=entryMap.value.get(k)
    return s&&s.builtin&&s.access!=='server'&&s.rating!=='adult'
  })
  return {type:'GlowCat.SourceGroup',version:1,name:group.name,description:group.description,
    icon:group.icon,color:group.color,members}
}
export function readGroup(raw:string){
  if(raw.length>512*1024)throw Error('组合文件过大。')
  const data=JSON.parse(raw.replace(/^\uFEFF/,''))
  if(data?.type!=='GlowCat.SourceGroup'||data.version!==1||!Array.isArray(data.members)||
    data.members.some((k:unknown)=>!validKey(k))||!clean(data.name,48))throw Error('请选择光猫阅读导出的来源组合。')
  return sanitize({...data,id:crypto.randomUUID(),pin:false,favorite:false})
}
export async function downloadJSON(name:string,data:unknown){
  if(window.__TAURI__){
    const filename=name.replace(/[\\/:*?"<>|]/g,'_')+'.json'
    return !!await native<string|null>('save_markdown_export',{filename,body:JSON.stringify(data,null,2),format:'json'})
  }
  const blob=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=blob
  link.download=name.replace(/[\\/:*?"<>|]/g,'_')+'.json'
  link.click()
  setTimeout(()=>URL.revokeObjectURL(blob),30000)
  return true
}
