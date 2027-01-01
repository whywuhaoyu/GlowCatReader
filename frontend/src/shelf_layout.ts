import {computed, nextTick, onBeforeUnmount, ref, watch} from 'vue'
import {syncPreference} from './preferences_sync'

export type ShelfView = 'grid' | 'cover' | 'rows' | 'table'
export const columnOptions = [
  {value:'standard', label:'自动'},
  ...[2,3,4,5,6,7,8].map(n=>({value:String(n), label:n+' 列'})),
  {value:'compact', label:'紧凑'},
  {value:'spacious', label:'宽松'}
]

/** 宫格、图文列表和表格行高不同，切换时跟随第一本在看的书。 */
function viewport(gallery:HTMLElement){
  const container=gallery.closest<HTMLElement>('.cm-main')??gallery
  const pinned=container.querySelector<HTMLElement>('thead th,.cm-library-head')
  const bounds=container.getBoundingClientRect()
  return {container,top:Math.max(bounds.top,pinned?.getBoundingClientRect().bottom??0),bottom:bounds.bottom}
}

/** 仅从书架留白开始框选。书本上的拖动仍交给原来的分类、分组拖放。
 * 先预览范围，松手才改选择，避免整理栏出现时移动正在框选的书。 */
export function useShelfSelection(items:()=>{id:string}[], current:()=>string[],
  blocked:()=>boolean, apply:(ids:string[])=>void){
  let cancel:(()=>void)|undefined
  onBeforeUnmount(()=>cancel?.())
  watch(items,()=>cancel?.(),{flush:'sync'})
  return (event:PointerEvent)=>{
    const area=event.currentTarget as HTMLElement
    if(event.target!==area||event.pointerType!=='mouse'||event.button!==0||!event.isPrimary||
      event.altKey||event.defaultPrevented||event.offsetX>=area.clientWidth||event.offsetY>=area.clientHeight||blocked())return
    cancel?.()
    const {container,top,bottom}=viewport(area)
    const left=area.getBoundingClientRect().left,right=left+area.clientWidth
    if(event.clientY<top||event.clientY>=bottom)return
    const startX=event.clientX,startY=event.clientY+container.scrollTop
    const keep=event.ctrlKey||event.metaKey||event.shiftKey
    const base=new Set(keep?current():[])
    const allowed=new Set(items().map(item=>item.id))
    const boxes=new Map<string,{left:number;right:number;top:number;bottom:number}>()
    const frame=document.createElement('div')
    frame.className='shelf-selection-frame'
    frame.setAttribute('aria-hidden','true')
    const abort=new AbortController(),options={signal:abort.signal}
    const pointer=event.pointerId
    let x=startX,y=event.clientY,raf=0,active=false
    function finish(){
      cancelAnimationFrame(raf)
      abort.abort()
      if(area.hasPointerCapture(pointer))area.releasePointerCapture(pointer)
      frame.remove()
      cancel=undefined
    }
    function update(){
      const scroll=container.scrollTop
      const x1=Math.min(x,startX),x2=Math.max(x,startX)
      const y1=Math.min(y+scroll,startY),y2=Math.max(y+scroll,startY)
      const clipTop=Math.max(top,y1-scroll)
      Object.assign(frame.style,{left:x1+'px',top:clipTop+'px',width:Math.max(1,x2-x1)+'px',height:Math.max(1,Math.min(bottom,y2-scroll)-clipTop)+'px'})
      // 虚拟书架会回收滚出视口的行，记住经过的书在滚动内容中的坐标。
      for(const node of Array.from(area.querySelectorAll<HTMLElement>('[data-book],[data-comic]'))){
        const id=node.dataset.book||node.dataset.comic
        if(!id||!allowed.has(id))continue
        const r=node.getBoundingClientRect()
        boxes.set(id,{left:r.left,right:r.right,top:r.top+scroll,bottom:r.bottom+scroll})
      }
      return {x1,x2,y1,y2}
    }
    function paint(){
      raf=0
      if(!area.isConnected||blocked()){finish();return}
      update()
      const before=container.scrollTop
      if(y<top+16)container.scrollTop-=12
      else if(y>bottom-16)container.scrollTop+=12
      if(before!==container.scrollTop)raf=requestAnimationFrame(paint)
    }
    area.setPointerCapture(pointer)
    cancel=finish
    area.addEventListener('pointermove',e=>{
      if(e.pointerId!==pointer)return
      x=Math.min(right,Math.max(left,e.clientX))
      y=Math.min(bottom,Math.max(top,e.clientY))
      if(!active){
        if(Math.hypot(x-startX,y+container.scrollTop-startY)<5)return
        active=true
        document.body.append(frame)
      }
      if(!raf)raf=requestAnimationFrame(paint)
    },options)
    area.addEventListener('pointerup',e=>{
      if(e.pointerId!==pointer)return
      if(active){
        const {x1,x2,y1,y2}=update()
        for(const [id,r] of boxes)if(r.right>x1&&r.left<x2&&r.bottom>y1&&r.top<y2)base.add(id)
      }
      finish()
      if(!blocked()&&(active||!keep))apply([...base])
    },options)
    area.addEventListener('lostpointercapture',finish,options)
    area.addEventListener('pointercancel',finish,options)
    window.addEventListener('blur',finish,options)
    window.addEventListener('resize',finish,options)
    window.addEventListener('keydown',e=>{
      if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation()}
      if(!['Shift','Control','Meta'].includes(e.key))finish()
    },{...options,capture:true})
    event.preventDefault()
  }
}

/** 从实体陈列切回普通视图后，选中的作品若仍在画面内，就让它继续作为下一种布局的起点。 */
export function layoutAnchor(gallery:HTMLElement){
  const selected=gallery.querySelector<HTMLElement>('[data-study-focus]')
  if(selected){
    const {top,bottom}=viewport(gallery)
    const rect=selected.getBoundingClientRect()
    if(Math.min(rect.bottom,bottom)-Math.max(rect.top,top)>=Math.min(54,rect.height/2)){
      return selected.dataset.book||selected.dataset.comic
    }
  }
  return leadingItem(gallery)
}

export function leadingItem(gallery:HTMLElement,exceptBook?:string){
  const {container,top,bottom}=viewport(gallery)
  if(container.scrollTop<=1)return
  const cards=gallery.querySelectorAll<HTMLElement>('[data-book],[data-comic]')
  for(let index=0;index<cards.length;index++){
    const card=cards[index]
    if(exceptBook&&card.dataset.book===exceptBook)continue
    const rect=card.getBoundingClientRect()
    if(rect.top>=bottom)break
    if(rect.bottom-top>Math.min(54,rect.height/2))return card.dataset.book??card.dataset.comic
  }
}

export function revealItem(gallery:HTMLElement,id:string,align:'start'|'nearest'){
  const key=CSS.escape(id)
  const row=gallery.querySelector<HTMLElement>('[data-book="'+key+'"],[data-comic="'+key+'"]')
  if(!row)return
  const {container,top,bottom}=viewport(gallery)
  const rect=row.getBoundingClientRect()
  if(align==='nearest'&&Math.min(rect.bottom,bottom)-Math.max(rect.top,top)>=Math.min(rect.height*.6,160))return row
  container.scrollTop+=rect.top-top-4
  return row
}

/** 仅保存展示偏好。按实际可用宽度限制列数，拉宽后恢复用户选择。 */
export function useShelfLayout(section:'shelf'|'comics'){
  const key='inkdesk.'+section+'.'
  const comics=section==='comics'
  let saved:string|null=null, size:string|null=null
  try{
    saved=localStorage.getItem(key+'view')
    size=localStorage.getItem(key+'density')
  }catch{}
  // 旧版书架的 list 是数据表格，漫画的 list 是图文列表。
  const view=ref<ShelfView>(saved==='list'?(comics?'rows':'table'):saved==='cover'||saved==='rows'?saved:'grid')
  const legacySize=saved==='small'?'compact':saved==='large'?'spacious':'standard'
  const density=ref(size&&columnOptions.some(o=>o.value===size)?size:legacySize)
  watch([view,density],([mode,n])=>{
    const stored=mode==='table'||(comics&&mode==='rows')?'list':mode
    syncPreference(key+'view',stored)
    syncPreference(key+'density',n)
    try{
      localStorage.setItem(key+'view',stored)
      localStorage.setItem(key+'density',n)
    }catch{}
  })

  const gallery=ref<HTMLElement>()
  const width=ref(0)
  watch(gallery,(node,_,onCleanup)=>{
    if(!node){width.value=0;return}
    // 从阅读器返回时先取得列数，首屏定位不必等到下一帧的 ResizeObserver。
    if(!comics){
      const style=getComputedStyle(node)
      width.value=Math.max(0,node.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight))
    }
    const observer=new ResizeObserver(([entry])=>{width.value=entry.contentRect.width})
    observer.observe(node)
    onCleanup(()=>observer.disconnect())
  },{flush:'post'})
  const gap=computed(()=>{
    if(comics)return width.value<650?14:width.value<940?18:20
    // 书架按实际内容区排版，展开分类或调整系统缩放后自动重算。
    if(view.value==='cover')return Math.max(14,Math.min(28,Math.round(width.value*.02)))
    return Math.max(14,Math.min(30,Math.round(width.value*.019)))
  })
  const fit=(min:number)=>Math.max(1,Math.floor((width.value+gap.value)/(min+gap.value)))
  const columns=computed(()=>{
    if(!width.value)return 0
    const requested=Number(density.value)
    if(requested)return Math.min(requested,fit(114))
    // 纯封面省去书名与进度行，同宽可多排一册。手选列数、漫画布局保持原规则。
    if(!comics&&view.value==='cover'){
      const standard=width.value<860?118:126
      return fit(density.value==='compact'?114:density.value==='spacious'?178:standard)
    }
    const standard=comics?152:width.value>=860?154:136
    return fit(density.value==='compact'?128:density.value==='spacious'?202:standard)
  })
  const gridStyle=computed(()=>({
    '--shelf-columns':columns.value||1,
    '--shelf-gap':gap.value+'px'
  }))
  // 书架由 useBookShelfWindow 在新行挂载后恢复位置，避免两个滚动操作相互覆盖。
  if(comics)watch([view,density],async()=>{
    const id=gallery.value&&layoutAnchor(gallery.value)
    if(!id)return
    await nextTick()
    if(gallery.value)revealItem(gallery.value,id,'start')
  })
  // 只跟踪由键盘打开的条目，鼠标返回时不常驻焦点框或悬浮工具。
  const controls=comics?['.cm-cover','.cm-name']:[
    '.books-cover','.books-card-select input','.books-item-title>button:not(.books-edit)','tr[data-book]',
    '.shelf-row-read','.shelf-row-detail','.shelf-cover-detail'
  ]
  const control=(el:Element)=>controls.find(selector=>el.matches(selector))
  const target=(row:HTMLElement,selector:string)=>row.matches(selector)?row:row.querySelector<HTMLElement>(selector)
  let previous:string|undefined
  function rememberFocus(){
    const el=document.activeElement
    previous=el&&gallery.value?.contains(el)&&el.matches(':focus-visible')?control(el):undefined
  }
  function restoreFocus(row?:HTMLElement|null,fallback?:HTMLElement){
    const selector=previous
    previous=undefined
    if(!selector||document.activeElement!==document.body)return
    const control=row?target(row,selector):fallback
    control?.focus({preventScroll:true})
  }

  function moveByKey(e:KeyboardEvent){
    const pane=gallery.value,el=e.target
    if(!pane||!(el instanceof HTMLElement)||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.isComposing||e.defaultPrevented)return
    const selector=control(el)
    if(!selector)return
    const linear=view.value==='rows'||view.value==='table'
    if(linear&&(e.key==='ArrowLeft'||e.key==='ArrowRight'))return
    const row=el.closest<HTMLElement>('[data-book],[data-comic]')
    if(!row?.parentElement)return
    // 宫格中的 article 和表格 tbody 中的 tr 都是同级项。长按方向键时避免反复复制整座书架。
    const rows=row.parentElement.children
    const index=Array.prototype.indexOf.call(rows,row),step=linear?1:Math.max(1,columns.value)
    if(index<0)return
    const last=rows.length-1
    let next=index
    switch(e.key){
      case 'Home': next=0;break
      case 'End': next=last;break
      case 'ArrowUp': next-=step;break
      case 'ArrowDown':
        // 末行没排满时落在最后一本。已经在末行的按下键保持原位。
        if(Math.floor(index/step)<Math.floor(last/step))next=Math.min(last,index+step)
        break
      case 'ArrowLeft': next--;break
      case 'ArrowRight': next++;break
      default: return
    }
    e.preventDefault()
    const item=rows[next]
    if(!(item instanceof HTMLElement)||index===next)return
    const dest=target(item,selector)
    if(!dest||dest.matches(':disabled'))return
    dest.focus({preventScroll:true})
    const {container,top,bottom}=viewport(pane)
    const box=item.getBoundingClientRect()
    if(box.top<top||box.height>bottom-top)container.scrollTop+=box.top-top-3
    else if(box.bottom>bottom)container.scrollTop+=box.bottom-bottom+3
  }
  return {view,density,gallery,columns,gridStyle,control,moveByKey,rememberFocus,restoreFocus}
}

export function cycleDialogFocus(e:KeyboardEvent){
  if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||e.isComposing)return
  const dialog=e.currentTarget as HTMLDialogElement
  const active=document.activeElement
  if(active?.closest('dialog')!==dialog)return
  // WebView2 在弹窗首尾会多停一拍。样架的按钮仍有尺寸，但 inert 区域不能接收焦点。
  const items=Array.from(dialog.querySelectorAll<HTMLElement>('button:enabled,input:enabled,textarea:enabled,select:enabled,summary,a[href],[tabindex]'))
    .filter(n=>n.tabIndex>=0&&!n.matches(':disabled')&&!n.closest('[inert]')&&n.closest('dialog')===dialog
      &&n.getClientRects().length&&getComputedStyle(n).visibility==='visible')
  const first=items[0],last=items[items.length-1]
  if(!first||(e.shiftKey?first:last)!==active&&!active.matches('[autofocus][tabindex="-1"]'))return
  e.preventDefault()
  const target=e.shiftKey?last:first
  target.focus()
}

/** 原生 popover 进入顶层后用客户区坐标定位，字号、布局和窗口变化时重新避让。 */
export function useShelfPopup(){
 let panel:HTMLElement|undefined,trigger:HTMLElement|undefined
 let observing:ResizeObserver|undefined,changes:MutationObserver|undefined
 let shelf:HTMLElement|undefined,scene:HTMLElement|undefined
 // 快捷栏的锚点始终是按钮。仅在挡住书时临时缩览整座书架，保留分页、书位和底部题录。
 function fitShelf(){
  if(!shelf||!panel?.matches(':popover-open'))return
  const next=shelf.querySelector<HTMLElement>('.study-room > .room-scene')??undefined
  if(scene!==next){
   if(scene){
    observing?.unobserve(scene)
    scene.style.removeProperty('--room-overview')
   }
   scene=next
   if(scene)observing?.observe(scene)
  }
  if(!scene)return
  const area=scene.getBoundingClientRect()
  if(!area.height)return
  const available=area.bottom-panel.getBoundingClientRect().bottom-12
  let upper=area.bottom
  // 木箱与平放书的命中框只覆盖露出的部分，另量书体，避免压住斜向书口。
  const volumes=scene.querySelectorAll<HTMLElement>(
   ':scope > .room-book,:scope > :is(.bin-volume,.laid-volume,.resting-volume) :is(.bf,.edge.top)'
  )
  volumes.forEach(el=>{
   const box=el.getBoundingClientRect()
   if(box.height>0)upper=Math.min(upper,box.top)
  })
  // 上次缩览可能依然有效，先还原到未缩放的逻辑高度，避免重复缩小。
  const occupied=(area.bottom-upper)*scene.offsetHeight/area.height
  const scale=occupied>available&&occupied>0?Math.min(1,Math.max(.45,available/occupied)):1
  if(scale<1)scene.style.setProperty('--room-overview',scale.toFixed(5))
  else scene.style.removeProperty('--room-overview')
 }
 function position(){
  if(!panel||!trigger||!panel.matches(':popover-open'))return
  const rect=trigger.getBoundingClientRect()
  const below=innerHeight-rect.bottom-16,above=rect.top-16
  const up=below<220&&above>below
  panel.style.maxHeight=Math.max(0,up?above:below)+'px'
  if(panel.classList.contains('study-room-picker')){
   const start=trigger.closest('.study-bar')?.getBoundingClientRect().left??0
   panel.style.setProperty('--room-span',Math.max(420,Math.floor(rect.right-start-12))+'px')
  }
  const width=panel.offsetWidth
  // 菜单跟随入口。选书和切换房间都会让书的位置变化，不能拿书封当定位基准。
  const left=Math.max(8,Math.min(innerWidth-width-8,rect.right-width))
  panel.style.left=left+'px'
  panel.style.top=Math.max(8,up?rect.top-panel.offsetHeight-8:rect.bottom+8)+'px'
  fitShelf()
 }
 function release(){
  observing?.disconnect()
  changes?.disconnect()
  scene?.style.removeProperty('--room-overview')
  shelf=scene=undefined
  window.removeEventListener('resize',position)
  panel=trigger=undefined
 }
 onBeforeUnmount(release)
 return (event:Event)=>{
  const element=event.currentTarget as HTMLElement
  if(!element.matches(':popover-open')){if(panel===element)release();return}
  release()
  panel=element
  trigger=panel.parentElement?.querySelector<HTMLElement>('[popovertarget="'+panel.id+'"]')??undefined
  if(!trigger)return
  observing=new ResizeObserver(position)
  observing.observe(trigger);observing.observe(panel)
  const toolbar=trigger.closest('.study-bar')
  if(toolbar)observing.observe(toolbar)
  if(panel.classList.contains('study-room-picker')){
   shelf=trigger.closest<HTMLElement>('.shelf-browser,.cm-main')??undefined
   if(shelf){
    changes=new MutationObserver(fitShelf)
    changes.observe(shelf,{childList:true,subtree:true,attributes:true,attributeFilter:['class']})
   }
  }
  window.addEventListener('resize',position)
  position()
  if(trigger.matches(':focus-visible')){
   const selected=panel.querySelector<HTMLElement>('button[aria-pressed=true]:enabled')||panel.querySelector<HTMLElement>('button:enabled')
   selected?.focus({preventScroll:true})
   selected?.scrollIntoView({block:'nearest'})
  }
 }
}
