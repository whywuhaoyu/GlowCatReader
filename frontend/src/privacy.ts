/** 界面显示和新请求的边界。原件、阅读位置和下载记录不随可见性改变。 */
import {computed,ref} from 'vue'
import {flushPreferences,saveLibraryPreference} from './preferences_sync'

export type Rating='general'|'teen'|'adult'|'unknown'
export type Family='novel'|'comic'
export type Purpose='search'|'discovery'|'random'|'private'
export const ratingNames:Record<Rating,string>={general:'普通',teen:'青少年适宜',adult:'成人向',unknown:'未明确分级'}
export const ratingOptions=Object.entries(ratingNames).map(([value,label])=>({value,label}))
export type WorkPolicy={rating?:Rating;private?:boolean;hideCover?:boolean;hideTitle?:boolean;hideRecent?:boolean}
export type Privacy={
  localOnly:boolean;showAdult:boolean;search:boolean;discovery:boolean;random:boolean
  covers:'hide'|'blur'|'show';home:boolean;recent:boolean;history:boolean;notifications:boolean
  separate:boolean;allowGroups:boolean;saveHistory:boolean
  ratings:Record<string,Rating>;works:Record<string,WorkPolicy>
}
export const privacyChoices=[
  ['discovery','普通发现'],['search','普通搜索'],['random','随机发现'],
  ['allowGroups','普通来源组合'],['home','首页推荐'],['recent','最近阅读'],
  ['notifications','更新中显示书名'],['history','保留相关搜索记录'],['separate','单列到私密分组'],
] as const
const initial=():Privacy=>({
  localOnly:false,showAdult:false,search:false,discovery:false,random:false,covers:'hide',
  home:false,recent:false,history:false,notifications:false,separate:true,allowGroups:false,saveHistory:false,
  ratings:{},works:{}
})
export const privacy=ref(initial())
export const shield=ref(false)
// 沉浸阅读不中断会话，临时遮挡的时间单独排除。
export const curtainOpen=ref(false)
// 会话开关不写入书库或设备。切换书库后恢复常规模式。
export const quietReading=ref(false)
export const inPrivate=ref(false)
export const privateSearch=ref(false)
export const privacyVersion=ref(0)
export const showRestricted=computed(()=>privacy.value.showAdult&&!shield.value)
export const declared=ref<Record<string,Rating>>({})
const key='inkdesk.privacy'
const isRating=(value:unknown):value is Rating=>typeof value==='string'&&Object.prototype.hasOwnProperty.call(ratingNames,value)
const validId=(value:string)=>/^[\w.:-]{1,180}$/.test(value)&&!['__proto__','constructor','prototype'].includes(value)
export function hydratePrivacy(){
  const next=initial()
  inPrivate.value=privateSearch.value=shield.value=false
  declared.value={}
  try{
    const raw=JSON.parse(localStorage.getItem(key)||'{}')
    if(!raw||Array.isArray(raw)||typeof raw!=='object')throw Error()
    for(const k of Object.keys(next) as (keyof Privacy)[]){
      if(typeof next[k]==='boolean'&&typeof raw[k]==='boolean')Object.assign(next,{[k]:raw[k]})
    }
    if(['hide','blur','show'].includes(raw.covers))next.covers=raw.covers
    for(const [id,v] of Object.entries(raw.ratings||{}))if(validId(id)&&isRating(v))next.ratings[id]=v
    for(const [id,data] of Object.entries(raw.works||{})){
      if(!validId(id)||!data||typeof data!=='object')continue
      const item=data as WorkPolicy
      next.works[id]={rating:isRating(item.rating)?item.rating:undefined,private:item.private===true,
        hideTitle:item.hideTitle===true,hideRecent:item.hideRecent===true,hideCover:item.hideCover===true}
    }
  }catch{next.localOnly=true}
  privacy.value=next
  privacyVersion.value++
}
export async function updatePrivacy(patch:Partial<Privacy>){
  const next={...privacy.value,...patch}
  saveLibraryPreference(key,next)
  privacy.value=next
  if(!next.showAdult)inPrivate.value=false
  privacyVersion.value++
  await flushPreferences()
}
export function setWork(id:string,policy:WorkPolicy){
  return updatePrivacy({works:{...privacy.value.works,[id]:{...policy}}})
}
export function sourceRating(ref:string,fallback:Rating='unknown'):Rating{
  const type=declared.value[ref]||fallback
  if(type==='adult'||fallback==='adult')return 'adult'
  return privacy.value.ratings[ref]||type
}
export type VisibleWork={id?:string;book_id?:string;comic_id?:string;source_id?:string;source?:string;rating?:Rating;title?:string}
export function workPolicy(row:VisibleWork){
  return privacy.value.works[row.id||row.book_id||row.comic_id||'']||{}
}
export function workRating(row:VisibleWork,family:Family){
  const source=row.source_id||row.source||''
  const type=sourceRating(family+':'+source,row.rating)
  const local=workPolicy(row).rating
  return type==='adult'?'adult':local||type
}
export function privateWork(row:VisibleWork,family:Family){
  const item=workPolicy(row)
  return !!(item.private||item.hideTitle||workRating(row,family)==='adult'&&privacy.value.separate)
}
export function canShow(row:VisibleWork,family:Family,area:'recent'|'home'|'library'|'private'|'search'|'notice'|'random'|'discovery'){
  const rule=workPolicy(row),prefs=privacy.value
  const adult=workRating(row,family)==='adult'
  if(adult&&!showRestricted.value)return false
  if(area==='private')return !shield.value&&(privateWork(row,family)||adult)
  if(rule.private||rule.hideTitle||adult&&shield.value)return false
  if((area==='recent'||area==='home')&&rule.hideRecent)return false
  if(!adult)return true
  if(area==='library')return !prefs.separate
  if(area==='notice')return prefs.notifications
  if(area==='recent')return prefs.home&&prefs.recent
  return prefs[area]
}
export function coverMode(row:VisibleWork,kind:Family){
  if(workPolicy(row).hideCover)return 'hide'
  if(workRating(row,kind)==='adult')return showRestricted.value?privacy.value.covers:'hide'
  return 'show'
}
export function permitted(rating:Rating,purpose:Purpose,grouped=false){
  const prefs=privacy.value
  if(prefs.localOnly)return false
  if(rating!=='adult')return true
  if(!showRestricted.value||grouped&&!prefs.allowGroups)return false
  return purpose==='private'||prefs[purpose]
}
export function toggleShield(){
  shield.value=!shield.value
  inPrivate.value=privateSearch.value=false
  privacyVersion.value++
}
