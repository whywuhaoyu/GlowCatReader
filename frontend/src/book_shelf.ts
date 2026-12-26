/** 书籍空间的目录、排序和筛选，保持原书记录只读。 */
import {computed,ref,watch,type Ref} from 'vue'
import {saveLibraryPreference} from './preferences_sync'
import type {Category} from './material_types'
import type {Book,BookGroup} from './book_types'
import {searchText} from './search_text'
import {duplicateSets} from './book_extras'
import {bookSeries} from './book_series'
import {savedChoice,usePicture} from './cover_design'

// 按书源 ID 去重，同名副本保留可区分的短标识，搜索、筛选和换源共用同一规则。
export function sourceLabels(books:Pick<Book,'source_id'|'source_name'>[],sources:{id:string;name:string}[]=[]){
  const names=new Map<string,string>()
  for(const b of books)if(b.source_id)names.set(b.source_id,b.source_name||'网络书源')
  for(const s of sources)names.set(s.id,s.name)
  const byName=new Map<string,string[]>()
  for(const [id,name] of names){
    const ids=byName.get(name)||[]
    ids.push(id);byName.set(name,ids)
  }
  for(const [name,ids] of byName){
    if(ids.length<2)continue
    let length=8
    while(new Set(ids.map(id=>id.slice(0,length))).size<ids.length)length++
    for(const id of ids)names.set(id,name+' · '+id.slice(0,length))
  }
  return names
}

export const statusOptions=[{value:'want',label:'想读'},{value:'reading',label:'在读'},{value:'read',label:'已读'}]
export const sorts=[
  {value:'recent',label:'最近阅读'},{value:'created',label:'导入时间'},{value:'title',label:'书名'},
  {value:'author',label:'作者'},{value:'series',label:'系列与卷序'},{value:'progress',label:'阅读进度'},{value:'duration',label:'阅读时长'},
  {value:'chapter',label:'章节数'},{value:'category',label:'分类'},{value:'group',label:'分组'},{value:'format',label:'格式'},{value:'source',label:'来源'}
]
export const normalize=(text:string)=>text.toLocaleLowerCase().replace(/[\s《》]/g,'')
// 以整架图书的导入顺序编号，筛选、排序或虚拟滚动都不会让同一版本突然换号。
export function localEditionLabels(books:readonly Book[]):Map<string,string>{
  const same=new Map<string,Book[]>(),labels=new Map<string,string>()
  for(const book of books){
    if(book.source_id||book.format==='web')continue
    const key=JSON.stringify([normalize(book.title),normalize(book.author),book.format])
    const group=same.get(key)
    if(group)group.push(book)
    else same.set(key,[book])
  }
  for(const group of same.values()){
    if(group.length<2)continue
    group.sort((a,b)=>a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id))
    group.forEach((book,i)=>labels.set(book.id,'版本 '+(i+1)))
  }
  return labels
}
export const recentTime=(b:Book)=>b.last_opened_at>b.state.updated_at?b.last_opened_at:b.state.updated_at||b.last_opened_at||''
export function progressText(value:number){
  if(value>0&&value<1)return '<1%'
  if(value>99&&value<100)return '>99%'
  return Math.round(value)+'%'
}
// PDF 进度记录的是当前页号，打开末页不等于读者已确认读完。
function pendingPdfEnd(book:Book){
  return book.format==='pdf'&&book.status!=='read'&&book.progress>=100
}
export function bookProgressText(book:Book,detailed=false){
  if(pendingPdfEnd(book))return '末页'
  return detailed?preciseProgress(book.progress):progressText(book.progress)
}
export function preciseProgress(value:number){
  if(value>0&&value<.1)return '<0.1%'
  if(value>99.9&&value<100)return '>99.9%'
  return value.toFixed(1)+'%'
}
export const displayDate=(s:string)=>s?new Date(s).toLocaleDateString('zh-CN'):'未读'
export const duration=(s:number)=>s>=3600?Math.floor(s/3600)+' 时 '+Math.floor(s%3600/60)+' 分':s>=60?Math.floor(s/60)+' 分':s+' 秒'
export type Shelf='all'|'reading'|'added'|'duplicates'|'trash'|'imported'|'favorite'|'later'|'paused'
type Filter={label:string;options:{value:string;label:string}[];get:(b:Book)=>string[]}
function preference(key:string,values:string[]){
  const name='inkdesk.shelf.'+key
  const value=ref(values[0])
  try{const saved=localStorage.getItem(name);if(saved&&values.includes(saved))value.value=saved}catch{}
  watch(value,v=>{try{localStorage.setItem(name,v)}catch{}})
  return value
}
const dates=[{value:'1',label:'今天'},{value:'7',label:'近 7 天'},{value:'30',label:'近 30 天'}]
function timeBands(stamp:string){
  if(!stamp)return []
  const date=new Date(stamp).getTime(),today=new Date()
  return dates.filter(({value})=>date>=new Date(today.getFullYear(),today.getMonth(),today.getDate()+1-Number(value)).getTime()).map(o=>o.value)
}
function readingBands(book:Book){
  const stamp=recentTime(book)
  if(!stamp)return ['never']
  const bands=timeBands(stamp)
  return bands.length?bands:['earlier']
}
function coverKind(book:Book){
  const choice=savedChoice(book)
  if(usePicture(book,choice))return 'picture'
  return choice.series||choice.tone||choice.variant||choice.insteadOf?'personal':'default'
}
type Flag='pin'|'favorite'|'later'|'paused'
export function readShelfFlags():Record<string,Flag[]>{
  try{
    const stored=JSON.parse(localStorage.getItem('inkdesk.shelf.markers')||'{}')
    if(stored&&typeof stored==='object')return Object.fromEntries(Object.entries(stored).filter(([,v])=>Array.isArray(v))) as Record<string,Flag[]>
  }catch{}
  return {}
}
/** 根据书架范围和组合筛选条件生成书目，视图与排序偏好保存在本机。
 * @param books 在架书籍
 * @param trashBooks 回收站书籍
 * @param categories 书籍分类树
 * @param groups 跨分类分组
 * @return 当前可见书目、树形统计和视图操作
 * @author why
 * @date 2026/12/10
 */
export function useShelf(books:Ref<Book[]>,trashBooks:Ref<Book[]>,categories:Ref<Category[]>,groups:Ref<BookGroup[]>){
  const shelf=ref<Shelf>('all'),showTrash=computed(()=>shelf.value==='trash'),imported=ref<string[]>([])
  const importedIds=computed(()=>new Set(imported.value))
  const selectedCategory=ref('all'),selectedGroup=ref('all'),direct=ref(false),search=ref(''),filters=ref<Record<string,string[]>>({})
  const sort=preference('sort',sorts.map(o=>o.value)),direction=preference('direction',['desc','asc'])
  const sortKey=computed(()=>sort.value==='recent'&&shelf.value==='added'?'created':sort.value)
  const flags=ref(readShelfFlags())
  const marked=(b:Book,key:Flag)=>flags.value[b.id]?.includes(key)??false
  function toggleFlag(book:Book,key:Flag){
    const current=flags.value[book.id]||[]
    const next={...flags.value,[book.id]:marked(book,key)?current.filter(f=>f!==key):[...current,key]}
    if(!next[book.id].length)delete next[book.id]
    try{saveLibraryPreference('inkdesk.shelf.markers',next)}
    catch{return false}
    flags.value=next;return true
  }
  const paths=computed(()=>{
    const map=new Map(categories.value.map(c=>[c.id,c])),out=new Map<string,Category[]>()
    for(const node of categories.value){
      let c:Category|undefined=node
      const path:Category[]=[]
      while(c&&!path.includes(c)){path.unshift(c);c=map.get(c.parent_id||'')}
      out.set(node.id,path)
    }
    return out
  })
  const ancestors=(id:string|null)=>paths.value.get(id||'')||[]
  const categoryName=(id:string|null)=>ancestors(id).map(c=>c.name).join(' / ')||'未分类'
  const categoryOptions=computed(()=>[{value:'',label:'未分类'},...categories.value.map(c=>({value:c.id,label:categoryName(c.id)}))])
  const groupNames=(book:Book)=>groups.value.filter(g=>book.group_ids.includes(g.id)).map(g=>g.name).join('、')||'未分组'
  const categoryCounts=computed(()=>{
    const counts=new Map<string,number>()
    for(const b of books.value)for(const id of b.category_id?ancestors(b.category_id).map(c=>c.id):['unclassified'])counts.set(id,(counts.get(id)||0)+1)
    return counts
  })
  const sourceNames=computed(()=>sourceLabels([...books.value,...trashBooks.value]))
  const editions=computed(()=>localEditionLabels(showTrash.value?trashBooks.value:books.value))
  const library=computed(()=>showTrash.value?trashBooks.value:books.value)
  const collator=new Intl.Collator('zh-CN',{numeric:true})
  // 只有按卷序陈列或展开相应筛选时才解析题名。大书架排序期间复用每本书的解析结果。
  const volumes=computed(()=>new Map(library.value.map(book=>[book.id,bookSeries(book.title)])))
  const seriesOf=(b:Book)=>volumes.value.get(b.id)!
  const names=(values:string[])=>[...new Set(values)].filter(Boolean).sort(collator.compare).map(value=>({value,label:value}))
  const authorOptions=computed(()=>names(library.value.map(b=>b.author.trim()).filter(a=>a!=='作者未知')))
  const seriesOptions=computed(()=>names([...volumes.value.values()].filter(v=>v.numbered).map(v=>v.name)))
  const fields=computed<Record<string,Filter>>(()=>({
    status:{label:'阅读状态',options:statusOptions,get:b=>[b.status]},
    format:{label:'文件格式',options:['txt','epub','pdf','web'].map(value=>({value,label:value==='web'?'网络小说':value.toUpperCase()})),get:b=>[b.format]},
    source:{label:'来源',options:[{value:'local',label:'本地图书'},{value:'web',label:'网络书源'},{value:'offline',label:'已下载'},{value:'fresh',label:'有新章节'},
      ...Array.from(sourceNames.value,([value,label])=>({value,label}))],
      get:b=>b.source_id?['web',b.source_id,...(b.downloaded?['offline']:[]),...(b.fresh?['fresh']:[])]:['local']},
    category:{label:'书籍分类',options:categoryOptions.value,get:b=>b.category_id?ancestors(b.category_id).map(c=>c.id):['']},
    group:{label:'书籍分组',options:[{value:'',label:'未分组'},...groups.value.map(g=>({value:g.id,label:g.name}))],get:b=>b.group_ids.length?b.group_ids:['']},
    progress:{label:'阅读进度',options:['未开始','未读完','已完成'].map(label=>({value:label,label})),get:b=>[b.progress>=100&&!pendingPdfEnd(b)?'已完成':b.progress>0?'未读完':'未开始']},
    author:{label:'作者信息',options:['有作者','作者未知'].map(label=>({value:label,label})),get:b=>[b.author&&b.author!=='作者未知'?'有作者':'作者未知']},
    writer:{label:'作者',get options(){return authorOptions.value},get:b=>[b.author.trim()]},
    series:{label:'系列',get options(){return seriesOptions.value},get:b=>[seriesOf(b).name]},
    cover:{label:'书籍封面',options:[{value:'picture',label:'图片封面'},{value:'personal',label:'单独装帧'},{value:'default',label:'默认装帧'}],get:b=>[coverKind(b)]},
    created:{label:'导入时间',options:dates,get:b=>timeBands(b.created_at)},
    read:{label:'阅读时间',options:[...dates,{value:'earlier',label:'超过 30 天未读'},{value:'never',label:'从未读过'}],get:readingBands}
  }))
  const chips=computed(()=>Object.entries(fields.value).flatMap(([key,f])=>{
    const chosen=filters.value[key]
    if(!chosen?.length)return []
    // 动态作者和系列可能因资料修改不再存在，保留筛选入口供读者单独移除。
    if(key==='writer'||key==='series')return chosen.map(value=>({key,value,label:value}))
    return f.options.filter(o=>chosen.includes(o.value)).map(o=>({key,...o}))
  }))
  const recent=computed(()=>books.value.filter(b=>b.status==='reading'&&recentTime(b)&&!marked(b,'paused')).sort((a,b)=>recentTime(b).localeCompare(recentTime(a))))
  const added=computed(()=>books.value.filter(b=>timeBands(b.created_at).includes('7')))
  const duplicates=computed(()=>duplicateSets(books.value.filter(b=>!b.source_id)).flat())
  const activeGroup=computed(()=>groups.value.find(g=>g.id===selectedGroup.value))
  const visible=computed(()=>{
    const q=searchText(search.value),cat=selectedCategory.value,group=selectedGroup.value
    const source=showTrash.value?trashBooks.value:shelf.value==='reading'?recent.value:shelf.value==='added'?added.value:shelf.value==='duplicates'?duplicates.value:shelf.value==='imported'?books.value.filter(b=>importedIds.value.has(b.id)):books.value
    const checks=Object.entries(filters.value).filter(([,v])=>v.length)
    const list=source.filter(b=>{
      const tag=shelf.value
      if((tag==='favorite'||tag==='later'||tag==='paused')&&!marked(b,tag))return false
      if(cat!=='all'&&!(cat==='unclassified'?!b.category_id:direct.value?b.category_id===cat:ancestors(b.category_id).some(c=>c.id===cat)))return false
      if(group!=='all'&&!(group==='ungrouped'?!b.group_ids.length:b.group_ids.includes(group)))return false
      if(q&&![b.title,b.author,b.format,editions.value.get(b.id)||'',sourceNames.value.get(b.source_id||'')||'本地图书',categoryName(b.category_id),groupNames(b)].some(t=>searchText(t).includes(q)))return false
      return checks.every(([key,options])=>fields.value[key].get(b).some(v=>options.includes(v)))
    })
    const key=sortKey.value
    const value=(b:Book)=>key==='source'?b.source_name||'本地图书':key==='duration'?b.duration_seconds:key==='created'?b.created_at:key==='chapter'?b.chapter_count:key==='category'?categoryName(b.category_id):key==='group'?groupNames(b):key==='recent'?(showTrash.value?b.removed_at||'':recentTime(b)):b[key as 'title'|'author'|'format'|'progress']
    return list.sort((a,b)=>{
      if(!showTrash.value&&marked(a,'pin')!==marked(b,'pin'))return marked(a,'pin')?-1:1
      if(key==='series'){
        const left=seriesOf(a),right=seriesOf(b)
        return (direction.value==='asc'?1:-1)*(collator.compare(left.name,right.name)||
          collator.compare(a.author,b.author)||left.number-right.number||collator.compare(a.title,b.title))||a.id.localeCompare(b.id)
      }
      const x=value(a),y=value(b)
      return (direction.value==='asc'?1:-1)*(typeof x==='number'?x-Number(y):collator.compare(x,String(y)))||b.created_at.localeCompare(a.created_at)||a.id.localeCompare(b.id)
    })
  })
  function setSort(key:string){
    direction.value=key===sortKey.value?(direction.value==='asc'?'desc':'asc'):['title','author','series','format','category','group','source'].includes(key)?'asc':'desc'
    sort.value=key
  }
  function resetFilters(){filters.value={};search.value='';direct.value=false}
  return {sourceNames,editions,sortKey,marked,toggleFlag,shelf,showTrash,imported,selectedCategory,selectedGroup,direct,search,filters,sort,direction,ancestors,categoryName,categoryOptions,groupNames,categoryCounts,fields,chips,recent,added,duplicates,activeGroup,visible,setSort,resetFilters}
}
