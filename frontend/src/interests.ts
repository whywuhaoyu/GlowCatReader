import type {Hit} from './discovery'
import type {Family} from './privacy'
import type {Entry} from './source_center'
import {searchText} from './search_text'

export type Taste={topics:string[];avoid:string[];personal:boolean}
export const genres={
  novel:['玄幻','都市','悬疑','科幻','男频后宫','仙侠','历史','武侠','奇幻','推理','言情','轻小说','冒险','古典'],
  comic:['热血','冒险','国漫','日漫','科幻','奇幻','恋爱','悬疑','校园','日常','搞笑','治愈','科普']
}
export const defaults=(family:Family):Taste=>({topics:genres[family].slice(0,family==='novel'?5:4),avoid:[],personal:true})
export function cleanList(input:unknown):string[]{
  if(!Array.isArray(input))return []
  return Array.from(new Set(input.filter((s):s is string=>typeof s==='string')
    .map(s=>s.trim()).filter(s=>s.length>0&&s.length<=20))).slice(0,12)
}
export function readTaste(raw:Partial<Taste>,family:Family):Taste{
  return {topics:Array.isArray(raw.topics)?cleanList(raw.topics):defaults(family).topics,
    avoid:cleanList(raw.avoid),personal:raw.personal!==false}
}

// 兴趣用于发现页本地排序，不把选项悄悄拼入发往各站的关键词。
const related:Record<string,string[]>={
  '男频后宫':['多女主','男频后宫','男频后宫文','男頻後宮','多女主文'],
  '玄幻':['修仙','修真','东方玄幻','玄奇'], '悬疑':['悬念','推理','刑侦','侦探','怪谈','懸疑','探案'],
  '科幻':['科學幻想','科学幻想','太空','科幻','赛博朋克','反乌托邦','星际','人工智能','末世'],
  '都市':['职场','當代都市','重生都市'], '冒险':['冒險','探险','探險','冒险','历险','冒険'],
  '热血':['熱血','热血','少年战斗','格斗','格鬥','战斗','戰鬥'],
  '日漫':['日本漫画','日本漫畫','日漫'],'国漫':['國漫','国漫','国产漫画','國產漫畫'],
  '古典':['古典','古籍','章回','名著','演义']
}
function terms(label:string){
  const extra=Array.isArray(related[label])?related[label]:[]
  return [...new Set([label,...extra].map(s=>searchText(s)).filter(Boolean))]
}
export function matchInterests(selected:string[]){
  const rules=selected.map(topic=>({topic,terms:terms(topic)}))
  return (entry:string)=>rules.find(rule=>rule.terms.some(tag=>entry.includes(tag)))?.topic
}

export function titleInfo(row:Hit,source?:Entry){
  // 有些来源把整个站点的题材表复制给每部作品。不能让一部书命中整站的所有题材。
  const genres=row.genres||[]
  const shared=source?.genres?.length===genres.length&&genres.every((tag,i)=>tag===source?.genres?.[i])
  const origin=['bh3','weicomic'].includes(row.source)?'国漫':['fgo','ubunchu','ndl'].includes(row.source)?'日漫':''
  const tags=shared?'':genres.join('|')
  const fighting=/(动作|動作)/.test(tags)&&/(少年|冒险|冒險)/.test(tags)?'热血':''
  return searchText([row.title,row.author,...row.aliases||[],tags,fighting,origin,row.region,
    row.description?.slice(0,140)].filter(Boolean).join('|'))
}
export function bookMatch(q:string,row:Hit){
  const title=searchText(row.title)
  if(title===q)return 4
  if(title.startsWith(q))return 3
  if(title.includes(q))return 2
  return row.author&&searchText(row.author).includes(q)?1:0
}

// 推荐记录只含可核对的作品名与目录入口。官网链接不参与直读结果计数。
export type Suggestion={site:string;title:string;tags:string[];author?:string;path?:string;label?:string;variant?:number}
export const suggestions:Record<Family,Suggestion[]>={
  novel:[
    {site:'cn-originals',title:'编神纪',author:'kevinten-ai',tags:['玄幻','仙侠']},
    {site:'cn-originals',title:'夜行档案',author:'郭锐灵',tags:['都市','悬疑']},
    {site:'cn-originals',title:'深渊回声',author:'郭锐灵',tags:['悬疑','推理'],variant:1},
    {site:'cn-originals',title:'雾峡轨城',author:'mtgh',tags:['科幻','冒险']},
    {site:'cn-originals',title:'关键一票',author:'郭锐灵',tags:['科幻']},
    {site:'cn-originals',title:'铜匣记',author:'郭锐灵',tags:['悬疑','冒险']},
    {site:'cn-originals',title:'周宛萍：全球倒退两千年',author:'郭锐灵',tags:['都市']},
    {site:'cn-originals',title:'血之挽歌',author:'20000419',tags:['奇幻','冒险']},
    {site:'cn-originals',title:'奉天1928',author:'奉天1928 创作组',tags:['历史']},
    {site:'readao',title:'看不见的因果',tags:['都市','悬疑','科幻']},
    {site:'readao',title:'昨日地球',tags:['科幻','悬疑']},
    {site:'zongheng',title:'星辰大道',tags:['玄幻'],path:'/detail/1385191'},
    {site:'zongheng',title:'最强狂兵Ⅱ：黑暗荣耀',tags:['都市'],path:'/detail/1366535'},
    {site:'zongheng',title:'智械战争',tags:['科幻'],path:'/detail/1287140'},
    {site:'zongheng',title:'太荒吞天诀',tags:['玄幻'],path:'/detail/916691'},
    {site:'zongheng',title:'天黑请点灯',tags:['悬疑'],path:'/detail/1415876'},
    {site:'zongheng',title:'重生1958：从窝在深山打猎开始',tags:['都市'],path:'/detail/1322926'},
    {site:'zongheng',title:'蠢贼',tags:['悬疑','推理'],path:'/detail/1182921'},
    {site:'zongheng',title:'封界',tags:['科幻'],path:'/detail/1410976'},
    {site:'zongheng',title:'乱世大乾：广积粮，缓称王',author:'苦海有花',tags:['男频后宫','历史'],label:'后宫文',path:'/detail/1474214'},
    {site:'zongheng',title:'问道长生：我家鱼缸连通修仙界',author:'禹墨',tags:['男频后宫','玄幻'],label:'后宫文',path:'/detail/1475393'},
    {site:'zongheng',title:'开局阴阳宗，我靠炼丹成仙！',author:'奔跑的烤冷面',tags:['男频后宫'],label:'多女主',path:'/detail/1469654'},
    {site:'zongheng',title:'陆地键仙',author:'六如和尚',tags:['男频后宫'],label:'多女主',path:'/detail/1005752'},
  ],
  comic:[
    {site:'bh3',title:'逃离长空篇',tags:['热血','国漫']},
    {site:'weicomic',title:'冒險少年浩平',tags:['冒险','科幻','国漫']},
    {site:'bh3',title:'第二次崩坏',tags:['国漫','热血']},
    {site:'weicomic',title:'勇者X魔王',tags:['冒险','国漫']},
    {site:'weicomic',title:'刃之制裁團',tags:['冒险','国漫']},
    {site:'fgo',title:'ますますマンガで分かる！Fate/Grand Order',author:'リヨ',tags:['日漫','搞笑']},
    {site:'ubunchu',title:'乌班啾！ · Ubunchu! 简中译本',author:'瀬尾浩史',tags:['日漫','校园']},
    {site:'tencent',title:'一人之下',tags:['热血','国漫'],path:'/Comic/comicInfo/id/531490'},
    {site:'tencent',title:'航海王',tags:['冒险','日漫','热血'],path:'/Comic/comicInfo/id/505430'},
    {site:'tencent',title:'火影忍者',author:'岸本齐史',tags:['日漫','热血','冒险'],path:'/Comic/comicInfo/id/505432'},
    {site:'tencent',title:'龙珠',author:'鸟山明',tags:['日漫','热血','冒险'],path:'/Comic/comicInfo/id/505436'},
    {site:'tencent',title:'镖人',tags:['热血','国漫','冒险'],path:'/Comic/comicInfo/id/540487'},
    {site:'ubunchu',title:'うぶんちゅ！ · Ubunchu! 日文原版',author:'瀬尾浩史',tags:['日漫','校园']},
    {site:'ndl',title:'北斎漫画 · 第一编',author:'葛饰北斋',tags:['日漫','绘画']},
    {site:'tencent',title:'狐妖小红娘',tags:['国漫','恋爱','奇幻'],path:'/Comic/comicInfo/id/518333'},
  ]
}
export function platformQuery(id:string,query:string){
  const value=query.trim()
  if(!value||value==='.'||value==='..'||value.length>160)return ''
  const keyword=encodeURIComponent(value)
  switch(id){
    case 'zongheng':return 'https://search.zongheng.com/s?keyword='+keyword
    case 'ciweimao':return 'https://www.ciweimao.com/get-search-book-list/0-0-0-0-0-0/全部/'+keyword+'/1'
    case 'tencent':return 'https://ac.qq.com/Comic/searchList/search/'+keyword
    case 'kuaikan':return 'https://www.kuaikanmanhua.com/sou/'+keyword
    default:return ''
  }
}
