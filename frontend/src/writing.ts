/** 原创写作资料、候选和确认契约；章节正文继续复用现有笔记。
 * @author why
 */
export type MemoryKind='fact'|'summary'|'character'|'event'|'foreshadow'
export interface CharacterCard {id:string;name:string;aliases:string;role:string;goal:string;secret:string;knowledge:string}
export interface ChapterPlan {chapter_id:string;title:string;events:string;character_ids:string[];conflict:string;actions:string;hook:string;exclude_characters?:boolean}
export interface PreparationCandidate {goal:string;setting:string;character_cards:CharacterCard[];chapter_plans:ChapterPlan[]}
export interface ReviewFinding {id:string;category:'causality'|'time'|'motivation'|'knowledge'|'setting'|'repetition';quote:string;issue:string;evidence:string;suggestion:string;offset:number;end_offset?:number|null;chapter_revision?:number|null;resolution:'pending'|'modified'|'ignored'|'question'}
export interface ReviewDecision {finding_id:string;resolution:'modified'|'ignored'|'question';note:string}
export interface ManualReview {chapter_revision:number;dependencies:Record<string,string>;question_id:string;decisions:ReviewDecision[];reviewed_at:string;stale:boolean}
export interface ChapterConfirmation {id:string;chapter_revision:number;dependencies:Record<string,string>;memory_ids:string[];reviewed_at:string;confirmed_at:string;stale:boolean}
export interface WritingFact {id:string;text:string;chapter_id:string;quote:string;chapter_revision:number;kind:MemoryKind;character_id:string;dependencies:Record<string,string>;confirmation_id:string;stale:boolean}
export interface FactCandidate {id:string;text:string;quote:string;kind?:MemoryKind;character_id?:string}
export interface WritingReference {id:string;kind:'excerpt'|'analysis'|'legacy';title:string;book_id:string;version:string;page:number|null;quote:string;question_id:string;text:string;enabled:boolean;created_at:string;offset?:number;end_offset?:number}
export interface WritingChapter {id:string;title:string;note_id:string;body:string;revision:number;updated_at:string;review:ManualReview|null;confirmation:ChapterConfirmation|null}
export interface WritingProject {
  can_undo_preparation:boolean
  id:string;title:string;goal:string;setting:string;characters:string;outline:string;facts:WritingFact[]
  character_cards:CharacterCard[];chapter_plans:ChapterPlan[];references:WritingReference[];use_legacy_reference:boolean
  revision:number;created_at:string;updated_at:string;chapters:WritingChapter[]
}
export type ChapterSummary=Pick<WritingChapter,'id'|'title'|'updated_at'>&{words:number}
export type ProjectSummary=Pick<WritingProject,'id'|'title'|'goal'|'setting'|'updated_at'|'revision'>&{chapter_count:number;chapters?:ChapterSummary[]}
export interface ChapterSaved {
  project_id:string;revision:number;updated_at:string;saved_revision:number;chapter:WritingChapter
  plan_title:string|null;can_undo_preparation:boolean;stale_reviews:string[];stale_confirmations:string[];stale_facts:string[]
}
export class UnsavedWriting extends Error {
  constructor(public projectId:string){super('还有未保存修改，请先保存。恢复副本不会替代正式正文。')}
}
export function referencedCards(plan:ChapterPlan|undefined,cards:CharacterCard[]){
  return plan?.exclude_characters?[]:plan?.character_ids.length?cards.filter(card=>plan.character_ids.includes(card.id)):cards
}
export function setPlanCharacters(plan:ChapterPlan,ids:string[],all=false){
  plan.character_ids=ids
  if(ids.length||all)delete plan.exclude_characters
  else plan.exclude_characters=true
}
export function sameExcerpt(a:WritingReference,b:WritingReference){
  return a.kind==='excerpt'&&b.kind==='excerpt'&&a.book_id===b.book_id&&a.version===b.version&&a.page===b.page&&a.quote===b.quote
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
export function resumeChapter<T extends Pick<WritingChapter,'id'|'updated_at'>>(work:{id:string;chapters?:T[]},locations:WritingLocation[]){
  const last=locations.find(item=>item.project===work.id)
  return work.chapters?.find(c=>c.id===last?.chapter)||
    work.chapters?.reduce<T|undefined>((latest,c)=>!latest||c.updated_at>latest.updated_at?c:latest,undefined)
}


/** 与服务端按稳定标识合并的规则一致。单独列出只有在明确选择替换时才会移除的内容。 */
export function preparationChanges(project:WritingProject,candidate:PreparationCandidate){
  const added:string[]=[],changed:string[]=[],removed:string[]=[]
  function compare(label:string,oldText:string,newText:string){
    if(oldText===newText)return
    if(!newText.trim()){if(oldText.trim())removed.push(label)}
    else if(oldText.trim())changed.push(label)
    else added.push(label)
  }
  compare('故事方向',project.goal,candidate.goal)
  compare('作品设定',project.setting,candidate.setting)
  const cardNames=new Map(project.character_cards.map((c,i)=>[c.id,c.name.trim()||'未命名人物 '+(i+1)]))
  const oldCards=new Map(project.character_cards.map(card=>[card.id,card]))
  const cards=new Map(candidate.character_cards.map(card=>[card.id,card]))
  const cardFields={name:'姓名',aliases:'别名',role:'角色',goal:'目标',secret:'秘密',knowledge:'知情范围'} as const
  for(const [id,old] of oldCards){
    const name='人物「'+cardNames.get(id)+'」'
    const next=cards.get(id)
    if(!next){removed.push(name);continue}
    for(const key of Object.keys(cardFields) as (keyof typeof cardFields)[]){
      compare(name+' · '+cardFields[key],old[key],next[key])
    }
  }
  for(const [id,card] of cards)if(!oldCards.has(id))added.push('人物「'+(card.name||'未命名')+'」')
  const titles=new Map(project.chapters.map(c=>[c.id,c.title]))
  const oldPlans=new Map(project.chapter_plans.map(plan=>[plan.chapter_id,plan]))
  const plans=new Map(candidate.chapter_plans.map(plan=>[plan.chapter_id,plan]))
  const planFields={title:'标题',events:'事件',conflict:'冲突',actions:'行动',hook:'悬念'} as const
  for(const [id,old] of oldPlans){
    const name='章纲「'+(old.title||titles.get(id)||'未命名')+'」'
    const next=plans.get(id)
    if(!next){removed.push(name);continue}
    for(const key of Object.keys(planFields) as (keyof typeof planFields)[]){
      compare(name+' · '+planFields[key],old[key],next[key])
    }
    if(!old.exclude_characters&&next.exclude_characters&&!old.character_ids.length)removed.push(name+' · 全部人物引用')
    if(old.exclude_characters&&!next.exclude_characters&&!next.character_ids.length)removed.push(name+' · 不引用人物限制')
    for(const person of old.character_ids){
      if(!next.character_ids.includes(person))removed.push(name+' · 出场人物「'+(cardNames.get(person)||'未命名')+'」')
    }
    for(const person of next.character_ids){
      if(!old.character_ids.includes(person))added.push(name+' · 出场人物「'+(cards.get(person)?.name||'未命名')+'」')
    }
  }
  for(const [id,plan] of plans){
    if(!oldPlans.has(id))added.push((titles.has(id)?'章纲':'新章节及章纲')+'「'+(plan.title||titles.get(id)||'未命名')+'」')
  }
  return {added,changed,removed}
}
