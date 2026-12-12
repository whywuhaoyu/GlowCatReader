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

function leadingItem(gallery:HTMLElement){
  const {container,top,bottom}=viewport(gallery)
  if(container.scrollTop<=1)return
  const cards=gallery.querySelectorAll<HTMLElement>('[data-book],[data-comic]')
  for(let index=0;index<cards.length;index++){
    const card=cards[index]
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
  if(align==='nearest'&&Math.min(rect.bottom,bottom)-Math.max(rect.top,top)>=Math.min(rect.height*.6,160))return
  container.scrollTop+=rect.top-top-4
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
    const observer=new ResizeObserver(([entry])=>{width.value=entry.contentRect.width})
    observer.observe(node)
    onCleanup(()=>observer.disconnect())
  },{flush:'post'})
  const gap=computed(()=>width.value<650?14:width.value<940?18:24)
  const fit=(min:number)=>Math.max(1,Math.floor((width.value+gap.value)/(min+gap.value)))
  const columns=computed(()=>{
    if(!width.value)return 0
    const requested=Number(density.value)
    if(requested)return Math.min(requested,fit(114))
    return fit(density.value==='compact'?128:density.value==='spacious'?202:154)
  })
  const gridStyle=computed(()=>({
    '--shelf-columns':columns.value||1,
    '--shelf-gap':gap.value+'px'
  }))
  watch([view,density],async()=>{
    const id=gallery.value&&leadingItem(gallery.value)
    if(!id)return
    await nextTick()
    if(gallery.value)revealItem(gallery.value,id,'start')
  })
  return {view,density,gallery,columns,gridStyle}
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
