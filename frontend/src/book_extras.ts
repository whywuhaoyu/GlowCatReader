/** 书架详情和版本对照共用的本机资料。 */
import type {Book, BookGroup} from './book_types'
import {api} from './api'

export interface BookSummary {
  id:string; filename:string; size_bytes:number|null; chapter_count:number
  bookmark_count:number; annotation_count:number; duration_seconds:number
  today_seconds:number; week_seconds:number; session_count:number; error:string
}

export async function bookSummaries(generation:string,ids:string[],signal:AbortSignal){
  const result:BookSummary[]=[]
  for(let i=0;i<ids.length;i+=2000){
    const batch=await api<{items:BookSummary[]}>('/books/summary',{generation,book_ids:ids.slice(i,i+2000)},signal)
    result.push(...batch.items)
  }
  return result
}
export function formatBytes(bytes:number|null){
  if(bytes==null)return '大小未知'
  if(bytes<1024)return bytes+' B'
  return bytes<1048576?(bytes/1024).toFixed(1)+' KB':(bytes/1048576).toFixed(2)+' MB'
}
export function timeRead(value:number){
  const hours=Math.floor(value/3600),minutes=Math.floor(value%3600/60)
  return hours?hours+' 小时 '+minutes+' 分钟':minutes?minutes+' 分钟':value+' 秒'
}
export function groupNames(book:Book,groups:BookGroup[]){
  return groups.filter(group=>book.group_ids.includes(group.id)).map(group=>group.name).join('、')||'未分组'
}

// 只用于筛选待核对的版本。保留书名中的数字和副标题，避免误把续集归为同一本。
function versionKey(title:string){
  let clean=title.normalize('NFKC').toLowerCase().trim()
    .replace(/\.(?:txt|epub|pdf)$/i,'')
    .replace(/^(?:[\w.-]+\.(?:com|net|org|cn)@|[【\[][^】\]]*(?:网|论坛|书吧)[^】\]]*[】\]])\s*/,'')
    .replace(/\s*作者\s*[:：].*$/,'')
    .replace(/[\s《》“”]/g,'')
  const suffix=/[_·⊙◎-]*(?:[【\[(]?(?:第?\d+[-~至—_]第?\d+[章卷回]?|已?完结(?:版)?|精校(?:版)?|完整版|校对版|无删减(?:版)?|修订版|搜书吧)[】\])]?|\(\d+\))$/
  // 文件名常叠加多个后缀，例如「(1-300章)精校版[搜书吧]」。
  while(suffix.test(clean))clean=clean.replace(suffix,'')
  return clean
}
/** 根据书名查找需要人工对比的版本，原书与阅读记录保持独立。
 * @param books 当前有效书籍
 * @return 含至少两个候选版本的书籍组
 * @author why
 * @date 2026/12/10
 */
export function duplicateSets(books:Book[]):Book[][]{
  const sets=new Map<string,Book[]>()
  for(const book of books){
    if(book.removed)continue
    const key=versionKey(book.title)
    if(!key)continue
    const group=sets.get(key)
    if(group)group.push(book)
    else sets.set(key,[book])
  }
  return [...sets.values()].filter(group=>group.length>1)
}
