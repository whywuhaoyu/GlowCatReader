/** 书架内容随库切换。显示和窗口习惯优先采用本设备的值。 */
import {ref} from 'vue'
import {api} from './api'
import {mergedLocations,recentLocations} from './writing_locations'

export const preferenceWarning=ref('')
function warn(batch:Batch){
  if(batch!==active)return
  let local=true
  try{
    for(const [key,expected] of batch.pending){
      const raw=localStorage.getItem(preferenceCacheKey(key,batch.generation))
      if(raw===null||raw!==expected&&raw!==JSON.stringify(expected)){local=false;break}
    }
    remember(batch)
  }catch{local=false}
  preferenceWarning.value=local?'偏好已保留在本机，尚未同步到书库。':'偏好未能同步，本机也可能无法保留最近的显示选择。'
}

// 服务端口可能随启动改变。设备缓存保留旧版分库键，入库的键固定，不携带代次。
export const writingPosition = 'inkdesk.writing.location'
export function preferenceCacheKey(key:string,generation:string) {
  return key===writingPosition ? key+'.'+generation : key
}
const libraryKeys = new Set([
  'inkdesk.platforms', 'inkdesk.shelf.markers', 'inkdesk.reading.layouts', writingPosition,
  'inkdesk.cover.design', 'inkdesk.study.v1', 'inkdesk.desk.v1', 'inkdesk.catalogue.v1', 'inkdesk.notebook.v1', 'inkdesk.sources', 'inkdesk.privacy', 'inkdesk.discovery', 'inkdesk.search.history',
])
// 这些内容只能在完整读出后修改。新一代书库重新核对，不能把失败时的空白界面写回。
const guardedKeys = new Set(['inkdesk.cover.design','inkdesk.study.v1','inkdesk.desk.v1','inkdesk.catalogue.v1','inkdesk.notebook.v1'])
const deviceKeys = [
  'inkdesk.version.seen', 'inkdesk.theme', 'inkdesk.pdf.night', 'inkdesk.appearance',
  'inkdesk.shelf.view', 'inkdesk.shelf.density', 'inkdesk.comics.view', 'inkdesk.comics.density',
  'inkdesk.reading.display', 'inkdesk.navigation-order', 'inkdesk.navigation-layout',
  'inkdesk.sidebar-collapsed', 'inkdesk.corner-style', 'inkdesk.corner-custom', 'inkdesk.font-scale',
]
const cacheOwner = 'inkdesk.preferences.owner.v1'
type Preferences = {generation:string;restored:boolean;items:Record<string,unknown>;invalid:string[]}
type Batch = {
  generation:string
  pending:Map<string,unknown>
  dirty:Set<string>
  blocked:Set<string>
  timer?:ReturnType<typeof setTimeout>
  saving?:Promise<void>
}
let active:Batch|undefined

const privacyKey='inkdesk.privacy'
const missingSources=JSON.stringify({defaults:{novel:'!missing',comic:'!missing'}})
export class PrivacyIssue extends Error{
  constructor(readonly source:'database'|'cache'){
    super(source==='database'?'书库隐私偏好损坏':'无法核实本机隐私偏好')
  }
}
const record=(value:unknown):value is Record<string,unknown>=>!!value&&typeof value==='object'&&!Array.isArray(value)
function validPrivacy(value:unknown){
  if(!record(value))return false
  const rating=(v:unknown)=>v==='general'||v==='teen'||v==='adult'||v==='unknown'
  const id=(v:string)=>/^[\w.:-]{1,180}$/.test(v)&&!['__proto__','constructor','prototype'].includes(v)
  const switches=['localOnly','showAdult','search','discovery','random','home','recent','history','notifications','separate','allowGroups','saveHistory']
  return Object.entries(value).every(([key,v])=>{
    if(key==='covers')return v==='hide'||v==='blur'||v==='show'
    if(key==='ratings')return record(v)&&Object.entries(v).every(([k,r])=>id(k)&&rating(r))
    if(key==='works')return record(v)&&Object.entries(v).every(([k,w])=>id(k)&&record(w)&&
      Object.entries(w).every(([field,rule])=>field==='rating'?rating(rule):
        ['private','hideTitle','hideCover','hideRecent'].includes(field)&&typeof rule==='boolean'))
    return switches.includes(key)&&typeof v==='boolean'
  })
}

async function readPreferences(generation:string){
  const remote=await api<Preferences>('/preferences')
  if(!generation||remote?.generation!==generation)throw new Error('书库已经切换，请重新加载。')
  if(!record(remote.items)||!Array.isArray(remote.invalid)||!remote.invalid.every(k=>typeof k==='string')||
     typeof remote.restored!=='boolean'||privacyKey in remote.items&&!validPrivacy(remote.items[privacyKey]))
    throw new Error('未能核实书库的隐私偏好，请重新加载。')
  return remote
}

// 保全原文并解除同代旧值的同步标记。避免明确重设后响应丢失，重载又把旧值写回。
function preserveLocal(key:string,generation:string){
  const raw=localStorage.getItem(key)
  if(raw!==null)localStorage.setItem(key+'.recovery.'+generation+'.'+crypto.randomUUID(),raw)
  let previous
  try{previous=JSON.parse(localStorage.getItem(cacheOwner)||'null')}catch{return}
  if(previous?.generation===generation&&Array.isArray(previous.dirty)&&previous.dirty.includes(key)){
    previous.dirty=previous.dirty.filter((item:unknown)=>item!==key)
    localStorage.setItem(cacheOwner,JSON.stringify(previous))
  }
}

export async function resetPrivacy(generation:string,issue:PrivacyIssue){
  preserveLocal(privacyKey,generation)
  if(issue.source==='database'){
    await api('/preferences/privacy-reset',{generation,confirmed:true})
  }else{
    const latest=await readPreferences(generation)
    if(latest.invalid.includes(privacyKey))throw new Error('隐私偏好状态已改变，请重新加载。')
    const saved=latest.items[privacyKey]
    const safe={...(record(saved)?saved:{}),localOnly:true,showAdult:false}
    await api('/preferences',{generation,items:{[privacyKey]:safe}})
  }
  // 同代未同步标记可能仍指向旧值，重设后以本库重新读回的偏好为准。
  const fresh=await readPreferences(generation)
  const saved=fresh.items[privacyKey]
  if(fresh.invalid.includes(privacyKey)||!record(saved)||saved.localOnly!==true)
    throw new Error('未能确认重设结果，请重新加载。')
  localStorage.setItem(privacyKey,JSON.stringify(saved))
}

function remember(batch:Batch) {
  // 只登记未确认的键，内容仍保存在原有键中。正常刷新不能丢掉尚在防抖窗口内的编辑。
  localStorage.setItem(cacheOwner,JSON.stringify({generation:batch.generation,dirty:[...batch.dirty]}))
}

export function pausePreferenceSync() {
  clearTimeout(active?.timer)
  active=undefined
  preferenceWarning.value=''
}

// 与本机接口的单项限制一致。超限或格式错误的旧偏好不能阻断其他书目和设置的读取。
const preferenceLimit=512*1024
function tooLarge(raw:string){
  return raw.length>preferenceLimit&&Array.from(raw).length>preferenceLimit
}

export function saveLibraryPreference(key:string,value:unknown) {
  if(active?.blocked.has(key)){
    preferenceWarning.value='这项书库偏好损坏，已停止保存并保留原记录。'
    throw new Error(preferenceWarning.value)
  }
  const raw=JSON.stringify(value)
  if(tooLarge(raw))throw new Error('单项偏好过大，请先精简。')
  localStorage.setItem(key,raw)
  syncPreference(key,value)
}

export let freshLibrary=false
export async function hydratePreferencesFromDatabase(generation:string,restoring=false):Promise<string> {
  pausePreferenceSync()
  const remote=await readPreferences(generation)
  if(remote.invalid.includes(privacyKey))throw new PrivacyIssue('database')
  const owner=localStorage.getItem(cacheOwner)
  const unsaved=new Set<string>()
  let sameLibrary=false,unknownOwner=false
  if(owner!==null&&!restoring){
    try{
      const previous=JSON.parse(owner)
      if(!previous||typeof previous.generation!=='string'||!Array.isArray(previous.dirty)||
         !previous.dirty.every((key:unknown)=>typeof key==='string'))throw Error()
      sameLibrary=previous.generation===generation
      if(sameLibrary)for(const key of previous.dirty)unsaved.add(key)
    }catch{unknownOwner=true}
  }
  const migrate:Record<string,unknown>={}
  const deferred=new Set<string>()
  const invalid=new Set(remote.invalid)
  const blocked=new Set([...invalid].filter(key=>guardedKeys.has(key)))
  const firstUpgrade=!owner&&!remote.restored&&!restoring
  freshLibrary=firstUpgrade&&Object.keys(remote.items).length===0&&!remote.invalid.length
  const localPrivacy=localStorage.getItem(privacyKey)
  if(unknownOwner&&localPrivacy!==null&&localPrivacy!==JSON.stringify(remote.items[privacyKey]))
    throw new PrivacyIssue('cache')
  // 同库待同步的限制或升级前的本机限制不可静默丢失。先核对，异常时不改任何缓存。
  if(unsaved.has(privacyKey)||!(privacyKey in remote.items)&&localPrivacy!==null&&(firstUpgrade||sameLibrary)){
    try{
      if(!localPrivacy||tooLarge(localPrivacy)||!validPrivacy(JSON.parse(localPrivacy)))throw Error()
    }catch{throw new PrivacyIssue('cache')}
    unsaved.add(privacyKey)
  }
  for(const key of [...libraryKeys,...deviceKeys]){
    const cacheKey=preferenceCacheKey(key,generation)
    const local=localStorage.getItem(cacheKey)
    const present=Object.prototype.hasOwnProperty.call(remote.items,key)
    const value=remote.items[key]
    if(blocked.has(key)){
      // 同库允许查看本机副本。旧库缓存绝不用于新书库，也不参与迁移或自动重试。
      if(!sameLibrary&&local!==null){
        if(unknownOwner||!owner)preserveLocal(cacheKey,generation)
        localStorage.removeItem(cacheKey)
      }
      if(sameLibrary&&unsaved.has(key))deferred.add(key)
      continue
    }
    if(libraryKeys.has(key)){
      // 旧版光标只有同代的本机记录，首次打开时保留它。下次离开编辑器再同步筛选过的数值。
      if(key===writingPosition){
        if(unsaved.has(key)&&local!==null){
          try{
            const positions=recentLocations(JSON.parse(local),preferenceLimit)
            if(positions)migrate[key]=positions
            else deferred.add(key)
          }catch{deferred.add(key)}
        }else if(present){
          const positions=local&&!restoring?mergedLocations(value,local):value
          localStorage.setItem(cacheKey,JSON.stringify(positions))
        }
        continue
      }
      if(key==='inkdesk.sources'){
        // 失效范围只留在本机，不让首次升级或同代待同步值把默认范围扩大到全部。
        if(invalid.has(key)||!present&&local===missingSources&&(sameLibrary||firstUpgrade)){
          if(local!==missingSources){
            if(unsaved.has(key))preserveLocal(key,generation)
            localStorage.setItem(cacheKey,missingSources)
          }
          continue
        }
        if(local===missingSources)unsaved.delete(key)
      }
      if(local!==null&&(unsaved.has(key)||!present&&firstUpgrade&&!invalid.has(key))){
        if(tooLarge(local))deferred.add(key)
        else try{migrate[key]=JSON.parse(local)}catch{deferred.add(key)}
      }else if(present)localStorage.setItem(cacheKey,JSON.stringify(value))
      else localStorage.removeItem(cacheKey)
    }else{
      // 同一书库可能在不同端口启动，已确认的旧缓存不能盖过最近一次同步。
      // 换库时仍优先采用本机显示偏好，并沿用现有偏好接口，后续重开才能保持一致。
      const stored=typeof value==='string'?value:JSON.stringify(value)
      if(present&&(local===null||sameLibrary&&!unsaved.has(key))){
        if(local!==stored)localStorage.setItem(key,stored)
      }else if(local!==null&&(unsaved.has(key)||!invalid.has(key)&&local!==stored)&&!tooLarge(local)){
        if(key.endsWith('.view')||key.endsWith('.density'))migrate[key]=local
        else try{migrate[key]=JSON.parse(local)}catch{migrate[key]=local}
      }
    }
  }
  const batch:Batch={generation,pending:new Map(Object.entries(migrate)),dirty:deferred,blocked}
  for(const key of batch.pending.keys())batch.dirty.add(key)
  active=batch
  try{remember(batch)}catch{warn(batch)}
  if(batch.pending.size)await flushPreferences().catch(()=>{})
  if(batch.dirty.has(privacyKey)){
    pausePreferenceSync()
    throw new Error('隐私偏好尚未同步到书库，请重新加载。')
  }
  return (deferred.size?'有 '+deferred.size+' 项本机偏好格式异常或过大，原值保留在本机，未同步至书库。':'')+
    (invalid.size?'有 '+invalid.size+' 项书库偏好无法读取，已保留原记录。':'')
}

export function syncPreference(key:string,value:unknown,generation=active?.generation):void {
  const batch=active
  if(!batch||batch.generation!==generation||batch.blocked.has(key))return
  batch.pending.set(key,value)
  batch.dirty.add(key)
  try{remember(batch)}catch{warn(batch)}
  clearTimeout(batch.timer)
  batch.timer=setTimeout(()=>{if(active===batch)void flushPreferences().catch(()=>{})},400)
}

export async function flushPreferences():Promise<void> {
  const batch=active
  if(!batch)return
  clearTimeout(batch.timer)
  while(batch.saving)await batch.saving
  if(active!==batch||!batch.pending.size)return
  const items=Object.fromEntries(batch.pending)
  batch.pending.clear()
  const controller=new AbortController()
  const timer=setTimeout(()=>controller.abort(),6000)
  // 只裁剪发送的副本。请求失败时，完整的本机记录仍用于重试和核对。
  const outgoing=writingPosition in items
    ? {...items,[writingPosition]:recentLocations(items[writingPosition],preferenceLimit)}
    : items
  batch.saving=api('/preferences',{generation:batch.generation,items:outgoing},controller.signal).then(()=>{
    if(active!==batch)return
    for(const key of Object.keys(items))if(!batch.pending.has(key))batch.dirty.delete(key)
    remember(batch)
    if(!batch.pending.size)preferenceWarning.value=''
  }).catch(error=>{
    if(active!==batch)return
    for(const [key,value] of Object.entries(items))if(!batch.pending.has(key))batch.pending.set(key,value)
    warn(batch)
    throw error
  }).finally(()=>{clearTimeout(timer);batch.saving=undefined})
  await batch.saving
}
