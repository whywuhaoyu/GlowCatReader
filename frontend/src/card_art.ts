/** 摘录卡用同一个画布排版和导出，避免预览与本机 PNG 字体不同。 */
export const cardNames=['极简文学','海岸手记','东方书笺','深色典藏','现代杂志','传统书页']
export const papers=['#f7f6f1','#f9efd6','#e9dbc1','#192541','#f7f7f4','#eadbc2']
export const cardFonts=['"Songti SC","SimSun","Noto Serif SC",serif','"Microsoft YaHei","PingFang SC",sans-serif','"KaiTi","STKaiti","SimSun",serif']
export type CardCopy={title:string;author:string;quote:string;date:string;memo:string;paper:string;font:number;source:string;counter?:string}
function rows(ctx:CanvasRenderingContext2D,value:string,width:number){
 const lines:string[]=[]
 if(!value)return lines
 const widths=new Map<string,number>()
 for(const raw of value.replace(/\r\n?/g,'\n').split('\n')){
  let line='',length=0
  for(const c of raw){
   let n=widths.get(c)
   if(n===undefined){n=ctx.measureText(c).width;widths.set(c,n)}
   if(length+n>width&&line){
    // 不把左引号留在行尾，也不让句末标点单独落在下一行。
    const last=Array.from(line).at(-1)!
    const carry=line.length>last.length&&(/[“‘（《【〈「『]/u.test(last)||/[，。！？、；：”’）》】〉」』]/u.test(c))
    lines.push(carry?line.slice(0,-last.length):line)
    line=carry?last:'';length=carry?widths.get(last)!:0
   }
   line+=c;length+=n
  }
  lines.push(line)
 }
 return lines
}
function measures(index:number){
 return {width:index===4?461:index===5?755:738,maxH:index===0?455:index===4?341:index===5?415:339,weight:index===4?'700 ':'500 '}
}
const creditFor=(copy:CardCopy)=>[copy.author.trim(),copy.title.trim()&&'《'+copy.title.trim()+'》',copy.source.trim(),copy.date,copy.counter].filter(Boolean).join('　')
// 先按每种版式的可用版心分页，再让单张在页内放大字号。铭文和出处每张都有。
export function paginateCard(ctx:CanvasRenderingContext2D,index:number,copy:CardCopy):CardCopy[]{
 const pages:CardCopy[]=[]
 if(!copy.quote.trim())return []
 if(index===2){
  const chars=Array.from((copy.quote+(copy.memo.trim()?'\n\n感想　'+copy.memo:'')).replace(/\r\n?|\n/g,'　'))
  for(let i=0;i<chars.length;i+=180){
   const quote=chars.slice(i,i+180).join('')
   if(quote.trim())pages.push({...copy,quote,memo:''})
  }
 }else{
  const {width,maxH,weight}=measures(index),font=cardFonts[copy.font]||cardFonts[0],minimum=22
  ctx.font=weight+minimum+'px '+font
  const text=rows(ctx,copy.quote,width)
  ctx.font='400 '+Math.round(minimum*.66)+'px '+font
  const memo=copy.memo.trim()?rows(ctx,'感想　'+copy.memo,width):[]
  const available=maxH-28-minimum*rows(ctx,creditFor({...copy,counter:'9999 / 9999'}),width).length
  if(available<minimum*1.5)return []
  let main:string[]=[],extra:string[]=[],used=0
  function finish(){
   if(main.some(line=>line.trim())||extra.some(line=>line.trim()))pages.push({...copy,quote:main.join('\n'),memo:extra.join('\n')})
   main=[];extra=[];used=0
  }
  for(const line of text){
   if(used+minimum*1.5>available)finish()
   main.push(line);used+=minimum*1.5
  }
  for(const line of memo){
   if(used+minimum>available)finish()
   extra.push(line);used+=minimum
  }
  if(used)finish()
 }
 return pages.map((page,i)=>({...page,counter:pages.length>1?(i+1)+' / '+pages.length:''}))
}
export function drawCard(canvas:HTMLCanvasElement,index:number,copy:CardCopy,small=false){
 const ctx=canvas.getContext('2d')!,scale=small?.5:2
 canvas.width=960*scale;canvas.height=620*scale
 ctx.scale(scale,scale)
 const paper=copy.paper||papers[index],rgb=parseInt(paper.slice(1),16)
 const light=(rgb>>16)*.21+((rgb>>8)&255)*.72+(rgb&255)*.07>141
 const ink=light?'#202422':index===3?'#efd18e':'#f8f2db',red=light?'#a7492d':'#da8966'
 const font=cardFonts[copy.font]||cardFonts[0]
 ctx.fillStyle=paper;ctx.fillRect(0,0,960,620)
 const line=(x:number,y:number,a:number,b:number,color:string,lw=1)=>{
  ctx.strokeStyle=color;ctx.lineWidth=lw;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(a,b);ctx.stroke()
 }
 const circle=(x:number,y:number,r:number,color:string)=>{ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill()}
 const waves=(dark:boolean)=>{
  ctx.strokeStyle=dark?'#d6b677':'#537571';ctx.lineWidth=1.55
  for(let i=0;i<24;i++){
   ctx.beginPath();ctx.moveTo(-8,500+i*8)
   ctx.bezierCurveTo(190,534+i*7,161,365+6*i,336,458+i*7)
   ctx.bezierCurveTo(416,494+i*7,474,601+i*3,598,539+i*6)
   ctx.bezierCurveTo(708,475+i*4,771,407+i*6,982,503+i*5);ctx.stroke()
  }
 }
 if(index===1){
  circle(835,83,59,red);circle(683,517,58,'#bc6249')
  ctx.globalAlpha=.58
  for(let i=0;i<7;i++)line(660,70+i*11,992,34+i*11,ink,1)
  waves(false);ctx.globalAlpha=1
 }
 if(index===2||index===5){
  const border=index===2?'#9b523c':'#7e6a4a'
  ctx.strokeStyle=border;ctx.lineWidth=2;ctx.strokeRect(62,48,836,524)
  for(let i=1;i<19;i++){
   const x=62+i*44
   if(index===2)line(x,48,x,572,border+'54')
   else{line(x,48,x,88,border+'54');line(x,535,x,572,border+'54')}
  }
  if(index===2){
   ctx.fillStyle=light?'#f4efdb':'#293231';ctx.fillRect(751,46,150,530)
   ctx.strokeStyle=ink;ctx.strokeRect(756,50,140,520);ctx.strokeRect(764,58,124,504)
   ctx.fillStyle=red;ctx.fillRect(91,477,61,64);ctx.strokeStyle=paper;ctx.strokeRect(94,480,55,58)
   for(let j=0;j<3;j++){line(100+j*18,487,100+j*18,529,paper,3);line(102,491+j*16,139,491+j*16,paper,2)}
  }else{
   ctx.lineWidth=1;ctx.strokeRect(52,38,856,544)
   line(62,88,898,88,border);line(62,535,898,535,border)
  }
 }
 if(index===3){
  waves(true)
  ctx.strokeStyle='#cead7296'
  for(let i=0;i<9;i++){ctx.beginPath();ctx.arc(929,-92,182+i*10,0,Math.PI*2);ctx.stroke()}
  for(let i=0;i<18;i++)circle(560+(i*151)%407,(i*79)%139,(i%5)*.53+.9,ink)
 }
 if(index===4){
  const gradient=ctx.createLinearGradient(565,0,960,520)
  gradient.addColorStop(0,'#e9e9e5');gradient.addColorStop(1,'#989d9a')
  ctx.fillStyle=gradient;ctx.fillRect(578,0,382,620)
  ctx.fillStyle='#1e2122'
  const tower=new Path2D('M650 534L807 487L982 451V640H569V581Z M693 520L739 198H809L849 518Z M719 175H830V199H719Z M736 155V107H813V155Z M719 101L775 73L829 101Z M773 80V32H777V80Z')
  ctx.fill(tower)
  for(let j=0;j<5;j++){line(733+j*20,151,733+j*20,183,'#0c1110',4);line(748+j*13,116,748+j*13,145,'#ced0c8',6)}
  line(724,156,826,156,'#0c1110',4);line(771,307,771,343,'#e2e0d9',8)
  ctx.fillStyle='#d5532b';ctx.font='bold 211px Georgia'
  ctx.fillText('“',42,184);ctx.fillText('”',795,625)
 }
 let seed=337
 if(!small){
  for(let i=0;i<23500;i++){
   seed=seed*16807%2147483647;const x=seed%960
   seed=seed*16807%2147483647
   ctx.fillStyle=seed%2?'#2015050d':'#ffffff12'
   ctx.fillRect(x,seed%620,seed%5+1,.76)
  }
 }
 const credit=creditFor(copy)
 const vertical=index===2
 let fits=true
 if(vertical){
  const text=Array.from(copy.quote)
  const name=Array.from(copy.title.trim()),author=Array.from([copy.author.trim(),copy.source.trim()].filter(Boolean).join('　'))
  const print=(chars:string[],right:number,columns:number,max:number,step:number,height=443)=>{
   const size=Math.min(max,Math.floor(height/Math.max(1,Math.ceil(chars.length/columns))))
   if(size<16){fits=false;return}
   const count=Math.floor(height/size)
   ctx.fillStyle=ink;ctx.font='500 '+(size*.85)+'px '+font
   ctx.textAlign='center'
   chars.forEach((c,i)=>ctx.fillText(c,right-Math.floor(i/count)*step,78+size*(i%count+.83)))
  }
  print(name,name.length>10?846:826,2,43,42);print(text,700,10,41,44)
  // 栏心对准界格，日期单独落款，不把年份截在作者列末尾。
  print(author,260,4,28,44,378)
  if(copy.date)print(Array.from(copy.date),84,1,25,44,378)
  if(copy.counter){ctx.font='17px '+font;ctx.textAlign='center';ctx.fillText(copy.counter,826,544)}
 }else{
  const x=index===4?66:index===5?100:114
  const middle=index===4?323:index===5?303:index===0?302:260
  const {width,maxH,weight}=measures(index)
  let size=index===4?48:46,lines:string[]=[],extra:string[]=[],creditLines:string[]=[]
  for(;size>=19;size--){
   ctx.font=weight+size+'px '+font;lines=rows(ctx,copy.quote,width)
   ctx.font='400 '+Math.round(size*.66)+'px '+font
   extra=copy.memo.trim()?rows(ctx,copy.memo,width):[]
   creditLines=credit?rows(ctx,credit,width):[]
   if(lines.length*size*1.5+(creditLines.length+extra.length)*size+28<=maxH)break
  }
  if(size<19)return false
  const height=lines.length*size*1.5+(creditLines.length+extra.length)*size+28
  let y=middle-height/2
  ctx.fillStyle=ink;ctx.font=weight+size+'px '+font;ctx.textAlign='left'
  for(const item of lines){y+=size*1.5;ctx.fillText(item,x,y)}
  ctx.font='400 '+Math.round(size*.66)+'px '+font;y+=13
  for(const item of extra){y+=size;ctx.fillText(item,x,y)}
  ctx.textAlign='right'
  for(const item of creditLines){y+=size;ctx.fillText(item,x+width,y)}
 }
 return fits
}
