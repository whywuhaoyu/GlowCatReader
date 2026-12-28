import {api} from './api'
import {workKey,type Work} from './catalogue'
import type {Book} from './book_types'
import type {Comic} from './comic_pages'

type Result={id:string;issues:string[]}
export async function checkFiles(works:Work[],generation:string,signal:AbortSignal,progress:(count:number)=>void){
 const found=new Map<string,string[]>()
 const novels=works.filter((w):w is Book=>'format' in w)
 const comics=works.filter((w):w is Comic=>!('format' in w))
 let count=0
 progress(0)
 for(let i=0;i<novels.length&&!signal.aborted;i+=16){
  const chunk=novels.slice(i,i+16),book_ids=chunk.map(w=>w.id)
  try{
   const data=await api<{items:Result[]}>('/books/health',{generation,book_ids},signal)
   for(const item of data.items)found.set('book-'+item.id,item.issues)
  }catch{if(signal.aborted)break}
  progress(count+=chunk.length)
 }
 for(const w of comics){
  if(signal.aborted)break
  try{
   const item=await api<Result>('/comics/health',{generation,id:w.id},signal)
   if(item.id===w.id)found.set(workKey(w),item.issues)
  }catch{if(signal.aborted)break}
  progress(++count)
 }
 return found
}
