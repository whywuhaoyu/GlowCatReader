import {computed, nextTick, ref, watch} from 'vue'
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
    '.books-cover','.books-item-title>button:not(.books-edit)','tr[data-book]',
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
  if(e.defaultPrevented)return
  const dialog=e.currentTarget as HTMLDialogElement
  const items=Array.from(dialog.querySelectorAll<HTMLElement>('button:enabled,input:enabled'))
    .filter(n=>n.tabIndex>=0&&n.getClientRects().length)
  const first=items[0],last=items[items.length-1]
  if(!first||(e.shiftKey?first:last)!==document.activeElement)return
  e.preventDefault()
  const target=e.shiftKey?last:first
  target.focus()
}
