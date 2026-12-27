import {coverSeed} from './cover_design'

export type Scene = 'walnut'|'oak'|'tide'

// 版面由陈列区实测尺寸决定。书墙给当页任一书脊预留旋出一册的宽度。
export function roomLayout(scene:Scene,width:number,height:number,total:number){
  const gap=width<860?36:60
  const available=width-gap*2
  const night=scene==='tide',wall=scene==='walnut'
  const minSpine=Math.min(height*.64,326)
  const singleLimit=wall?Math.max(1,Math.floor((available-minSpine*.7-14)/(minSpine*.184+3))+1):
    Math.min(6,Math.floor(available/160))
  const rows=!night&&height>=445&&total>singleLimit?2:1
  const rowHeight=height/rows
  // 书恰好多出一两本时稍微收窄同排的书，别让末页只剩孤零零的一本。
  const neighbors=Math.max(0,Math.ceil(total/rows)-1)
  const fit=(available-14-3*neighbors)/(.694+neighbors*.184)
  const bookHeight=Math.floor(night?Math.min(height*.59,available/(total===1?1.12:total<=3?2.4:3.21),484):
    wall?Math.min(rowHeight*.76,rows===1?442:314,available*.47,Math.max(fit,Math.min(rowHeight*(rows===1 ? .59 : .66),288))):
    Math.min(rowHeight*.71,rows===1?386:294,available*.53))
  const face=Math.round(bookHeight*172/248)
  const space=wall?Math.floor((available-face-12)/(bookHeight*.184+3))+1:
    Math.min(8,Math.floor(available/(face+Math.max(20,face*.26))))
  const columns=night?1:Math.max(1,Math.min(space,neighbors+1))
  return {gap,face,bookHeight,columns,rows,capacity:rows*columns,rowHeight}
}

export function roomDisplay<T extends {id:string;title:string}>(scene:Scene,works:T[],index:number,width:number,height:number){
  const total=works.length
  let layout=roomLayout(scene,width,height,total)
  const {capacity}=layout
  const first=scene==='tide'?0:Math.floor(index/capacity)*capacity
  // 末架不足一层时重新居中陈列，保留整架容量用于前后翻页。
  if(first>0&&total-first<=layout.columns){
    const last=roomLayout(scene,width,height,total-first)
    if(last.capacity>=total-first)layout={...last,capacity}
  }
  const {face,bookHeight,columns,rows,rowHeight,gap}=layout
  const books:{item:T;index:number;depth:number;seed:number;style:Record<string,string|number>}[]=[]
  const boards:number[]=[]
  if(!total||width<200||height<100)return {...layout,boards,books}
  if(scene==='tide'){
    // 少于五册时，首尾衔接也只展示每本一次。
    const left=total===2?index:Math.min(2,Math.floor(total/2))
    const right=Math.min(4,total-1)-left
    for(let d=-left;d<=right;d++){
      const i=(index+d+total)%total
      const item=works[i],depth=Math.abs(d)
      const x=width/2-face/2+Math.sign(d)*face*[0,.85,1.47][depth]
      const y=(height-bookHeight)*.46-depth*bookHeight*.015
      const turn=-Math.sign(d)*[0,27,38][depth]
      books.push({item,index:i,depth,seed:coverSeed(item.title),style:{
        width:face+'px',height:bookHeight+'px',zIndex:5-depth,
        transform:'translate3d('+Math.round(x)+'px,'+Math.round(y)+'px,0) perspective(1050px) rotateY('+turn+'deg) scale('+[1,.77,.59][depth]+')'
      }})
    }
    return {...layout,boards,books}
  }
  const wall=scene==='walnut'
  for(let r=0;r<rows;r++){
    const start=first+r*columns
    const line=works.slice(start,start+columns).map((item,offset)=>{
      const seed=coverSeed(item.title)
      return {item,seed,i:start+offset,spine:Math.round(bookHeight*(.135+(seed%7)*.008))}
    })
    if(!line.length)break
    const base=Math.round((r+(rows===1 ? .5 : wall ? .52 : .47))*rowHeight+bookHeight*.5)
    boards.push(base)
    // 以最薄一册旋出时的最大总宽度居中。切换选中项时，整排的起点不动。
    const span=line.reduce((n,v)=>n+v.spine+2,face+10)-Math.min(...line.map(v=>v.spine))
    let edge=Math.max(gap,Math.round((width-span)/2))
    const pitch=Math.min((width-gap*2)/columns,face*1.78)
    const origin=(width-pitch*line.length)/2
    for(const [offset,{item,seed,i,spine}] of line.entries()){
      const selected=i===index
      const h=wall&&!selected?Math.round(bookHeight*(.865+(seed%10)*.013)):bookHeight
      const w=wall&&!selected?spine:face
      const x=wall?edge+(selected?5:0):Math.round(origin+pitch*(offset+.5)-face/2)
      // 以层板为旋转轴。书高改变时，书底仍贴住层板。
      books.push({item,index:i,depth:0,seed,style:{
        width:w+'px',height:h+'px',marginTop:-h+'px',zIndex:selected?3:1,'--spine-width':spine+'px',
        transform:'translate3d('+x+'px,'+base+'px,0)'
      }})
      edge+=w+(selected?12:2)
    }
  }
  return {...layout,boards,books}
}
