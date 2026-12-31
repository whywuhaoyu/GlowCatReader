import {coverSeed,type CoverChoice,type CoverBook} from './cover_design'
import {editionFor} from './edition_art'
import {coverMode,type Family} from './privacy'
import {catalogue,keyFor} from './catalogue'
import {rooms,type Study} from './study'

export type RoomWork={id:string;title:string;author:string;description?:string|null}
type Volume<T>={id:string;item:T;book:CoverBook;ratio:number;h:number;d:number;vol:number}
type Pose={width?:number;base?:number;depth?:number;flat?:boolean;stacked?:boolean;crate?:boolean;flatLay?:boolean;wrapped?:boolean
 hit?:{dx:number;dy:number;w:number;h:number};tab?:{x:number;y:number}}
type Placement<T>=Pose&{b:Volume<T>;x:number;y:number;h:number;ry:number;rx:number;rz:number;z:number;l:number}
const position=(x:number,y:number,width:number,height:number)=>({left:x+'px',top:y+'px',width:width+'px',height:height+'px'})

/** 以层板上沿为书底。只为本架生成尺寸和书体，筛选、排序以及 ID 均沿用工作区。 */
export function roomDisplay<T extends RoomWork>(list:readonly T[],ix:number,W:number,H:number,study:Study,
    family:Family,cover:(item:T)=>CoverBook,preview?:(item:T)=>CoverChoice|undefined){
 const compact=W<775||H<418,roomy=study.spacing==='roomy',dense=study.spacing==='dense',few=list.length<=3
 const plan=catalogue.value[family]
 const manual=study.poses&&plan.manual&&!preview&&list.some(b=>plan.pose[keyFor(family,b.id)])
 const r=manual?study.room===0||study.room===2||study.room===5?2:1:study.layout==='auto'?study.room:({spine:1,front:2,focus:3,series:study.room===4?4:1,mix:study.room===6?6:study.room===5?5:1})[study.layout]
 const poster=!manual&&study.style==='C'&&study.layout==='auto'
 const boards:{kind:string;style:ReturnType<typeof position>&{transform?:string;zIndex?:number}}[]=[]
 const labels:{id:string;index:number;title:string;style:ReturnType<typeof position>}[]=[]
 const slips:{style:{left:string;top:string;transform:string;maxWidth:string};text:string}[]=[]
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
 // 仅利用已留空的位置。摆件不计入书架容量，也不缩小真实书籍。
 function statuette(center:number,base:number,edge:number,onBook=false){
   if(study.decorate&&edge>=(onBook?36:53))block(onBook?'reader-statuette on-book':'reader-statuette',center-edge/2,base-edge,edge,edge)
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
  const header=engraved?Math.min(H*.18,128):r===2&&!few&&!dense?H*.048:0,nrow=few||H<295?1:dense&&H>=440?3:2
  const cols=few?Math.max(1,list.length):roomy?(compact?3:4):dense?(compact?6:9):compact?4:6
  columns=cols
  const data=paged(Math.max(1,cols)*nrow)
  const side=compact?22:W*(r===2?.038:.029),gap=(W-2*side)/Math.max(1,cols),rh=(H-header-(r===0?16:24))/nrow
  for(let j=0;j<nrow;j++){
   const level=header+(j+1)*rh-(r===2?rh*.028:rh*.065)
   if(r===2){
     board(0,level,W,Math.min(17,H*.022),'floating')
     if(j===nrow-1&&data.length>j*cols&&data.length<(j+1)*cols)
       statuette(side+gap*(data.length-j*cols+.5),level,Math.min(140,gap*.78,rh*.49))
   }
   for(let i=0;i<cols;i++){
    let b=data[j*cols+i];if(!b)continue
    const selected=r===2&&b.id===list[ix]?.id
    const h=Math.min(rh*(r===2?.776:.805),gap*(r===2?1.14:1.087),gap*.855/b.ratio,few?H*.61:Infinity)*b.h*(selected?1.095:1)
    const bottom=level+(selected?Math.min(8,H*.011):-2)
    place(b,side+gap*(i+.5),bottom-h/2,h,r===2?(i%3===2?-5:4):0,r===2?-4:0,0,{flat:r===0,base:bottom,depth:selected?48:0})
   }
  }
 }else if(r===1){
  const margin=Math.max(15,W*.029),space=W-2*margin
  const only=study.layout==='spine'||study.layout==='series'
  const slot=dense?28:roomy?Math.max(48,Math.min(63,(H-12)*.116)):44
  const maxCols=only?Math.max(2,Math.floor(space/slot)):roomy?4:dense?(compact?11:16):6
  const singleTier=list.length>0&&list.length<=maxCols&&(only||!dense&&study.layout==='auto')
  const classic=study.layout==='auto'&&!dense&&!roomy&&study.fronts<0
  // 在高缩放的小窗中，书高仍有约 80 像素时保留胡桃木双层柜，避免翻页和摆件突变。
  const twoTierHeight=classic&&study.room===1&&W>=440?264:296
  // 书脊能放下一层时不留整层空柜。单页多层均摊书目，键盘上下沿相同列数移动。
  const maxRows=singleTier||H<twoTierHeight||roomy&&list.length<=maxCols?1:dense&&H>=440?3:2
  const nrow=only&&list.length?Math.min(maxRows,Math.ceil(list.length/maxCols)):maxRows
  const cap=only&&list.length?Math.min(maxCols,Math.ceil(list.length/nrow)):maxCols
  columns=cap
  const data=paged(nrow*cap),top=H*.082,rh=(H-top-12)/nrow
  const cabinet=classic&&nrow===2
  const walnut=nrow===2&&study.room===1&&study.edge==='plain'&&(study.wood==='auto'||study.wood==='nut')
  if(walnut)block('walnut-case',0,0,W,H)
  else{
   block('post',0,0,margin,H);block('post right',W-margin,0,margin,H);block('crown',0,0,W,top)
  }
  for(let j=0;j<nrow;j++){
   // 柜体底图的两块承托面在 1024 高度中的 502 和 954 处。自选层板继续按尺寸计算。
   const bottom=walnut?H*(j===0?502:954)/1024:singleTier?H*.835:top+(j+1)*rh-Math.max(12,H*(cabinet?.05:.039))
   if(!walnut)board(margin*.98,bottom,W-margin*1.96,top*.49)
   const row=data.slice(cap*j,cap*(j+1));if(!row.length)continue
   // 上层保留六本正封。下层以成组书脊、横放单册和正封相间，所有书仍按原顺序出现。
   if(cabinet&&row.length>=4){
    const baseH=Math.min(H*.314,space/(row.length*.684+.18))
    const bottomRow=j===1
    const strip=bottomRow&&row.length>=5
    // 横放的书从右上方俯看。两个转角相同，给书口和真实的封面投影留出宽度。
    const pitch=8,cos=Math.cos(pitch*Math.PI/180),sin=Math.sin(pitch*Math.PI/180)
    const cells=row.map((b,i)=>{
     const selected=b.id===list[ix]?.id
     const spine=strip&&i<2,side=strip&&i===3
     const h=baseH*(.994+(b.h-.985)*.41)*(selected&&!side?1.105:1)
     const th=Math.min(h*.208,Math.max(h*b.d/147,h*.146))
     const angle=spine?90:side?90:selected?31:strip&&i===2?22:2
     const span=side?h*(cos+b.ratio*sin):spine?th:h*b.ratio*Math.cos(angle*Math.PI/180)+th*Math.sin(angle*Math.PI/180)
     return {b,selected,angle,spine,side,h,th,span}
    })
    const used=cells.reduce((sum,c)=>sum+c.span,0)
    const gap=Math.min(baseH*(strip?.115:.078),Math.max(9,(space-used-48)/(cells.length-1)))
    const factor=Math.min(1,(space-Math.max(15,W*.036))/(used+gap*(cells.length-1)))
    const occupied=factor*(used+gap*(cells.length-1))
    let x=(W-occupied)*.5
    cells.forEach(({b,angle,spine,side,selected,h,th,span},i)=>{
      h*=factor;th*=factor;span*=factor
      const roll=side?-90:spine&&i===1?-4:0
      const y=bottom-(selected?-1:2)
      const rise=side?th*cos+h*sin*(b.ratio*cos+sin):h
      const center=y-rise/2
      place(b,x+span/2,center,h,angle,side?-pitch:selected?-3:0,roll,{width:th,base:y,stacked:side,depth:selected?39:5+i})
      if(side)statuette(x+span*.58,center-th*cos/2+h*.002,Math.min(126,h*.49),true)
      x+=span+gap*factor
    })
    continue
   }
   const height=singleTier&&only?(dense?.476:roomy?.696:.63):dense?.74:singleTier?.703:.759
   let groups=row.map((b,i)=>{
    const frontSlots=compact?[[1,7],[3,9],[0,6]]:[[1,5,10,14],[0,4,9,13],[2,6,11,15]]
    let forward=!only&&(study.layout==='auto'&&j===0&&!dense|| (dense?(!b.vol&&(frontSlots[j].includes(i)||row.length===1)):(row.length<5?i===1||row.length===1||i===3:(j===0?(i===0||i===2||i===cap-1):(i===2||i===3||i===cap-1)))))
    if(!only&&study.fronts>=0)forward=Math.floor((i+1)*study.fronts/100+.5)>Math.floor(i*study.fronts/100+.5)
    let h=rh*height*b.h,th=Math.max(h*b.d/(dense?143:165),h*(dense?.179:.153))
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
   const right=x+3-breathing,available=W-margin-right-8
   if(study.decorate&&available>76&&(singleTier||j===nrow-1)){
    const size=Math.min(152,available,rh*.46)
    statuette(right+size*.5,bottom,size)
   }else if(study.decorate&&available>37)block('bookend',right,bottom-endH,28,endH)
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
  const hero=data.splice(ix-frameNo*capacity,1)[0]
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
  artWall(left,.039,.303,.566)
  artWall(middle,.524,.203,.536)
  plinth(.321,.313,.693,'middle')
  plinth(.656,.318,.776,'end')
  if(hero){
    const h=Math.min(H*.54,W*.251/hero.ratio)
    place(hero,W*.444,H*.693-h/2,h,18,-1,0,{width:h*.14,depth:55,base:H*.693})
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
  const elev=Math.min(42,Math.max(23,73*H/W)),e=elev*Math.PI/180
  const alpha=38*Math.PI/180,ux=Math.cos(alpha),uy=-Math.sin(e)*Math.sin(alpha)
  const vx=Math.sin(alpha),vy=Math.sin(e)*Math.cos(alpha),vertical=Math.cos(e)
  const rim=Math.max(5,Math.min(W*.014,H*.0165))
  const pitch=Math.min(W*.068,H*.137)
  // 搜索结果和最后一页按当页书量摆放，少量书共用一只箱子。
  const count=data.length,singleBin=count<=5
  const top=data.shift(),other=data.length>5?data.pop():undefined
  const amount=singleBin?data.length:Math.min(n,Math.round(data.length*.38))
  const span=Math.min(W*.382,H*.768,pitch*Math.max(2,amount+.36))
  // 高窗里右侧的书堆会遮住后箱。把两箱移到上半桌，桌前给两摞书和正在读的书各留一个位置。
  const frontRow=!singleBin&&H>W*.61
  const tall=Math.min(H*.485,W*.28),startY=H*(singleBin ? .819 : frontRow ? .70 : .9)
  // 两个箱子越宽，离镜头最远的书角越高。给后排书口和倾斜的书脊留出投影高度。
  const rows=data.length>amount?2:1
  const rise=-uy*(span*rows+rim*5)+tall*1.05*(vertical+vy*.82-uy*.226*study.lean/100)
  const fit=Math.min(1,(startY-H*.026)/rise)
  const tray=span*fit,height=tall*fit,trayDepth=height*.802
  // 桌前另起一排时，按两只木箱投影的总宽度居中，少量筛选结果也不偏到桌角。
  const stride=ux*(tray+rim*4)+W*.038
  const firstCenter=singleBin?W*.29:(W-stride)*.5
  const left=singleBin||frontRow?firstCenter+(vx*trayDepth-ux*(tray+rim*2))*.5:W*.096
  const startX=Math.max(left,vx*trayDepth+rim*1.16)
  function panel(kind:string,x:number,y:number,w:number,h:number,a:number,b:number,c:number,d:number,rank:number){
    boards.push({kind:'pine-plane '+kind,style:{...position(0,0,w,h),transform:'matrix('+[a,b,c,d,x,y].join(',')+')',zIndex:rank}})
  }
  function bin(row:Volume<T>[],x:number,y:number,span:number,rank:number){
    if(!row.length)return
    const near=rank===32,cut=near?' near':' rear'
    const upright=Math.min(H*.157,height*.396)*vertical,farX=x-vx*trayDepth,farY=y-vy*trayDepth
    const w=span+rim*2,shoulder=upright*2,knee=trayDepth*.61
    // 侧板前低后高，刨口沿肩线折下。远端的板先画，近端和唇边最后遮住书脚。
    function endBoard(left:number,top:number,outside:boolean){
      const z=rank+(outside?30:2),edge=outside?0:-rim
      panel((outside?'bin-side':'bin-in')+' shaped'+cut,left,top,trayDepth,shoulder,vx,vy,0,1,z)
      panel('bin-lip',left+edge*ux,top+edge*uy,rim,knee,ux,uy,vx,vy,z+1)
      panel('bin-lip bevel',left+edge*ux+vx*knee,top+edge*uy+vy*knee,rim,trayDepth-knee,ux,uy,vx,vy+upright/(trayDepth-knee),z+1)
    }
    panel('bin-floor',farX,farY,w,trayDepth,ux,uy,vx,vy,rank)
    panel('bin-in',farX,farY-shoulder,w,shoulder,ux,uy,0,1,rank+1)
    panel('bin-lip',farX,farY-shoulder,w,rim,ux,uy,vx,vy,rank+2)
    endBoard(farX+w*ux,farY+w*uy-shoulder,false)
    const tilt=(near?9:13)*study.lean/100
    const headroom=Math.min(span*.24,height*Math.sin(tilt*Math.PI/180))
    const weight=row.map(b=>.65+Math.min(.87,b.d/61)+.1*Math.sin(coverSeed(b.id)%31))
    const pitchUnit=Math.min(pitch,(span-headroom)/weight.reduce((a,b)=>a+b,0))
    let foot=rim+headroom
    row.forEach((b,i)=>{
      const h=height*(.976+.041*Math.sin(i*4))*(1+(b.h-1)*.72)
      const d=pitchUnit*weight[i],v=h*b.ratio/2+rim*(1.15+.28*Math.cos(i*7))
      const lean=tilt*(.94+.045*Math.cos(i*2)),rad=lean*Math.PI/180
      const mid=foot+d/2-h*Math.sin(rad)/2
      foot+=d
      // 以箱沿以上的书脊为焦点，保留原书体中心供取书和放回动画使用。
      const spine=h*b.ratio/2,drift=h*ux*Math.sin(rad),rise=h*(vertical*Math.cos(rad)+uy*Math.sin(rad))
      const dx=vx*spine-drift*.15,dy=vy*spine-rise*.15
      place(b,x+ux*mid-vx*v,y+uy*mid-vy*v-h*vertical*Math.cos(rad)*.5,h,128,-elev,lean,
        {width:d*.958,depth:rank+9+row.length-i,crate:true,hit:{dx,dy,w:d*ux*.93,h:rise*.48},
          tab:{x:vx*spine-drift*.5,y:vy*spine-rise*.5}})
    })
    endBoard(farX,farY-shoulder,true)
    panel('bin-front'+cut,x,y-upright,w,upright,ux,uy,0,1,rank+32)
    panel('bin-lip front-lip',x-rim*vx,y-upright-rim*vy,w,rim,ux,uy,vx,vy,rank+33)
    if(study.decorate&&near){
      // 箱口较低时把纸签贴到前板上，给书脊留出可读、可点击的位置。
      const tab=span*.085,onBoard=upright<48
      const edge=onBoard?upright*.5:upright+vy*rim
      slips.push({style:{left:x+ux*tab+'px',top:y+uy*tab-edge+'px',maxWidth:span*.86+'px',
        transform:'matrix('+[ux,uy,0,1,0,0].join(',')+') translateY('+(onBoard?'-50%':'-96%')+')'},text:study.name||rooms[study.room]})
    }
  }
  bin(data.splice(0,amount),startX,startY,tray,32)
  bin(data.splice(0,amount),startX+stride,startY+uy*(tray+rim*4)-H*.014,tray,4)
  function laid(b:Volume<T>,x:number,y:number,h:number,angle:number,depth:number,th:number,wrapped=false,under=false){
    const a=Math.abs(angle)*Math.PI/180
    const halfY=(h*Math.sin(e)*(Math.cos(a)+b.ratio*Math.sin(a))+th*vertical)*.5
    const halfX=h*(Math.sin(a)+b.ratio*Math.cos(a))*.5
    // 横摞里的摄影画册可能比下面的书更宽。下层的操作中心取前侧短边，避免相邻长边重叠。
    const dx=Math.sign(angle)*h*Math.sin(a)*.5,dy=h*Math.cos(a)*Math.sin(e)*.5
    const hit=under?{dx,dy,w:h*.3,h:th*vertical*1.28}:undefined
    const tab={x:-dx,y:-dy-th*vertical*.5}
    place(b,Math.min(x,W*.988-halfX),Math.min(y,H*.978-halfY),h,angle,-elev,0,{width:th,flatLay:true,depth,wrapped,hit,tab})
  }
  if(top)laid(top,W*(count===1 ? .5 : singleBin ? .68 : frontRow ? .515 : .636),
    H*(count===1 ? .5 : singleBin ? .608 : frontRow ? .755 : .692),
    Math.min(W*(frontRow ? .27 : .288),H*(count===1 ? .64 : .497)),36,72,Math.min(W*.036,H*.054))
  // 每一摞只使用本页真实书籍，按实际厚度逐本累加高度。点下层书时才将它移到这摞的最上面。
  function pile(row:Volume<T>[],left:boolean){
    if(!row.length)return
    const lift=row.findIndex(b=>b.id===list[ix]?.id)
    if(lift>=0)row.push(...row.splice(lift,1))
    const size=left?Math.min(W*.21,H*.344):Math.min(H*.456,W*(frontRow ? .234 : .254))
    // 以这摞书最大半对角线统一留边，逐册贴齐桌边会压扁最下面几本书。
    const radius=size*.5*Math.hypot(1,Math.max(...row.map(b=>b.ratio)))
    const cx=Math.min(W*(left ? (frontRow ? .204 : .373) : .855),W*.988-radius-size*.022)
    let base=Math.min(H*(left ? .87 : frontRow ? .742 : .453),H*.978-radius*Math.sin(e))
    row.forEach((b,i)=>{
      const offset=Math.sin(i*4.17+.2),rake=left?34+offset*3:-38+offset*2.7
      const h=size*(.975+.025*Math.cos(i*4.3)),th=h*(.091+Math.min(.058,b.d/550))
      const mid=base-th*vertical/2
      laid(b,cx+offset*size*.022,mid,h,rake,(left?68:52)+i,th,!left&&study.decorate,i<row.length-1)
      base-=th*vertical
    })
  }
  if(other)pile(data.length>=4?[...data.splice(0,1),other]:[other],true)
  pile(data,false)
 }

 const books=objs.map((p,i)=>{
   const {h,stacked,z,x,y,l,hit,tab}=p
   const dx=hit?.dx||0,dy=hit?.dy||0
   const style={...position(x+dx,y+dy,hit?.w??(p.flatLay?h*.8:stacked?h:l),hit?.h??(p.flatLay?h*.58:stacked?z:h)),
    ...(hit&&{'--center-x':-dx+'px','--center-y':-dy+'px'}),
    ...(tab&&{'--tab-x':tab.x-dx+'px','--tab-y':tab.y-dy+'px'}),'--shade':r===2||r===6?-1:1,
    '--shadow':Math.max(3,h*.027)+'px','--depth':p.depth||i+1}
   return {...p,style}
 })
 return {r,poster,boards,books,labels,slips,engraved,pages,frameNo,capacity,columns}
}
