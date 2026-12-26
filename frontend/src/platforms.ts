/** 官网只保留平台目录和标签状态。网页、地址参数及登录会话由各自的 WebView2 管理。 */
import {computed, ref} from 'vue'
import sites from '../../desktop/platforms.json'
import {native} from './api'
import {siteStates,type SourceTest} from './online'
import {privacy,sourceRating,showRestricted,type Family,type Rating} from './privacy'
import {saveLibraryPreference} from './preferences_sync'

export type Platform={id:string;name:string;host:string;path?:string;group:string;language?:string;browser?:boolean;family?:Family;rating?:Rating;genres?:string[]}
type PlatformTab={id:number;site:Platform;host:string;status:string}
type Pinned={checks:Record<string,SourceTest>;allowed:string[];confirmed:string[];favorites:string[];pins:string[];hidden:string[];order:string[];added:Platform[]}
export const platformTabs=ref<PlatformTab[]>([])
export const activePlatform=ref(0)
export const currentPlatform=computed(()=>platformTabs.value.find(t=>t.id===activePlatform.value))
const key='inkdesk.platforms'
let serial=0
const initialPrefs=():Pinned=>({checks:{},allowed:[],confirmed:[],favorites:['qidian','fanqie'],pins:[],hidden:[],order:[],added:[]})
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
    for(const field of ['favorites','pins','hidden','order','allowed','confirmed'] as const)
      if(Array.isArray(saved[field]))prefs.value[field]=saved[field].filter((id:unknown)=>typeof id==='string')
    // 仅从内置编号恢复简短检测状态。禁止导入保存页头、重定向地址或网页内容。
    for(const site of sites){
      const result=saved.checks?.[site.id]
      if(siteRating(site as Platform)==='adult'||!result||!Object.hasOwn(siteStates,result.state)||!Number.isFinite(Date.parse(result.checked)))continue
      const state=result.state as keyof typeof siteStates
      prefs.value.checks[site.id]={
        state,code:Number.isInteger(result.code)?result.code:0,level:state==='page'?'connected':'failed',
        stage:'官网入口',checked:result.checked,error:state==='page'?'':siteStates[state],
        sample:state==='page'?'只核对入口，登录及阅读以官网为准。':''
      }
    }
    prefs.value.added=[]
    for(const site of Array.isArray(saved.added)?saved.added:[]){
      try{if(site?.id?.startsWith('custom-')&&typeof site.name==='string'&&publicHome(site.host)===site.host)
        prefs.value.added.push(custom(site.name,site.host,!!site.language))}catch{}
    }
  }catch{}
}
export function siteFamily(site:Platform):Family{return site.family||(site.language?'comic':'novel')}
export function siteEnabled(site:Platform){
  return !prefs.value.hidden.includes(site.id)&&prefs.value.allowed.includes(site.id)&&
    (siteRating(site)!=='adult'||showRestricted.value&&prefs.value.confirmed.includes(site.id))
}
export function siteRating(site:Platform){return sourceRating('platform:'+site.id,site.rating)}
export function mayOpenSite(site:Platform){
  return !privacy.value.localOnly&&!prefs.value.hidden.includes(site.id)&&(siteRating(site)!=='adult'||siteEnabled(site))
}
export function recordSiteCheck(site:Platform,result:SourceTest){
  if(siteRating(site)==='adult'||!result.state)return
  prefs.value.checks[site.id]={state:result.state,code:result.code,level:result.level,
    stage:'官网入口',checked:result.checked,error:result.error,sample:result.sample}
  save()
}
export function setSiteAccess(site:Platform,enabled:boolean,confirmed=false){
  const data=prefs.value
  data.hidden=data.hidden.filter(id=>id!==site.id)
  data.allowed=data.allowed.filter(id=>id!==site.id)
  data.confirmed=data.confirmed.filter(id=>id!==site.id)
  if(enabled&&siteRating(site)==='adult'&&showRestricted.value&&confirmed)data.confirmed.push(site.id)
  if(enabled&&(siteRating(site)!=='adult'||data.confirmed.includes(site.id)))data.allowed.push(site.id)
  if(!enabled)data.hidden.push(site.id)
  if(siteRating(site)==='adult')delete data.checks[site.id]
  save()
}
function custom(name:string,host:string,comic:boolean):Platform{
  return {id:'custom-'+(comic?'comic-':'novel-')+host,name:name.trim().slice(0,40),host,group:'我的平台',family:comic?'comic':'novel',language:comic?'自定义':'',browser:true}
}
function save(){
  const data=JSON.stringify(prefs.value)
  saveLibraryPreference(key,JSON.parse(data))
}
export const allPlatforms=computed<Platform[]>(()=>{
  const {pins,order,added}=prefs.value
  const rank=(id:string)=>order.includes(id)?order.indexOf(id):order.length
  return [...sites as Platform[],...added].sort((a,b)=>Number(pins.includes(b.id))-Number(pins.includes(a.id))||rank(a.id)-rank(b.id))
})
export const platforms=computed(()=>allPlatforms.value.filter(site=>siteRating(site)!=='adult'||siteEnabled(site)))
export function addPlatform(name:string,url:string,comic:boolean){
  const site=custom(name,publicHome(url.trim()),comic)
  if(!site.name)throw new Error('请填写平台名称。')
  if(allPlatforms.value.some(p=>p.host===site.host&&(siteFamily(p)==='comic')===comic))throw new Error('这个站点已经在目录中，可在管理中查看。')
  prefs.value.added.push(site)
  prefs.value.allowed.push(site.id)
  save()
  return site.id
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
  if(privacy.value.localOnly)return Promise.reject(Error('仅本地模式下不打开外部链接。'))
  if(window.__TAURI__)return native('open_web_link',{url})
  window.open(url,'_blank','noopener,noreferrer')
  return Promise.resolve()
}
export const homeUrl=(site:Platform)=>'https://'+site.host+(site.path||'/')
export async function openPlatform(site:Platform){
  if(privacy.value.localOnly)throw Error('仅本地模式下不打开外部平台。')
  if(!mayOpenSite(site))throw Error('请在来源中心先启用这个平台。')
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
