import {type Hit,emptyFilters,searchText} from './discovery'
import type {CoverBook} from './cover_design'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'
import {type Entry} from './source_center'
import {type Family,canShow} from './privacy'

export type Work=Book|Comic
export const itemId=(item:Hit)=>item.book_id||item.comic_id
export function workCover(r:Hit,b:Work|undefined,comic:boolean):CoverBook{
  const fallback=b?(comic?'/api/comics/cover/'+encodeURIComponent(b.id)+'?v='+encodeURIComponent(b.updated_at):'cover_url' in b?b.cover_url:null):null
  return {...b,title:r.title,author:r.author||'',source_id:r.source,source_name:r.source_name,id:itemId(r),rating:r.rating||b?.rating,
    format:b&&'format' in b?b.format:comic?'漫画':'web',tags:r.genres,cover_url:r.cover?.startsWith('data:image/jpeg;base64,')?r.cover:fallback}
}
export function workLength(r:Hit,b?:Work){
  if(r.length==='short'||r.length==='long')return r.length
  // 流式漫画的 count 是页数。只有作品目录的条目数可以用于判断篇幅。
  const chapters=r.chapters||chapterCount(b)||(r.mode==='series'?r.count:undefined)
  const large=r.words?r.words>=100000:chapters?chapters>=40:undefined
  return large===undefined?'':large?'long':'short'
}
export function shelved(row:Hit,library:Map<string,Work>){
  const id=itemId(row)
  if(!id)return false
  const book=library.get(id)
  return book?!('trashed' in book?book.trashed:book.removed):!(row.removed||row.trashed)
}
export function lastRead(book?:Work){
  return book&&('last_read' in book?book.last_read:book.last_opened_at)
}
export function chapterCount(book?:Work){
  return book&&('chapter_count' in book?book.chapter_count:book.count)
}
export function sourceFacts(row:Hit,site?:Entry){
  const facts=[row.language,row.version||row.edition,row.translator,row.volume]
  if(row.mode==='folder')facts.push('目录')
  else if(row.mode==='file')facts.push('整卷文件',row.ext)
  else if(!row.local)facts.push(site?.allow_download?'可离线':'在线阅读')
  if(row.completed!=null)facts.push(row.completed?'已完结':'连载中')
  return facts.filter(Boolean).join(' · ')
}
export const newAt=(date?:string)=>date?Date.parse(date)||0:0
export function takeShelf(books:Work[],family:Family,pool:string,flags:Record<string,string[]>,index:Map<string,Entry>,explicitList:boolean){
  const rows:Hit[]=[]
  for(const book of books){
    const comic='trashed' in book
    if(comic?book.trashed:book.removed)continue
    // 主动打开「稍后读」遵守普通书架和发现的可见性，和随机选书的开关相互独立。
    if(explicitList){
      if(!canShow(book,family,'library')||!canShow(book,family,'discovery'))continue
    }else if(!canShow(book,family,'random'))continue
    if(pool==='later'&&!(comic?book.status==='want':flags[book.id]?.includes('later')))continue
    if(pool==='forgotten'&&(!lastRead(book)||Date.now()-newAt(lastRead(book))<30*86400000))continue
    if(pool==='new'&&Date.now()-newAt(book.created_at)>14*86400000)continue
    if(pool==='fresh'&&!(comic?book.new_count:book.fresh))continue
    const ref=family+':'+(book.source_id||'local'),site=index.get(ref)
    rows.push({key:'shelf-'+book.id,ref,source:book.source_id||'',url:'',local:true,title:book.title,
      ...(comic?{comic_id:book.id,completed:book.completed==null?undefined:!!book.completed,fresh:book.new_count}:
        {book_id:book.id,completed:book.finished??undefined,latest:book.latest,description:book.description,fresh:book.fresh}),
      source_name:site?.name||(comic?'我的漫画':'我的书架'),author:book.author,rating:book.rating,language:site?.language,
      genres:[...new Set([...(site?.genres||[]),book.category||''].filter(Boolean))],
      chapters:chapterCount(book),created:book.created_at,lastRead:lastRead(book)})
  }
  return rows
}
export function matchResult(r:Hit,f:ReturnType<typeof emptyFilters>,library:Map<string,Work>,site?:Entry){
  const b=library.get(itemId(r)||'')
  const search=(parts:(string|undefined)[],q:string)=>searchText(parts.join(' ')).includes(searchText(q))
  if(f.author&&!search([r.author],f.author)||f.language&&r.language!==f.language||f.region&&r.region!==f.region||
     f.source&&r.ref!==f.source||f.genre&&!r.genres?.includes(f.genre))return false
  if(f.local&&!search([r.title,r.author,r.description,r.source_name,r.series,r.volume,r.alias,r.aliases?.toString(),r.latest,...r.genres||[]],f.local))return false
  if(f.kind==='file'&&r.mode!=='file'||f.kind==='read'&&['folder','file'].includes(r.mode||''))return false
  if(f.excludeRead&&(b?.status==='read'||b?.status==='done'||lastRead(b)))return false
  const subscribed=shelved(r,library)
  const complete=b?('favorite' in b?b.completed==null?undefined:!!b.completed:b.finished):r.completed
  const fresh=r.fresh||(b&&('new_count' in b?b.new_count:b.fresh))
  const downloaded=b&&('downloads' in b?b.downloads:b.downloaded)
  if(f.status==='shelf'&&!subscribed||f.status==='unseen'&&subscribed||f.status==='fresh'&&!fresh||
     f.status==='offline'&&(!site?.allow_download&&!downloaded&&!(r.local&&!r.source)||
       r.mode==='folder')||f.status==='done'&&!complete||f.status==='series'&&complete!==false)return false
  if(f.length&&workLength(r,b)!==f.length)return false
  return true
}
export function rotateBatch(keys:string[],previous:string[],size:number){
  const excluded=new Set(previous)
  const rest=keys.filter(k=>!excluded.has(k)),pool=rest.length>=size?rest:keys.slice()
  const take=Math.min(size,pool.length)
  for(let i=0;i<take;i++){
    const j=i+Math.floor(Math.random()*(pool.length-i))
    ;[pool[i],pool[j]]=[pool[j],pool[i]]
  }
  return pool.slice(0,take)
}
