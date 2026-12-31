/** 漫画翻页、跨话和图像尺寸计算。页码从 0 开始。 */
export type Comic={cover_revision?:string;cover_source?:'page'|'original'|'custom';has_custom?:boolean;has_cover_page?:boolean;cover_previous?:boolean;id:string;source_id?:string;source_name?:string;version?:string;mode?:string|null;rating?:import('./privacy').Rating;title:string;author:string;tags:string;source:string;category:string;group_name:string;favorite:number;trashed:number;status:string;last_read:string;updated_at:string;created_at:string;count:number;read_count:number;downloads:number;withdrawn?:number;archived_downloads?:number;new_count:number;current_title:string|null;current_missing?:number|boolean;mixed_source:number;completed:number|null;progress:{chapter_id?:string;page?:number;half?:'left'|'right'}}
export const supportsComicUpdates=(mode?:string|null)=>mode==='series'||mode==='webimages'
export function followsComic(c:Comic){
  return c.source==='network'&&!c.trashed&&!!c.favorite&&supportsComicUpdates(c.mode)
}
export function comicCompletion(c:Comic){
  const continuing=c.source==='network'?supportsComicUpdates(c.mode)&&c.completed!==1:c.completed===0
  return continuing?'已追平':'已看完'
}
export function comicSource(c:Comic){
  if(c.mixed_source)return '漫画 · 混合来源'
  if(c.source==='network')return '网络漫画'
  return c.source==='local'?'漫画 · 原位置引用':c.source==='copy'?'漫画 · 已入库':'漫画'
}
export function comicPageCaption(page:number,half?:'left'|'right'){
  return '第 '+(page+1)+' 页'+(half==='left'?' · 左半页':half==='right'?' · 右半页':'')
}
export function pageLabel(c:Comic){
  const page=c.progress?.page
  return (c.current_title||c.progress?.chapter_id)&&page!=null&&Number.isInteger(page)&&page>=0?comicPageCaption(page,c.progress.half):''
}
export function comicPosition(c:Comic){
  const title=c.current_title||(c.progress?.chapter_id?'上次章节已不在目录':'')
  if(!title)return c.read_count||c.last_read||c.status==='done'||c.status==='reading'?'暂无具体阅读位置':'未开始阅读'
  return [title,pageLabel(c),c.current_missing?'已撤下':''].filter(Boolean).join(' · ')
}
export type Chapter={id:string;title:string;page_count:number;is_read:boolean|0|1;downloaded?:boolean|0|1;missing?:boolean|0|1;revised?:boolean|0|1}
export function canReadChapter(c?:Chapter){
  return !!c&&c.page_count>0&&(!(c.missing||c.revised)||!!c.downloaded)
}
export function canReadPage(c:Chapter|undefined,page=0){
  return !!c&&canReadChapter(c)&&Number.isInteger(page)&&page>=0&&page<c.page_count
}
export function chapterNotice(c?:Chapter){
  if(c?.missing&&c.revised&&!c.downloaded)return '旧版页序已变 · 请从目录选择新版'
  if(c?.missing)return canReadChapter(c)?'已撤下 · 离线可读':'已撤下 · 无离线副本'
  if(c?.revised)return canReadChapter(c)?'已改版 · 本机旧版':'已改版 · 待核对'
  return ''
}

/** 纯数字匹配完整话数，#序号定位原目录第几项。卷号、番外等仍可按原章名搜索。 */
export function chapterMatcher(query:string){
  const normalized=(text:string)=>text.normalize('NFKC').toLowerCase().replace(/\s+/g,'')
  const term=normalized(query)
  const ordinal=term.match(/^#(\d+)$/)
  if(ordinal)return (_:Chapter,index:number)=>index+1===Number(ordinal[1])
  if(/^\d+$/.test(term)){
    const number=Number(term)
    return (c:Chapter)=>{
      const title=normalized(c.title)
      const episode=title.match(/第?(\d+)(?:话|話|回|章|集)/)
      return episode?Number(episode[1])===number:title.match(/\d+/g)?.some(n=>Number(n)===number)??false
    }
  }
  return (c:Chapter)=>!term||normalized(c.title).includes(term)
}

export type Page={chapter:number; page:number}
export type Picture={width:number; height:number; left:number; top:number; right:number; bottom:number}
export type Layout='auto'|'strip'|'single'|'spread'|'horizontal'
export type Fit='width'|'height'|'contain'|'actual'
export const defaults={
  mode:'auto' as Layout,rtl:false,fit:'contain' as Fit,width:100,fixedWidth:900,fixed:false,
  zoom:100,gap:0,brightness:100,rotation:0,trim:false,bg:'#20262d',divider:true,
  soloCover:true,splitWide:false,filmstrip:true,autoHide:true,pin:false,autoFit:true
}
export type Preferences=typeof defaults
export function comicReaderPreferences(settings:Partial<Preferences>={}):Preferences{
  const prefs={...defaults,...settings}
  // 旧版智能模式只会自动适宽或适应窗口，另两种是手动选择。
  if(settings.autoFit===undefined&&(prefs.fit==='height'||prefs.fit==='actual'))prefs.autoFit=false
  return prefs
}
export function setComicMode(prefs:Preferences,value:Layout,strip=false){
  if(value===prefs.mode&&(value!=='auto'||prefs.autoFit))return
  prefs.mode=value
  prefs.autoFit=value==='auto'
  prefs.zoom=100
  prefs.fit=value==='strip'||value==='auto'&&strip?'width':value==='horizontal'?'height':'contain'
}
export function setComicFit(prefs:Preferences,key:Fit){
  prefs.autoFit=false
  prefs.fit=key
  prefs.zoom=100
}
export const clamp=(n:number,min:number,max:number)=>Math.min(max,Math.max(min,n))
export const pageKey=({chapter,page}:Page)=>chapter+'-'+page
export function adjacent(chapters:Chapter[],current:Page,direction:number):Page|null{
  let {chapter,page}=current
  page+=direction
  if(page>=0&&page<chapters[chapter].page_count)return {chapter,page}
  // 撤下的离线副本只允许主动打开。跨话、滚动预载和上下话按钮共用现行目录。
  if(chapters[chapter].missing)return null
  do{chapter+=direction}while(chapters[chapter]&&(chapters[chapter].missing||!canReadChapter(chapters[chapter])))
  if(!chapters[chapter])return null
  return {chapter,page:direction>0?0:chapters[chapter].page_count-1}
}
// 跨话仅保留当前附近的图片，避免把整部作品展开成数万张图。
export function nearby(chapters:Chapter[],current:Page){
  const result=[current]
  for(const direction of [-1,1]){
    let cursor:Page|null=current
    for(let i=0;i<(direction<0?2:4);i++){
      cursor=adjacent(chapters,cursor,direction)
      if(!cursor)break
      if(direction<0)result.unshift(cursor)
      else result.push(cursor)
    }
  }
  return result
}
export function spread(chapter:Chapter,current:Page,cover:boolean,isWide:(p:Page)=>boolean){
  const here=(page:number)=>({chapter:current.chapter,page})
  for(let i=0;i<chapter.page_count;){
    const solo=(!i&&cover)||i+1===chapter.page_count||isWide(here(i))||isWide(here(i+1))
    if(current.page===i||(!solo&&current.page===i+1))return solo?[here(i)]:[here(i),here(i+1)]
    i+=solo?1:2
  }
  return [current]
}
/**
 * 按阅读器选定的适配方式和扣除固定面板后的可用区域计算页面尺寸。
 * @param p 原图和裁边信息，加载完成前使用占位尺寸
 * @param settings 阅读器已解析智能适配或用户指定的缩放方式
 * @param width 可用宽度
 * @param height 可用高度
 * @param layout 当前阅读布局
 * @return 图片和旋转后外框的显示尺寸
 * @author why
 * @date 2026/12/10
 */
export function pictureSize(p:Picture|undefined,settings:Preferences,width:number,height:number,layout:Layout,side?:'left'|'right'){
  const image=p||{width:750,height:1060,left:0,right:0,top:0,bottom:0}
  let {left,right,top,bottom}=settings.trim?image:{left:0,right:0,top:0,bottom:0}
  // 在原图中线处分开。裁白边只影响纸张外沿，避免不对称留白挪动画稿中缝。
  if(side&&settings.rotation%180===0){
    const cut=image.width/2
    if((side==='left')===(settings.rotation%360===0))right=cut
    else left=cut
  }
  const w=image.width-left-right,h=image.height-top-bottom
  const rotated=settings.rotation%180!==0
  const boxW=rotated?h:w,boxH=rotated?w:h
  const contentWidth=settings.fixed?Math.min(width,settings.fixedWidth):width*settings.width/100
  const sx=contentWidth/boxW,sy=height/boxH
  const fit=settings.fit
  const scale=(fit==='width'?sx:fit==='height'?sy:fit==='actual'?1:Math.min(sx,sy))*settings.zoom/100
  return {
    width:Math.max(1,Math.round(boxW*scale)),height:Math.max(1,Math.round(boxH*scale)),
    rawW:image.width*scale,rawH:image.height*scale,
    clipW:w*scale,clipH:h*scale,dx:left*scale,dy:top*scale,
    slices:layout==='strip'&&!settings.rotation?Math.min(128,Math.ceil(boxH*scale/4096)):1,
  }
}
// 只对等比例缩小的同源图片采样。最多裁去各边 12%，避免整页留白被误判。
export function measure(image:HTMLImageElement,trim:boolean):Picture{
  const width=image.naturalWidth,height=image.naturalHeight
  const size={width,height,left:0,right:0,top:0,bottom:0}
  if(!width||!height||!trim)return size
  const canvas=document.createElement('canvas')
  const w=canvas.width=Math.min(width,256),h=canvas.height=Math.min(height,512)
  const ctx=canvas.getContext('2d')
  if(!ctx)return size
  ctx.drawImage(image,0,0,w,h)
  const data=ctx.getImageData(0,0,w,h).data
  function count(vertical:boolean,reverse:boolean){
    const outside=vertical?w:h,inside=vertical?h:w
    for(let row=0;row<Math.floor(outside*.12);row++){
      const pos=reverse?outside-1-row:row
      for(let col=0;col<inside;col++){
        const i=(vertical?col*w+pos:pos*w+col)*4
        if(data[i+3]>16&&Math.min(data[i],data[i+1],data[i+2])<242)return row
      }
    }
    return 0
  }
  return {width,height,left:count(true,false)*width/w,right:count(true,true)*width/w,top:count(false,false)*height/h,bottom:count(false,true)*height/h}
}
