import {computed,reactive,ref,shallowRef,watch,type ComputedRef} from 'vue'
import {workKey,workRecent,workProgress,profile,familyOf,type Work} from './catalogue'
import {canShow,coverMode} from './privacy'
import {savedChoice,usePicture} from './cover_design'
import {editionFor} from './edition_art'
import {deskCover} from './desk'
import {searchText} from './search_text'

export const colors=['红','橙','黄','绿','青','蓝','紫','粉','灰白','墨黑']
const blank=()=>({from:'',to:'',added:'',read:'',author:'',tag:'',min:'',max:'',color:'',light:'',note:false})
function shade(r:number,g:number,b:number){
 const hi=Math.max(r,g,b),lo=Math.min(r,g,b),d=hi-lo
 const h=d===0?0:((hi===r?(g-b)/d:hi===g?2+(b-r)/d:4+(r-g)/d)*60+360)%360
 const l=.213*r+.715*g+.072*b
 return {light:l<135?'深':'浅',color:hi<44?'墨黑':d<19||d/hi<.11?l<95?'墨黑':'灰白':h<14||h>346?'红':h<42?'橙':h<68?'黄':
  h<161?'绿':h<193?'青':h<251?'蓝':h<296?'紫':'粉'}
}
async function sample(w:Work,signal:AbortSignal){
 const kind=familyOf(w)
 if(!canShow(w,kind,'search')||coverMode(w,kind)!=='show')return
 const book=deskCover(w)
 if(!usePicture(book,savedChoice(book))){
  // 没有本地预览的远程图片不参与推测。
  if('format' in w?w.source_id||w.format==='web':w.source==='network'||w.mixed_source)return
  const hex=editionFor(book).bg
  if(!/^#[0-9a-f]{6}$/i.test(hex))return
  const n=parseInt(hex.slice(1),16)
  return shade(n>>16,(n>>8)&255,n&255)
 }
 if(!book.cover_url?.startsWith('/api/'))return
 const response=await fetch(book.cover_url,{signal})
 if(!response.ok)return
 const img=await createImageBitmap(await response.blob(),{resizeWidth:18,resizeHeight:24,resizeQuality:'medium'})
 const canvas=document.createElement('canvas');canvas.width=18;canvas.height=24
 const g=canvas.getContext('2d')
 if(!g){img.close();return}
 g.drawImage(img,0,0);img.close()
 const pixels=g.getImageData(0,0,18,24).data
 const count=new Map<string,number>()
 let light=0,size=0
 for(let i=0;i<pixels.length;i+=4){
  if(pixels[i+3]<128)continue
  const s=shade(pixels[i],pixels[i+1],pixels[i+2])
  if(s.light==='浅')light++
  count.set(s.color,(count.get(s.color)||0)+1);size++
 }
 if(size)return {light:light*2>=size?'浅':'深',color:[...count].sort((a,b)=>b[1]-a[1])[0]?.[0]}
}
export function useImpression(works:ComputedRef<Work[]>){
 const filter=reactive(blank()),swatches=shallowRef(new Map<string,ReturnType<typeof shade>>())
 const running=ref(false),missed=ref(0)
 const active=computed(()=>Object.values(filter).some(Boolean))
 function reset(){Object.assign(filter,blank())}
 const base=computed(()=>{
  if(!active.value)return works.value
  const f=filter,a=searchText(f.author),tag=searchText(f.tag)
  return works.value.filter(w=>{
   const length=Array.from(w.title.replace(/\s/g,'')).length,n=workProgress(w)
   return (!a||searchText(w.author||'').includes(a))&&(!tag||searchText([profile(w).tags,profile(w).impression,'tags' in w?w.tags:''].join(' ')).includes(tag))&&
    (!f.from||length>=Number(f.from))&&(!f.to||length<=Number(f.to))&&(!f.min||n>=Number(f.min))&&(!f.max||n<=Number(f.max))&&
    (!f.added||w.created_at?.startsWith(f.added))&&(!f.read||workRecent(w)?.startsWith(f.read))&&(!f.note||'format' in w&&!!w.note_count)
  })
 })
 watch(()=>filter.color||filter.light?base.value:undefined,(items,_,cleanup)=>{
  running.value=false;missed.value=0
  if(!items)return
  const ctrl=new AbortController()
  cleanup(()=>ctrl.abort())
  running.value=true
  const current=new Map(swatches.value)
  void (async()=>{
   for(let i=0;i<items.length&&!ctrl.signal.aborted;i+=8){
    await Promise.all(items.slice(i,i+8).map(async w=>{
     const id=workKey(w)
     if(current.has(id))return
     try{const v=await sample(w,ctrl.signal);if(v)current.set(id,v)}catch{/* 隐藏或损坏的封面不猜色 */}
    }))
    if(i%80===0)await new Promise(resolve=>window.setTimeout(resolve,5))
   }
   if(ctrl.signal.aborted)return
   missed.value=items.filter(w=>!current.has(workKey(w))).length
   swatches.value=current
   running.value=false
  })()
 })
 const filtered=computed(()=>!filter.color&&!filter.light?base.value:base.value.filter(w=>{
  const sample=swatches.value.get(workKey(w))
  return sample&&(!filter.light||filter.light===sample.light)&&(!filter.color||filter.color===sample.color)
 }))
 return {filter,filtered,active,running,missed,reset}
}
