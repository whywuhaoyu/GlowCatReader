/** 按书库保存分类型默认方案与单本选择。图片和原书始终沿用书库自己的记录。 */
import {shallowRef} from 'vue'
import type {Comic} from './comic_pages'
import type {Book} from './book_types'
import {canShow,coverMode,workRating,type Family,type VisibleWork} from './privacy'
import {seriesFor} from './catalogue'
import {flushPreferences,saveLibraryPreference} from './preferences_sync'

export type CoverBook = VisibleWork & Pick<Book,'title'|'author'|'source_name'|'cover_url'> &
  Partial<Pick<Book,'id'|'sha256'|'cover_sha256'>> & {
    format: Book['format']|'漫画'|'手稿'
    tags?:string | string[]
    category?:string;removed?:boolean;trashed?:number
  }

export const seriesNames = {
  coast:'海岸书房', stitched:'古籍线装', gilt:'藏金精装', petal:'花卉图谱',
  transit:'站台文库', skyline:'城市剪影', jazz:'唱片海报', orbit:'星空测绘',
  trails:'山野地图', bamboo:'竹林剑影', noir:'暗室推理', prism:'构成主义',
  manuscript:'手稿拾页', panels:'黑白分镜', burst:'原色漫画',
  wash:'松烟山水', atrium:'书窗午后', clock:'机械曙光', folio:'铅字索引', citadel:'远征城堡',
  tide:'潮汐套印', nautical:'航海图志', quay:'港湾构成',
  woodcut:'海岸木刻',reeds:'芦花铜版',horizon:'地平线',
  tram:'港町电车',whale:'鲸跃星河',speech:'对白小剧场',reel:'逐格胶片',
}
export type Series = keyof typeof seriesNames
export const allSeries = Object.keys(seriesNames) as Series[]

// 由浅至深的纸色和布面色。每套均给出相配的文字、图案与点色，避免任意调色失去对比度。
export const tones = {
  jade:{name:'玉版',colors:['#e4eadd','#1e433b','#73978a','#be563f']},
  ochre:{name:'杏黄',colors:['#f8dea4','#452d25','#a36939','#c3492c']},
  stone:{name:'素纸',colors:['#f5f0e1','#2b3333','#808b8b','#b4492d']},
  blue:{name:'浅蓝',colors:['#d9e7eb','#193955','#6491a7','#c95738']},
  rose:{name:'藕荷',colors:['#f3d8d2','#562638','#b16c73','#b24535']},
  mint:{name:'松石',colors:['#145449','#fff2d0','#8dbeb0','#e2b270']},
  plum:{name:'紫檀',colors:['#67344c','#fff1d3','#cb8994','#f3c674']},
  bronze:{name:'赤陶',colors:['#9b422e','#fff1da','#e7a17a','#f8d583']},
  night:{name:'靛夜',colors:['#1c304e','#faf0d2','#6995b5','#f1be72']},
  soot:{name:'玄墨',colors:['#25282b','#fff6dc','#93998b','#f88e58']},
} as const
export type Tone = keyof typeof tones
export const allTones = Object.keys(tones) as Tone[]
const printRun:Record<Series,Tone[]>={
  coast:['jade','ochre','stone','blue','rose','mint','plum','bronze','night','soot'],
  stitched:['night','mint','soot','jade','bronze'],
  gilt:['mint','night','plum','bronze','soot'],
  petal:['jade','rose','stone','mint','plum'],
  transit:['stone','jade','blue','rose','ochre'],
  skyline:['blue','ochre','jade','night','rose'],
  jazz:['bronze','soot','ochre','stone','mint'],
  orbit:['night','soot','plum','mint','blue'],
  trails:['stone','jade','blue','ochre','mint'],
  bamboo:['jade','stone','mint','soot','blue'],
  noir:['soot','night','bronze','plum','mint'],
  prism:['ochre','stone','blue','rose','bronze'],
  manuscript:['stone','jade','ochre','rose','blue'],
  panels:['stone','soot','blue','jade'],
  burst:['ochre','rose','blue','bronze','plum'],
  wash:['stone','jade','blue','rose','night'],
  atrium:['jade','rose','blue','ochre','stone'],
  clock:['soot','night','bronze','ochre','mint'],
  folio:['stone','ochre','blue','jade','rose','soot'],
  citadel:['night','plum','soot','mint','blue'],
  tide:['stone','blue','jade','night','mint'],
  nautical:['stone','blue','ochre','jade'],
  quay:['mint','night','soot','bronze','plum','stone'],
  woodcut:['stone','blue','stone','jade','mint'],
  reeds:['stone','jade','ochre','stone','blue'],
  horizon:['soot','stone','night','mint','blue'],
  tram:['stone','blue','jade','ochre','rose'],
  whale:['night','mint','blue','stone','plum'],
  speech:['ochre','jade','blue','rose','bronze'],
  reel:['soot','stone','blue','ochre','jade'],
}
export type CoverChoice = {
  series?:Series;tone?:Tone;variant?:number;insteadOf?:string
  edition?:number;print?:number;volume?:number;imprint?:string;thickness?:number
  locked?:boolean;photo?:boolean;zoom?:number;focusX?:number;focusY?:number;exposure?:number
  font?:'song'|'hei'|'kai';authorFont?:'song'|'hei'|'kai';scale?:number;tracking?:number
  paper?:string;ink?:string;material?:'cloth'|'paper'|'hide';frame?:boolean
  belt?:string;memo?:string;ribbon?:boolean;spine?:string
}
export type CoverTemplate={name:string;choice:CoverChoice}
export type WorkshopBook=CoverBook&{id:string;cover_previous?:boolean;has_custom?:boolean;has_cover_page?:boolean;
  cover_source?:'page'|'original'|'custom';cover_revision?:string}
type Defaults=Partial<Record<Family,CoverChoice[]>>
type CoverDesign = {favorites:Series[];defaults?:Defaults;defaultUndo?:Defaults;books:Record<string,CoverChoice>;templates?:CoverTemplate[];
  recent?:CoverChoice[];previous?:Record<string,CoverChoice|null>;batchIds?:string[]}
const key='inkdesk.cover.design'
const defaultDesign=():CoverDesign=>({favorites:[],books:{}})
export const coverDesign=shallowRef<CoverDesign>(defaultDesign())
// 本机写入后等待书库同步时，工坊仍需用提交前的装帧计算保护范围和对比图。
let pendingDesign:CoverDesign|undefined
function publishDesign(){
  if(!pendingDesign)return
  const saved=pendingDesign
  pendingDesign=undefined
  coverDesign.value=saved
}
export const coverProblem=shallowRef('')
// 仅在当前书库会话中暂存设置草稿，不含作品、图片或题字。
export const coverDrafts:Partial<Record<Family,{pool:CoverChoice[];active:CoverChoice;multiple:boolean;restore:boolean}>>={}

export function hydrateCoverDesign(){
  pendingDesign=undefined
  delete coverDrafts.novel
  delete coverDrafts.comic
  coverProblem.value=''
  coverDesign.value=defaultDesign()
  try{
    const raw=localStorage.getItem(key)
    if(!raw)return
    const item=JSON.parse(raw)
    if(!Array.isArray(item?.favorites)||!item.favorites.every((series:unknown)=>allSeries.includes(series as Series))||
      !item.books||typeof item.books!=='object'||Array.isArray(item.books)||!Object.values(item.books).every(validChoice)||
      !validDefaults(item.defaults)||!validDefaults(item.defaultUndo)||
      item.templates!==undefined&&!validTemplates(item.templates)||
      item.previous!==undefined&&(!item.previous||typeof item.previous!=='object'||Array.isArray(item.previous)||
        !Object.values(item.previous).every(c=>c===null||validChoice(c)))||
      item.batchIds!==undefined&&(!Array.isArray(item.batchIds)||!item.batchIds.every((id:unknown)=>typeof id==='string'&&Object.hasOwn(item.previous||{},id)))||
      item.recent!==undefined&&(!Array.isArray(item.recent)||!item.recent.every(validChoice))){
      throw Error()
    }
    coverDesign.value=item
  }catch{coverProblem.value='封面偏好无法读取。已保留原记录，请重新打开书库后再试。'}
}
const optionalRange=(n:unknown,low:number,high:number)=>n===undefined||typeof n==='number'&&Number.isInteger(n)&&n>=low&&n<=high
const shortText=(s:unknown,limit:number)=>s===undefined||typeof s==='string'&&s.length<=limit
const choiceFields=new Set('series tone variant insteadOf edition print volume imprint thickness locked photo zoom focusX focusY exposure font authorFont scale tracking paper ink material frame belt memo ribbon spine'.split(' '))
export function validChoice(value:unknown):value is CoverChoice{
  if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!choiceFields.has(k)))return false
  const c=value as CoverChoice
  return (c.series===undefined||allSeries.includes(c.series))&&(c.tone===undefined||allTones.includes(c.tone))&&
    optionalRange(c.variant,0,Number.MAX_SAFE_INTEGER)&&optionalRange(c.edition,1,8)&&
    optionalRange(c.print,0,c.edition===4?6:5)&&optionalRange(c.volume,1,9999)&&optionalRange(c.thickness,10,46)&&
    shortText(c.imprint,24)&&shortText(c.belt,28)&&shortText(c.memo,72)&&shortText(c.spine,28)&&
    [c.locked,c.photo,c.frame,c.ribbon].every(x=>x===undefined||typeof x==='boolean')&&
    optionalRange(c.zoom,100,300)&&optionalRange(c.focusX,0,100)&&optionalRange(c.focusY,0,100)&&
    optionalRange(c.exposure,45,165)&&optionalRange(c.scale,70,125)&&optionalRange(c.tracking,0,8)&&
    [c.font,c.authorFont].every(f=>f===undefined||['song','hei','kai'].includes(f))&&
    (c.material===undefined||['cloth','paper','hide'].includes(c.material))&&
    [c.paper,c.ink].every(color=>color===undefined||typeof color==='string'&&/^#[a-f0-9]{6}$/i.test(color))&&
    (c.insteadOf===undefined||typeof c.insteadOf==='string'&&/^(?:[0-9a-f]{64}|comic:(?:original|[\da-f-]{36}))$/.test(c.insteadOf))
}
function validDefaults(value:unknown){
  return value===undefined||!!value&&typeof value==='object'&&!Array.isArray(value)&&
    Object.entries(value).every(([family,list])=>(family==='novel'||family==='comic')&&Array.isArray(list)&&
      list.every(c=>validChoice(c)&&(c.series||c.edition)&&Object.keys(c).length===Object.keys(styleOnly(c)).length))
}
function validTemplates(list:unknown):list is CoverTemplate[]{
  return Array.isArray(list)&&list.length<=60&&list.every(row=>typeof row?.name==='string'&&row.name.trim()&&
    row.name.length<=36&&validChoice(row.choice))&&new Set(list.map(t=>t.name)).size===list.length
}

/** 旧版单书键原样沿用，漫画在独立命名空间记录。模板绝不包含样本身份、卷数、图片引用和私人题字。 */
export function coverKey(book:CoverBook){
  return book.id?(book.format==='漫画'?'comic:'+book.id:book.id):''
}
export function asComicCover(comic:Comic,available=true):WorkshopBook{
  const revision=comic.cover_revision||'original'
  // 暂时不能取图与确实没有封面分开判断。离线、链接失效和加载失败都不改变原图身份。
  const noPage=comic.count===0&&!comic.downloads&&!comic.archived_downloads&&!comic.has_custom&&
    !comic.has_cover_page&&(!comic.cover_source||comic.cover_source==='original')
  return {...comic,format:'漫画',cover_url:available&&!noPage?'/api/comics/cover/'+encodeURIComponent(comic.id)+'?v='+encodeURIComponent(revision+'-'+comic.updated_at):null,
    cover_sha256:noPage?null:'comic:'+revision}
}
export function styleOnly(input:CoverChoice):CoverChoice{
  const {locked,insteadOf,volume,imprint,memo,belt,spine,photo,focusX,focusY,zoom,exposure,...style}=input
  return JSON.parse(JSON.stringify(style))
}
export function hasDesign(book:CoverBook){
  return Object.hasOwn(coverDesign.value.books,coverKey(book))
}
export function savedChoice(book:CoverBook):CoverChoice{
  return hasDesign(book)?coverDesign.value.books[coverKey(book)]:{}
}
/** 一处判定负责影响说明、保存前复核和实际渲染。受保护作品连计数也不进入预览。 */
export function defaultScope(book:CoverBook){
  const family=book.format==='漫画'?'comic':'novel'
  if(book.removed||book.trashed||book.format==='手稿'||!canShow(book,family,'recent')||
    !canShow(book,family,'library')||workRating(book,family)==='adult'||coverMode(book,family)!=='show')return 'private'
  if(savedChoice(book).locked)return 'locked'
  if(hasDesign(book))return 'personal'
  if(book.format==='web'||book.source_id&&family==='novel')return 'online'
  if(book.cover_url||book.cover_sha256)return 'picture'
  return 'eligible'
}
export function defaultChoices(family:Family):CoverChoice[]{
  return coverDesign.value.defaults?.[family]??coverDesign.value.favorites.map(series=>({series}))
}
export function defaultFor(book:CoverBook,pool:CoverChoice[]):CoverChoice{
  // 沿用旧版混选的系列种子，旧书、相邻卷和旧 favorites 迁入后保持原有分配。
  if(!pool.length)return {series:bindingFor(book,{},[]).series}
  return pool.length===1?pool[0]:pool[seriesSeedFor(book)%pool.length]
}
export function effectiveChoice(book:CoverBook):CoverChoice{
  if(hasDesign(book))return savedChoice(book)
  const pool=coverDesign.value.defaults?.[book.format==='漫画'?'comic':'novel']
  return pool&&defaultScope(book)==='eligible'?defaultFor(book,pool):{}
}
export function usePicture(book:CoverBook,choice:CoverChoice){
  return !!book.cover_url&&(!book.cover_sha256||choice.insteadOf!==book.cover_sha256)
}
export function changedCover(book:CoverBook){
  return !!book.cover_sha256&&!!savedChoice(book).insteadOf&&savedChoice(book).insteadOf!==book.cover_sha256
}
type Change={family:Family;defaults:CoverChoice[]}|{templates:CoverTemplate[]}|{items:WorkshopBook[];choice?:(book:WorkshopBook)=>CoverChoice;undo?:boolean;batch?:boolean;image?:boolean}
export async function commitCovers(change:Change){
  if(coverProblem.value)throw new Error(coverProblem.value)
  // 连续写入要承接上一笔已经落到本机的结果。
  publishDesign()
  const next={...coverDesign.value}
  if('defaults' in change){
    const family=change.family,defaults:CoverChoice[]=JSON.parse(JSON.stringify(change.defaults))
    if(!validDefaults({[family]:defaults}))throw Error('默认装帧中含有无效版式或单本专属内容，请重新选择。')
    // 不改写旧 favorites。另一种作品、旧版单本只调套色的选款以及图片故障回退仍使用旧规则。
    next.defaultUndo={...next.defaultUndo,[family]:defaultChoices(family)}
    next.defaults={...next.defaults,[family]:defaults}
  }
  else if('templates' in change){
    if(!validTemplates(change.templates))throw Error('模板名称重复、样式无效或超过了 60 个模板。')
    next.templates=change.templates
  }else{
    const previous:Record<string,CoverChoice|null>=Object.create(null)
    next.books={...next.books}
    let style:CoverChoice|undefined
    for(const book of change.items){
      const id=coverKey(book)
      if(!id||['constructor','prototype','__proto__'].includes(id))throw Error('作品标识无效，请重新打开书库。')
      if(change.undo&&!Object.hasOwn(next.previous||{},id))continue
      const choice=change.undo?next.previous![id]||{}:JSON.parse(JSON.stringify(change.choice!(book))) as CoverChoice
      if(!validChoice(choice))throw Error('请检查装帧参数、卷号和文字长度。')
      if(JSON.stringify(choice)===JSON.stringify(savedChoice(book))&&!(change.image&&next.batchIds?.includes(id)))continue
      previous[id]=hasDesign(book)?savedChoice(book):null
      if(Object.keys(choice).length){
        next.books[id]=choice
        if(!style&&!change.undo)style=styleOnly(choice)
      }else delete next.books[id]
    }
    if(!Object.keys(previous).length)return true
    // 每次保留一批和最近一笔单本操作。单独调整过的书退出那一批，撤销整批时保留后来的手选款。
    if(change.batch){
      next.previous=change.undo?{...next.previous,...previous}:previous
      if(!change.undo)next.batchIds=Object.keys(previous)
    }else{
      const history=next.previous||{}
      next.batchIds=(next.batchIds||[]).filter(id=>!Object.hasOwn(previous,id))
      next.previous={...Object.fromEntries(next.batchIds.map(id=>[id,history[id]])),...previous}
    }
    if(style&&Object.keys(style).length)next.recent=[style,...(next.recent||[]).filter(c=>JSON.stringify(c)!==JSON.stringify(style))].slice(0,6)
  }
  try{saveLibraryPreference(key,next)}
  catch{throw new Error('没有保存装帧。请检查本机空间，或减少本次选择的作品数量。')}
  pendingDesign=next
  try{await flushPreferences();return true}
  catch{return false}
  finally{
    // 同步失败也保留本机结果。切库或已有下一笔写入时，不用迟到的结果覆盖它。
    if(pendingDesign===next)publishDesign()
  }
}

/** 原图有可能与先前被装帧遮住的图片相同。手工选图成功后，也要保护它免受旧批次撤销影响。 */
export async function adoptPicture(items:WorkshopBook[]){
  const batch=new Set(coverDesign.value.batchIds)
  const changed=items.filter(b=>!savedChoice(b).locked&&(savedChoice(b).insteadOf||batch.has(coverKey(b))))
  if(!changed.length)return ''
  try{
    const synced=await commitCovers({items:changed,image:true,choice:book=>{
      const {insteadOf,...style}=savedChoice(book)
      return style
    }})
    return synced?'':'图片已保存，装帧偏好尚未同步。'
  }catch{return '图片已保存，旧装帧仍可能遮住它。请在工坊切到原图。'}
}

export function coverSeed(text:string,initial=2166136261){
  let seed=initial
  for(const c of text)seed=Math.imul(seed^c.codePointAt(0)!,16777619)
  return seed>>>0
}

const ordinary:Series[]=['coast','petal','gilt','transit','wash','skyline','jazz','trails','atrium','noir',
  'prism','manuscript','quay','orbit','stitched','folio','coast','nautical','wash','tide','woodcut','reeds','horizon','bamboo']
const comics:Series[]=['panels','whale','burst','tram','reel','skyline','speech','prism','citadel','orbit','noir','quay','tide','woodcut','jazz','horizon','atrium']
const comicTopics:[RegExp,Series[]][]=[
  [/星|太空|时空|行星|宇宙|银河|科幻|astro|space|orbit/i,['orbit','whale','horizon','prism','clock']],
  [/电车|车站|列车|铁道|海岸|日常|青春|夏天|生活|校园|学校|school|railway/i,['tram','reel','transit','quay','speech']],
  [/海|潮|港|鲸|帆|航|旅|水|岛|sea|island|journey/i,['whale','tram','tide','woodcut','nautical','trails']],
  [/魔|王国|奇幻|剑|龙|冒险|神话|传说|hero|fantasy|dragon/i,['citadel','reel','bamboo','burst','clock','panels']],
  [/山|林间|森林|松林|竹林|荒野|远足|田园|山村|自然|forest|mountain|hiking/i,['trails','wash','bamboo','woodcut','reeds']],
  [/四季|初春|冬日|雪|秋日|秋天|春日|晚秋|落叶|winter|springtime|autumn|snow/i,['horizon','tram','atrium','petal','reel']],
  [/猫|笑|幽默|趣|喜剧|欢乐|四格|comic strip|cat|humou?r/i,['speech','burst','reel','panels','jazz']],
  [/悬疑|推理|探案|侦探|怪谈|秘密|谜|侦查|谋杀|noir|mystery/i,['panels','noir','reel','skyline','clock']],
]
const genres:[RegExp,Series[]][]=[
  [/芦苇|芦花|芦荡|草木|芒草|草叶|麦田|原野|秋草|reeds?/i,['reeds','reeds','petal','trails']],
  [/地平线|暮色|长夜|暮光|余晖|现代主义|horizons?/i,['horizon','horizon','skyline','quay']],
  [/航海|航线|航路|罗盘|海图|经纬|测绘|海岛|大洋|voyage|nautical/i,['nautical','quay','nautical','woodcut']],
  [/海浪|浪花|海风|海边|海岸|海湾|潮水|潮汐|观潮|潮痕|潮声|tides?|waves?/i,['tide','tide','woodcut','coast']],
  [/机械|蒸汽|机器|钟表|时钟|发明|工业|机械师|clockwork/i,['clock','jazz','prism','clock']],
  [/魔法|魔幻|奇幻|精灵|城堡|龙骑|远征|神殿|巫师|castle|fantasy/i,['citadel','gilt','citadel','orbit']],
  [/青山|山水|山河|江南|山居|云山|烟雨|故里|群峰|水墨|烟云/,['wash','stitched','wash','coast']],
  [/书店|书房|窗台|窗前|猫|午后|咖啡|小屋|房间|书桌|cafe/i,['atrium','petal','atrium','manuscript']],
  [/天文|星际|宇宙|银河|星空|科幻|星球|太空|行星|星云|galaxy|space/i,['orbit','orbit','prism','skyline']],
  [/武侠|剑|江湖|仙侠|玄幻|修仙|刀客|侠客|风云|风雪|长安/,['bamboo','stitched','bamboo','gilt']],
  [/历史|古典|古籍|志异|史记|诗集|宋词|唐诗|古文|章回|演义|传说/,['stitched','gilt','stitched','wash']],
  [/推理|侦探|疑案|谜案|悬疑|密室|凶手|暗影|迷雾|mystery/i,['noir','gilt','noir','jazz']],
  [/旅行|远行|山川|地理|雪山|雪线|地质|地图|森林|松林|山林|探险|群岛|山脉|atlas/i,['trails','coast','trails','transit']],
  [/书信|手稿|日记|笔记|随笔|散文|札记|诗歌|书简|信笺|短笺|手记|letters/i,['manuscript','coast','petal','manuscript']],
  [/都市|纽约|上海|北京|东京|地铁|街道|城市|列车|铁道|车站|city/i,['skyline','transit','jazz','quay']],
  [/恋爱|爱情|花园|花卉|蔷薇|植物|玫瑰|言情|花开|花间|garden/i,['petal','transit','petal','manuscript']],
  [/编程|指南|技术|算法|数学|计算机|设计|工程|科学|开发|数据|python|java/i,['prism','orbit','clock','folio']],
]
function topicSeries(book:CoverBook,title:string):Series[]{
  if(book.format==='漫画'){
    for(const [match,styles] of comicTopics)if(match.test(title))return styles
    const tags=[book.category,book.tags].filter(Boolean).join(' ')
    if(tags&&coverSeed(title)%2)for(const [match,styles] of comicTopics)if(match.test(tags))return styles
    return comics
  }
  if(book.format==='手稿')return ['manuscript','gilt','coast','petal']
  // 作品题材优先。来源名作为较弱线索，避免同一来源的整架书都落在同一个系列。
  for(const [match,styles] of genres)if(match.test(title))return styles
  if(/灯塔|港/.test(title)&&title.length<=8)return ['coast','coast','coast','skyline']
  const tags=[book.category,book.tags].filter(Boolean).join(' ')
  if(tags)for(const [match,styles] of genres)if(match.test(tags))return styles
  if(book.source_name&&coverSeed(title)%4===0){
    for(const [match,styles] of genres)if(match.test(book.source_name))return styles
  }
  return ordinary
}
// 本地 TXT 常以“站点@《书名》（范围）精校版 作者：…”命名。封面和陈列大标题使用题名，原始记录仍用于检索、题录和选款。
const namedText=/^(?:(?:https?:\/\/)?[\w-]+(?:\.[\w-]+)+(?:\/[^\s@＠《]*)?[@＠\s]+\s*)?《([^《》]+)》\s*(?:[（(]\s*(?:第\s*)?\d+\s*[-_—至~～]\s*\d+\s*章?\s*[）)]\s*)?(?:(?:精校|校对|完结|全本)版?\s*)?(?:作者\s*[:：]\s*(.+))?$/iu
export function printedTitle(book:CoverBook,fallback=book.title){
  if(book.format!=='txt')return fallback
  const label=book.title.trim()
  return label.match(namedText)?.[1].trim()||label
}
export function printedAuthor(book:CoverBook){
  const credit=book.author?.trim()
  if(credit&&!/^(?:作者未详|作者未知|未知作者)$/u.test(credit))return credit
  return book.format==='txt'?book.title.trim().match(namedText)?.[2]?.trim()||'':''
}

function seriesSeedFor(book:CoverBook,family=seriesFor(book)){
  const imprint=[book.author?.trim(),book.format,book.source_name||book.source_id].filter(Boolean).join('|')
  const edition=book.format==='web'||book.format==='漫画'?'':book.sha256||''
  return coverSeed(family.numbered?'':edition,coverSeed(imprint,coverSeed(family.name)))
}
export function bindingFor(book:CoverBook,choice:CoverChoice=effectiveChoice(book),mix:Series[]=coverDesign.value.favorites){
  const title=book.title.trim().replace(/^《(.+)》$/u,'$1')
  const family=seriesFor(book)
  const edition=book.format==='web'||book.format==='漫画'?'':book.sha256||''
  // 丛书按题名和署名选款，单册再按版本选款。同一套内的卷号依次轮换套色。
  const seriesSeed=seriesSeedFor(book,family)
  const variant=choice.variant||0
  const original=coverSeed([title,edition,0].join('|'),seriesSeed)
  const seed=variant?coverSeed([title,edition,variant].join('|'),seriesSeed):original
  const choices=mix.length?mix:topicSeries(book,family.name)
  // 漫画常有同作者同栏目和相邻卷号。折入高位后再选构图，避免总落到同一两款分镜。
  const layoutSeed=book.format==='漫画'&&!mix.length?(seriesSeed^(seriesSeed>>>16))>>>0:seriesSeed
  const series=choice.series||choices[(layoutSeed+variant)%choices.length]
  const inks=printRun[series]
  const colorSeed=(family.numbered?seriesSeed+family.number:original)+variant
  const tone=choice.tone||inks[colorSeed%inks.length]
  return {title:printedTitle(book,title),series,tone,seed,palette:tones[tone].colors}
}
