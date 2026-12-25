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
const libraryKeys = new Set(['inkdesk.platforms', 'inkdesk.shelf.markers', 'inkdesk.reading.layouts', writingPosition])
const deviceKeys = [
  'inkdesk.theme', 'inkdesk.pdf.night',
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
  timer?:ReturnType<typeof setTimeout>
  saving?:Promise<void>
}
let active:Batch|undefined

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
  const raw=JSON.stringify(value)
  if(tooLarge(raw))throw new Error('单项偏好过大，请先精简。')
  localStorage.setItem(key,raw)
  syncPreference(key,value)
}

export async function hydratePreferencesFromDatabase(generation:string,restoring=false):Promise<string> {
  pausePreferenceSync()
  const remote=await api<Preferences>('/preferences')
  if(!generation||remote.generation!==generation)throw new Error('书库已经切换，请重新加载。')
  const owner=localStorage.getItem(cacheOwner)
  const unsaved=new Set<string>()
  let sameLibrary=false
  if(owner&&!restoring){
    try{
      const previous=JSON.parse(owner)
      sameLibrary=previous.generation===generation
      if(sameLibrary&&Array.isArray(previous.dirty))for(const key of previous.dirty)unsaved.add(key)
    }catch{ /* 无法确定来源时不把旧标记写进书库。 */ }
  }
  const migrate:Record<string,unknown>={}
  const deferred=new Set<string>()
  const invalid=new Set(remote.invalid)
  const firstUpgrade=!owner&&!remote.restored&&!restoring
  for(const key of [...libraryKeys,...deviceKeys]){
    const cacheKey=preferenceCacheKey(key,generation)
    const local=localStorage.getItem(cacheKey)
    const present=Object.prototype.hasOwnProperty.call(remote.items,key)
    const value=remote.items[key]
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
  const batch:Batch={generation,pending:new Map(Object.entries(migrate)),dirty:deferred}
  for(const key of batch.pending.keys())batch.dirty.add(key)
  active=batch
  try{remember(batch)}catch{warn(batch)}
  if(batch.pending.size)await flushPreferences().catch(()=>{})
  return (deferred.size?'有 '+deferred.size+' 项本机偏好格式异常或过大，原值保留在本机，未同步至书库。':'')+
    (invalid.size?'有 '+invalid.size+' 项书库偏好无法读取，已保留原记录。':'')
}

export function syncPreference(key:string,value:unknown,generation=active?.generation):void {
  const batch=active
  if(!batch||batch.generation!==generation)return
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
