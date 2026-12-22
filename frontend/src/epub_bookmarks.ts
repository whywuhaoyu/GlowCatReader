import type {BookMark,ImageAnchor} from './book_types'

export function bookmarkAt(mark:BookMark,chapter:number,offset:number,image?:ImageAnchor){
  if(mark.chapter!==chapter||mark.offset!==offset)return false
  const saved=mark.image_anchor
  if(!image||!saved)return !image&&!saved
  return image.index===saved.index&&Math.abs(image.y-saved.y)<=.02
}

const clamp=(v:number)=>Math.max(0,Math.min(1,v))
const guide=(frame:DOMRect)=>frame.top+Math.min(48,frame.height/4)

// 用同一条视口参考线采集和恢复图内坐标。出现顺序可区分复用同一资源的多张插图。
export function visibleImage(body:HTMLElement,frame:DOMRect,scroll:number):ImageAnchor|undefined{
  const images=body.getElementsByTagName('img')
  const line=guide(frame)
  const atLine=document.elementsFromPoint(frame.left+frame.width/2,line)
    .find(el=>el instanceof HTMLImageElement&&body.contains(el))
  if(atLine instanceof HTMLImageElement&&atLine.naturalWidth){
    const rect=atLine.getBoundingClientRect()
    return {index:Array.prototype.indexOf.call(images,atLine),y:clamp((line-rect.top)/rect.height),scroll}
  }
  // 细小插图、留白以及侧栏遮住参考点时，取参考线附近第一张可见图。
  let first:ImageAnchor|undefined
  for(let i=0;i<images.length;i++){
    const image=images[i]
    if(!image.naturalWidth)continue
    const rect=image.getBoundingClientRect()
    if(!rect.width||!rect.height||rect.right<=frame.left||rect.left>=frame.right||
      rect.bottom<=frame.top||rect.top>=frame.bottom)continue
    first={index:i,y:clamp((line-rect.top)/rect.height),scroll}
    if(rect.bottom>line)break
  }
  return first
}

export function alignImage(body:HTMLElement,host:HTMLElement,frame:DOMRect,paged:boolean,anchor:ImageAnchor){
  const image=body.getElementsByTagName('img')[anchor.index]
  if(!image)return 'missing'
  if(!image.complete)return 'loading'
  const rect=image.getBoundingClientRect()
  if(!image.naturalWidth||!rect.width||!rect.height)return 'missing'
  if(paged){
    const midpoint=host.scrollLeft+rect.left+rect.width/2-frame.left
    host.scrollLeft=Math.floor(midpoint/frame.width)*frame.width
  }else host.scrollTop+=rect.top+anchor.y*rect.height-guide(frame)
  return 'aligned'
}
