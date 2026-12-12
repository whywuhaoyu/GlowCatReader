/** 原创写作资料、候选和确认契约；章节正文继续复用现有笔记。
 * @author why
 */
export type MemoryKind='fact'|'summary'|'character'|'event'|'foreshadow'
export interface CharacterCard {id:string;name:string;aliases:string;role:string;goal:string;secret:string;knowledge:string}
export interface ChapterPlan {chapter_id:string;title:string;events:string;character_ids:string[];conflict:string;actions:string;hook:string}
export interface PreparationCandidate {goal:string;setting:string;character_cards:CharacterCard[];chapter_plans:ChapterPlan[]}
export interface ReviewFinding {id:string;category:'causality'|'time'|'motivation'|'knowledge'|'setting'|'repetition';quote:string;issue:string;evidence:string;suggestion:string;offset:number;resolution:'pending'|'modified'|'ignored'|'question'}
export interface ReviewDecision {finding_id:string;resolution:'modified'|'ignored'|'question';note:string}
export interface ManualReview {chapter_revision:number;dependencies:Record<string,string>;question_id:string;decisions:ReviewDecision[];reviewed_at:string;stale:boolean}
export interface ChapterConfirmation {id:string;chapter_revision:number;dependencies:Record<string,string>;memory_ids:string[];reviewed_at:string;confirmed_at:string;stale:boolean}
export interface WritingFact {id:string;text:string;chapter_id:string;quote:string;chapter_revision:number;kind:MemoryKind;character_id:string;dependencies:Record<string,string>;confirmation_id:string;stale:boolean}
export interface FactCandidate {id:string;text:string;quote:string;kind?:MemoryKind;character_id?:string}
export interface WritingReference {id:string;kind:'excerpt'|'analysis'|'legacy';title:string;book_id:string;version:string;page:number|null;quote:string;question_id:string;text:string;enabled:boolean;created_at:string}
export interface WritingChapter {id:string;title:string;note_id:string;body:string;revision:number;updated_at:string;review:ManualReview|null;confirmation:ChapterConfirmation|null}
export interface WritingProject {
  id:string;title:string;goal:string;setting:string;characters:string;outline:string;facts:WritingFact[]
  character_cards:CharacterCard[];chapter_plans:ChapterPlan[];references:WritingReference[];use_legacy_reference:boolean
  revision:number;created_at:string;updated_at:string;chapters:WritingChapter[]
}
export interface ChapterContext {dependencies:Record<string,string>;context:string;body:string;chapter_revision:number;warnings:string[]}
export interface DraftContent {title:string;body?:string;goal?:string;setting?:string;characters?:string;outline?:string;character_cards?:CharacterCard[];chapter_plans?:ChapterPlan[];use_legacy_reference?:boolean}
export interface RecoveryDraft {project_id:string;object_id:string;generation:string;base_revision:number;content:DraftContent;saved_at:string;dismissed:boolean;conflicts:boolean}
export interface WritingExport {filename:string;content:string;format:'md'|'txt';unconfirmed:string[]}
export const memoryLabels:Record<MemoryKind,string>={fact:'明确事实',summary:'本章摘要',character:'人物状态',event:'已发生事件',foreshadow:'伏笔'}
export const reviewLabels:Record<ReviewFinding['category'],string>={causality:'因果',time:'时间',motivation:'人物动机',knowledge:'知情范围',setting:'设定冲突',repetition:'重复内容'}

// 本机按书库代次记录光标。保留旧版最近一次的位置字段，不写入标题或正文。
type WritingLocation={project:string;chapter:string;scroll:number;caret:number}
const locationKey=(generation:string)=>'inkdesk.writing.location.'+generation
export function writingLocations(generation:string):WritingLocation[]{
  try{
    const saved=JSON.parse(localStorage.getItem(locationKey(generation))||'null')
    if(!saved)return []
    return [saved,...(Array.isArray(saved.history)?saved.history:[])]
      .filter(item=>typeof item?.project==='string'&&typeof item.chapter==='string')
      .map(({project,chapter,scroll,caret})=>({project,chapter,scroll:Number(scroll)||0,caret:Number(caret)||0}))
  }catch{return []}
}
export function saveWritingLocation(generation:string,current:WritingLocation){
  const history=writingLocations(generation).filter(item=>item.project!==current.project||item.chapter!==current.chapter)
  try{localStorage.setItem(locationKey(generation),JSON.stringify({...current,history}))}
  catch{/* 界面位置无法写入时，仍然允许保存正文。 */}
}
export function resumeChapter(work:WritingProject,locations:WritingLocation[]){
  const last=locations.find(item=>item.project===work.id)
  return work.chapters.find(c=>c.id===last?.chapter)||
    work.chapters.reduce<WritingChapter|undefined>((latest,c)=>!latest||c.updated_at>latest.updated_at?c:latest,undefined)
}
