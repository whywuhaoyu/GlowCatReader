import {coverSeed,type CoverChoice,type CoverBook} from './cover_design'
import {editionFor} from './edition_art'
import {coverMode,type Family} from './privacy'
import {catalogue,keyFor} from './catalogue'
import {rooms,type Study} from './study'

export type RoomWork={id:string;title:string;author:string;description?:string|null}
type Volume<T>={id:string;item:T;book:CoverBook;ratio:number;h:number;d:number;vol:number}
type Pose={width?:number;base?:number;depth?:number;flat?:boolean;stacked?:boolean;crate?:boolean;flatLay?:boolean}
type Placement<T>=Pose&{b:Volume<T>;x:number;y:number;h:number;ry:number;rx:number;rz:number;z:number;l:number}
const position=(x:number,y:number,width:number,height:number)=>({left:x+'px',top:y+'px',width:width+'px',height:height+'px'})

/** 以层板上沿为书底。只为本架生成尺寸和书体，筛选、排序以及 ID 均沿用工作区。 */
export function roomDisplay<T extends RoomWork>(list:readonly T[],ix:number,W:number,H:number,study:Study,
    family:Family,cover:(item:T)=>CoverBook,preview?:(item:T)=>CoverChoice|undefined){
 const compact=W<775||H<418,roomy=study.spacing==='roomy',dense=study.spacing==='dense',few=list.length<=3
 const plan=catalogue.value[family]
 const manual=study.poses&&plan.manual&&!preview&&Object.keys(plan.pose).length>0
 const r=manual?study.room===0||study.room===2||study.room===5?2:1:study.layout==='auto'?study.room:({spine:1,front:2,focus:3,series:study.room===4?4:1,mix:study.room===6?6:study.room===5?5:1})[study.layout]
 const poster=!manual&&study.style==='C'&&study.layout==='auto'
 const boards:{kind:string;style:ReturnType<typeof position>&{transform?:string;zIndex?:number}}[]=[]
 const labels:{id:string;index:number;title:string;style:ReturnType<typeof position>}[]=[]
 const slips:{style:{left:string;top:string;transform?:string};text:string}[]=[]
 const objs:Placement<T>[]=[]
 let frameNo=0,pages=1,capacity=1,columns=1,engraved=false
 function describe(item:T):Volume<T>{
  const book=cover(item)
  const binding=coverMode(item,family)==='show'?editionFor(book,preview?.(item)):undefined
  const seed=coverSeed(item.id)
  return {item,id:item.id,book,ratio:binding?.ratio||.694,d:binding?.d||23,
    h:binding?.c===6?1:.929+(seed%14)*.008,vol:binding?.vol||0}
 }
 function block(kind:string,x:number,y:number,w:number,h:number){
   boards.push({kind,style:position(x,y,w,h)})
 }
 function board(x:number,y:number,w:number,h:number,cls=''){block('plank '+cls,x,y,w,h)}
 function place(b:Volume<T>,x:number,y:number,h:number,ry=0,rx=0,rz=0,options:Pose={}){
  if(!b||h<=0)return
  if(!options.stacked&&!options.crate&&!options.flatLay){
   if(Math.abs(ry)<45)ry*=study.lean/100
   if(Math.abs(rz)<20)rz*=study.lean/100
  }
  const z=options.width||Math.max(3,h*b.d/260),rad=ry*Math.PI/180
  const l=Math.abs(Math.cos(rad))*h*b.ratio+Math.abs(Math.sin(rad))*z
  objs.push({b,x,y,h,ry,rx,rz,z,l,...options})
 }
 function paged(cap:number){
  capacity=cap;frameNo=Math.floor(ix/cap);pages=Math.max(1,Math.ceil(list.length/cap))
  return list.slice(frameNo*cap,(frameNo+1)*cap).map(describe)
 }
 if(manual){
  const margin=W*.04,rows=few||H<300?1:dense&&H>490?3:2
  columns=few?Math.max(1,list.length):Math.max(2,Math.min(dense?10:roomy?4:6,Math.floor(W/(dense?88:122))))
  const data=paged(columns*rows),span=(W-2*margin)/columns,rh=(H-19)/rows
  if(r===1){block('post',0,0,margin*.6,H);block('post right',W-margin*.6,0,margin*.6,H);block('crown',0,0,W,H*.04)}
  for(let j=0;j<rows;j++){
   const bottom=rh*(j+1)-3
   board(0,bottom,W,Math.min(17,H*.03),r===2?'floating':'')
   data.slice(j*columns,(j+1)*columns).forEach((b,i)=>{
    const pose=plan.pose[keyFor(family,b.id)]||'front',side=pose==='stack'
    const h=Math.min(rh*.78,span*(side?.78:1.04))*b.h
    const z=Math.min(span*.44,Math.max(h*b.d/170,Math.min(26,h*.21)))
    place(b,margin+(i+.5)*span,bottom-(side?z:h)/2,h,pose==='front'?6:90,0,side?-90:0,{stacked:side,width:z,base:bottom})
   })
  }
 }else if(poster&&list.length){
  if(study.room===1||study.room===4){
    const beam=Math.max(9,W*.012)
    block('post',0,0,beam,H);block('post right',W-beam,0,beam,H);block('crown',0,0,W,H*.023)
  }
  const b=describe(list[ix])
  const solo=list.length===1,base=H*.877,h=Math.min(H*.836,W*(solo?.72:.464))
  board(W*(solo?.309:.045),base,W*.382,H*.024,'floating')
  place(b,W*(solo?.5:.236),base-h/2,h,7,0,0,{base})
  const n=compact?4:6,pick=Math.floor(ix/(n+1))*(n+1)
  capacity=n+1;pages=Math.ceil(list.length/capacity);frameNo=Math.floor(ix/capacity)
  const rest=list.slice(pick,pick+capacity).filter(item=>item.id!==b.id).map(describe)
  const others=rest.slice(0,n),nc=compact?2:3,dx=W*.516/nc
  others.forEach((b,i)=>{
   const bottom=(i<nc?.424:.871)*H,ht=Math.min(dx*1.15,H*.37)
   const x=W*.464+dx*(i%nc+.5)
   place(b,x,bottom-ht/2,ht,0,0,0,{flat:true,base:bottom})
   labels.push({id:b.id,index:pick+i+(pick+i>=ix?2:1),title:b.item.title,style:position(x-dx*.5,bottom+6,dx,Math.max(26,H*.078))})
  })
 }else if(r===0||r===2){
  engraved=r===0&&study.room===0&&study.decorate&&!compact&&!dense
  const header=engraved?Math.min(H*.18,128):r===2&&!few&&!dense?H*.16:0,nrow=few||H<295?1:dense&&H>=440?3:2
  const cols=few?Math.max(1,list.length):roomy?(compact?3:4):dense?(compact?6:9):compact?4:6
  columns=cols
  const data=paged(Math.max(1,cols)*nrow)
  const side=compact?22:W*(r===2?.038:.029),gap=(W-2*side)/Math.max(1,cols),rh=(H-header-(r===0?16:24))/nrow
  for(let j=0;j<nrow;j++){
   const level=header+(j+1)*rh-(r===2?rh*.028:rh*.065)
   if(r===2)board(0,level,W,Math.min(17,H*.022),'floating')
   for(let i=0;i<cols;i++){
    let b=data[j*cols+i];if(!b)continue
    const selected=r===2&&b.id===list[ix]?.id
    const h=Math.min(rh*(r===2?.748:.805),gap*1.087,few?H*.61:Infinity)*b.h*(selected?1.123:1)
    const bottom=level+(selected?Math.min(21,H*.037):0)
    place(b,side+gap*(i+.5),bottom-h/2,h,r===2?(i%3===2?-5:4):0,r===2?-4:0,0,{flat:r===0,base:bottom,depth:selected?48:0})
   }
  }
 }else if(r===1){
  const margin=Math.max(15,W*.029),space=W-2*margin
  const only=study.layout==='spine'||study.layout==='series'
  const cap=only?Math.max(2,Math.floor(space/(dense?28:roomy?63:44))):roomy?4:dense?(compact?11:16):6
  const singleTier=list.length>0&&list.length<=cap&&!dense&&study.layout==='auto'
  const nrow=singleTier||H<296||roomy&&list.length<=cap?1:dense&&H>=440?3:2
  columns=cap
  const data=paged(nrow*cap),top=H*.082,rh=(H-top-12)/nrow
  const cabinet=study.layout==='auto'&&!dense&&!roomy&&study.fronts<0&&nrow===2
  block('post',0,0,margin,H);block('post right',W-margin,0,margin,H);block('crown',0,0,W,top)
  for(let j=0;j<nrow;j++){
   const bottom=singleTier?H*.835:top+(j+1)*rh-Math.max(12,H*(cabinet?.05:.039))
   board(margin*.98,bottom,W-margin*1.96,top*.49)
   const row=data.slice(cap*j,cap*(j+1));if(!row.length)continue
   // 上层保留六本正封。下层以成组书脊、横放单册和正封相间，所有书仍按原顺序出现。
   if(cabinet&&row.length>=4){
    const baseH=Math.min(H*.314,space/(row.length*.684+.18))
    const bottomRow=j===1
    const strip=bottomRow&&row.length>=5
    const cells=row.map((b,i)=>{
     const selected=b.id===list[ix]?.id
     const spine=strip&&i<2,side=strip&&i===3
     const h=baseH*(.994+(b.h-.985)*.41)*(selected&&!side?1.105:1)
     const th=Math.min(h*.208,Math.max(h*b.d/147,h*.146))
     const angle=spine?90:side?90:selected?31:strip&&i===2?22:2
     const span=side?h:spine?th:h*b.ratio*Math.cos(angle*Math.PI/180)+th*Math.sin(angle*Math.PI/180)
     return {b,selected,angle,spine,side,h,th,span}
    })
    const used=cells.reduce((sum,c)=>sum+c.span,0)
    const gap=Math.min(baseH*(strip?.09:.067),Math.max(5,(space-used-48)/(cells.length-1)))
    const factor=Math.min(1,(space-Math.max(15,W*.036))/(used+gap*(cells.length-1)))
    let x=(W-factor*(used+gap*(cells.length-1)))*.5
    cells.forEach(({b,angle,spine,side,selected,h,th,span},i)=>{
      h*=factor;th*=factor;span*=factor
      const roll=side?-90:spine&&i===1?-4:0
      const y=bottom-(selected?-1:2)
      place(b,x+span/2,y-(side?th:h)/2,h,angle,selected&&!side?-3:0,roll,{width:th,base:y,stacked:side,depth:selected?39:5+i})
      x+=span+gap*factor
    })
    continue
   }
   let groups=row.map((b,i)=>{
    const frontSlots=compact?[[1,7],[3,9],[0,6]]:[[1,5,10,14],[0,4,9,13],[2,6,11,15]]
    let forward=!only&&(study.layout==='auto'&&j===0&&!dense|| (dense?(!b.vol&&(frontSlots[j].includes(i)||row.length===1)):(row.length<5?i===1||row.length===1||i===3:(j===0?(i===0||i===2||i===cap-1):(i===2||i===3||i===cap-1)))))
    if(!only&&study.fronts>=0)forward=Math.floor((i+1)*study.fronts/100+.5)>Math.floor(i*study.fronts/100+.5)
    let h=rh*(dense?.74:singleTier?.703:.759)*b.h,th=Math.max(h*b.d/(dense?143:165),h*(dense?.179:.153))
    return {b,i,h,th,forward,span:forward?h*b.ratio+th*.4:th}
   })
   let total=groups.reduce((q,g)=>q+g.span+3,0)
   let factor=Math.min(1,(space-30)/total)
   const free=Math.max(0,space-total*factor-27)
   const breathing=only||groups.length<4&&!singleTier?0:Math.min(rh*(singleTier?.045:.146),free/(groups.length+1))
   let x=margin+Math.max(11,(space-total*factor-breathing*(groups.length-1))*.5)
   groups.forEach(({b,i,h,th,forward,span})=>{
    h*=factor;span*=factor;th*=factor
    place(b,x+span/2,bottom-h/2,h,forward?9:90,0,0,{width:th,base:bottom})
    x+=span+3*factor+breathing
   })
   const endH=rh*.41*factor
   if(study.decorate&&x+45<W-margin)block('bookend',x+3-breathing,bottom-endH,28,endH)
  }
 }else if(r===3){
  board(0,H*.699,W,H*.301,'desk')
  const cap=Math.min(list.length,dense?(compact?7:9):5)
  const data=Array.from({length:cap},(_,i)=>describe(list[(ix+i-Math.floor(cap/2)+list.length)%list.length]))
  const f=Math.floor(data.length/2)
  capacity=1;columns=cap
  data.forEach((b,i)=>{
   const j=i-f,p=Math.abs(j),sign=Math.sign(j)
   const heroH=Math.min(H*.682,W*(dense?.318:.383))
   const h=!p?heroH:heroH*b.h*(dense?.794-p*.055:.755-p*.021)
   const x=W*.5+sign*W*(dense?.135+.067*p:p===1?.209:.282)
   const bottom=H*(.879-(dense?.018:.014)*p)
   const lean=!dense&&p===2?-sign*11:0
   const yaw=!p?5:90+sign*(p===1?5:9)
   const tilt=p?-13:-1,theta=Math.abs(tilt)*Math.PI/180
   const z=p?Math.min(W*(dense?.039:.043),h*.16):h*.139
   const span=h*Math.cos(theta)+Math.sin(theta)*b.ratio*h
   place(b,x,bottom-span/2,h,yaw,tilt,lean,{base:bottom,depth:50-p,width:z})
  })
  pages=list.length;frameNo=ix
 }else if(r===4){
  // 四格榫架。开函、平叠、斜靠和立放共用同一层板上沿。
  const wood=Math.max(9,W*.016),base=H*.921,t=H*.037
  const cap=dense?24:roomy?9:15,data=paged(cap)
  columns=4
  const split=[0,.233,.482,.72,1]
  split.forEach((f,i)=>block('post'+(i===4?' right':i?' inside':''),i===4?W-wood:W*f,0,wood,H))
  block('crown',0,0,W,t)
  block('shoji',wood,t,W-2*wood,base-t)
  board(0,base,W,t)
  const shelf=(col:number,y:number)=>board(W*split[col]+wood*.68,H*y,W*(split[col+1]-split[col]),t*.79)
  shelf(1,.384);shelf(2,.468);shelf(3,.48)
  function group(arr:Volume<T>[],cx:number,bottom:number,span:number,h:number,angle=0){
    if(!arr.length)return
    const inc=Math.min(span/arr.length,h*.216)
    arr.forEach((b,i)=>{
      const length=h*Math.min(1,b.h),rz=angle&&(i!==arr.length-1||arr.length<3)?angle:0
      const rad=Math.abs(rz)*Math.PI/180
      const hh=length*Math.cos(rad)+inc*Math.sin(rad)
      const x=cx+(i-(arr.length-1)/2)*(inc+1)
      place(b,x,bottom-hh/2,length,90,0,rz,{width:inc*.95,base:bottom})
    })
  }
  const n=data.length,box=data.slice(0,Math.min(n,dense?4:n<5?2:3)),caseH=Math.min(H*.694,W*.384)
  if(box.length){
    let span=Math.min(W*.168,box.length*caseH*.151)
    block('casebox',W*.131-span/2-8,base-caseH*1.075,span+16,caseH*1.075+2)
    group(box,W*.131,base,span,caseH)
  }
  const rest=data.slice(box.length),hero=rest.shift()
  let stack=rest.splice(0,dense?4:rest.length<5?1:2)
  const th=Math.min(W*.037,H*.25/Math.max(1,stack.length))
  stack.forEach((b,i)=>{
    const w=Math.min(W*.192,H*.423),bottom=H*.384-i*th
    place(b,W*.364+(i%2?2:-2),bottom-th*.49,w,90,0,-90,{width:th-1,base:bottom,stacked:true})
  })
  const q=Math.ceil(rest.length/4)
  const cells=[rest.splice(0,q),rest.splice(0,Math.ceil(rest.length/3)),rest.splice(0,Math.ceil(rest.length/2)),rest]
  group(cells[0],W*.61,H*.468,W*.173,Math.min(W*.23,H*.35),-13)
  group(cells[1],W*.868,H*.48,W*.211,Math.min(W*.24,H*.357))
  group(cells[2],W*.866,base,W*.208,Math.min(W*.23,H*.367))
  group(cells[3],W*.334,base,W*.128,Math.min(W*.199,H*.414),-11)
  if(hero){
    const h=Math.min(W*.186/hero.ratio,H*.441)
    place(hero,W*.531,base-h/2,h,9,0,0,{base,depth:43})
  }
 }else if(r===5){
  // 石台后排以正封为主，前方错一级，不把展台均分成六个商品格。
  const data=paged(dense?18:roomy?7:12)
  columns=4
  const solo=data.length<4
  const hero=data.shift()
  const left=data.splice(0,solo?1:dense?4:roomy?2:3)
  const middle=data.splice(0,solo?0:dense?3:2)
  const right=data
  const plinth=(x:number,w:number,y:number,cls='')=>board(W*x,H*y,W*w,H*(1-y),'podium '+cls)
  function artWall(row:Volume<T>[],x:number,w:number,y:number){
    const pitch=W*w/Math.max(1,row.length)
    row.forEach((b,i)=>{
      const h=Math.min(pitch*.995/b.ratio,H*(.436-(i%3)*.025))*Math.min(1,b.h)
      place(b,W*x+(i+.5)*pitch,H*y-h/2,h,i%2?-6:8,0,0,{base:H*y})
    })
  }
  plinth(.029,.391,.566,'rear')
  plinth(.436,.294,.536,'rear')
  artWall(left,.047,.346,.566)
  artWall(middle,.464,.254,.536)
  plinth(.321,.313,.693,'middle')
  plinth(.656,.318,.776,'end')
  if(hero){
    const h=Math.min(H*.54,W*.251/hero.ratio)
    place(hero,W*.44,H*.693-h/2,h,18,-1,0,{width:h*.14,depth:55,base:H*.693})
  }
  const span=Math.min(W*.278/Math.max(1,right.length),H*.083)
  right.forEach((b,i)=>{
    const h=Math.min(W*.264,H*.466)*b.h*(i<2?1:.923)
    place(b,W*.813+span*(i-(right.length-1)/2),H*.776-h/2,h,90,0,0,{width:span*.929,base:H*.776})
  })
 }else if(r===6){
  // 桌面共用一组正交投影。箱体的前沿、侧面、书脊和页口使用同一相机角度。
  const n=roomy?4:dense?10:6
  const data=paged(n*2+(roomy?4:7))
  columns=n
  const elev=Math.min(42,Math.max(23,75*H/W)),e=elev*Math.PI/180
  const alpha=36*Math.PI/180,ux=Math.cos(alpha),uy=-Math.sin(e)*Math.sin(alpha)
  const vx=Math.sin(alpha),vy=Math.sin(e)*Math.cos(alpha),vertical=Math.cos(e)
  const rim=Math.max(5,H*.015)
  const pitch=Math.min(W*.073,H*.149)
  const height=Math.min(H*.409,W*.252)
  const trayDepth=height*.802
  function panel(kind:string,x:number,y:number,w:number,h:number,a:number,b:number,c:number,d:number,rank:number){
    boards.push({kind:'pine-plane '+kind,style:{...position(0,0,w,h),transform:'matrix('+[a,b,c,d,x,y].join(',')+')',zIndex:rank}})
  }
  function bin(row:Volume<T>[],x:number,y:number,span:number,rank:number){
    if(!row.length)return
    const upright=H*.168*vertical,farX=x-vx*trayDepth,farY=y-vy*trayDepth
    const w=span+rim*2
    panel('bin-floor',farX,farY,w,trayDepth,ux,uy,vx,vy,rank)
    panel('bin-in',farX,farY-upright,w,upright,ux,uy,0,1,rank+1)
    panel('bin-lip',farX,farY-upright,w,rim,ux,uy,vx,vy,rank+2)
    const sideX=farX+w*ux,sideY=farY+w*uy-upright
    panel('bin-in',sideX,sideY,trayDepth,upright,vx,vy,0,1,rank+2)
    panel('bin-lip',sideX-rim*ux,sideY-rim*uy,rim,trayDepth,ux,uy,vx,vy,rank+3)
    row.forEach((b,i)=>{
      const h=height*(.96+.066*Math.sin(i*4))*b.h
      const d=Math.min(pitch,(span-rim)/row.length),s=rim+d*(i+.5),v=h*b.ratio/2+rim+Math.cos(i*7)*rim*.42
      // 沿箱底长边同向倚靠。变更倾角时，书脚仍落在原来的槽位。
      const lean=(rank===32?-6.5:-10.5)*study.lean/100
      const rad=lean*Math.PI/180,mid=s-h*Math.sin(rad)*.5
      place(b,x+ux*mid-vx*v,y+uy*mid-vy*v-h*vertical*Math.cos(rad)*.5,h,126,-elev,lean,
        {width:d*.95,depth:rank+9+row.length-i,crate:true})
    })
    panel('bin-side',farX,farY-upright,trayDepth,upright,vx,vy,0,1,rank+30)
    panel('bin-lip',farX,farY-upright,rim,trayDepth,ux,uy,vx,vy,rank+31)
    panel('bin-front',x,y-upright,w,upright,ux,uy,0,1,rank+32)
    panel('bin-lip',x-rim*vx,y-upright-rim*vy,w,rim,ux,uy,vx,vy,rank+33)
    if(study.decorate&&rank===32)slips.push({style:{left:x+span*.11+'px',top:y-upright*.84+span*uy*.24+'px',
      transform:'matrix('+[ux,uy,0,1,0,0].join(',')+')'},text:study.name||rooms[study.room]})
  }
  const top=data.shift(),other=data.length>5?data.pop():undefined
  const amount=Math.min(n,Math.max(1,Math.ceil(data.length*.385)))
  const tray=Math.min(W*.382,H*.768,pitch*Math.max(2,amount+.3)),startX=W*.101,startY=H*.925
  bin(data.splice(0,amount),startX,startY,tray,32)
  bin(data.splice(0,amount),startX+ux*(tray+rim*4),startY+uy*(tray+rim*4),tray,4)
  function laid(b:Volume<T>,x:number,y:number,h:number,angle:number,depth:number,th:number){
    place(b,x,y,h,angle,-elev,0,{width:th,flatLay:true,depth})
  }
  if(top)laid(top,W*(list.length===1?.5:.636),H*(list.length===1?.5:.748),Math.min(W*.293,H*(list.length===1?.64:.453)),33,72,H*.052)
  if(other)laid(other,W*.356,H*.842,Math.min(W*.24,H*.373),20,70,H*.041)
  const blockH=Math.min(H*.427,W*.251)
  data.forEach((b,i)=>{
    const side=H*.06
    laid(b,W*.844+(i%3-1)*3,H*.443-i*side*vertical,blockH,-34+(i%3-1)*2,52+i,side)
  })
 }

 const books=objs.map((p,i)=>{
   const {h,stacked,z,x,y,l}=p
   const style={...position(x,y,p.flatLay?h*.8:p.crate?z*.89:stacked?h:l,p.flatLay?h*.58:stacked?z:h),'--shade':r===2||r===6?-1:1,
    '--shadow':Math.max(3,h*.027)+'px','--depth':p.depth||i+1}
   return {...p,style}
 })
 return {r,poster,boards,books,labels,slips,engraved,pages,frameNo,capacity,columns}
}
