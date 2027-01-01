/** 发现页在本次书库会话内保留结果与阅读返回位置。只把版式、读者主动选择和可选的历史写入书库。 */
import {computed,reactive,ref,shallowRef} from 'vue'
import {api} from './api'
import {compactText} from './search_text'
import {sourceLabels} from './book_shelf'
import {defaults,readTaste,type Taste} from './interests'
import {saveLibraryPreference} from './preferences_sync'
import {friendlyError,type NovelResult} from './online'
import {defaultScope,entryMap,recordUse,resolveScope,visibleEntries,type DiscoverEntry,type Entry,type Scope} from './source_center'
import {canShow,quietReading,privacy,updatePrivacy,privateSearch,workRating,workPolicy,permitted,type VisibleWork,type Family,type Purpose} from './privacy'

export const modes={folio:'封面与详情',large:'大封面',grid:'标准宫格',dense:'紧凑宫格',list:'标准列表',compact:'紧凑列表',covers:'纯封面'}
export type Mode=keyof typeof modes
export const sizes=[12,24,36,48,60]
export interface Hit extends NovelResult{
  has_next?:boolean;next_page?:boolean;local?:boolean;chapters?:number;words?:number;length?:string;fresh?:number;lastRead?:string;created?:string
  key:string;ref:string;comic_id?:string;trashed?:boolean;favorite?:boolean;mode?:string;size?:number;count?:number
  cover?:string;region?:string;version?:string;edition?:string;translator?:string;volume?:string;series?:string
  status?:string;completed?:boolean;ext?:string;alias?:string;aliases?:string[];work_id?:string
}
export interface Card {key:string;main:Hit;variants:Hit[]}
type View=Taste&{mode:Mode;size:number;columns:number;aggregate:boolean;hideStore:boolean;hideTopics:boolean;hidePick:boolean}
type Display=Record<Family,View>&{favorites:Record<string,string>;ignored:string[]}
export const emptyFilters=()=>({author:'',genre:'',language:'',status:'',source:'',local:'',length:'',region:'',kind:'',excludeRead:false})
type History={family:Family;word:string;restricted:boolean}
export const history=ref<History[]>([])
const preferences=(family:Family):View=>({...defaults(family),mode:'folio',size:24,columns:0,aggregate:true,hideStore:false,hideTopics:false,hidePick:false})
const display=():Display=>({novel:preferences('novel'),comic:preferences('comic'),favorites:{},ignored:[]})
export const views=ref<Display>(display())
const prefKey='inkdesk.discovery'
const historyKey='inkdesk.search.history'
export {compactText,searchText} from './search_text'
export function titleKey(row:Hit){
  const author=compactText(row.author),title=compactText(row.title)
  if(!author||!title||author===compactText(row.source_name)||/^(佚名|匿名|不详|未知|各作品作者|unknown|anonymous)$/.test(author)||row.mode==='folder')return row.key
  return JSON.stringify([title,author,row.language||'',row.volume||'',row.edition||row.version||'',row.translator||'',row.work_id||''])
}
export function aggregate(items:Hit[],grouped:boolean,favorites:Record<string,string>={}):Card[]{
  const result=new Map<string,Card>()
  for(const row of items){
    const key=grouped?titleKey(row):row.key
    let card=result.get(key)
    if(!card){card={key,main:row,variants:[]};result.set(key,card)}
    card.variants.push(row)
    if(favorites[key]===row.ref)card.main=row
  }
  return [...result.values()]
}
export const pageCount=(total:number,size:number)=>Math.max(1,Math.ceil(total/size))
export function pageSlice<T>(list:T[],page:number,size:number){
  const start=(Math.min(Math.max(1,page),pageCount(list.length,size))-1)*size
  return list.slice(start,start+size)
}
export function saveView(family:Family,patch:Partial<View>){
  saveDisplay({[family]:{...views.value[family],...patch}})
}
export function saveDisplay(patch:Partial<Display>){
  const value={...views.value,...patch}
  saveLibraryPreference(prefKey,value)
  views.value=value
}
export function clearHistory(restrictedOnly=false){
  const next=restrictedOnly?history.value.filter(item=>!item.restricted):[]
  saveLibraryPreference(historyKey,next)
  history.value=next
}
export async function disableHistory(restrictedOnly:boolean){
  const before=history.value,settings=privacy.value
  // 两项偏好同批写入。若本机无法保存开关，恢复原记录。书库同步失败则保留两项待重试。
  clearHistory(restrictedOnly)
  try{await updatePrivacy(restrictedOnly?{history:false}:{saveHistory:false})}
  catch(e){
    if(privacy.value===settings){
      saveLibraryPreference(historyKey,before)
      history.value=before
    }
    throw e
  }
}
function pruneHistory(keep:(entry:History)=>boolean){
  const next=history.value.filter(keep)
  if(next.length!==history.value.length){
    history.value=next
    saveLibraryPreference(historyKey,next)
  }
}
export function sensitiveTitles(family:Family,catalog:VisibleWork[]){
  const titles:{name:string;hidden:boolean}[]=[]
  for(const row of catalog){
    const flags=workPolicy(row)
    const hidden=!!(flags.private||flags.hideTitle)
    if(!hidden&&workRating(row,family)!=='adult')continue
    const name=compactText(row.title)
    if(name)titles.push({name,hidden})
  }
  return (word:string)=>{
    const term=compactText(word)
    if(!term)return ''
    let restricted=false
    for(const {name,hidden} of titles){
      if(name!==term&&!(term.length>1&&name.includes(term))&&!(name.length>1&&term.includes(name)))continue
      if(hidden)return 'omit'
      restricted=true
    }
    return restricted?'restricted':''
  }
}
export function protectHistory(family:Family,check:(word:string)=>string){
  pruneHistory(item=>item.family!==family||!check(item.word)||(item.restricted&&check(item.word)==='restricted'&&privacy.value.history))
}
function remember(family:Family,word:string,restricted:boolean){
  if(quietReading.value||!word||/https?:\/\/|[?&]\w+=/i.test(word)||privateSearch.value||!privacy.value.saveHistory||restricted&&!privacy.value.history)return
  const next=[{family,word,restricted},...history.value.filter(h=>h.word!==word||h.family!==family)].slice(0,32)
  saveLibraryPreference(historyKey,next)
  history.value=next
}
export function resetDiscovery(){
  const data=display()
  history.value=[]
  try{
    const raw=JSON.parse(localStorage.getItem(prefKey)||'{}')
    for(const family of ['novel','comic'] as const){
      const value=raw?.[family]||{}
    Object.assign(data[family],readTaste(value,family))
      if(Object.hasOwn(modes,value.mode))data[family].mode=value.mode
      if(sizes.includes(value.size))data[family].size=value.size
      if([0,4,5,6,7,8,9,10].includes(value.columns))data[family].columns=value.columns
      data[family].aggregate=value.aggregate!==false
      data[family].hideStore=value.hideStore===true
      data[family].hideTopics=value.hideTopics===true
      data[family].hidePick=value.hidePick===true
    }
    if(raw?.favorites&&typeof raw.favorites==='object')data.favorites=raw.favorites
    if(Array.isArray(raw?.ignored))data.ignored=raw.ignored.filter((v:unknown)=>typeof v==='string')
    const old=JSON.parse(localStorage.getItem(historyKey)||'[]')
    if(privacy.value.saveHistory&&Array.isArray(old))history.value=old.filter(h=>h&&['novel','comic'].includes(h.family)&&typeof h.word==='string').slice(0,32)
  }catch{ /* 保持安全默认，旧数据留待下次读取。 */ }
  views.value=data
  for(const type of ['novel','comic'] as const){sessions[type].stop();sessions[type]=newSession(type)}
}
interface Cursor {page:number;next:boolean;count:number;error:string;attempt:number;stage:string}
type Folder={name:string;url:string;ref:string}
export function newSession(family:Family){
  const labels=computed(()=>sourceLabels([],visibleEntries.value.filter(s=>s.family===family&&!s.platform)))
  const data=reactive({
    family,word:'',submitted:'',topic:'',scope:defaultScope(),purpose:'discovery' as Purpose,filter:emptyFilters(),
    order:'arrival',page:1,scroll:0,anchor:'',preview:'',expanded:'',sub:'browse' as 'browse'|'browseShop'|'random'|'official',
    matches:shallowRef<Hit[]>([]),deferred:shallowRef<Hit[]>([]),status:{} as Record<string,Cursor>,
    scopeKeys:[] as string[],pending:[] as string[],remaining:[] as string[],category:'',folderPage:1,folder:[] as Folder[],
    noTrace:false,confidential:false,volumes:false,pool:'online',running:false,searched:false,interrupted:false,warning:'',frozen:false,randomKeys:[] as string[]
  })
  type Position=Pick<typeof data,'filter'|'order'|'page'|'scroll'|'anchor'|'preview'|'randomKeys'|'pool'>
  const positions=new Map<typeof data.sub,Position>()
  const parents:{state:typeof data;positions:typeof positions;restricted:boolean;hidden:boolean}[]=[]
  const entered=new WeakSet<DiscoverEntry>()
  function consume(entry?:DiscoverEntry){
    // 从追更或下载返回时组件会重建。首次进来的自动提交只消费一次。
    if(!entry||entered.has(entry))return
    entered.add(entry)
    return entry
  }
  // 结果列表使用浅引用。以同一来源和作品地址替换命中的行，让卡片、对照页和上级目录同步更新。
  function bindShelf(item:NovelResult,id:string){
    const link=family==='novel'?{book_id:id,removed:false}:{comic_id:id,trashed:false}
    for(const state of [data,...parents.map(parent=>parent.state)]){
      for(const field of ['matches','deferred'] as const){
        const rows=state[field],index=rows.findIndex(row=>row.source===item.source&&row.url===item.url)
        if(index<0)continue
        const next=rows.slice()
        next[index]={...rows[index],...link}
        state[field]=next
      }
    }
  }
  function switchTab(tab:typeof data.sub){
    const {filter,order,page,scroll,anchor,preview,randomKeys,pool}=data
    positions.set(data.sub,{filter,order,page,scroll,anchor,preview,randomKeys,pool})
    Object.assign(data,positions.get(tab)||{filter:emptyFilters(),order:'arrival',page:1,scroll:0,anchor:'',preview:'',randomKeys:[],pool:'online'},{sub:tab})
  }
  const seen=new Set<string>()
  let version=0,controller:AbortController|undefined
  let pendingHistory=false,restricted=false,hidden=false
  // 已提交的查询只能缩小。组合、默认范围和停用状态改变后，新增成员要等下次主动搜索。
  const currentKeys=computed(()=>new Set(resolveScope(family,data.scope,data.purpose).sources
    .filter(item=>!data.category||item.categories?.includes(data.category)).map(item=>item.key)))
  const activeKeys=computed(()=>new Set(data.scopeKeys.filter(key=>currentKeys.value.has(key))))
  function reconcile(){
    const active=activeKeys.value
    if(active.size===data.scopeKeys.length)return
    pendingHistory=false
    data.scopeKeys=[...active]
    data.remaining=data.remaining.filter(key=>active.has(key))
    data.pending=data.pending.filter(key=>active.has(key))
    data.matches=data.matches.filter(row=>active.has(row.ref))
    data.deferred=data.deferred.filter(row=>active.has(row.ref))
    for(const key in data.status)if(!active.has(key))delete data.status[key]
    data.warning='搜索范围已变化，仅保留仍在范围内的结果。重新搜索后会使用当前选择。'
  }
  function historyPolicy(flag:string|null){
    if(flag==='omit')hidden=true
    if(flag==='restricted')restricted=true
    if(hidden||restricted&&!privacy.value.history)data.confidential=data.noTrace=true
    // 后续翻页也可能遇到此前没有分级的作品。随即撤回同词的普通历史。
    if((hidden||restricted)&&data.submitted){
      const term=compactText(data.submitted)
      try{pruneHistory(item=>item.family!==family||compactText(item.word)!==term||
        item.restricted&&privacy.value.history&&!hidden)}
      catch{data.warning='本次搜索不留痕。此前的同名历史未能清除，请在设置中重试。'}
    }
  }
  function stop(){
    version++
    controller?.abort();controller=undefined
    data.interrupted=data.interrupted||data.pending.length>0
    data.remaining=[...new Set([...data.pending,...data.remaining])]
    data.pending=[]
    data.running=false
  }
  function enterFolder(row:Hit){
    stop()
    parents.push({state:{...data},positions:new Map(positions),restricted,hidden})
    data.folder=[...data.folder,{name:row.title,url:row.url,ref:row.ref}]
    // 目录翻页沿用之前提交的关键词，输入框中的下一次查询还留在父页。
    data.word=row.next_page?data.submitted:''
  }
  function up(){
    const prior=parents.pop()
    if(!prior)return
    reset(true)
    Object.assign(data,prior.state)
    restricted=prior.restricted
    hidden=prior.hidden
    for(const [key,pos] of prior.positions)positions.set(key,pos)
    reconcile()
    for(const row of [...data.matches,...data.deferred])seen.add(row.key)
  }
  function reset(insideFolder=false){
    stop()
    data.folderPage=1
    if(!insideFolder){
      parents.length=0
      data.folder=[]
    }
    pendingHistory=restricted=hidden=false
    seen.clear()
    positions.clear()
    Object.assign(data,{matches:[],deferred:[],status:{},scopeKeys:[],remaining:[],topic:'',submitted:'',filter:emptyFilters(),
      noTrace:false,confidential:false,searched:false,interrupted:false,page:1,scroll:0,anchor:'',preview:'',expanded:'',warning:'',frozen:false,randomKeys:[]})
  }
  function reveal(){
    data.matches=[...data.matches,...data.deferred]
    data.deferred=[]
    data.frozen=false
  }
  function accept(item:Entry,result:Hit[],page:number,previous:Cursor,continuation:string|null){
    const incoming:Hit[]=[]
    let filtered=false
    for(const entry of result){
      if(typeof entry.url!=='string'||!entry.title)continue
      const key=item.key+'\n'+entry.url
      if(seen.has(key))continue
      const row={...entry,key,ref:item.key,source:item.id,source_name:labels.value.get(item.id)||item.name,
        language:entry.language||item.language,genres:entry.genres||item.genres,
        completed:entry.finished??entry.completed}
      const rating=workRating(row,family),flags=workPolicy(row)
      if((flags.private||flags.hideTitle)&&!hidden)historyPolicy('omit')
      else if(rating==='adult'&&!restricted)historyPolicy('restricted')
      if(!permitted(rating,data.purpose,false)){filtered=true;continue}
      seen.add(key)
      incoming.push(row)
    }
    const paged=data.category&&!item.builtin?/\{\{\s*page\s*\}\}/.test((item.rules?.glowExplore as {name:string;url:string}[]|undefined)?.find(c=>c.name===data.category)?.url.split('#')[0]||''):item.paged
    // paged 表示来源具备分页能力。本次目录可能只有一页，也可能本页恰好被全部过滤。
    const further=continuation!==null?continuation==='1':result.some(row=>row.has_next??!item.builtin)
    const next=!!paged&&page<1000&&further&&(!result.length||incoming.length>0||filtered)
    if(incoming.length){
      if(data.frozen&&(data.order!=='arrival'||data.sub==='random'||data.sub==='browse'&&(data.submitted||views.value[family].personal)))data.deferred=[...data.deferred,...incoming]
      else data.matches=[...data.matches,...incoming]
    }
    data.status[item.key]={...previous,page,error:'',stage:'',next,count:previous.count+incoming.length}
  }
  async function request(list:string[]){
    if(data.running||!list.length)return
    reconcile()
    const queue=[...new Set(list)].filter(key=>activeKeys.value.has(key))
    if(!queue.length)return
    const id=++version
    data.interrupted=false
    controller=new AbortController()
    const signal=controller.signal
    data.pending=[...queue]
    data.running=true
    const run=async()=>{
      while(id===version&&queue.length){
        const key=queue.shift()!
        if(!activeKeys.value.has(key))continue
        const previous:Cursor=data.status[key]||{page:0,next:false,count:0,error:'',attempt:1,stage:''}
        const item=entryMap.value.get(key)
        const page=previous.attempt>previous.page?previous.attempt:1
        data.status[key]={...previous,attempt:page}
        try{
          if(!item)continue
          let continuation:string|null=null
          const onHeaders=(headers:Headers)=>{
            if(id!==version||!activeKeys.value.has(key))return
            continuation=headers.get('X-GlowCat-Continue')
            historyPolicy(headers.get('X-GlowCat-History'))
          }
          const body={source:item.id,query:data.submitted,page,purpose:data.purpose,category:data.category}
          const rows=family==='novel'?await api<Hit[]>('/novel-sources/search',body,signal,onHeaders):
            await api<{error:string;items:Hit[]}>('/comics/sources/search',
              {...body,volumes:data.volumes,folder:data.folder.at(-1)?.url||''},signal,onHeaders).then(r=>{
                if(r.error)throw Error(r.error)
                return r.items
              })
          if(id!==version)return
          if(!activeKeys.value.has(key))continue
          accept(item,rows,page,previous,continuation)
        }catch(e){
          if(id!==version)return
          if(!activeKeys.value.has(key))continue
          data.status[key]={...previous,next:false,error:friendlyError(e),attempt:page,stage:data.submitted?'搜索':'读取目录'}
        }finally{
          if(id===version)data.pending=data.pending.filter(k=>k!==key)
        }
        if(queue.length)await new Promise<void>(resolve=>setTimeout(resolve,120))
      }
    }
    await Promise.all(Array.from({length:Math.min(3,queue.length)},run))
    if(id!==version)return
    data.running=false;controller=undefined
    reconcile()
    // 用户选择的来源（包括待继续的批次）全部成功后，才知道混合内容的分级。
    if(pendingHistory&&!data.remaining.length&&data.scopeKeys.every(k=>data.status[k]?.page&&!data.status[k]?.error)){
      pendingHistory=false
      if(!quietReading.value&&!data.noTrace&&!privateSearch.value&&!hidden){
        try{
          remember(family,data.submitted,restricted)
          if(!restricted)recordUse(data.scopeKeys.slice(0,24))
        }catch{data.warning='本次检索仍可继续，使用记录未能保存。'}
      }
    }
  }
  // 指定来源筛选时只续取这一家，其他来源排队位置不变，清除筛选后仍可继续。
  function mayContinue(key:string){
    if(data.filter.source&&data.filter.source!==key)return false
    const item=entryMap.value.get(key)
    const purpose=data.sub==='random'?'random':data.sub==='browseShop'?'discovery':data.purpose
    return !!item?.enabled&&permitted(item.rating,purpose)
  }
  const queued=computed(()=>data.remaining.filter(mayContinue))
  const remote=computed(()=>data.scopeKeys.filter(k=>data.status[k]?.next&&mayContinue(k)))
  async function more(){
    if(data.running)return
    reconcile()
    const batch=queued.value.slice(0,24)
    data.remaining=data.remaining.filter(k=>!batch.includes(k))
    await request(batch)
  }
  async function start(sources:Entry[],purpose:Purpose,automatic=false,policy=''){
    const inherited=data.folder.length>0&&data.noTrace
    reset(data.folder.length>0)
    data.noTrace=inherited||quietReading.value||privateSearch.value||purpose==='private'
    data.purpose=purpose
    data.submitted=data.word.trim().slice(0,160)
    data.searched=true
    // 用户未确认的检索词只进入输入框。初次精选仅访问已启用内置来源，其他来源需主动选择。
    const list=sources.filter(item=>!automatic||item.builtin&&item.access==='read')
    data.scopeKeys=[...new Set(list.map(s=>s.key))]
    data.remaining=[...data.scopeKeys]
    historyPolicy(policy)
    if(list.some(s=>s.rating==='adult'))historyPolicy('restricted')
    pendingHistory=!automatic&&list.length>0&&!data.noTrace
    await more()
  }
  async function nextRemote(){
    if(data.running||queued.value.length)return
    const list=remote.value
    for(const key of list){
      const status=data.status[key]
      status.attempt=status.page+1
    }
    data.remaining=[...data.remaining,...list]
    await more()
  }
  function retry(keys?:string[]){
    return request((keys||data.scopeKeys).filter(k=>data.status[k]?.error))
  }
  return {data,consume,bindShelf,start,stop,reset,switchTab,queued,remote,more,nextRemote,retry,reveal,reconcile,currentKeys,enterFolder,up}
}
export const sessions={novel:newSession('novel'),comic:newSession('comic')}
// 只接受当前页面确实使用的可见范围，不能凭其他页面的权限把隐藏作品带入普通书架。
export function fromReadingSection(row:VisibleWork,family:Family,section:string){
  if(section==='updates'||section==='downloads')return canShow(row,family,'notice')
  if(section!=='discover')return false
  const {sub,pool}=sessions[family].data
  return (sub==='random'||sub==='browseShop'&&pool!=='online'&&pool!=='later')&&canShow(row,family,'random')
}
export function clearSessions(){
  for(const family of ['novel','comic'] as const){
    const session=sessions[family]
    session.reset()
    Object.assign(session.data,{word:'',submitted:'',folder:[],category:'',purpose:'discovery',sub:'browse',scope:defaultScope()})
  }
}
