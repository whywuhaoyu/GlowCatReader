/** 学习资料目录、正文及播放进度的本机接口类型。
 * @author why
 */
export type MaterialKind='bank'|'document'|'note'|'video'
export type NoteFormat='markdown'|'text'
export interface Category {
  id:string;parent_id:string|null;name:string;position:number;created_at:string;updated_at:string;count:number
}
export interface MaterialItem {
  id:string;kind:MaterialKind;title:string;category_id:string|null;category_path:string[]
  created_at:string;updated_at:string;format:string;removed:boolean;count?:number
  document_id?:string|null;external_path?:string|null
}
export interface MaterialList {items:MaterialItem[];total:number;page:number;page_size:number}
export interface MaterialSource {id:string;name:string;kind:'pdf'|'text';pages:number}
export interface MaterialNote {body:string;revision:number;format:NoteFormat}
export interface VideoProgress {position:number;duration:number;updated_at:string}
export interface CategoryOption extends Category {depth:number;path:string;ancestors:string[]}
export const materialNames:Record<MaterialKind,string>={bank:'题库',document:'PDF',note:'笔记',video:'视频'}
export function categoryOptions(categories:Category[]):CategoryOption[]{
  const result:CategoryOption[]=[],seen=new Set<string>()
  const visit=(parent:string|null,depth:number,path:string[],ancestors:string[])=>{
    for(const item of categories.filter(row=>row.parent_id===parent).sort((a,b)=>a.position-b.position||a.name.localeCompare(b.name,'zh-CN'))){
      if(seen.has(item.id))continue
      seen.add(item.id);const parts=[...path,item.name]
      result.push({...item,depth,path:parts.join(' / '),ancestors});visit(item.id,depth+1,parts,[...ancestors,item.id])
    }
  }
  visit(null,0,[],[]);return result
}
export function materialTime(seconds:number){
  const value=Math.max(0,Math.floor(Number.isFinite(seconds)?seconds:0)),hours=Math.floor(value/3600)
  return (hours?hours+':':'')+String(Math.floor(value/60)%60).padStart(2,'0')+':'+String(value%60).padStart(2,'0')
}
