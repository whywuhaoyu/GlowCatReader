import {computed,nextTick,ref,watch,type ComputedRef} from 'vue'
import type {Book} from './book_types'
import {leadingItem,revealItem,useShelfLayout} from './shelf_layout'

/** 选择、排序、拖放仍然用整份结果。这里只截取完整的行，前后各多保留两行。 */
export function useBookShelfWindow(books:ComputedRef<Book[]>){
  const layout=useShelfLayout('shelf')
  const {view,gallery,columns,density}=layout
  const enabled=computed(()=>books.value.length>72)
  const across=computed(()=>view.value==='rows'||view.value==='table'?1:Math.max(1,columns.value))
  const leading=ref(0),height=ref(0),stride=ref(0),gap=ref(0)
  const range=computed(()=>{
    const total=books.value.length,n=across.value
    if(!enabled.value)return {start:0,end:total,before:0,after:0}
    const rows=Math.ceil(total/n)
    const count=Math.max(1,Math.ceil(height.value/(stride.value||160)))
    const first=Math.min(Math.floor(leading.value/n),Math.max(0,rows-count))
    const start=Math.max(0,first-2),end=Math.min(rows,first+count+3)
    return {start:start*n,end:end*n,before:start*stride.value,after:(rows-end)*stride.value}
  })
  const drawn=computed(()=>books.value.slice(range.value.start,range.value.end))
  const windowStyle=computed(()=>{
    if(!enabled.value)return {}
    const {before,after}=range.value,display=view.value==='table'?'table-row':'block'
    return {
      '--shelf-before':before?display:'none','--shelf-after':after?display:'none',
      '--shelf-before-size':Math.max(0,before-gap.value)+'px',
      '--shelf-after-size':Math.max(0,after-gap.value)+'px'
    }
  })
  function syncScroll(){
    if(!enabled.value||!gallery.value||!stride.value){leading.value=0;return}
    leading.value=Math.max(0,Math.floor(gallery.value.scrollTop/stride.value))*across.value
  }
  function measure(el:HTMLElement){
    const row=el.querySelector<HTMLElement>('[data-book]')
    if(!row)return
    const size=row.getBoundingClientRect().height
    if(!size)return
    height.value=el.clientHeight
    gap.value=parseFloat(getComputedStyle(el).rowGap)||0
    stride.value=size+gap.value
  }
  let pending=0
  async function position(index:number){
    const el=gallery.value
    if(!el||!enabled.value||index<0)return
    const ticket=++pending
    leading.value=index
    measure(el)
    await nextTick()
    if(ticket!==pending||el!==gallery.value)return
    el.scrollTop=Math.floor(index/across.value)*stride.value
    syncScroll()
    await nextTick()
  }
  watch([gallery,enabled,()=>drawn.value[0]?.id],([el,active],_,cleanup)=>{
    if(!active||!el){leading.value=0;return}
    const observer=new ResizeObserver(()=>{
      const old=stride.value
      measure(el)
      if(old&&old!==stride.value&&leading.value)void position(leading.value)
    })
    measure(el)
    observer.observe(el)
    const row=el.querySelector('[data-book]')
    if(row)observer.observe(row)
    cleanup(()=>observer.disconnect())
  },{flush:'post'})
  watch([view,density,across],async()=>{
    const el=gallery.value
    if(!el)return
    // 以真正露出的第一本书为准。缓冲区和只剩几像素的上一行都不应成为新视图的起点。
    const focused=el.querySelector<HTMLElement>('[data-book]:focus-visible,[data-book] :focus-visible')
    const id=focused?.closest<HTMLElement>('[data-book]')?.dataset.book||leadingItem(el)
    if(!id)return
    const ticket=++pending
    await nextTick()
    if(ticket!==pending||!gallery.value)return
    if(enabled.value)await position(books.value.findIndex(b=>b.id===id))
    else revealItem(gallery.value,id,'start')
  })
  async function mountBook(id:string){
    if(!enabled.value)return
    const index=books.value.findIndex(b=>b.id===id)
    if(index>=0&&(index<range.value.start||index>=range.value.end))await position(index)
  }
  async function moveByKey(event:KeyboardEvent){
    const el=event.target
    if(!enabled.value||!['Home','End'].includes(event.key)||!(el instanceof HTMLElement)||
      event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||event.isComposing||event.defaultPrevented){
      layout.moveByKey(event)
      return
    }
    const selector=layout.control(el)
    if(!selector)return
    event.preventDefault()
    const i=event.key==='Home'?0:books.value.length-1
    await position(i)
    const row=gallery.value?.querySelector<HTMLElement>('[data-book="'+CSS.escape(books.value[i]?.id||'')+'"]')
    const dest=row?.matches(selector)?row:row?.querySelector<HTMLElement>(selector)
    dest?.focus({preventScroll:true})
    row?.scrollIntoView({block:'nearest'})
  }
  return {...layout,drawn,windowStyle,syncScroll,mountBook,moveByKey}
}
