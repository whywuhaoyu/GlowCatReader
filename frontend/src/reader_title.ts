import type {ObjectDirective} from 'vue'

// 只让实际截断的标题进入 Tab 顺序。漫画的书名、章节分为两行，各自省略。
const titles=new WeakMap<HTMLElement,string>()
function measure(el:HTMLElement){
  const title=titles.get(el)
  if(title&&el.clientWidth&&[el,...Array.from(el.children)].some(line=>line.clientWidth&&line.scrollWidth>line.clientWidth+1)){
    if(el.dataset.tooltip!==title)el.dataset.tooltip=title
    el.tabIndex=0
  }else{
    delete el.dataset.tooltip
    el.removeAttribute('tabindex')
  }
}
const observer=new ResizeObserver(entries=>{
  for(const {target} of entries)measure(target as HTMLElement)
})
export const vReaderTitle:ObjectDirective<HTMLElement,string|undefined>={
  mounted(el,{value}){
    titles.set(el,value||'')
    observer.observe(el)
  },
  updated(el,{value,oldValue}){
    if(value===oldValue)return
    titles.set(el,value||'')
    measure(el)
  },
  unmounted(el){
    observer.unobserve(el)
    titles.delete(el)
  }
}
