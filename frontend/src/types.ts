/** 前后端共享字段及界面初始值。
 * @author why
 */
export type Mastery = 'unknown' | 'learning' | 'familiar' | 'mastered'
export type Kind = 'short_answer' | 'single_choice' | 'multiple_choice' | 'true_false' | 'essay' | 'case_analysis'
export interface CasePart {id:string;title:string;reference:string;explanation?:string}
export interface Source {document_id:string;kind?:'pdf'|'docx'|'sheet'|'text';page_start?:number|null;page_end?:number|null;block_start?:number|null;block_end?:number|null;sheet?:string;row_start?:number|null;row_end?:number|null;line_start?:number|null;line_end?:number|null;book_id?:string|null;book_version?:string|null;book_location?:number|null;book_location_unit?:'chapter'|'page'|null;book_offset?:number|null}
export const sourceRange=(source:Source)=>source.kind==='docx'?[source.block_start||1,source.block_end||1,'块']:source.kind==='sheet'?[source.row_start||1,source.row_end||1,'行']:source.kind==='text'?[source.line_start||1,source.line_end||1,'行']:[source.page_start||1,source.page_end||1,'页']
export const sourceLabel=(source:Source)=>{if(source.book_id&&source.book_location)return source.book_location_unit==='page'?'原书 · 第 '+source.book_location+' 页':'原书 · 章节位置 '+source.book_location;const [start,end,unit]=sourceRange(source);return (source.kind==='sheet'?source.sheet+' · ':'')+start+'–'+end+' '+unit}
export interface Question { id:string; bank_id:string; chapter:string; number:string; title:string; question_type:Kind; options:{id:string;text:string}[]; correct:string[]; reference:string; explanation:string; tags:string[]; material:string; parts:CasePart[];source_label:string;source_id:string; source:Source|null; attachments:string[]; version:number; archived:boolean }
export interface Answer {text:string; choices:string[];parts?:Record<string,string>}
export interface Progress {draft:Answer; revision:number; committed_revision:number; editing:boolean; peeked:boolean; reveal:boolean; mastery:Mastery|null; mastery_source:string|null; last_id:string|null; legacy_count:number; attempts?:number}
export interface Attempt {id:string; question_id:string; submitted_at:string; question_snapshot:Question; answer:Answer; peeked:boolean; mastery:Mastery|null; mastery_source:string|null; missed_points:number[]; previous_missed_points:number[]; evaluation:any; origin:string; revision:number; review_notice?:string}
export interface Session {bank_id:string; chapters:string[]; question_type:string; priority:string; range:string; order:'sequential'|'random'; queue:string[]; index:number; completed:boolean; mode:'practice'|'review'; blind:boolean; prepared_ids:string[]; round_submitted:string[]; query:string}
export interface ReviewItem {draft:Answer;revision:number;peeked:boolean;revealed:boolean;attempt_id:string|null;prior_attempt_id:string|null;mastery:Mastery|null;note:string;finished_at:string|null}
export interface ReviewRound {id:string;bank_id:string;chapters:string[];scope:'all'|'answered'|'weak';order:'sequential'|'random';method:'written'|'oral';queue:string[];index:number;status:'active'|'completed'|'abandoned';created_at:string;finished_at:string|null;items:Record<string,ReviewItem>}
export interface Bank {id:string;title:string;count:number;category_id?:string|null}
export interface Job {id:string;kind:string;status:string;data:any;created_at:string}
export interface Candidate {id:string; job_id:string; data:{question:Question;warning?:string;allow_conflict?:boolean}; reviewed:number; committed_id:string|null}
export const kinds:Record<Kind,string>={short_answer:'简答',single_choice:'单选',multiple_choice:'多选',true_false:'判断',essay:'论文',case_analysis:'案例分析'}
export const subjective=(kind:Kind)=>['short_answer','essay','case_analysis'].includes(kind)
export const ratings:Record<Mastery,string>={unknown:'不会',learning:'不熟',familiar:'基本掌握',mastered:'已掌握'}
export const ratingHints:Record<Mastery,string>={unknown:'需要重学',learning:'回忆不全',familiar:'还需巩固',mastered:'独立答全'}
export const needsReview=(value:Mastery|null|undefined)=>value==='unknown'||value==='learning'||value==='familiar'
export const sources:Record<string,string>={manual:'手动标记',ai:'AI 建议',objective:'标准答案判定'}
export const emptyAnswer=():Answer=>({text:'',choices:[]})
export const blankQuestion=(bank_id:string):Question=>({id:'',bank_id,chapter:'未分章',number:'',title:'',question_type:'short_answer',options:[],correct:[],reference:'',explanation:'',tags:[],material:'',parts:[],source_label:'',source_id:'',source:null,attachments:[],version:1,archived:false})
export const emptyProgress=():Progress=>({draft:emptyAnswer(),revision:0,committed_revision:0,editing:true,peeked:false,reveal:false,mastery:null,mastery_source:null,last_id:null,legacy_count:0})
export const blankSession=(bank_id:string):Session=>({bank_id,chapters:[],question_type:'all',priority:'all',range:'all',order:'sequential',queue:[],index:0,completed:false,mode:'practice',blind:false,prepared_ids:[],round_submitted:[],query:''})
export const copy=<T>(value:T):T=>JSON.parse(JSON.stringify(value))
// 时间戳按本机日历显示；版本发布日期等纯日期不经过此函数。
export function date(value:string,mode:'date'|'compact'|'full'='full'){
  const stamp=new Date(value)
  if(!Number.isFinite(stamp.getTime()))return '时间不详'
  const pad=(part:number)=>String(part).padStart(2,'0')
  const day=[String(stamp.getFullYear()).padStart(4,'0'),pad(stamp.getMonth()+1),pad(stamp.getDate())].join('.')
  if(mode==='date')return day
  const time=pad(stamp.getHours())+':'+pad(stamp.getMinutes())
  return day+' '+time+(mode==='full'?':'+pad(stamp.getSeconds()):'')
}
export const answerText=(q:Question,a:Answer)=>q.question_type==='case_analysis'?(q.parts||[]).map((p,i)=>'【问题 '+(i+1)+'】\n'+(a.parts?.[p.id]||'（未作答）')).join('\n\n'):subjective(q.question_type)?a.text:a.choices.map(id=>id==='true'?'正确':id==='false'?'错误':id+'．'+(q.options.find(o=>o.id===id)?.text||'')).join('\n')
