/** 预览与落盘共用同一次排位。传入完整的可见书架，不能只传搜索命中或当前页。 */
export type Pose='front'|'spine'|'stack'
export type Placement={manual:boolean;order:string[];fixed:string[];pose:Record<string,Pose>}
export type PlacementChange={pose?:Pose;at?:number;fixed?:boolean;mode?:'auto'|'manual'|'reset'}
export function emptyPlacement():Placement{return {manual:false,order:[],fixed:[],pose:{}}}

export function planPlacement(plan:Placement,visible:string[],ids:string[],change:PlacementChange){
 const shown=new Set(visible),selected=new Set(ids),pins=new Set(plan.fixed)
 const order=[...new Set([...plan.order,...visible])]
 let slots:number[]=[]
 const fail=(reason:string)=>({next:plan,slots,reason})
 if(change.mode==='auto')return {next:{...plan,manual:false},slots,reason:''}
 if(change.mode==='reset'){
  // 本次重置仅涉及可见作品。隐私隐藏和暂不可用的作品保持原始槽位和属性。
  const next=emptyPlacement()
  if(order.some(k=>!shown.has(k))||plan.fixed.some(k=>!shown.has(k))||Object.keys(plan.pose).some(k=>!shown.has(k))){
   let i=0
   const sequence=[...shown]
   next.order=order.map(k=>shown.has(k)?sequence[i++]:k)
   next.fixed=plan.fixed.filter(k=>!shown.has(k))
   next.pose=Object.fromEntries(Object.entries(plan.pose).filter(([k])=>!shown.has(k)))
  }
  return {next,slots,reason:''}
 }
 if(change.mode==='manual')return {next:{...plan,manual:true,order},slots,reason:''}
 if(!ids.length)return fail('请先选择作品。')
 if(ids.some(k=>!shown.has(k)))return fail('选中范围已变，请重新选择。')
 const next={...plan,manual:true,order}
 if(change.at!==undefined){
  const at=change.at
  if(!Number.isInteger(at)||at<1||at>shown.size)return fail('请输入 1 到 '+shown.size+' 之间的整数。')
  if(ids.some(k=>pins.has(k)))return fail('选中项含固定作品，请先解除固定或取消选择。')
  const positions:number[]=[],remaining:string[]=[],moving:string[]=[]
  let slot=0
  for(const key of order){
   if(!shown.has(key))continue
   slot++
   if(pins.has(key))continue
   positions.push(slot)
   ;(selected.has(key)?moving:remaining).push(key)
  }
  // 从指定位置起向后跳过固定项。末端容纳不下时，宁可说明原因也不悄悄往前挤。
  const insertion=positions.findIndex(n=>n>=at)
  if(insertion<0||positions.length-insertion<moving.length)return fail('从这里起空位不足，请选更靠前的位置。')
  slots=positions.slice(insertion,insertion+moving.length)
  const sequence=[...remaining.slice(0,insertion),...moving,...remaining.slice(insertion)]
  let i=0
  next.order=order.map(k=>shown.has(k)&&!pins.has(k)?sequence[i++]:k)
  if(next.order.every((key,i)=>key===order[i]))return fail('所选作品已经在目标位置。')
 }
 if(change.pose){
  next.pose={...plan.pose}
  for(const id of ids)next.pose[id]=change.pose
 }
 if(change.fixed!==undefined)next.fixed=change.fixed?[...new Set([...plan.fixed,...ids])]:plan.fixed.filter(k=>!selected.has(k))
 return {next,slots,reason:''}
}
