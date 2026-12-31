/** 自制出版图形。所有外部文字只经 tx 转义，SVG 颜色、坐标和图形取自本地版式。 */
import {bindingFor,effectiveChoice,printedAuthor,seriesNames,tones,type CoverBook,type CoverChoice} from './cover_design'
import {coastalPrint} from './coastal_print'
import {seriesFor} from './catalogue'
import seaWall from './sea-wall.jpg'
import breakwater from './breakwater.jpg'

export interface Binding {
  c:number;v:number;bg:string;ink:string;title:string;author:string;style:CoverChoice
  ratio:number;d:number;vol:number;imprint:string
}
function abbreviate(value:string,limit:number){
  const glyphs=Array.from(value.trim())
  if(glyphs.length<=limit)return glyphs.join('')
  let end=limit-1
  // 省略时尽量保留完整单词或驼峰段，不把右侧的半个词当成完整题名。
  const word=/[\p{Script=Latin}\p{N}]/u
  while(end>0&&word.test(glyphs[end-1])&&word.test(glyphs[end])){
    if(/\p{Ll}/u.test(glyphs[end-1])&&/\p{Lu}/u.test(glyphs[end]))break
    end--
  }
  const head=glyphs.slice(0,end||limit-1).join('').trimEnd()
  const closed=head.replace(/[（《「〈【“‘(][^》〉」】）”’)]*$/u,'').replace(/[\s，。；：、,;:…]+$/u,'')
  return (closed||head)+'…'
}
export function editionFor(book:CoverBook,choice:CoverChoice=effectiveChoice(book)):Binding{
  const design=bindingFor(book,choice)
  const {title,seed}=design
  const inks=design.series==='coast'?coastalPrint(book,choice,design).colors:design.palette
  const family=seriesFor(book)
  const c=choice.edition||1,v=choice.print||0
  let [bg,ink]=c===1?inks:paper[c]
  if(c===3)bg=['#1d4650','#542838','#4d3329','#405968','#173535','#2f4d43'][v]
  if(c===5)bg=['#243952','#224245','#3b3432','#523030','#363854','#1c334a'][v]
  if(c===7&&v===0){bg='#eeeae2';ink='#141b1d'}
  if(c===8&&(v===4||v===1))bg=v===4?'#2c493e':'#223933'
  if(c===4&&!v)ink='#e35328'
  if(c===4&&v===6){bg='#a1b6c4';ink='#141d24'}
  const numbered=c===6||c===7
  const vol=choice.volume||(family.numbered&&family.number<10000?family.number:0)
  const ratio=[0,.694,.632,.71,v||choice.photo ? .793 : .694,.66,.677,.655,.694][c]
  const depth=[0,22,13,39,28,15,35,19,32][c]
  const d=choice.thickness??(c===6?depth:Math.round(depth*(.9+seed%23/100)))
  return {c,v,bg:choice.paper||bg,ink:choice.ink||ink,vol,ratio,d,style:choice,title:abbreviate(numbered&&vol?family.name:title,20)||'未命名',
    author:abbreviate(printedAuthor(book),14),imprint:abbreviate(choice.imprint||'',12)}
}
const esc = (s:unknown)=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const  num = (n:number)=>n>0?String(n).padStart(2,'0'):''
const seq = (n:number,f:(i:number)=>string)=>Array.from({length:n},(_,i)=>f(i)).join('')
export const editionNames = ['原装','光猫经典装帧','极简文学文库','高级精装典藏','摄影与艺术画报','东方线装与书函','连续书脊与套书','漫画单行本与连载刊','私人藏书票']
export const editionPrints=[[],['海岸书房','潮汐套印','航海图志','港湾构成','海岸木刻','地平线'],['中轴横排','切边大字','天头竖签','下沉左题','贴脊竖排','双栏对读'],['亚麻盲压','丝绒徽章','皮革烫线','珠光浮雕','开窗护封','金边半皮'],['全幅','半幅','长条开窗','图集拼贴','留白小照','电影压字','灯塔海报'],['四眼线装','六眼线装','包角','蝴蝶装','经折装','四合函'],['海岸','山水','林带','城市','星轨','建筑'],['黑白分镜','彩色单行本','连载刊','竖卷','全景书匣','跨卷联景'],['贴票','跨脊书腰','借阅插袋','纪念压章','护角编目','手签扉页']]
export function bindingLabel(c:CoverChoice){
  const id=c.edition||1
  return [editionNames[id],id===1?(c.series?seriesNames[c.series]:'自动搭配'):editionPrints[id][c.print||0],
    id===1&&c.tone?tones[c.tone].name:Object.values(tones).find(t=>t.colors[0]===c.paper&&t.colors[1]===c.ink)?.name||
      [c.paper,c.ink].filter(Boolean).join(' / '),
    c.material&&({cloth:'亚麻布面',paper:'纸面',hide:'皮纹'})[c.material],c.variant?'变体 '+c.variant:'',
    c.font&&({song:'宋体',hei:'黑体',kai:'楷体'})[c.font],c.scale&&c.scale+'%',c.tracking!==undefined?'字距 '+c.tracking:'',
    c.frame?'内框':'',c.ribbon?'丝带':''].filter(Boolean).join(' · ')
}
export function representative(id:number):CoverChoice{
  return id===1?{series:'coast'}:{edition:id,print:id===7?3:0}
}
const paper:Record<number,string[]> = {
 1:['#f3eddb','#1f4d47'],2:['#f8f4ed','#1a1d1e'],3:['#124644','#f2deaa'],4:['#1e2528','#ff633e'],
 5:['#243952','#f7f0d8'],6:['#eae7dc','#1b4051'],7:['#f3e4c8','#124674'],8:['#cec5ab','#393127']
}
let artId=0
const serif='Noto Serif SC,Source Han Serif SC,STSong,SimSun,serif',sans='Noto Sans SC,Microsoft YaHei UI,sans-serif'
// 同一底片的左右两段用于前后封，地平线在书衣摊开时连续。
const photograph=(x:number,y:number,w:number,h:number,align='xMidYMid',source=seaWall)=>
  `<image href="${source}" x="${x}" y="${y}" width="${w}" height="${h}" preserveAspectRatio="${align} slice"/>`
function typeLine(s:string,x:number,y:number,z:number,col:string,anchor='middle',f=serif,wt=560,space=0){
 if(!s)return ''
 return `<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${col}" font-family="${f}" font-size="${z}" font-weight="${wt}" letter-spacing="${space}">${esc(s)}</text>`
}
const latin=/\p{Script=Latin}/u
// 先保留完整的括注和英文词，再考虑均分。找不到合适断点时才拆开较长的括注。
function titleBreak(s:string){
 const chars=Array.from(s),middle=Math.ceil(chars.length/2)
 if(chars.length<4||/^\d+(?:[—–~.至-]\d+)?$/u.test(s))return s.length
 let fallback=0
 for(let d=0;d<=3;d++)for(const n of [middle+d,middle-d]){
   if(n<2||n>chars.length-2||/^[\s…]$/u.test(chars[n]))continue
   if(/[（《「〈【“‘(]/u.test(chars[n-1])||/[，。、？！：；》〉」】）”’.,!?:;)]/u.test(chars[n]))continue
   if(/[\p{Script=Latin}\p{Nd}]/u.test(chars[n-1])&&/[\p{Script=Latin}\p{Nd}]/u.test(chars[n]))continue
   const left=chars.slice(0,n).join('')
   if(!/[（《「〈【“‘(][^》〉」】）”’)]*$/u.test(left))return left.length
   fallback ||= left.length
 }
 return fallback||(latin.test(s)?s.length:chars.slice(0,middle).join('').length)
}
// 竖排书签和书脊的括号、破折号随行方向旋转，文字本身保留原字符。
function upright(ch:string,x:number,y:number,size:number,color:string,font:string,weight:number){
 const text=typeLine(ch,x,y,size,color,'middle',font,weight)
 return /[《》〈〉（）【】「」“”()—–…]/u.test(ch)
   ?'<g transform="rotate(90 '+x+' '+(y-size*.36)+')">'+text+'</g>':text
}
function typeColumn(s:string,x:number,y:number,z:number,col:string,max=202,gap=3,font=serif,w=600){
 if(!s)return ''
 if(latin.test(s)){
   const units=Array.from(s).reduce((sum,ch)=>sum+(/[\x20-\x7e]/.test(ch)?.7:1),0)
   const size=Math.min(z,(max-Array.from(s).length*.4)/units)
   return `<g class="rotated-run" transform="translate(${x-size*.34},${y}) rotate(90)">${typeLine(s,0,0,size,col,'start',font,w,.4)}</g>`
 }
 const a=Array.from(s),n=a.length>10?Array.from(s.slice(0,titleBreak(s))).length:a.length
 const height=Math.max(n,a.length-n),pitch=Math.min(gap,max/Math.max(1,height)*.36),size=Math.min(z,(max-pitch*(height-1))/height)
 return seq(a.length,i=>upright(a[i],x-(i<n?0:size+6),y+(i<n?i:i-n)*(size+pitch)+size*.88,size,col,font,w))
}
const path=(d:string,f:string,stroke='none',w=1,extra='')=>`<path d="${d}" fill="${f}" stroke="${stroke}" stroke-width="${w}" ${extra}/>`
const rect=(x:number,y:number,w:number,h:number,c:string,s='none',sw=1)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}" stroke="${s}" stroke-width="${sw}"/>`
const dot=(x:number,y:number,r:number,c:string)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${c}"/>`
const contourLines=new Map<string,string>()
function contours(n=22,w=1.1){
 const cacheKey=n+'/'+w
 if(contourLines.has(cacheKey))return contourLines.get(cacheKey)!
 const lines=seq(n,i=>{
  const r=9+i*4.8
  let d=seq(68,j=>{
   let t=j/68*Math.PI*2,u=r*(1+.123*Math.sin(3*t+r*.011)+.09*Math.sin(t*5-.9)+.048*Math.cos(t*9+r*.04)+.026*Math.sin(t*16))
   return (j?'L':'M')+(u*1.26*Math.cos(t)).toFixed(1)+' '+(u*(.79*Math.sin(t)-.24*Math.cos(t))).toFixed(1)
  })
  return path(d+'Z','none','currentColor',i%5===1?w:w*.55)
 })
 contourLines.set(cacheKey,lines)
 return lines
}
// 竖卷用两次套色表现海浪。浪花和刻线合并成路径，密排时不逐点挂载节点。
function tidePrint(){
 const jade='#447f95',water='#1d4d70',deep='#133655',foam='#f9edd4',sky='#e9bd79'
 const crest='M-7 219C25 192 24 95 93 73Q126 59 150 86Q112 79 84 129C45 202 139 231 257 119L256 349H-7Z'
 const strokes=seq(17,i=>`M-12 ${223+i*5} C${49+i*1.4} ${160+i*6} ${17+i*1.7} ${62+5*i} ${112-i*2} ${72+i*1.8}`)
 const surf=seq(15,i=>`M-10 ${237+i*5} Q37 ${155+i*3} ${62-i*2} ${117+i*8} C${30+i} ${210+i*7} 159 ${239+i*8} 244 ${135+i*7}`)
 const swell=seq(12,i=>`M-12 ${293+i*6} Q42 ${221+i*4} 120 ${256+4*i} T256 ${234+i*7}`)
 const foamTips=seq(13,i=>{
   const x=12+i*10,y=193-Math.sin(i*.131)*127
   return `M${x} ${y}q-4 -12 5 -15q6 -3 9 4q-10 -5 -11 10Z`
 })
 const bubbles=seq(72,i=>{
  const x=(i*79%153),y=178-119*Math.sin(Math.min(x/120,1)*1.6)-Math.cos(i*2.1)*27-(i%4)*9
  return `M${x} ${y}l${(i%3)+1} 1l-1 ${2+i%4}l-2 -1z`
 })
 return rect(0,0,240,340,'#f2d39e')+dot(131,132,69,'#ce602f')+
  path(seq(31,i=>`M120 146L${i*10-45} -10`),'none',sky,1)+
  path('M0 149L33 137L62 148L109 130L125 139L166 112L228 142L240 139V212H0Z',jade)+
  path('M89 161H174L142 175H103Z M118 111V159H91Z M122 108L154 158H122Z',deep)+
  path(crest,water)+path(strokes,'none',jade,1.8)+path(surf,'none',foam,.85)+
  path('M0 193Q31 170 37 122Q57 65 91 57L84 65Q122 43 155 72Q146 67 142 71Q153 77 155 97Q139 74 126 90L117 82Q110 87 107 98Q101 91 89 110Q91 94 98 87Q47 109 43 163Q36 152 34 150Q31 191 0 212Z',foam)+
  path(foamTips+bubbles,foam)+path('M-11 293Q44 214 128 251T253 224V348H-11Z',deep)+path(swell,'none',jade,1.8)+
  path('M0 279Q50 217 127 251Q184 278 241 227Q199 288 109 251Q66 232 0 288Z',foam)
}
function lighthouse(x:number,y:number,sz:number,c:string){
 return `<g transform="translate(${x},${y}) scale(${sz})">${path('M-21 0L-12 -70 H12 L21 0Z M-16 -74 H16 V-69 H-16Z M-12 -77 V-90 H12 V-77Z M-18 -92 L0 -106 18 -92Z',c)}${path('M-7 -79v-9m7 9v-9m7 9v-9M0 -56v7M0 -32v7','none','#e9e6cf',3)}</g>`
}
function shore(c:string,accent:string){
 return dot(152,197,29,accent)+seq(7,i=>path(`M-9 ${220+i*14}Q37 ${170+i*20} 87 ${211+i*12}T170 ${224+i*14}T265 ${206+i*16}V360H-9Z`,c,'#e6e1c6',1.5))+seq(25,i=>path(`M-5 ${220+i*5}q42 ${-34+Math.cos(i/7)*21} 95 -4t90 4t90 -3`,'none','#ece6d2',.6))
}
function panorama(v=0){
 if(v===2)return rect(0,189,288,151,'#1f403c')+seq(50,i=>path(`M${i*6-12} 284 l15 -${65+(i*13)%53} 15 ${65+(i*13)%53}Z`,i%2?'#1c4243':'#436456'))
 if(v===1)return dot(77,155,20,'#a34c39')+seq(6,i=>path(`M-16 ${178+i*24} Q42 ${161+i*17} 98 ${183+i*18} T200 ${172+i*20} T310 ${169+i*24} V345H-16Z`,['#a6b39f','#778e7e','#577468','#365856','#244442','#153535'][i]))+seq(15,i=>path(`M13 ${215+i*3} Q42 ${225-i} 71 ${213+i*2}T142 ${204+i*3}T243 ${208+i*2}`,'none','#e5e5cd',.55))
 if(v===5)return rect(0,120,288,220,'#b35639')+rect(0,258,288,82,'#5f2e22')+seq(6,i=>path(`M${4+i*48} 262V193a20 20 0 0 1 40 0v69Z`,'#20333a')+rect(6+i*48,256,36,2,'#e0c6a5')+rect(i*48+1,158,46,3,'#683727')+rect(i*48+4,131,40,2,'#eecc9f')+rect(i*48+4,139,40,1,'#eecc9f'))
 if(v===3)return rect(0,195,288,145,'#92aeb2')+seq(25,i=>rect(i*12,126+(i*17)%77,13,142,i%3?'#244e5d':'#74949a')+rect(i*12+2,210,7,11,'#d3bc93'))
 if(v===4)return rect(0,125,288,217,'#183347')+seq(95,i=>dot((i*49)%288,130+(i*i*7)%142,i%4===1?1.5:.65,'#f5e2ae'))+path('M8 235Q83 86 143 169T288 147','none','#cfad75')
 return dot(216,153,17,'#c57754')+path('M0 196L48 174L75 180L112 148L166 172L186 166L253 186L288 165V320H0Z','#9ab6bb')+path('M0 189L70 191L107 205L153 173L191 195L256 172L288 180V330H0Z','#56828e')+rect(0,202,288,138,'#396780')+seq(32,i=>path(`M0 ${205+i*3}q35 ${i%2?3:-3} 85 0t110 -1t100 2`,'none','#94b9c7',.65))+path('M0 207L28 216L79 207L128 222L164 202L185 213L191 210L251 230L288 202V346H0Z','#183d51')+path('M0 241L47 234L105 247L168 234L236 251L288 235V346H0Z','#112e40')+(v===0?lighthouse(166,210,.26,'#172e39'):'')
}
function monogram(x:number,y:number,c:string,scale=1){
 return `<g transform="translate(${x},${y}) scale(${scale})" fill="none" stroke="${c}" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"><path d="M-12 -1l1 -11 7 5q4 -1 8 0l7 -5 1 11M0 4Q-5 0 -15 1v10q10 -1 15 4 5 -5 15 -4V1Q5 0 0 4v10M-5 -2h1M4 -2h1"/></g>`
}
// 烫金海图的线条在书口自然截断。细线、虚线和星点共用一张版，散页和正式书衣的图案一致。
function seaChart(back:boolean,ink:string){
 const line=(d:string,weight=.54,extra='')=>path(d,'none',ink,weight,extra)
 const coast=(d:string)=>line(d,.74,'stroke-dasharray=".58 2.3" stroke-linecap="round"')
 const star=(x:number,y:number,n:number)=>`<g transform="translate(${x} ${y}) scale(${n})">`+
    path('M0 -6L.82 -.82 5.8 0 .82 .82 0 6 -.82 .82 -5.8 0 -.82 -.82Z',ink)+
    line('M-3.6 -3.6L3.6 3.6M-3.6 3.6L3.6 -3.6',.48)+'</g>'
 const dust=seq(back?94:71,i=>{
   const x=(83*i+17)%241,y=back?243-x*.6+36*Math.sin(i*4)+i%16:9+(i*i*29+57*i)%313
   return !back&&x>81&&x<148&&y<229?'':dot(x,y,i%8===0?.93:i%3===0?.58:.34,ink)
 })
 if(back)return '<g opacity=".69">'+
  coast('M-8 222C3 213 9 191 24 190C36 182 53 175 51 156S75 145 86 131S102 128 119 131S150 129 158 109S170 90 182 92S205 85 218 89S239 84 244 69')+
  coast('M-5 287C15 267 23 266 38 255S57 253 75 248C93 245 83 211 105 221S131 211 137 205S161 199 171 185C178 172 179 166 197 164S224 157 250 134M225 64C214 55 232 41 244 27')+
  dust+star(72,174,.46)+star(167,122,.39)+star(203,148,.32)+'</g>'
 const rings=(x:number,y:number,n:number,d:string)=>seq(n,i=>{
   const k=1-i*.84/n
   return line(d,(i%4===0?.75:.48)/k,`transform="translate(${x} ${y}) scale(${k})"${i%5===3?' stroke-linecap="round" stroke-dasharray=".74 2"':''}`)
 })
 return '<g opacity=".77">'+
   line('M-7 24C6 48 14 34 28 45S58 28 73 29C95 27 96 8 104 -6M-6 42C8 42 19 58 37 50S60 32 76 32S98 17 111 -6')+
   rings(72,-4,5,'M-33 -8C-26 9 -18 9 -15 21S-5 18 3 19C20 20 23 1 24 -11')+
   rings(231,133,8,'M29 -86C-2 -91 -1 -54 -28 -55C-56 -57 -38 -19 -63 -13S-90 1 -70 18C-55 27 -26 41 0 40S42 26 39 4')+
   rings(14,274,14,'M-87 -120C-37 -146 -3 -128 6 -94S44 -64 55 -73C80 -91 81 -57 101 -46C144 -19 130 -4 96 17C64 36 96 67 28 80S-60 54 -75 37Z')+
   line('M78 210C103 240 124 212 128 207S142 195 151 211Q167 215 149 239')+
   coast('M-4 199Q19 216 38 230M14 75L33 86 55 96M166 231Q186 236 191 249L211 256M193 99Q214 104 240 81')+
   dust+'</g>'+star(59,60,.88)+star(151,71,.71)+star(74,172,.94)+star(196,20,1)+
   star(167,197,.83)+star(81,126,.63)+star(158,301,.97)+star(181,282,.57)+star(145,241,.39)
}
export function headland(width=960,height=118){
  // 短浪的留白从题签右侧逐渐收束。远景和礁石用不同方向的排线，窄横幅也保留日轮。
  const ink='currentColor'
  const wave=seq(29,i=>{
    const y=29+i*3.15,x=694-i*14.5+Math.sin(i*.79)*49
    return seq(9,j=>{
      const start=x+j*87+Math.sin(i+j)*22
      if(start>973)return ''
      const a=(1.3+i*.073)*Math.sin(j*.7+i*.13)
      return path(`M${start.toFixed(1)} ${(y+Math.sin(i*2+j)*2).toFixed(1)}q21 ${a.toFixed(1)} 40 0t${21+(j*17+i*13)%35} 0`,'none',ink,.61)
    })
  })
  function rock(x:number,y:number,w:number,h:number){
    const edge='M0 0 Q10 -4 16 -14L26 -16 37 -35 48 -39 52 -36 59 -28 68 -25 78 -13 88 -10 100 1Q64 -3 55 3L37 1 24 5Z'
    const shade=seq(13,i=>path(`M${46-i*1.8} ${-37+i*1.8}q${-3-i*.21} 10 -12 13l${-6-i*.34} ${9-i*.14}`,'none',ink,.48))
    const ribs=seq(11,i=>path(`M${50+i*2.7} ${-35+i*2.4}q${.1+i*.33} 7 5 ${9-i*.13}l${7+i*.76} ${10-i*.86}`,'none',ink,.55))
    return `<g transform="translate(${x} ${y}) scale(${w/100} ${h/40})">${path(edge,'var(--ui-page)',ink,1.15)}${shade}${ribs}${path('M44 -32 L41 -23 27 -8M49 -28L56 -13 73 -6 M15 -4L33 -6 43 -14 M32 0Q50 -6 70 -3','none',ink,.9)}</g>`
  }
  const reefs=[[885,28,110,18],[823,42,53,12],[776,49,41,8],[705,57,76,14],[861,61,89,21],
    [604,66,71,16],[724,78,42,11],[784,86,94,25],[913,80,76,19],[479,92,84,24],[653,104,116,29],[845,98,40,10],[556,103,29,8]]
  return `<svg class="diagram" viewBox="0 0 960 120" width="${width}" height="${height}" preserveAspectRatio="none" aria-hidden="true">
    ${dot(731,37,13,'#bf6648')}<g opacity=".62">${wave}</g><g opacity=".88">${reefs.map(([x,y,w,h])=>rock(x,y,w,h)).join('')}</g></svg>`
}

export function editionArt(b:Binding,face:'front'|'spine'|'back'='front',horizontal=false){
 const {c,bg,ink:k,v=0,style:p}=b,a=b.author,vol=b.vol
 const t=face==='spine'&&p.spine?abbreviate(p.spine,14):b.title
 // 卷号占用完整的横排字宽，不能套用竖排单字的书脊横向补偿。
 const digits=num(vol)
 function volumeMark(x:number,y:number,size:number,width:number,color:string,weight:number,anchor='middle'){
   if(!digits)return ''
   const fit=Math.min(size,width/(digits.length*.69))
   return '<g class="volume-mark">'+tx(digits,x,y-(size-fit)*.36,fit,color,anchor,sans,weight)+'</g>'
 }
 const typeface=(s:string,f:string)=>{
   const which=s===t?p.font:s===a?p.authorFont:undefined
   return which==='hei'?sans:which==='kai'?'KaiTi,STKaiti,serif':which==='song'?serif:f
 }
 const scale=(p.scale||100)/100,tracked=p.tracking
 function tx(s:string,x:number,y:number,z:number,color:string,anchor='middle',font=serif,w=560,space=0){
   if(face==='front'&&s===t){
     space=Math.min(tracked??space,66/Math.max(1,t.length))
     z=Math.max(4,Math.min(z*scale,((anchor==='start'?215-x:2*Math.min(x-6,234-x))-space*(t.length-1))/Math.max(1,t.length*.99)))
   }
   return typeLine(s,x,y,z,color,anchor,typeface(s,font),w,space)
 }
 function vert(s:string,x:number,y:number,z:number,color:string,max=202,gap=3,font=serif,w=600){
   const title=face==='front'&&s===t
   return typeColumn(s,x,y,title?z*scale:z,color,max,title?Math.min(tracked??gap,max/Math.max(1,s.length)*.45):gap,typeface(s,font),w)
 }
 const key='a'+(++artId),foil='url(#'+key+'f)',salt='url(#'+key+'s)',mesh='url(#'+key+'m)'
 const defs=`<defs><linearGradient id="${key}f" x1="0" y1="0" x2="94%" y2="30%"><stop stop-color="#ac8755"/><stop offset=".25" stop-color="#ffefbe"/><stop offset=".53" stop-color="#b9965d"/><stop offset=".68" stop-color="#fce7b7"/><stop offset="1" stop-color="#bd9e69"/></linearGradient><linearGradient id="${key}s" x2="8%" y2="95%"><stop stop-color="#1d3244"/><stop offset=".5" stop-color="#788989"/><stop offset=".68" stop-color="#f1dbb4"/><stop offset=".7" stop-color="#586466"/><stop offset="1" stop-color="#243334"/></linearGradient><linearGradient id="${key}w" x2="10%" y2="98%"><stop stop-color="#0c233f"/><stop offset=".58" stop-color="#466689"/><stop offset=".85" stop-color="#e0ad95"/><stop offset="1" stop-color="#223348"/></linearGradient><pattern id="${key}m" width="5" height="5" patternUnits="userSpaceOnUse"><circle r="1.3" cx="2" cy="2" fill="#fbedd7"/></pattern></defs>`
 let u=''
 const tag=`<g transform="translate(43,40)">${monogram(0,0,k,.68)}</g>`
 const base=(s:string,x=120,y=65,z=33,color=k,f=serif)=>{
  if(s===t&&Array.from(s).length>10&&z>=18){
   const n=titleBreak(s)
   const left=s.slice(0,n).trim(),right=s.slice(n).trim()
   if(right){
    const sz=Math.min(19,164/Math.max(Array.from(left).length,Array.from(right).length),z)
    return tx(left,x,y-sz*.79,sz,color,'middle',typeface(t,f),620)+tx(right,x,y+sz*.49,sz,color,'middle',typeface(t,f),620)
   }
  }
  return tx(s,x,y,Math.min(z,188/(s.length*(latin.test(s)?.69:1))),color,'middle',f,620,0)
 }
 const insetTitle=(x:number,y:number,z:number,color:string,h:number,w:number,font=serif,bold=610)=>{
  if(t.length<11||latin.test(t))return vert(t,x,y,z,color,h,2,font,bold)
  const n=titleBreak(t),rows=Math.max(n,t.length-n),fs=Math.min(z,(w-5)/2,(h-2*rows)/rows)
  return vert(t.slice(0,n),x+(fs+4)/2,y,fs,color,h,2,font,bold)+vert(t.slice(n),x-(fs+4)/2,y,fs,color,h,2,font,bold)
 }
 if(face==='back'){
  if(c===3&&!v){
   // 同一块布跨过书脊，封底保留烫金海图和印记，不虚构出版编号。
   u=seaChart(true,p.ink||'#d7b984')+
     (b.imprint?base(b.imprint,118,319,8,p.ink||foil):monogram(117,317,p.ink||foil,.49))
  }else if(c===1||c===3||c===7){
   const line=c===3?'#dacda7':k
   u=`<g color="${line}" opacity=".58"><g transform="translate(211,-36) rotate(62) scale(1.38,1.02)">${contours(25,1.1)}</g><g transform="translate(-24,311) rotate(28) scale(1.6,1.42)">${contours(25,1.05)}</g></g>`
   if(b.imprint)u+=base(b.imprint,120,176,11,line)
  }
  if(c===6)u=`<g transform="translate(0,44) scale(.84,.83)">${panorama(v)}</g>`
  if(c===5)u=rect(12,10,214,320,'none','#b7b087',.8)+(v<3?stitch(18,v===1?6:4):'')
  if(c===4)u=v===6?rect(0,145,240,130,salt)+lighthouse(61,239,.66,'#171a1b'):
    photograph(-264,0,504,340)+(b.imprint?rect(12,288,122,30,bg)+base(b.imprint,73,307,9,k,sans):'')
  if(c===8)u=rect(0,216,240,56,'#f4eedd')+monogram(119,242,k,1.25)
  const cc=c===3?'#e6d5ae':c===8&&(v===4||v===1)?'#f4ead4':k
  if(![1,3,7].includes(c)&&(c!==4||v===6)){
   u+=tx(b.imprint||'光  猫  阅  读',120,47,10,cc)+base(t,120,100,18,cc)+base(a,120,129,12,cc)
   if(c!==5&&c!==8)u+=monogram(119,294,cc,1.06)
  }
 }else if(face==='spine'){
  let s=c===3?foil:c===8&&(v===4||v===1)?'#f4ead4':k
  if(horizontal){
    // 横放的书在书架上仍从左向右读题名。绕书脊外侧的角补偿书体的 -90° 旋转。
    const title=abbreviate(t,13),credit=c===6||c===7?num(vol):abbreviate(a,5)
    const size=Math.min(22,(credit?183:228)/Math.max(1,Array.from(title).length))
    u+='<g transform="translate(48,0) rotate(90)">'+rect(12,6,316,36,'none',s,.65)+
      tx(title,26,24+size*.36,size,s,'start',serif,640)+tx(credit,281,29,12,s,'end')+
      rect(290,12,.8,24,s)+monogram(308,24,s,.55)+'</g>'
  }else if(c===6)u+=`<g transform="translate(${-Math.max(0,(vol-1)%6)*48},0)">${panorama(v)}</g>`+volumeMark(24,28,18,38,k,640)+vert(latin.test(t)?t:abbreviate(t,10),24,39,13,k,99,2)+monogram(24,310,'#f8edc8',.62)
  else if((c===3||c===4)&&!v){
    const mark=p.ink||(c===4?'#ff986f':s),font=c===4?sans:serif
    if(c===3)u+=rect(0,0,48,340,'#00171721')
    const glyphs=Array.from(t),top=c===3?37:24
    const space=Math.max(134,Math.min(a?180:248,glyphs.length*14)),sz=Math.min(c===3?21:24,space/glyphs.length)
    if(latin.test(t))u+=vert(t,24,top,21,mark,space,1,font,520)
    else u+=glyphs.map((ch,i)=>upright(ch,24,top+(i+.86)*sz,sz,mark,typeface(t,font),520)).join('')
    if(a)u+=vert(abbreviate(a,9),24,top+space+5,11,mark,Math.min(82,284-top-space),1,font,520)
    u+=monogram(24,309,mark,.49)
  }else{
   if(c===3)u+=seq(2,i=>rect(0,17+i*294,48,1.3,foil)+rect(0,22+i*294,48,.65,foil))+monogram(24,284,foil,.68)
   if(c===5)u+=rect(7,14,34,206,'#eee6cf')
   if(c===7)u+=rect(0,233,48,107,k)+volumeMark(24,273,31,39,'#f2dec4',810)+monogram(24,309,'#f2dec4',.82)
   if(c===8)u+=v===1?rect(0,208,48,79,'#963f2b')+monogram(24,249,'#fbdfaf',.81):rect(0,226,48,66,'#f7efda')+monogram(24,260,'#8f422e',.91)
   if(c===1)u+=rect(5,274,38,.75,k)+monogram(24,301,k,.69)
   if(c===2)u+=rect(7,11,1,314,'#b53226')+volumeMark(26,312,13,32,k,600)
   const spineType=c===5?'#232926':s
   const letters=Array.from(t)
   if(letters.length>10&&!latin.test(t)){
     // 为卷号、作者和书标各留一段，长题名不再侵入下方署名区。
     const top=c===3?35:21,end=c===5||c===8?207:219
     const pitch=(end-top)/letters.length
     u+=letters.map((ch,i)=>upright(ch,24,top+(i+.83)*pitch,Math.min(13,pitch*.92),spineType,typeface(t,serif),560)).join('')
   }else u+=vert(t,24,c===3?43:26,c===7?24:20,spineType,c===3?163:181,3,c===7||c===4?sans:serif,c===7?800:600)
   if(a&&c!==5&&c!==7&&c!==8)u+=vert(abbreviate(a,latin.test(a)?8:5),24,226,12,s,42,1)
  }
 }else switch(c){
 case 1:
  u=tag+vert(t,189,29,27,k,146)+vert(a,136,34,11,k,95,1)+shore(k,'#c6573d')
  if(v===1)u=lighthouse(66,210,.97,k)+seq(8,i=>rect(28,42+i*4,48+i*4,1,k))+shore(k,'#c6573d')+vert(t,187,25,28,k,142)+vert(a,148,25,11,k,90)
  if(v===2)u=`<g transform="translate(57,268) scale(1.1)" color="${k}">${contours(22,1)}</g>`+dot(184,265,8,'#b3442c')+vert(t,184,26,27,k,142)+vert(a,139,27,12,k,91,1)+monogram(44,35,k,1)
  if(v===3)u=rect(0,139,240,201,k)+rect(0,139,59,112,'#ca633d')+path('M63 337L240 142V273L193 337Z','#c9aa72')+lighthouse(140,245,1.08,'#e6e7d3')+base(t,120,73,36)+base(a,120,104,13)
  if(v===4)u=rect(0,0,240,340,k)+`<g transform="translate(0,36) scale(1,.8)">${shore('#e4dfc6','#d97b52')}</g>`+lighthouse(52,205,.91,'#e4dfc6')+vert(t,185,24,29,'#f6edd9',149)+vert(a,137,29,12,'#dddec9',94,1)
  if(v===5)u=dot(126,189,39,'#c9573b')+rect(0,188,240,152,k)+seq(17,i=>rect(88+(i*29)%43,190+i*4,63-i*3,.8,'#bbd2be'))+base(t,120,96,32,k)+base(a,120,294,14,'#e5e2ce')
  break
 case 2:
  u=rect(v===4?65:26,28,1,282,'#b7442d')+tx(num(vol),205,311,11,k,'end',sans,560,1)
  if(v===0)u+=base(t,124,148,35)+base(a,123,178,12)
  else if(v===1){
   const pivot=titleBreak(t)
   u+=base(t.slice(0,pivot).trimEnd(),126,pivot===t.length?192:139,91)+base(t.slice(pivot),126,232,83)+base(a,123,281,12)
  }
  else if(v===3)u+=tx(t,42,231,Math.min(37,178/t.length),k,'start',serif,540)+tx(a,43,258,Math.min(12,172/a.length),k,'start',serif,500,.9)
  else if(v===5){
    const pivot=titleBreak(t)
    u+=vert(t.slice(0,pivot).trimEnd(),181,27,28,k,159)+vert(t.slice(pivot),108,102,28,k,152)+base(a,pivot===t.length?99:126,282,12)
   }
  else if(v===4)u=rect(t.length>10?99:76,28,1,282,'#a44733')+vert(t,t.length>10?73:49,30,27,k,238)+vert(a,t.length>10?128:101,36,12,'#6d6a5d',123,1)+tx(num(vol),205,311,11,k,'end',sans,560,1)
  else u+=vert(t,175,30,28,k,238)+vert(a,93,36,12,'#6d6a5d',123,1)
  break
 case 3:{
  const star=(x:number,y:number,z:number)=>`<g transform="translate(${x},${y}) scale(${z}) translate(-71,-70)">${path('M36 70H105M71 35V104M49 48L92 92M91 49L50 91','none',foil,.72)+path('M71 37L75 66L100 70L75 74L71 102L67 74L40 70L67 66Z',foil)}</g>`
  const cart=(x:number,y:number,z:number,c:string)=>`<g transform="translate(${x},${y}) rotate(-13) scale(${z})" color="${c}">${contours(20,1.45)}</g>`
  if(v===0){
   const gold=p.ink||foil
   u=seaChart(false,p.ink||'#e2c28d')+
     insetTitle(114,36,25,gold,124,66,serif,550)+vert(a,114,168,11,gold,59,1.8,serif,520)
  }
  if(v===1)u=rect(23,22,194,296,'none',foil,1.8)+rect(28,27,184,286,'none',foil,.55)+base(t,120,95,29,foil)+dot(120,178,53,'#401e2b')+seq(33,i=>{let t=i*2*Math.PI/33;return dot(120+47*Math.cos(t),178+47*Math.sin(t),1.28,foil)})+monogram(120,177,foil,2.35)+base(a,120,277,12,'#e7d6b0')
  if(v===2)u=seq(17,i=>seq(11,j=>path(`M${25+j*19} ${15+i*19}l9 9-9 9-9-9Z`,'none','#382118',.8)))+rect(14,14,212,312,'none',foil,1.45)+rect(20,20,200,300,'none',foil,.65)+rect(33,69,174,99,'#352622',foil,.85)+base(t,120,112,Math.min(31,159/t.length),foil)+base(a,120,140,Math.min(12,161/a.length),'#e7d6b0')+lighthouse(120,277,.89,foil)
  if(v===3)u=cart(77,237,1.53,'#253e49')+cart(76,236,1.53,'#93a8ae')+base(t,120,83,37,'#f6ead1')+base(a,120,113,12,'#e3d5c2')+star(151,225,.85)
  if(v===4)u=cart(124,178,1.01,'#c2aa76')+star(146,158,1.11)+path('M0 0H240V340H0Z M40 100V251H204V100Z','#ded6be')+rect(40,100,164,151,'none','#8e7245',2)+rect(34,94,176,163,'none','#937c4f',.75)+base(t,120,62,30,'#283a31')+base(a,120,300,13,'#674732')
  if(v===5)u=cart(171,280,.96,'#b19b6a')+rect(0,0,58,340,'#653834')+rect(61,0,1.1,340,foil)+seq(4,i=>rect(0,[31,95,243,300][i],58,2,foil))+path('M201 0H240V38Z M201 340H240V302Z','#653834')+vert(t,175,34,29,foil,165,4)+vert(a,112,36,12,'#f2dcb3',132,1)+monogram(29,173,foil,.92)
  break}
 case 4:{
  if(v===6){
    u=rect(0,0,240,340,'#a1b6c4')+dot(123,72,19,'#c8452d')+
      path('M27 335L39 149H29V130H37V84H28L65 47L103 84H94V130H102V149H94L110 340H27Z','#131a1d')+
      path('M46 87H85V115H46Z M30 194L102 131V166L30 225Z M24 283L106 207V237L23 313Z','#a1b6c4')+
      insetTitle(181,28,39,'#111819',238,68)+base(a,178,297,12,'#17242a')
    break
  }
  const stock=p.paper||'#f1f0eb',accent=p.ink||'#e94a20'
  if(v===0){
    const letters=Array.from(t),n=Array.from(t.slice(0,titleBreak(t))).length,widest=Math.max(n,letters.length-n)
    const spacing=Math.min(tracked??2,38/widest)
    const size=Math.min(105,101*scale,(216-spacing*(widest-1))/widest)
    // 海面和天空需要不同明度的朱墨。保留手选墨色，明暗只在有字的边缘渐变。
    const titleBand=(line:string,y:number,ink:string)=>line?typeLine(line,120,y,size,p.ink||ink,'middle',typeface(t,sans),590,spacing):''
    const top=letters.slice(0,n).join('').trimEnd(),bottom=letters.slice(n).join('')
    const low=p.belt?213:276
    u=photograph(0,0,504,340)
    if(bottom){
      const h=low-86
      u+=`<defs><linearGradient id="${key}t" x2="0%" y2="100%">
        <stop stop-color="#090807" stop-opacity="0"/><stop offset=".58" stop-color="#090807" stop-opacity=".62"/>
        <stop offset="1" stop-color="#090807" stop-opacity=".71"/>
        </linearGradient></defs>`+rect(0,h,240,340-h,'url(#'+key+'t)')
    }
    u+=titleBand(top,67+size*.4,'#a22f12')+titleBand(bottom,low+size*.4,'#ffa37b')
  }else if(v===1){
    u=rect(0,0,240,340,stock)+photograph(0,0,145,340,'xMinYMid')+
     insetTitle(196,21,26,p.ink||'#202425',227,73,sans,630)+vert(a,195,264,9,p.ink||'#202425',62,1)
  }else if(v===2){
    u=rect(0,0,240,340,stock)+photograph(0,119,240,98)+base(t,120,78,36,p.ink||'#272724',sans)+base(a,120,271,13,p.ink||'#282421')
  }else if(v===3){
    u=rect(0,0,240,340,stock)+photograph(0,0,103,184,'xMinYMid')+photograph(107,0,133,122,'xMaxYMid',breakwater)+
      photograph(107,126,133,149)+photograph(0,188,103,87,'xMinYMax',breakwater)+base(t,120,304,22,p.ink||'#202224',sans)+base(a,120,326,10,p.ink||'#323132')
  }else if(v===4){
    u=rect(0,0,240,340,stock)+photograph(46,110,148,100)+base(t,120,72,22,p.ink||'#212627')+base(a,120,260,11,p.ink||'#212627')
  }else{
    u=photograph(0,0,240,340,'xMinYMid')+rect(0,0,240,340,'#080d1270')+
      base(t,120,172,38,p.ink||'#ff713c',sans)+tx(a,120,311,Math.min(11,165/a.length),'#f9efe0','middle',sans,480,2)
  }
  break}
 case 5:
  u=rect(36,6,198,330,'none','#637288',.6)+rect(160,17,54,220,'#f4efdc')+rect(164,21,46,212,'none','#344557',.75)+insetTitle(187,34,26,'#172b3d',176,38,'STKaiti,KaiTi,'+serif)+vert(a,133,33,13,k,130,2)+rect(172,260,25,25,'#9f3b27')+tx('藏',185,278,15,'#f7efdb')
  if(v<3)u+=stitch(20,v===1?6:4)
  if(v===2)u+=path('M0 0H49L0 43Z M0 340H49L0 299Z','#8d7450')
  if(v===3)u=rect(18,14,204,312,'none','#bb9860',.9)+rect(24,19,192,302,'none','#b5905e',.65)+seq(12,i=>rect(6,8+27*i,7,18,'#7e5142'))+rect(84,41,72,245,'#e5dec1')+rect(89,46,62,235,'none','#684e38',1)+insetTitle(128,56,23,'#342b24',200,37,'STKaiti,KaiTi,'+serif)+vert(a,100,75,10,'#53432f',164,2)
  if(v===4)u=seq(5,i=>rect(i*46+1,0,3,340,'#1d2335')+rect(i*46+4,0,1,340,'#afa486'))+dot(85,114,45,'#d4b788')+seq(9,i=>path(`M0 ${216+i*9} Q43 ${193+i*6} 103 ${205+i*11}T240 ${183+i*9}`,'none','#ab8867',1))+rect(159,16,55,213,'#dad6bf')+insetTitle(187,27,25,'#222529',181,42)+base(a,120,307,13,k)
  if(v===5)u+=rect(0,0,82,340,'#172c44')+rect(82,0,1,340,'#9aafac')+seq(2,i=>rect(73,67+193*i,18,32,'#777968')+rect(52,80+193*i,53,6,'#d2b37f'))
  break
 case 6:
  u=`<g transform="translate(0,30) scale(.84,.92)">${panorama(v)}</g>`+base(t,120,60,29)+base(a,120,87,10)+(vol?rect(93,265,55,46,'#172c35')+volumeMark(121,298,27,45,'#f5ecce',570):'')
  break
 case 7:{
  const blue=v===0?'#1a2023':'#144567',red=v===0?'#666964':'#cf562a'
  u=dot(83,142,67,red)+dot(83,142,65,mesh)+seq(24,i=>path(`M${7+i*9} 0L155 183`,'none',blue,.46))
  u+=path('M0 341V109Q49 62 93 133Q38 98 49 167Q62 241 146 207Q202 190 240 139V340Z',blue)+seq(18,i=>path(`M-8 ${132+i*9}C41 ${73+i*20} 66 ${310+i*7} 161 ${218+i*6}Q202 ${207+i*6} 244 ${153+i*8}`,'none','#f5eada',i%5===0?3:.99))+path('M77 183L144 178L128 191L92 193ZM112 113L111 178H77Z',blue)
  const wave=u
  if(v===0)u=rect(0,0,240,340,'#f1ebd9')+rect(16,90,207,201,blue)+`<g transform="translate(19,93) scale(.84,.57)">${wave}</g>`+rect(156,89,4,199,'#f1ebd9')+rect(157,161,65,4,'#f1ebd9')+base(t,119,66,49,blue,sans)+volumeMark(219,318,26,50,blue,850,'end')+tx(a,19,315,Math.min(12,143/a.length),blue,'start',sans,600)
  if(v===1)u+=rect(0,0,240,70,'#f3e4c8')+base(t,120,56,45,blue,sans)+rect(0,254,240,86,blue)+volumeMark(215,317,67,85,'#ffe5bd',880,'end')+tx(a,19,312,Math.min(13,103/a.length),'#ffefd6','start',sans,650)
  if(v===3){
   const paper=p.paper||'#f9ecd2'
   u=tidePrint()+rect(160,0,80,340,paper)+rect(165,0,1,340,'#b58651')+
    insetTitle(202,16,39,p.ink||'#123858',vol?191:232,65,sans,850)+
    volumeMark(202,286,53,62,'#c45426',850)+
    tx(a,18,315,Math.min(14,119/a.length),'#faeacb','start',sans,660)+monogram(202,315,'#b14d23',.58)
  }
  if(v===2)u=rect(0,0,240,340,'#efe4cb')+rect(0,0,240,32,'#b84823')+tx('新  潮  连  载',120,22,14,'#fff')+base(t,118,85,47,blue,sans)+`<g transform="translate(0,99) scale(1,.7)">${wave}</g>`+(vol?dot(188,146,34,'#a9321f')+volumeMark(188,159,39,50,'#f9eed5',850):'')+rect(0,300,240,40,blue)+base(a,120,326,13,'#fae6bc',sans)
  if(v===4)u=rect(0,0,240,340,'#123952')+rect(15,13,210,312,'none','#d3a467',1)+rect(29,61,180,201,'#f3e4c8')+`<g transform="translate(29,61) scale(.75,.59)">${wave}</g>`+base(t,120,44,Math.min(24,176/t.length),'#f0e1c4',sans)+volumeMark(184,308,37,50,'#f0e1c4',820,'end')+tx(a,34,300,Math.min(12,92/a.length),'#f0e1c4','start',sans,550)
  if(v===5)u=rect(0,0,240,340,'#f9e8cd')+`<g transform="translate(0,22) scale(1.1,.88)">${wave}</g>`+lighthouse(196,178,.97,blue)+rect(0,0,76,340,'#ae4225')+insetTitle(38,22,30,'#fff1d4',196,55,sans,860)+rect(0,260,240,80,blue)+volumeMark(74,316,50,63,'#f7dfb3',860,'end')+tx(a,218,310,Math.min(13,124/a.length),'#ffe8bf','end',sans,650)
  break}
 case 8:{
  const plate=rect(46,51,149,162,'#f5edd8')+rect(52,57,137,150,'none',k,1.15)+rect(59,66,123,102,'#263332')+seq(16,i=>path(`M64 ${72+i*5}l113 ${i%3+4}`,'none','#768780',.55))+dot(120,117,39,'#edddbe')+monogram(120,114,k,2.05)+tx(b.imprint||'光  猫  藏  书',120,190,10,k)
  if(v===0)u=plate+rect(0,227,240,52,'#f5eedc')+base(t,120,262,23)+base(a,120,306,11)
  if(v===1)u=rect(0,0,240,340,'#223933')+vert(t,180,38,30,'#ebdfc7',155)+vert(a,117,39,13,'#ebdfc7',151,2)+rect(0,208,240,79,'#963f2b')+tx('私 人 藏 书',26,240,12,'#f4debe','start')+tx(vol?'Nº '+num(vol):'EX LIBRIS',26,265,19,'#ffe6c2','start',serif)+monogram(188,247,'#fbdfaf',1.35)
  if(v===2)u=rect(36,29,168,253,'#eee6d1','#967555',1)+seq(6,i=>rect(46,130+i*23,148,1,'#b4ac97'))+base(t,120,82,Math.min(28,151/t.length))+base(a,120,108,Math.min(11,140/a.length))+path('M0 166L120 214L240 166V340H0Z','#a98d6e')+path('M0 174L120 222L240 174','none','#765e43')+monogram(120,268,'#35291e',1.23)+tx('借 阅 存 根',120,309,11,'#382b22')
  if(v===3)u=rect(14,15,212,310,'none','#927759',1)+base(t,120,110,34)+base(a,120,142,14)+dot(120,230,47,'#883229')+dot(120,230,42,'#ddba8d')+dot(120,230,41,'#883229')+tx('珍藏',120,238,25,'#f7e1be')+tx(b.imprint||'EX LIBRIS',120,298,11,k,'middle',serif,470,1)
  if(v===4)u=rect(23,25,194,289,'none','#bda777',1)+path('M0 0H67L0 59ZM240 340H173L240 281Z','#a58955')+rect(45,88,150,162,'#e3d9bb')+tx('典 藏 档 案',120,122,13,k)+rect(58,140,124,1,'#766343')+base(t,120,178,Math.min(24,132/t.length))+base(a,120,201,Math.min(11,129/a.length))+tx(vol?'Nº '+num(vol):'EX LIBRIS',120,231,13,'#5c3d2b')
  if(v===5)u=rect(18,17,204,305,'#efe7d0')+monogram(123,68,k,.93)+base(t,120,138,Math.min(32,182/t.length))+base(a,120,166,Math.min(13,169/a.length))+path('M56 233Q88 180 79 237T121 210T144 233T186 214','none','#803c2e',2)+rect(48,260,144,1,'#a17c60')+tx('纪   念   版',120,292,11,k)
  break}
 }
 if(p.frame&&face!=='spine')u+=rect(10,9,220,322,'none',c===3?foil:k,1)
 if(p.memo&&face==='back'){
   const memo=Array.from(p.memo),lines=Math.ceil(memo.length/18)
   u+=rect(19,190,202,lines*17+20,'#f8f1de')+seq(lines,i=>tx(memo.slice(i*18,(i+1)*18).join(''),120,211+i*17,10,'#363129'))
 }
 if(p.belt&&face!=='spine'){
   u+=rect(0,276,240,40,'#842f21')+tx(p.belt,120,301,Math.min(13,211/p.belt.length),'#fff3dc')
 }
 return `<svg class="diagram edition-drawing" viewBox="0 0 ${face==='spine'?48:240} 340" aria-hidden="true" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">${face==='spine'&&c!==3?'':defs}${rect(0,0,240,340,bg)}${u}</svg>`
}
function stitch(x:number,n:number){
 return path(`M${x} 2V339`,'none','#ded2af',1.7)+seq(n,i=>{let y=28+284/(n-1)*i
 return dot(x,y,3.4,'#171c22')+path(`M0 ${y}H${x}`,'none','#e7d9b1',2)})
}
export function night(x:number,y:number,w:number,h:number){
 // 舷窗随窗口伸展，月轮、灯塔和灯火单独抵消横向拉伸。
 const stretch=1100*h/(395*Math.max(1,w))
 const stars=seq(82,i=>dot((147*i+32)%1100,(23*i*i+25)%210,i%9?.53:1.14,'#bfd3e2'))
 const streak=seq(46,i=>path(`M${931-(i*.47+6)*Math.sin(i*12.7)} ${276+i*2.6}h${3+(i*19)%23}`,'none','#f4c075',.96))
 const ridges=(start:number,stop:number,base:number,wave:number)=>
  'M'+start+' 275'+seq(Math.ceil((stop-start)/6)+1,i=>'L'+(start+i*6)+' '+(base+Math.round(wave*Math.sin(.13*i)+3.7*Math.sin(.68*i)+2*Math.sin(1.87*i))))+'V275Z'
 const orb=`<g transform="translate(807 88) scale(${stretch} 1)">
   ${dot(0,0,138,'url(#moon)')}${dot(0,0,16,'#d1d9d9')}
   <g opacity=".46">${seq(26,i=>dot(Math.sin(i*13)*(i%12),Math.cos(i*12)*9,1+i%4,'#b0c4cc'))}</g>
 </g>`
 return `<svg class="diagram porthole" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px" viewBox="0 0 1100 395" preserveAspectRatio="none" aria-hidden="true">
 <defs>
  <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#0c1c34"/><stop offset=".48" stop-color="#273f59"/><stop offset=".68" stop-color="#59738a"/><stop offset=".683" stop-color="#29465f"/><stop offset="1" stop-color="#0c1b2a"/></linearGradient>
  <radialGradient id="moon"><stop stop-color="#c2deea" stop-opacity=".32"/><stop offset="1" stop-color="#839caa" stop-opacity="0"/></radialGradient>
  <radialGradient id="lamp"><stop stop-color="#ffdda4" stop-opacity=".82"/><stop offset=".45" stop-color="#f4c672" stop-opacity=".18"/><stop offset="1" stop-color="#e0ae60" stop-opacity="0"/></radialGradient>
 </defs>
 ${rect(0,0,1100,395,'url(#sky)')}<g opacity=".51">${stars}</g>${orb}
 ${path('M0 246Q53 195 86 205L124 223L168 216L187 234Q229 221 254 232T355 261L413 249L478 260L574 274H0Z','#1f3448')}
 ${path(ridges(0,226,253,-7)+ridges(840,1100,248,7),'#13273c')}
 ${path('M0 243L87 251L112 243L179 261L252 274H0ZM675 274L799 264L898 257L926 246L951 248L967 255L1012 249L1100 233V275Z','#0d1c2e')}
 <g opacity=".63">${seq(97,i=>path(`M${i*89%1090} ${278+(i*17%117)}q21 -2 53 0t${12+i*19%55} 0`,'none',i%4?'#4f6f86':'#82919c',i%3?.58:1))}</g>
 <g opacity=".51">${streak}</g><g transform="translate(936 250) scale(${stretch} 1)">
  ${lighthouse(0,0,.38,'#09192b')}${dot(0,-32,43,'url(#lamp)')}${dot(0,-32,3.8,'#ffebba')}
 </g></svg>`
}
