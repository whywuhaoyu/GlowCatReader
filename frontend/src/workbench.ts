/** 统一阅读工作区的同源接口契约。运行凭据由本机后台管理。 */
import {onScopeDispose,ref} from 'vue'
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
  writing_operation?:''|'draft'|'rewrite';writing_project_id?:string;writing_chapter_id?:string;writing_chapter_revision?:number;writing_project_revision?:number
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
// 只重查任务列表。写入、授权和生成请求不进入轮询。
export function useQuestionPolling(paths:()=>string[],published?:()=>void){
  const items=ref<ReadingQuestion[]>([]),warning=ref(''),reading=ref(false)
  let timer:ReturnType<typeof setTimeout>|undefined,active:AbortController|undefined
  let session='',lastSuccess='',failures=0,disposed=false,paused=false,again=false
  function stop(){
    clearTimeout(timer)
    active?.abort()
    active=undefined
    reading.value=false
    again=false
  }
  function reset(){
    stop()
    session=''
    items.value=[]
    warning.value=''
    failures=0
    lastSuccess=''
  }
  function schedule(delay:number){
    clearTimeout(timer)
    if(!disposed&&!paused)timer=setTimeout(refresh,delay)
  }
  async function refresh(){
    const urls=paths(),target=JSON.stringify(urls)
    if(disposed)return
    if(target!==session){reset();session=target}
    if(!urls.length)return
    if(active){again=true;return}
    clearTimeout(timer)
    const current=new AbortController()
    active=current
    reading.value=true
    const timeout=setTimeout(()=>current.abort(),15000)
    try{
      // 等本轮两个写作查询均结束再安排下一次，避免慢查询和重试叠加。
      const result=await Promise.allSettled(urls.map(url=>workbenchApi<ReadingQuestion[]>(url,undefined,current.signal)))
      if(active!==current||target!==JSON.stringify(paths()))return
      if(current.signal.aborted||result.some(item=>item.status==='rejected')){
        failures++
        warning.value='任务列表暂时无法读取。'+(lastSuccess?'当前显示 '+lastSuccess+' 的记录。':'')+
          (items.value.some(questionPending)&&failures<=4?'正在重试。':'请重新查询。')
      }else{
        published?.()
        items.value=result.flatMap(item=>item.status==='fulfilled'?item.value:[])
        warning.value=''
        failures=0
        lastSuccess=new Date().toLocaleTimeString('zh-CN')
      }
    }finally{
      clearTimeout(timeout)
      if(active===current){
        active=undefined
        reading.value=false
        if(again){again=false;schedule(0)}
        else if(items.value.some(questionPending)&&failures<=4)schedule(1200*Math.max(1,2**(failures-1)))
      }
    }
  }
  function suspend(){paused=true;stop()}
  function resume(){
    if(!paused||document.hidden)return
    paused=false
    if(session&&(!lastSuccess||items.value.some(questionPending)||warning.value))void refresh()
  }
  function visibility(){if(document.hidden)suspend();else resume()}
  window.addEventListener('blur',suspend)
  window.addEventListener('focus',resume)
  document.addEventListener('visibilitychange',visibility)
  onScopeDispose(()=>{
    disposed=true;stop()
    window.removeEventListener('blur',suspend)
    window.removeEventListener('focus',resume)
    document.removeEventListener('visibilitychange',visibility)
  })
  function submitted(item:ReadingQuestion){
    const target=JSON.stringify(paths())
    if(session!==target){reset();session=target}
    else stop()
    items.value.push(item)
    failures=0
    schedule(1000)
  }
  return {items,warning,reading,reset,refresh,submitted}
}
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
