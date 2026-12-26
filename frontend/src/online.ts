import type {Book,BookDetail,Passage} from './book_types'
import type {Rating} from './privacy'

/** 阅读器和 DOM 都按 UTF-16 计数，截取定位原文时避开代理对中间的位置。
 * @param text 当前章的纯文本
 * @param offset 阅读位置在纯文本中的偏移量
 * @return 可用于换源和修订后定位的短原文，章首或无效位置不生成锚点
 * @author why
 * @date 2026/12/18
 */
export function passage(text:string,offset:number):Passage|undefined{
  if(!offset||offset>text.length)return
  const low=(i:number)=>text.charCodeAt(i)>=0xdc00&&text.charCodeAt(i)<=0xdfff
  if(low(offset))return
  const start=Math.max(0,offset-24),end=offset+32
  return {before:text.slice(start+Number(low(start)),offset),after:text.slice(offset,end-Number(low(end)))}
}
export function locatePassage(text:string,anchor:Passage,original?:number){
  const excerpt=anchor.before+anchor.after
  if(original!==undefined&&original>=anchor.before.length&&text.startsWith(excerpt,original-anchor.before.length))return original
  const pos=text.indexOf(excerpt)
  return excerpt.length>=8&&pos>=0&&text.lastIndexOf(excerpt)===pos?pos+anchor.before.length:undefined
}
export const siteStates={
  page:'入口已核对',redirect:'跳转待核对',login:'需要登录',verify:'需原站验证',unknown:'标识待核对',
  limited:'访问受限',timeout:'访问超时',unavailable:'暂不可用'
} as const
export interface SourceTest {
  state?:keyof typeof siteStates;code?:number
  level:'readable'|'connected'|'failed';stage:string;error:string;sample?:string;checked?:string
}
export interface Source {
  id:string;name:string;url:string;host:string;kind:string;enabled:boolean;builtin:boolean
  language?:string;region?:string;title?:string;note?:string;test?:SourceTest;exportable:boolean
  allow_download?:boolean;rules?:Record<string,unknown>;lan?:boolean;genres?:string[]
  rating?:Rating;declared_rating?:Rating;adult_confirmed?:boolean;paged?:boolean;categories?:string[]
  discovery?:'search'|'fixed'|'catalog';feed?:string;added?:number;checked?:string;error?:string
}
export interface RuleRow {
  index:number;name:string;kind?:string;host?:string;error:string;duplicate?:boolean
  rule?:Record<string,unknown>;checked:boolean;action:'skip'|'copy'|'update';test?:SourceTest
  targets?:{id:string;name:string;enabled:boolean;allow_download:boolean}[]
  target_revision?:string;targetId?:string;signature?:string;language?:string;rating?:Rating;genres?:string[];warnings?:string[]
}
export interface NovelResult {
  finished?:boolean|null
  url:string;title:string;author?:string;description?:string;cover_url?:string;source:string;source_name:string
  book_id?:string;removed?:boolean;latest?:string;updated?:string;language?:string;rating?:Rating;genres?:string[]
}
export interface NovelTask {
  source_id:string;rating?:Rating
  book_id:string;chapter_id:string;title:string;source_name:string;chapter:string;ordinal:number;missing:boolean;damaged:boolean;can_retry:boolean
  status:'running'|'waiting'|'done'|'paused'|'failed';error:string;chars:number
}
export interface NetworkBook extends Book {
  last_success?:string;withdrawn?:number;renamed?:number
  source_id:string;source_name:string;source_enabled:boolean;source_builtin:boolean;allow_download:boolean;downloaded:number;damaged:number;fresh:number
  current_title:string;latest:string;checked:string;follow:boolean;error:string;description:string;source_note:string
}
export type NetworkDetail=NetworkBook & BookDetail & {downloading?:boolean}
export const sourceBase=(comic:boolean)=>comic?'/comics/sources':'/novel-sources'
export const novelPath=(id:string)=>(id.startsWith('web-')?'/online-books/':'/books/')+encodeURIComponent(id)
export const friendlyError=(e:unknown)=>e instanceof Error?e.message:String(e)
export const dateLabel=(date?:string)=>date?new Date(date).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):''
export const testLabels={readable:'可阅读',connected:'可连接',failed:'未通过'}
export const kindNames:Record<string,string>={legado:'阅读 3',wikisource:'公版小说',site:'光猫规则',direct:'文件直链',opds:'OPDS',webdav:'WebDAV',wolf:'整卷 CBZ',densho:'整卷 ZIP',sss:'SSS 订阅'}
