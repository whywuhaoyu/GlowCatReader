/** 书桌只保留书目引用。摘录、进度、书名每次均从允许展示的当前书目读取。 */
import {shallowRef} from 'vue'
import {preferenceWarning,saveLibraryPreference} from './preferences_sync'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'
import {canShow,workRating,coverMode} from './privacy'
export {workKey as deskKey} from './catalogue'
import {workKey} from './catalogue'
import {asComicCover} from './cover_design'

/** 仅整理自动预览，书名、手工摘录和正文始终保留原文。 */
export function previewLines(text:string,heading:string){
  return text.split(/[\r\n]+/).map(line=>line.trim()).filter(line=>
    line&&line!==heading&&!/^[-—=_*~·•…━─＊\s]{4,}$/.test(line)&&
    !/^(?:本(?:文件|书|文)(?:由|来自|下载自)|(?:发布页|下载地址|最新网址|备用网址|首发网址)[：:]|(?:https?:\/\/|www\.)\S+$)/i.test(line)
  ).join('　')
}

type Desk={fixed:string[];skip:string[];categories:string[];quote:boolean}
const defaults=():Desk=>({fixed:[],skip:[],categories:[],quote:true})
const key='inkdesk.desk.v1'
export const desk=shallowRef(defaults())
let broken=false
export function hydrateDesk(){
  desk.value=defaults()
  broken=false
  try{
    const raw=localStorage.getItem(key)
    if(!raw)return
    const d=JSON.parse(raw)
    for(const field of ['fixed','skip','categories']){
      if(!Array.isArray(d[field])||d[field].some((v:unknown)=>typeof v!=='string'||!v||v.length>200))throw Error()
    }
    desk.value={fixed:[...new Set<string>(d.fixed)].slice(0,4),skip:d.skip,categories:d.categories,quote:d.quote!==false}
  }catch{broken=true;preferenceWarning.value='书桌偏好无法解析，原记录已保留。'}
}
export function saveDesk(patch:Partial<Desk>){
  const next={...desk.value,...patch}
  if(broken){preferenceWarning.value='书桌偏好无法解析，未覆盖原记录。';return false}
  try{saveLibraryPreference(key,next)}
  catch{preferenceWarning.value='未能保存书桌偏好，请检查本机可用空间。';return false}
  desk.value=next
  return true
}
export function toggleFixed(b:Book|Comic){
  const id=workKey(b),fixed=desk.value.fixed
  if(fixed.includes(id))return saveDesk({fixed:fixed.filter(v=>v!==id)})
  if(fixed.length>=4||!canShow(b,'format' in b?'novel':'comic','recent'))return false
  return saveDesk({fixed:[...fixed,id]})
}
export function deskCover(b:Book|Comic){
  if('format' in b)return b.format==='web'||b.source_id?{...b,cover_url:null}:b
  return asComicCover(b,!(b.source==='network'||b.mixed_source))
}
export function mayExcerpt(b:Book){
  return !b.removed&&!b.source_id&&b.format!=='web'&&canShow(b,'novel','recent')&&canShow(b,'novel','random')
    &&workRating(b,'novel')!=='adult'&&coverMode(b,'novel')==='show'
}
