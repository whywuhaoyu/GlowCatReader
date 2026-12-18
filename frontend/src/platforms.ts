/** 官网只保留平台目录和标签状态。网页、地址参数及登录会话由各自的 WebView2 管理。 */
import {computed, ref} from 'vue'
import sites from '../../desktop/platforms.json'
import {native} from './api'
import {syncPreference} from './preferences_sync'

export type Platform={id:string;name:string;host:string;path?:string;group:string;language?:string;browser?:boolean}
type PlatformTab={id:number;site:Platform;host:string;status:string}
type Pinned={favorites:string[];pins:string[];hidden:string[];order:string[];added:Platform[]}
export const platformTabs=ref<PlatformTab[]>([])
export const activePlatform=ref(0)
export const currentPlatform=computed(()=>platformTabs.value.find(t=>t.id===activePlatform.value))
const key='inkdesk.platforms'
let serial=0
const initialPrefs=():Pinned=>({favorites:['qidian','fanqie'],pins:[],hidden:[],order:[],added:[]})
const prefs=ref<Pinned>(initialPrefs())
export const platformPrefs=computed(()=>prefs.value)
export const platformHints:Record<string,string>={
  qidian:'遇到验证或空白页时，可用浏览器登录。',
  linovel:'如果网页长时间未加载，可用浏览器打开。',
  webtoon:'部分网络或地区无法访问，可用浏览器重试。'
}
export const platformNotes:Record<string,string>={
  qidian:'从官网登录后进入「我的书架」阅读，订阅按原站账号处理。',
  fanqie:'支持打开作品阅读页。网页版书架与手机同步能力以平台实际提供为准。',
  ciweimao:'请在系统浏览器登录、加入书架和阅读。',
  sf:'登录后通过「火袋」收藏。部分章节需使用官方客户端。',
  dream:'官网支持电脑登录、书架及订阅。',
  linovel:platformHints.linovel,
  webtoon:platformHints.webtoon
}

/** 自定义平台只保存官网域名，避免把回调参数或私有链接写进偏好和备份。
 * @param value 用户填写的域名或官方首页地址
 * @return 通过 HTTPS 入口检查的标准域名
 * @author why
 * @date 2026/12/18
 */
function publicHome(value:string){
  const url=new URL(value.includes('://')?value:'https://'+value)
  if(url.protocol!=='https:'||url.port||url.username||url.password||url.search||url.hash||
     !/^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$/i.test(url.hostname)||
     /\.(local|lan|internal|localhost)$/i.test(url.hostname)||url.pathname!=='/')
    throw new Error('请只填写公开 HTTPS 官网域名，不包含登录信息、路径、端口或参数。')
  return url.hostname
}
export function hydratePlatforms(){
  prefs.value=initialPrefs()
  try{
    const saved=JSON.parse(localStorage.getItem(key)||'null')
    if(!saved)return
    for(const field of ['favorites','pins','hidden','order'] as const)
      if(Array.isArray(saved[field]))prefs.value[field]=saved[field].filter((id:unknown)=>typeof id==='string')
    prefs.value.added=[]
    for(const site of Array.isArray(saved.added)?saved.added:[]){
      try{if(site?.id?.startsWith('custom-')&&typeof site.name==='string'&&publicHome(site.host)===site.host)
        prefs.value.added.push(custom(site.name,site.host,!!site.language))}catch{}
    }
  }catch{}
}
function custom(name:string,host:string,comic:boolean):Platform{
  return {id:'custom-'+(comic?'comic-':'novel-')+host,name:name.trim().slice(0,40),host,group:'我的平台',language:comic?'自定义':'',browser:true}
}
function save(){
  const data=JSON.stringify(prefs.value)
  localStorage.setItem(key,data)
  syncPreference(key,JSON.parse(data))
}
export const platforms=computed<Platform[]>(()=>{
  const {pins,order,added}=prefs.value
  const rank=(id:string)=>order.includes(id)?order.indexOf(id):order.length
  return [...sites,...added].sort((a,b)=>Number(pins.includes(b.id))-Number(pins.includes(a.id))||rank(a.id)-rank(b.id))
})
export function addPlatform(name:string,url:string,comic:boolean){
  const site=custom(name,publicHome(url.trim()),comic)
  if(!site.name)throw new Error('请填写平台名称。')
  if(platforms.value.some(p=>p.host===site.host&&!!p.language===comic))throw new Error('这个站点已经在目录中，可在管理中查看。')
  prefs.value.added.push(site)
  save()
}
export function toggleSite(field:'favorites'|'hidden'|'pins',id:string){
  const list=prefs.value[field]
  prefs.value[field]=list.includes(id)?list.filter(v=>v!==id):[...list,id]
  save()
}
export function moveSite(id:string,other:string){
  if(prefs.value.pins.includes(id)!==prefs.value.pins.includes(other))return
  const order=platforms.value.map(p=>p.id)
  const a=order.indexOf(id),b=order.indexOf(other)
  if(a<0||b<0)return
  order[a]=other;order[b]=id
  prefs.value.order=order
  save()
}
export function openExternal(url:string){
  if(window.__TAURI__)return native('open_web_link',{url})
  window.open(url,'_blank','noopener,noreferrer')
  return Promise.resolve()
}
export const homeUrl=(site:Platform)=>'https://'+site.host+(site.path||'/')
export async function openPlatform(site:Platform){
  if(site.browser||!window.__TAURI__)return openExternal(homeUrl(site))
  const id=++serial
  platformTabs.value.push({id,site,host:'',status:'loading'})
  activePlatform.value=id
  try{await native('platform_tab',{action:'open',id,platform:site.id})}
  catch{const tab=platformTabs.value.find(t=>t.id===id);if(tab)tab.status='unavailable'}
}
export async function clearPlatforms(){
  const hadTabs=platformTabs.value.length
  activePlatform.value=0
  platformTabs.value=[]
  if(hadTabs&&window.__TAURI__)await native('platform_tab',{action:'clear',id:0})
}
