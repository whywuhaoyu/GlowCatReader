import {onMounted,onUnmounted,watch,type Ref} from 'vue'
import {native} from './api'

// 只观察配色所在的节点，不在每次书页滚动或封面重排时遍历文档。
export function useWindowPalette(reading:Ref<boolean>,ready:Ref<boolean>,theme:Ref<string>){
  if(!window.__TAURI__)return
  const contrast=matchMedia('(forced-colors: active)')
  let last='',frame=0
  function refresh(){
    cancelAnimationFrame(frame)
    frame=requestAnimationFrame(()=>{
      const surface=document.querySelector('.comic-reader,.book-reader')||document.querySelector('.ink-window')
      if(!surface||!ready.value)return
      const color=getComputedStyle(surface).backgroundColor
      const actual=color==='rgba(0, 0, 0, 0)'?getComputedStyle(document.body).backgroundColor:color
      // 只记住软件本身的深色选择，正文纸色、临时书房与书库内容不进入启动提示。
      const night=theme.value==='dark'
      const key=actual+night
      if(last===key)return
      const rgb=actual.match(/^rgb\((\d+), (\d+), (\d+)\)$/)?.slice(1).map(Number)
      if(!rgb)return
      last=key
      void native('set_window_palette',{rgb,night}).catch(()=>{last=''})
    })
  }
  const root=new MutationObserver(refresh),reader=new MutationObserver(refresh),mount=new MutationObserver(bind)
  function bind(){
    reader.disconnect()
    mount.disconnect()
    const target=document.querySelector('.book-reader,.comic-reader')
    if(reading.value){
      if(target){
        const options={attributes:true,attributeFilter:['class','style']}
        reader.observe(target,options)
        const pdf=target.querySelector('.pdf-reader')
        if(pdf)reader.observe(pdf,options)
        else if(target.classList.contains('reader-pdf'))mount.observe(target,{childList:true,subtree:true})
      }else mount.observe(document.getElementById('app')!,{childList:true,subtree:true})
    }
    refresh()
  }
  function force(){last='';refresh()}
  onMounted(()=>{
    root.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme','data-study']})
    contrast.addEventListener('change',force)
    bind()
  })
  watch([ready,theme],refresh,{flush:'post'})
  watch(reading,bind,{flush:'post'})
  onUnmounted(()=>{
    contrast.removeEventListener('change',force)
    cancelAnimationFrame(frame)
    for(const observer of [root,reader,mount])observer.disconnect()
  })
}
