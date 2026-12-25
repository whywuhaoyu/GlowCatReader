/** 按最近使用顺序保存写作位置。书库偏好有单项大小限制，本机仍可查到更早的位置。 */
export type WritingLocation={project:string;chapter:string;scroll:number;caret:number}

function location(value:unknown):WritingLocation|undefined{
  if(!value||typeof value!=='object')return
  const {project,chapter,scroll,caret}=value as Partial<WritingLocation>
  if(!project||!chapter||typeof project!=='string'||typeof chapter!=='string')return
  return {project,chapter,scroll:Number(scroll)||0,caret:Number(caret)||0}
}

function locationsFrom(value:unknown):WritingLocation[]{
  const first=location(value)
  if(!first)return []
  const history=(value as {history?:unknown}).history
  const result=[first]
  if(Array.isArray(history))for(const item of history){
    const point=location(item)
    if(point)result.push(point)
  }
  return result
}

export function localLocations(raw:string|null):WritingLocation[]{
  try{return raw?locationsFrom(JSON.parse(raw)):[]}catch{return []}
}

export function mergedLocations(value:unknown,raw:string){
  const [latest,...history]=locationsFrom(value)
  if(!latest)return value
  const key=(p:WritingLocation)=>JSON.stringify([p.project,p.chapter])
  const seen=new Set([key(latest),...history.map(key)])
  for(const point of localLocations(raw)){
    if(!seen.has(key(point))){history.push(point);seen.add(key(point))}
  }
  return {...latest,history}
}

export function recentLocations(value:unknown,limit:number){
  const [latest,...previous]=locationsFrom(value)
  if(!latest)return
  const history:WritingLocation[]=[]
  let available=limit-JSON.stringify({...latest,history}).length
  if(available<0)return
  for(const point of previous){
    available-=JSON.stringify(point).length+(history.length?1:0)
    if(available<0)break
    history.push(point)
  }
  return {...latest,history}
}
