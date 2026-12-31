import {shallowRef} from 'vue'
import {api,native} from './api'
import {saveLibraryPreference,preferenceWarning} from './preferences_sync'
import {keyFor,workKey,type Work} from './catalogue'
import type {BookAnnotation,BookMark,ReadingTarget} from './book_types'
import type {Family} from './privacy'
import {comicPageCaption} from './comic_pages'

export type NoteEntry={
 family:Family;kind:'bookmark'|'annotation';id:string;book_id:string;chapter:number;offset:number;created_at:string
 page?:number;half?:'left'|'right';chapter_id?:string;missing?:boolean;heading?:string;title?:string;quote?:string;body?:string
 pdf_anchor?:BookAnnotation['pdf_anchor'];image_anchor?:BookMark['image_anchor']
}
export type ReviewPlace={
 period:'日'|'周'|'月'|'年';cursor:Date;collection:string;term:string;status:string;focus:string
 calendarTop:number;ledgerTop:number
}
export type NotePlace={
 query:string;sort:string;starred:boolean;color:string;topic:string;tag:string;work:string;focus:string;controls:boolean
}
// 只随当前窗口保存命中键和筛选条件。切库、启用无痕或关闭搜索时丢弃。
export type LibraryPlace={
 query:string;key:string;index:number;range:string;here?:string[];notes?:NotePlace
 scope:'all'|'shelf'|'comics'|'favorite'|'later'|'following'
 kind:'all'|'work'|'body'|'bookmark'|'annotation'
 filter:ReturnType<typeof import('./impression').useImpression>['filter']
}
export type Label={star?:boolean;tag?:string;color?:string;topic?:string}
export type Hit={book_id:string;chapter:number;title:string;offset:number;quote:string}
export type Frame={review?:boolean;chapter:string;page:number;offset?:number;half?:'left'|'right'}
export const labelColors=['松叶','雾蓝','朱砂','琥珀','藤紫']
export const pigments=['#31765f','#427199','#ac4f3d','#a16b19','#866799']
const labels=shallowRef<Record<string,Label>>({})
const key='inkdesk.notebook.v1'
let broken=false
export function hydrateLabels(){
 broken=false;labels.value={}
 try{
  const raw=localStorage.getItem(key)
  if(!raw)return
  const rows=JSON.parse(raw)
  if(!rows||typeof rows!=='object'||Array.isArray(rows)||Object.values(rows).some((v:any)=>
    !v||typeof v!=='object'||v.star!==undefined&&typeof v.star!=='boolean'||
    ['tag','topic','color'].some(k=>v[k]!==undefined&&(typeof v[k]!=='string'||v[k].length>120))))throw Error()
  labels.value=rows
 }catch{broken=true;preferenceWarning.value='笔记标记读取失败，原记录已保留。'}
}
export function labelKey(n:NoteEntry){return keyFor(n.family,n.book_id)+'/'+n.id}
export function labelOf(n:NoteEntry):Label{return labels.value[labelKey(n)]||{}}
export function saveLabel(n:NoteEntry,label:Label){
 if(broken)return false
 const next={...labels.value}
 if(!label.star&&!label.tag&&!label.color&&!label.topic)delete next[labelKey(n)]
 else next[labelKey(n)]={...label}
 try{saveLibraryPreference(key,next);labels.value=next;return true}
 // 本机写入失败时尚未加入同步队列，由编辑器保留草稿并提示重试。
 catch{return false}
}
export function caption(n:NoteEntry,w:Work){
 return n.family==='comic'?[n.heading,comicPageCaption(n.page??0,n.half)].filter(Boolean).join(' · '):
  'format' in w&&w.format==='pdf'?'第 '+(n.chapter+1)+' 页':n.heading||'第 '+(n.chapter+1)+' 章'
}
export function linkTo(n:NoteEntry):{position?:ReadingTarget;frame?:Frame}{
 if(n.family==='comic')return {frame:{chapter:n.chapter_id!,page:n.page||0,offset:n.offset||0,half:n.half}}
 const mark:BookAnnotation|BookMark=n.kind==='annotation'?
  {...n,quote:n.quote||'',body:n.body||''}:{...n,title:n.title||'书签'}
 return {position:{page:n.chapter+1,offset:n.offset,chapterId:n.chapter_id,mark}}
}
export function fetchNotes(generation:string,works:Work[],query:string,start:number,signal:AbortSignal,kind?:NoteEntry['kind']){
 const book_ids:string[]=[],comic_ids:string[]=[]
 for(const w of works)('format' in w?book_ids:comic_ids).push(w.id)
 return api<{items:NoteEntry[];more:boolean}>('/books/notebook',{generation,book_ids,comic_ids,query,start,size:120,kind},signal)
}
export function notePairs(rows:NoteEntry[],works:Work[]){
 const map=new Map(works.map(w=>[workKey(w),w]))
 return rows.flatMap(n=>{
  const w=map.get(keyFor(n.family,n.book_id))
  return w?[{n,w}]:[]
 })
}
export async function exportNotes(entries:{n:NoteEntry;w:Work}[]){
 const escape=(s='')=>s.replace(/([\\`*_[\]<>#!|])/g,'\\$1')
 const body=['# 阅读手记',...entries.map(({n,w})=>{
  const l=labelOf(n)
  const source=[w.author,caption(n,w),n.created_at?.slice(0,10),l.tag,l.topic,l.color].filter(Boolean).join(' · ')
  return ['## '+escape(w.title),escape(source),n.quote?'> '+escape(n.quote).replace(/\n/g,'\n> '):'',
   escape(n.body||n.title||'')].filter(Boolean).join('\n\n')
 })].join('\n\n')
 const filename='光猫阅读-阅读手记.md'
 if(window.__TAURI__)return !!await native<string|null>('save_markdown_export',{filename,body})
 const url=URL.createObjectURL(new Blob([body],{type:'text/markdown;charset=utf-8'})),a=document.createElement('a')
 a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
 return true
}
