/** 统一阅读工作区的同源接口契约。运行凭据由本机后台管理。 */
import {api,native} from './api'
import type {MaterialItem} from './material_types'
import type {ReaderPosition} from './pdf_reader'
import type {FactCandidate,PreparationCandidate,ReviewFinding} from './writing'

export interface ReadingAnnotation {id:string;material_id:string;version:string;page:number;quote:string;body:string;created_at:string}
export interface ReadingSource {id:string;material_id:string;book_id?:string;version:string;title:string;page:number|null;quote:string;kind?:'document'|'knowledge';knowledge_base_id?:string;location_unit?:'chapter'|'page'|'position'|null;offset?:number|null}
export type QuestionScope='document'|'selection'|'chapter'|'knowledge'|'progress'
export type AssistantMode='study'|'fiction'
export type AssistantTask='question'|'summary'|'outline'|'quiz'|'plot'|'characters'|'preferences'|'rewrite'|'writing_draft'|'writing_facts'|'writing_preparation'|'writing_review'
export interface KnowledgeBase {id:string;title:string;document_count:number;status:'ready'|'unavailable';reason:string}
export interface ReadingSourceLink {system:'InkDesk'|'DeepTutor';material_id:string|null;book_id?:string|null;title:string;version:string;page:number|null;quote:string;sources:ReadingSource[];question_id?:string|null;scope?:QuestionScope|'';location_unit?:'chapter'|'page'|'position'|null;offset?:number|null}
export type QuestionStatus='preparing'|'running'|'completed'|'cancelled'|'failed'|'interrupted'
export interface ReadingQuestion {
  id:string;material_id:string;version:string;question:string;scope:QuestionScope;page:number|null;selection:string
  knowledge_base_id:string;knowledge_version?:string;parent_question_id:string|null;conversation_id:string
  status:QuestionStatus;text:string;error:string;sources:ReadingSource[];created_at:string;updated_at:string;model_name:string
  quiz_batch_id?:string
  offset?:number|null;assistant_mode?:AssistantMode;task_kind?:AssistantTask;preferences?:string;resumed_from?:string
  stage?:'preparing'|'summarizing'|'answering'|'finished';stage_completed?:number;stage_total?:number;stage_detail?:string;stage_draft?:string;reduced_summaries?:string[]
  partial_summaries?:string[];coverage?:{page:number;offset:number|null;end_offset:number|null}[];model_instance?:string
  provider?:'local'|'external'|'legacy';reviewed_text?:string;reviewed_at?:string
  quiz_bank_id?:string;quiz_type?:'short_answer'|'single_choice'|'multiple_choice'|'true_false';quiz_count?:5|10
  writing_project_id?:string;writing_chapter_id?:string;writing_chapter_revision?:number;writing_project_revision?:number
  fact_candidates?:FactCandidate[]
  writing_context?:string;writing_body?:string;writing_dependencies?:Record<string,string>;writing_stale?:boolean;writing_stale_reason?:string
  preparation_candidate?:PreparationCandidate|null;review_findings?:ReviewFinding[]
  termination_reason?:''|'normal'|'length'|'network'|'cancelled'|'interrupted'|'parse'|'error'|'filtered'|'tool_call'|'incomplete'
  reviewed_revision?:number;reviewed_versions?:{revision:number;text:string;saved_at:string}[];continued_from?:string;continued_revision?:number|null
}
export interface ReadingDetail {
  material:MaterialItem;version:string;note_revision:number|null;pages:number;body:string;original_url:string|null
  state:ReaderPosition;annotations:ReadingAnnotation[];notes:MaterialItem[];questions:ReadingQuestion[];source_links:ReadingSourceLink[]
}
export interface AssistantStatus {
  phase:'offline'|'starting'|'ready'|'error'|'stopping';message:string;owned:boolean
  model:{name:string;location:'local'|'external'|'unconfigured';configured:boolean}
  consent_required:boolean;consent_key:string;instance_id:string;multi_turn:boolean;knowledge_qa:boolean
}
export type HistoryKind='knowledge'|'reading'|'notebook'|'chat'|'learning'
export interface HistoryItem {
  id:string;kind:HistoryKind;title:string;summary:string;created_at:string;updated_at:string
  has_children:boolean;downloadable:boolean;format:string;status:'available'|'unavailable'|'external';readonly:true
}
export interface HistoryPage {items:HistoryItem[];total:number;page:number;page_size:number}
export interface HistoryRecord {id:string;title:string;role:string;text:string;created_at:string}
export interface HistoryDetail {item:HistoryItem;records:HistoryRecord[];total:number;page:number;page_size:number}
export interface RecentReading {material:MaterialItem;page:number;zoom:number;scroll:number;updated_at:string}
export interface WorkbenchRecent {reading:RecentReading[];notes:MaterialItem[]}

export const workbenchPath=(value:string)=>'/workbench'+value
export const workbenchApi=<T>(path:string,body?:unknown,signal?:AbortSignal)=>api<T>(workbenchPath(path),body,signal)
export const encodeId=(id:string)=>encodeURIComponent(id)
export const workbenchError=(error:unknown)=>error instanceof Error?error.message:String(error)
export const requestId=()=>crypto.randomUUID()
export const questionPending=(item:ReadingQuestion)=>item.status==='preparing'||item.status==='running'
export const questionStatusLabel:Record<QuestionStatus,string>={preparing:'正在准备资料',running:'正在回答',completed:'回答完成',cancelled:'已停止',failed:'回答未完成',interrupted:'连接已中断'}
export const historyKinds:{value:HistoryKind;label:string}[]=[{value:'knowledge',label:'知识库'},{value:'reading',label:'阅读材料'},{value:'notebook',label:'笔记'},{value:'chat',label:'对话'},{value:'learning',label:'学习记录'}]
export function workbenchTime(value:string){
  if(!value)return '时间未记录'
  const date=new Date(value);return Number.isNaN(date.getTime())?'时间未记录':date.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})
}

/**
 * 下载含来源的 Markdown 笔记；桌面交给原生另存窗口，浏览器使用下载操作。
 * @param id 工作台中的笔记标识。
 * @param title 用于建议导出文件名的笔记标题。
 * @return 桌面保存路径或取消时的 null；浏览器发起下载后返回 true。
 * @author why
 * @date 2026/10/26
 */
export async function exportWorkbenchNote(id:string,title:string){
  const response=await fetch('/api/workbench/notes/'+encodeId(id)+'/export')
  if(!response.ok){const value=await response.json().catch(()=>null);throw new Error(typeof value?.detail==='string'?value.detail:'笔记未能导出，请重试。')}
  const body=await response.text(),filename=(title.replace(/[<>:"/\\|?*\u0000-\u001f]/g,'_').slice(0,100)||'学习笔记')+'.md'
  if(window.__TAURI__)return await native<string|null>('save_markdown_export',{filename,body})
  const url=URL.createObjectURL(new Blob([body],{type:'text/markdown;charset=utf-8'})),link=document.createElement('a')
  link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  return true
}
