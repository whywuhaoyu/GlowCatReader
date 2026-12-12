<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {ArrowLeft,Plus,PenLine,BookOpen,Users,List,FileText,Save,Sparkles,Check,X,RefreshCw,Square,ShieldCheck,ChevronRight,PanelLeft,PanelRight,Download,History,Link} from 'lucide-vue-next'
import AppSelect from './AppSelect.vue'
import WritingPreparationEditor from './WritingPreparationEditor.vue'
import {ApiError,native} from '../api'
import {workbenchApi,workbenchError,requestId,questionPending,questionStatusLabel,workbenchTime,type ReadingQuestion,type AssistantStatus} from '../workbench'
import {memoryLabels,reviewLabels,resumeChapter,saveWritingLocation,writingLocations,type WritingProject,type WritingChapter,type PreparationCandidate,type CharacterCard,type ChapterPlan,type ChapterContext,type RecoveryDraft,type DraftContent,type WritingReference,type WritingExport,type ReviewDecision,type FactCandidate} from '../writing'
import {renderMaterialMarkdown} from '../materials'
import '../writing.css'
const props=defineProps<{generation:string;initialProjectId?:string;initialChapterId?:string;sourceBookId?:string;sourceReferences?:WritingReference[]}>()
const emit=defineEmits<{close:[projectId?:string];referencesConsumed:[]}>()
type Section='goal'|'setting'|'characters'|'outline'|'plan'|'chapters'|'facts'|'references'
type GenerateKind='draft'|'rewrite'|'facts'|'review'|'preparation'
type Dialog='project'|'chapter'|'apply-draft'|'preparation'|'candidate-edit'|'history'|'manual-review'|'confirm'|'recovery'|'export'|'reference'|'online'|null
const clone=<T,>(value:T):T=>JSON.parse(JSON.stringify(value))
const emptyProfile=()=>({title:'',goal:'',setting:'',characters:'',outline:'',character_cards:[] as CharacterCard[],chapter_plans:[] as ChapterPlan[],use_legacy_reference:false})
const projects=ref<WritingProject[]>([]),project=ref<WritingProject|null>(null),chapterId=ref(''),section=ref<Section>('chapters')
const profileDraft=reactive(emptyProfile()),draft=reactive({title:'',body:''})
const profileContent=()=>clone(profileDraft)
const activeChapter=computed(()=>project.value?.chapters.find(item=>item.id===chapterId.value))
const dirty=computed(()=>!!activeChapter.value&&(draft.title!==activeChapter.value.title||draft.body!==activeChapter.value.body))
const savedProfile=(value:WritingProject)=>({title:value.title,goal:value.goal,setting:value.setting,characters:value.characters,outline:value.outline,character_cards:value.character_cards||[],chapter_plans:value.chapter_plans||[],use_legacy_reference:value.use_legacy_reference||false})
const profileDirty=computed(()=>!!project.value&&JSON.stringify(profileDraft)!==JSON.stringify(savedProfile(project.value)))
const preparation=computed<PreparationCandidate>({get:()=>profileDraft,set:value=>Object.assign(profileDraft,value)})
const preparationSection=computed(()=>['goal','setting','characters','outline'].includes(section.value))
const currentPlan=computed(()=>profileDraft.chapter_plans.find(item=>item.chapter_id===chapterId.value))
const busy=ref(false),loading=ref(true),error=ref(''),notice=ref(''),recoveryStatus=ref(''),status=ref<AssistantStatus>()
const panel=ref<'library'|'assistant'|null>(null),reviewTab=ref<'candidate'|'review'|'memory'>('candidate'),instruction=ref('')
type ReferenceTab='outline'|'characters'|'history'|'assistant'
const referenceTab=ref<ReferenceTab>('outline')
const referenceTabs={characters:'人物',outline:'章纲',history:'历史',assistant:'助手'} as const
const leftVisible=ref(true),rightVisible=ref(true)
async function openReference(tab:ReferenceTab){
  referenceTab.value=tab
  rightVisible.value=true
  if(tab==='history')await listVersions().catch(e=>error.value=workbenchError(e))
}
async function listVersions(){
  revisions.value=[]
  const id=chapterId.value
  if(!id||!activeChapter.value)return
  const result=await workbenchApi<{revision:number;body:string}[]>(chapterPath()+'/revisions')
  if(chapterId.value===id)revisions.value=result
}
watch(()=>[chapterId.value,activeChapter.value?.revision],()=>{
  if(referenceTab.value==='history')void listVersions().catch(e=>error.value=workbenchError(e))
})
function togglePane(side:'library'|'assistant'){
  if(window.matchMedia('(max-width:1060px)').matches){panel.value=panel.value===side?null:side;return}
  if(side==='library')leftVisible.value=!leftVisible.value
  else rightVisible.value=!rightVisible.value
}
const tasks=ref<ReadingQuestion[]>([]),selectedTaskId=ref('')
const tasksForView=computed(()=>tasks.value.filter(task=>preparationSection.value?task.task_kind==='writing_preparation':task.writing_chapter_id===chapterId.value&&task.task_kind===(reviewTab.value==='review'?'writing_review':reviewTab.value==='memory'?'writing_facts':'writing_draft')))
const selectedTask=computed(()=>tasksForView.value.find(item=>item.id===selectedTaskId.value)||tasksForView.value.at(-1))
const taskRunning=computed(()=>tasks.value.some(questionPending)),staleTask=computed(()=>!!selectedTask.value?.writing_stale)
const context=ref<ChapterContext|null>(null),words=computed(()=>draft.body.replace(/\s/g,'').length)
const confirmedHere=computed(()=>project.value?.facts.filter(item=>item.chapter_id===chapterId.value)||[])
const dialog=ref<Dialog>(null),dialogElement=ref<HTMLElement>(),firstInput=ref<HTMLInputElement>(),bodyEditor=ref<HTMLTextAreaElement>()
const dialogTitle=ref(''),dialogGoal=ref(''),dialogTask=ref<ReadingQuestion|null>(null),candidateText=ref(''),candidateDraft=ref<PreparationCandidate>({goal:'',setting:'',character_cards:[],chapter_plans:[]})
const dialogContext=ref<ChapterContext|null>(null),reviewAcknowledged=ref(false),useReviewReport=ref(true),confirmAcknowledged=ref(false)
const decisions=reactive<Record<string,ReviewDecision>>({}),selectedFactIds=ref<string[]>([]),factEdits=reactive<Record<string,FactCandidate>>({})
const factOptions=computed(()=>selectedTask.value?.fact_candidates||[])
const factKindOptions=Object.entries(memoryLabels).map(([value,label])=>({value:value as NonNullable<FactCandidate['kind']>,label}))
const factCharacterOptions=computed(()=>[{value:'',label:'不关联人物'},...(project.value?.character_cards||[]).map(card=>({value:card.id,label:card.name||'未命名人物'}))])
function factCharacterName(id?:string){if(!id)return '';const card=project.value?.character_cards.find(item=>item.id===id);return card?card.name||'未命名人物':'关联人物已移除'}
const revisions=ref<{revision:number;body:string}[]>([]),historyRevision=ref(0),historyBody=computed(()=>revisions.value.find(item=>item.revision===historyRevision.value)?.body||'')
const exportScope=ref<'chapter'|'book'>('chapter'),exportFormat=ref<'md'|'txt'>('md'),exportPreview=ref<WritingExport|null>(null)
const incoming=ref<WritingReference[]>(clone(props.sourceReferences||[])),incomingChoices=ref<string[]>(incoming.value.map(item=>item.id))
const drafts=reactive<Record<string,RecoveryDraft|null>>({}),draftLoaded=reactive<Record<string,boolean>>({}),draftSeen=reactive<Record<string,boolean>>({}),recoveryTarget=ref('')
const recoveryRecord=computed(()=>drafts[recoveryTarget.value]||null),availableRecoveries=computed(()=>Object.entries(drafts).filter(([key,value])=>value&&!value.dismissed&&!draftSeen[key]))
const recoverySavedText=computed(()=>recoveryTarget.value==='profile'?profileDescription(savedProfile(project.value!)):project.value?.chapters.find(c=>c.id===recoveryTarget.value)?.body||'')
const recoveryDraftText=computed(()=>recoveryTarget.value==='profile'?profileDescription(recoveryRecord.value?.content||{}):recoveryRecord.value?.content.body||'')
const queued=ref<{kind:GenerateKind;resume?:ReadingQuestion;continuation?:ReadingQuestion}|null>(null)
const pendingWrite=ref<{endpoint:string;body:Record<string,unknown>}|null>(null),refreshAvailable=ref(false)
const projectOptions=computed(()=>projects.value.map(item=>({value:item.id,label:item.title})))
const sections:{value:Section;label:string;icon:typeof PenLine}[]=[{value:'goal',label:'故事方向',icon:PenLine},{value:'setting',label:'世界与设定',icon:BookOpen},{value:'characters',label:'人物卡',icon:Users},{value:'outline',label:'逐章章纲',icon:List},{value:'references',label:'阅读参考',icon:Link},{value:'facts',label:'已确认资料',icon:ShieldCheck}]
const stage=computed(()=>preparationSection.value||section.value==='references'?'prepare':section.value==='plan'?'plan':reviewTab.value==='review'?'review':reviewTab.value==='memory'||section.value==='facts'?'confirm':'draft')
const stageSteps=[{id:'prepare',label:'故事准备'},{id:'plan',label:'本章规划'},{id:'draft',label:'生成草稿'},{id:'review',label:'人工审阅'},{id:'confirm',label:'确认资料'}]
const labels:Record<GenerateKind,string>={preparation:'准备建议',draft:'单章草稿',rewrite:'润色建议',review:'一致性审阅',facts:'资料变化提取'}
const endingLabels:Record<string,string>={normal:'生成完成',length:'输出达到上限',network:'网络中断',cancelled:'已取消',interrupted:'程序中断',parse:'结构待处理',error:'生成失败',filtered:'服务未提供完整内容',tool_call:'服务返回了工具调用',incomplete:'未收到完整结束标记'}
const taskLabel=(item:ReadingQuestion)=>endingLabels[item.termination_reason||'']||questionStatusLabel[item.status]
const chapterStatus=(item:WritingChapter)=>item.confirmation?(item.confirmation.stale?'确认后有变化 · 需复查':'本章已确认'):item.review?(item.review.stale?'审阅后有变化 · 需复查':'人工审阅完成'):item.body?'正文草稿 · 待审阅':'尚未开始'
const taskText=(item?:ReadingQuestion|null)=>item?.reviewed_text||item?.text||item?.stage_draft||''
const base='/writing/projects',projectPath=()=>base+'/'+encodeURIComponent(project.value!.id),chapterPath=()=>projectPath()+'/chapters/'+encodeURIComponent(chapterId.value)
let disposed=false,sequence=0,statusSequence=0,hydrating=false,timer:ReturnType<typeof setTimeout>|undefined,statusTimer:ReturnType<typeof setTimeout>|undefined,autosaveTimer:ReturnType<typeof setTimeout>|undefined,autosavePromise:Promise<void>|null=null,returnFocus:HTMLElement|null=null
const pendingKey=()=> 'inkdesk.writing.pending.'+props.generation
function rememberPending(value:typeof pendingWrite.value){try{if(value)localStorage.setItem(pendingKey(),JSON.stringify(value));else localStorage.removeItem(pendingKey())}catch{if(value)throw new Error('无法保存请求恢复信息，请检查本机存储。')}pendingWrite.value=value}
async function write<T>(endpoint:string,body:Record<string,unknown>):Promise<T>{if(pendingWrite.value&&JSON.stringify(pendingWrite.value)!==JSON.stringify({endpoint,body}))throw new Error('上次写入结果尚未确认，请先核对并重试原请求。');rememberPending({endpoint,body});try{const value=await workbenchApi<T>(endpoint,body);rememberPending(null);return value}catch(e){if(!(e instanceof ApiError)||e.responseComplete)rememberPending(null);throw e}}
async function perform(action:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';notice.value='';try{await action()}catch(e){error.value=workbenchError(e)}finally{busy.value=false}}
function ensureSaved(){if(dirty.value||profileDirty.value)throw new Error('还有未保存修改，请先保存。恢复副本不会替代正式正文。')}
function applyProject(value:WritingProject,requested=chapterId.value){hydrating=true;recoveryStatus.value='';if(project.value?.id!==value.id)refreshAvailable.value=false;project.value=value;const index=projects.value.findIndex(p=>p.id===value.id);if(index<0)projects.value.unshift(value);else projects.value[index]=value;Object.assign(profileDraft,clone(savedProfile(value)));chapterId.value=value.chapters.some(c=>c.id===requested)?requested:resumeChapter(value,writingLocations(props.generation))?.id||'';const chapter=activeChapter.value;draft.title=chapter?.title||'';draft.body=chapter?.body||'';context.value=null;void nextTick(()=>{hydrating=false})}
async function loadStatus(){
  clearTimeout(statusTimer);const serial=++statusSequence,generation=props.generation
  const current=()=>!disposed&&serial===statusSequence&&generation===props.generation
  try{const value=await workbenchApi<AssistantStatus>('/assistant/status');if(!current())return;status.value=value}catch(e){if(!current())return;error.value=workbenchError(e)}
  if(current()&&['starting','stopping'].includes(status.value?.phase||''))statusTimer=setTimeout(loadStatus,1500)
}
async function connect(){await perform(async()=>{clearTimeout(statusTimer);++statusSequence;const generation=props.generation;const value=await workbenchApi<AssistantStatus>('/assistant/connect',{generation});if(disposed||generation!==props.generation)return;status.value=value;await loadStatus()})}
async function loadTasks(){clearTimeout(timer);if(!project.value){tasks.value=[];return}const serial=++sequence,pid=project.value.id,url=projectPath(),chapter=chapterId.value;try{const [prep,chap]=await Promise.all([workbenchApi<ReadingQuestion[]>(url+'/questions'),chapter?workbenchApi<ReadingQuestion[]>(url+'/chapters/'+encodeURIComponent(chapter)+'/questions'):Promise.resolve([])]);if(disposed||serial!==sequence||project.value?.id!==pid)return;tasks.value=[...prep,...chap];if(tasks.value.some(questionPending))timer=setTimeout(loadTasks,1200)}catch(e){if(!disposed&&serial===sequence)error.value=workbenchError(e)}}
async function loadContext(){if(!activeChapter.value){context.value=null;return}const url=chapterPath(),id=chapterId.value;const value=await workbenchApi<ChapterContext>(url+'/context');if(id===chapterId.value)context.value=value}
function resetRecoveries(){for(const key of Object.keys(drafts))delete drafts[key];for(const key of Object.keys(draftLoaded))delete draftLoaded[key];for(const key of Object.keys(draftSeen))delete draftSeen[key]}
async function loadRecovery(objectId:string){if(!project.value||draftLoaded[objectId])return;const pid=project.value.id;const value=await workbenchApi<RecoveryDraft|null>(projectPath()+'/drafts/'+encodeURIComponent(objectId));if(project.value?.id!==pid)return;drafts[objectId]=value;draftLoaded[objectId]=true}
async function saveRecovery(){clearTimeout(autosaveTimer);if(autosavePromise){await autosavePromise;return saveRecovery()}if(!project.value||hydrating||disposed)return;const pid=project.value.id,generation=props.generation,url=projectPath(),items:{id:string;base:number;content:DraftContent}[]=[];if(profileDirty.value)items.push({id:'profile',base:project.value.revision,content:profileContent()});if(dirty.value&&activeChapter.value)items.push({id:chapterId.value,base:activeChapter.value.revision,content:clone(draft)});autosavePromise=(async()=>{for(const item of items){await loadRecovery(item.id);if(project.value?.id!==pid||props.generation!==generation)return;if(drafts[item.id]&&!drafts[item.id]!.dismissed&&!draftSeen[item.id]){recoveryStatus.value='有旧恢复副本待核对，请先预览；当前编辑仍在此页。';throw new Error(recoveryStatus.value)}const value=await workbenchApi<RecoveryDraft>(url+'/drafts/'+encodeURIComponent(item.id),{generation,base_revision:item.base,content:item.content,expected_saved_at:drafts[item.id]?.saved_at||'',dismissed:false});if(project.value?.id===pid&&props.generation===generation){drafts[item.id]=value;draftSeen[item.id]=true;recoveryStatus.value='编辑恢复副本已保存 '+workbenchTime(value.saved_at)}}})();try{await autosavePromise}catch(e){recoveryStatus.value='恢复副本未保存：'+workbenchError(e);throw e}finally{autosavePromise=null}}
function scheduleRecovery(){if(hydrating||loading.value||disposed)return;clearTimeout(autosaveTimer);if(!dirty.value&&!profileDirty.value){recoveryStatus.value='';return}recoveryStatus.value='正在保存编辑恢复副本…';autosaveTimer=setTimeout(()=>{void saveRecovery().catch(()=>{})},800)}
watch(()=>JSON.stringify([draft,profileDraft]),scheduleRecovery)
async function dismissRecovery(objectId:string){const old=drafts[objectId];if(!old||old.dismissed)return;const value=await workbenchApi<RecoveryDraft>(projectPath()+'/drafts/'+encodeURIComponent(objectId),{generation:props.generation,base_revision:old.base_revision,content:old.content,expected_saved_at:old.saved_at,dismissed:true});drafts[objectId]=value;draftSeen[objectId]=true}
async function openProject(id:string){
  await perform(async()=>{
    ensureSaved()
    await saveRecovery()
    const next=await workbenchApi<WritingProject>(base+'/'+encodeURIComponent(id))
    resetRecoveries()
    applyProject(next,'')
    tasks.value=[];selectedTaskId.value='';selectedFactIds.value=[]
    await Promise.all([loadTasks(),loadRecovery('profile'),...(chapterId.value?[loadRecovery(chapterId.value)]:[])])
    panel.value=null
  })
}
async function selectChapter(item:WritingChapter,planning=false){await perform(async()=>{ensureSaved();chapterId.value=item.id;recoveryStatus.value='';hydrating=true;draft.title=item.title;draft.body=item.body;section.value=planning&&!item.body.trim()?'plan':'chapters';reviewTab.value='candidate';context.value=null;selectedTaskId.value='';selectedFactIds.value=[];panel.value=null;await nextTick();hydrating=false;await Promise.all([loadTasks(),loadRecovery(item.id),...(section.value==='plan'?[loadContext()]:[])])})}
function switchSection(value:Section){try{if(value===section.value)return;ensureSaved();section.value=value;panel.value=null;if(value==='plan')void loadContext().catch(e=>error.value=workbenchError(e))}catch(e){error.value=workbenchError(e)}}
function goStage(value:string){try{ensureSaved();if(value==='prepare')section.value='goal';else if(!activeChapter.value){section.value='outline';notice.value='请先建立一个章节。'}else{section.value=value==='plan'?'plan':'chapters';reviewTab.value=value==='review'?'review':value==='confirm'?'memory':'candidate';if(value==='plan')void loadContext().catch(e=>error.value=workbenchError(e))}}catch(e){error.value=workbenchError(e)}}
function openCreation(kind:'project'|'chapter'){try{ensureSaved();dialogTitle.value='';dialogGoal.value='';dialog.value=kind;error.value=''}catch(e){error.value=workbenchError(e)}}
async function createProject(){if(!dialogTitle.value.trim())return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(base,{generation:props.generation,request_id:requestId(),title:dialogTitle.value.trim(),goal:dialogGoal.value.trim()});resetRecoveries();applyProject(value);dialog.value=null;section.value='goal';tasks.value=[];await loadRecovery('profile');notice.value='作品已建立，可手填故事资料或主动生成准备建议。'})}
async function createChapter(){if(!dialogTitle.value.trim())return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(projectPath()+'/chapters',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,title:dialogTitle.value.trim(),body:''});applyProject(value,value.chapters.at(-1)?.id);dialog.value=null;section.value='plan';tasks.value=[];await loadRecovery(chapterId.value);notice.value='章节已建立。先规划本章要发生什么，也可以直接手写正文。'})}
async function createThreeChapterTemplate(){await perform(async()=>{ensureSaved();if(project.value!.chapters.length)throw new Error('已有章节时请使用新增章节，原目录保持不变。');for(let n=1;n<=3;n++){const value=await write<WritingProject>(projectPath()+'/chapters',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,title:'第 '+n+' 章',body:''});applyProject(value)}profileDraft.chapter_plans=project.value!.chapters.map(c=>({chapter_id:c.id,title:c.title,events:'',character_ids:[],conflict:'',actions:'',hook:''}));section.value='outline';notice.value='前三章已建立。章纲模板尚未保存，请填写后保存。';await loadRecovery('profile')})}
function ensureChapterPlan(){if(!activeChapter.value||currentPlan.value)return;profileDraft.chapter_plans.push({chapter_id:chapterId.value,title:activeChapter.value.title,events:'',character_ids:[],conflict:'',actions:'',hook:''})}
async function saveChapter(){if(!activeChapter.value||!draft.title.trim())return;await perform(async()=>{await saveRecovery();const value=await workbenchApi<WritingProject>(chapterPath(),{generation:props.generation,expected_revision:activeChapter.value!.revision,title:draft.title.trim(),body:draft.body});applyProject(value);await dismissRecovery(chapterId.value);await loadTasks();notice.value='正文已保存。已确认资料和后续审阅按实际依赖提示复查。'})}
async function saveProfile(){if(!project.value||!profileDraft.title.trim())return;await perform(async()=>{await saveRecovery();const value=await write<WritingProject>(projectPath(),{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,...profileContent()});applyProject(value);await dismissRecovery('profile');await loadTasks();notice.value='作品资料已保存。尚未采用的模型候选保持独立。'})}
async function generate(kind:GenerateKind,resume?:ReadingQuestion,continuation?:ReadingQuestion){
  if(busy.value||taskRunning.value||!project.value)return
  try{ensureSaved();if(kind!=='preparation'&&!activeChapter.value)throw new Error('请先建立章节。');if(kind!=='preparation'&&kind!=='draft'&&!draft.body.trim())throw new Error('请先写好并保存本章正文。');if(status.value?.phase!=='ready')throw new Error('请先启用当前模型。')}catch(e){error.value=workbenchError(e);return}
  if(status.value?.consent_required){queued.value={kind,resume,continuation};dialog.value='online';return}
  await perform(async()=>{const body:Record<string,unknown>={generation:props.generation,request_id:requestId(),expected_revision:kind==='preparation'?project.value!.revision:activeChapter.value!.revision,instruction:resume?.question||instruction.value};if(resume)body.resume_question_id=resume.id;if(kind!=='preparation'){body.kind=kind;body.project_revision=project.value!.revision;if(continuation){body.continue_question_id=continuation.id;body.continue_reviewed_revision=continuation.reviewed_revision}}
    const result=await write<ReadingQuestion>(kind==='preparation'?projectPath()+'/preparation/generate':chapterPath()+'/generate',body);tasks.value.push(result);selectedTaskId.value=result.id;if(kind==='preparation')section.value='goal';else{section.value='chapters';reviewTab.value=kind==='review'?'review':kind==='facts'?'memory':'candidate'}selectedFactIds.value=[];dialog.value=null;panel.value='assistant';await loadTasks()})
}
async function consent(){await perform(async()=>{await workbenchApi('/assistant/consent',{generation:props.generation,consent_key:status.value!.consent_key});await loadStatus();dialog.value=null});if(queued.value&&!status.value?.consent_required&&dialog.value!=='online'){const job=queued.value;queued.value=null;await generate(job.kind,job.resume,job.continuation)}}
async function cancelTask(item:ReadingQuestion){await perform(async()=>{await workbenchApi('/questions/'+encodeURIComponent(item.id)+'/cancel',{generation:props.generation});await loadTasks()})}
function openCandidate(kind:'apply-draft'|'candidate-edit'|'preparation'){try{ensureSaved();const item=selectedTask.value;if(!item)return;if(item.writing_stale&&kind!=='candidate-edit')throw new Error('候选依据已变化，请保留内容并重新核对。');dialogTask.value=clone(item);candidateText.value=taskText(item);if(kind==='preparation'){if(!item.preparation_candidate)throw new Error('准备结果尚未通过结构检查。');candidateDraft.value=clone(item.preparation_candidate)}dialog.value=kind;error.value=''}catch(e){error.value=workbenchError(e)}}
async function saveCandidate(){const item=dialogTask.value;if(!item||!candidateText.value.trim())return;await perform(async()=>{const saved=await workbenchApi<ReadingQuestion>('/questions/'+encodeURIComponent(item.id)+'/review',{generation:props.generation,expected_updated_at:item.updated_at,text:candidateText.value});selectedTaskId.value=saved.id;dialog.value=null;await loadTasks();notice.value='已保存独立的人工候选版本，原生成内容和结束状态保留。'})}
async function applyDraft(){const item=dialogTask.value;if(!item||!activeChapter.value)return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(chapterPath()+'/apply-draft',{generation:props.generation,request_id:requestId(),question_id:item.id,expected_revision:activeChapter.value!.revision,expected_reviewed_revision:item.reviewed_revision||0});applyProject(value);dialog.value=null;await dismissRecovery(chapterId.value);await loadTasks();notice.value='候选已采用为正文。可继续改稿，尚未确认人物与事件变化。'})}
async function applyPreparation(){if(!dialogTask.value)return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(projectPath()+'/preparation/apply',{generation:props.generation,request_id:requestId(),question_id:dialogTask.value!.id,expected_revision:project.value!.revision,candidate:clone(candidateDraft.value)});applyProject(value);dialog.value=null;await loadTasks();notice.value='准备候选已由你确认采用，计划中的情节不会写成已发生事实。'})}
function setDecision(id:string,resolution:ReviewDecision['resolution']){decisions[id]={finding_id:id,resolution,note:decisions[id]?.note||''}}
async function locateQuote(quote:string){section.value='chapters';panel.value=null;await nextTick();const index=draft.body.indexOf(quote);if(index<0){error.value='当前编辑内容中已找不到这段引文，请对照已保存正文或历史修订。';return}const editor=bodyEditor.value;if(!editor)return;editor.focus();editor.setSelectionRange(index,index+quote.length);editor.scrollTop=Math.max(0,index/Math.max(1,draft.body.length)*editor.scrollHeight-editor.clientHeight/3);notice.value='已选中原文，请核对上下文后修改。'}
async function openReview(){await perform(async()=>{ensureSaved();if(!activeChapter.value?.body.trim())throw new Error('请先写好并保存本章正文。');await loadContext();dialogContext.value=clone(context.value!);const task=selectedTask.value?.task_kind==='writing_review'&&selectedTask.value.status==='completed'?selectedTask.value:tasks.value.filter(t=>t.task_kind==='writing_review'&&t.status==='completed').at(-1);dialogTask.value=task?clone(task):null;useReviewReport.value=!!task;for(const key of Object.keys(decisions))delete decisions[key];const prior=activeChapter.value.review;for(const decision of prior?.question_id===task?.id?prior?.decisions||[]:[])decisions[decision.finding_id]=clone(decision);reviewAcknowledged.value=false;dialog.value='manual-review'})}
async function markReviewed(){if(!dialogContext.value||!activeChapter.value||!reviewAcknowledged.value)return;await perform(async()=>{ensureSaved();const findings=useReviewReport.value?dialogTask.value?.review_findings||[]:[];if(findings.some(f=>!decisions[f.id]))throw new Error('请为每条建议选择“已修改”“忽略”或“保留疑问”。');const value=await write<WritingProject>(chapterPath()+'/review',{generation:props.generation,request_id:requestId(),expected_revision:dialogContext.value!.chapter_revision,dependencies:dialogContext.value!.dependencies,question_id:useReviewReport.value?dialogTask.value?.id||'':'',decisions:findings.map(f=>decisions[f.id])});applyProject(value);dialog.value=null;reviewTab.value='memory';notice.value='人工审阅已记录，可提取资料变化或直接确认本章。'})}
function prepareFacts(){for(const item of factOptions.value)factEdits[item.id]??=clone({...item,kind:item.kind||'fact',character_id:item.character_id||''})}
function toggleFact(id:string){prepareFacts();selectedFactIds.value=selectedFactIds.value.includes(id)?selectedFactIds.value.filter(v=>v!==id):[...selectedFactIds.value,id]}
async function openConfirm(){await perform(async()=>{ensureSaved();if(!activeChapter.value?.review||activeChapter.value.review.stale)throw new Error('请先完成人工审阅，再确认本章。');await loadContext();dialogContext.value=clone(context.value!);const task=selectedTask.value;if(selectedFactIds.value.length&&(!task||task.task_kind!=='writing_facts'||task.writing_stale))throw new Error('所选资料候选的依据已变化，请重新提取或取消选择。');prepareFacts();dialogTask.value=selectedFactIds.value.length?clone(task!):null;confirmAcknowledged.value=false;dialog.value='confirm'})}
async function confirmChapter(){if(!dialogContext.value||!confirmAcknowledged.value)return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(chapterPath()+'/confirm',{generation:props.generation,request_id:requestId(),expected_revision:dialogContext.value!.chapter_revision,dependencies:dialogContext.value!.dependencies,question_id:dialogTask.value?.id||'',selected_ids:selectedFactIds.value,edited_facts:selectedFactIds.value.map(id=>({id,text:factEdits[id].text,quote:factEdits[id].quote,kind:factEdits[id].kind||'fact',character_id:factEdits[id].character_id||''}))});applyProject(value);dialog.value=null;selectedFactIds.value=[];await loadTasks();notice.value='本章正文与所选资料已一起确认。现在可以继续下一章。'})}
async function nextChapter(){try{ensureSaved();if(!activeChapter.value?.confirmation||activeChapter.value.confirmation.stale)throw new Error('请先确认当前正文与资料。');const next=project.value!.chapters[project.value!.chapters.findIndex(c=>c.id===chapterId.value)+1];if(next)await selectChapter(next,true);else openCreation('chapter')}catch(e){error.value=workbenchError(e)}}
async function showRevisions(requested?:number){await perform(async()=>{revisions.value=await workbenchApi<{revision:number;body:string}[]>(chapterPath()+'/revisions');historyRevision.value=requested??revisions.value[0]?.revision??0;dialog.value='history'})}
function useHistory(){try{ensureSaved();draft.body=historyBody.value;dialog.value=null;notice.value='历史正文已放入编辑器，请核对后保存。'}catch(e){error.value=workbenchError(e)}}
function profileDescription(value:Partial<DraftContent>){return ['作品：'+(value.title||''),'故事方向：\n'+(value.goal||''),'世界设定：\n'+(value.setting||''),'人物卡：\n'+(value.character_cards||[]).map(c=>[c.name,'别名：'+c.aliases,'角色：'+c.role,'目标：'+c.goal,'秘密：'+c.secret,'知情范围：'+c.knowledge].join('\n')).join('\n\n'),'逐章章纲：\n'+(value.chapter_plans||[]).map(p=>[p.title,'事件：'+p.events,'冲突：'+p.conflict,'行动：'+p.actions,'结尾：'+p.hook].join('\n')).join('\n\n'),'旧人物资料：\n'+(value.characters||''),'旧章纲：\n'+(value.outline||'')].join('\n\n')}
function openRecovery(id:string){recoveryTarget.value=id;dialog.value='recovery'}
async function restoreRecovery(){const saved=recoveryRecord.value;if(!saved)return;await perform(async()=>{ensureSaved();if(saved.object_id==='profile'){Object.assign(profileDraft,Object.fromEntries(Object.keys(emptyProfile()).filter(key=>key in saved.content).map(key=>[key,clone((saved.content as unknown as Record<string,unknown>)[key])])));section.value='goal'}else{const chapter=project.value!.chapters.find(c=>c.id===saved.object_id);if(!chapter)throw new Error('恢复草稿对应的章节已不存在。');chapterId.value=chapter.id;draft.title=saved.content.title;draft.body=saved.content.body||'';section.value='chapters';await loadTasks()}draftSeen[saved.object_id]=true;dialog.value=null;notice.value='恢复内容已放入编辑器，尚未覆盖正式内容；请对照后保存。';scheduleRecovery()})}
async function keepSaved(){await perform(async()=>{await dismissRecovery(recoveryTarget.value);dialog.value=null;notice.value='已保留当前编辑，恢复记录已标记为不再提示。'})}
async function loadExport(){if(!project.value)return;exportPreview.value=null;exportPreview.value=await workbenchApi<WritingExport>(projectPath()+'/export?format='+exportFormat.value+(exportScope.value==='chapter'?'&chapter_id='+encodeURIComponent(chapterId.value):''))}
async function openExport(){await perform(async()=>{exportScope.value=activeChapter.value?'chapter':'book';await loadExport();dialog.value='export'})}
async function changeExport(){await perform(loadExport)}
async function downloadExport(){const result=exportPreview.value;if(!result)return;await perform(async()=>{let saved:string|null|boolean;if(window.__TAURI__)saved=await native<string|null>('save_markdown_export',{filename:result.filename,body:result.content,format:result.format});else{const url=URL.createObjectURL(new Blob([result.content],{type:result.format==='md'?'text/markdown;charset=utf-8':'text/plain;charset=utf-8'})),link=document.createElement('a');link.href=url;link.download=result.filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);saved=true}if(saved){dialog.value=null;notice.value='已导出已保存正文。未采用候选未加入导出。'}else notice.value='已取消导出。'})}
async function addReferences(){await perform(async()=>{ensureSaved();for(const reference of incoming.value.filter(item=>incomingChoices.value.includes(item.id))){const value=await write<WritingProject>(projectPath()+'/references',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,reference});applyProject(value)}incoming.value=[];incomingChoices.value=[];emit('referencesConsumed');dialog.value=null;section.value='references';notice.value='已保存独立阅读参考，未写入作品事实或正式设定。'})}
async function toggleReference(reference:WritingReference){await perform(async()=>{ensureSaved();applyProject(await write<WritingProject>(projectPath()+'/references',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,reference:{...reference,enabled:!reference.enabled}}));notice.value='参考使用状态已保存。'})}
async function retryPending(){
  const value=pendingWrite.value;if(!value)return
  await perform(async()=>{
    const preserveEditing=dirty.value||profileDirty.value
    if(preserveEditing)await saveRecovery()
    const result=await write<WritingProject|ReadingQuestion>(value.endpoint,value.body)
    if('chapters'in result){
      if(preserveEditing){
        const index=projects.value.findIndex(item=>item.id===result.id)
        if(index<0)projects.value.unshift(result);else projects.value[index]=result
        // 当前 project 与 chapter 仍保留编辑开始时的基线，不能偷偷提升版本。
        refreshAvailable.value=true
      }else applyProject(result)
      dialog.value=null
    }else selectedTaskId.value=result.id
    await loadTasks()
    notice.value=preserveEditing?'请求结果已核对，当前编辑与原版本依据仍保留。可预览最新保存内容后再处理差异。':'已核对上次请求的结果。'
  })
}
async function previewLatestSaved(){
  await perform(async()=>{
    const objects=[...(profileDirty.value?['profile']:[]),...(dirty.value?[chapterId.value]:[])]
    await saveRecovery()
    const latest=await workbenchApi<WritingProject>(projectPath())
    applyProject(latest);refreshAvailable.value=false
    for(const objectId of objects)draftSeen[objectId]=false
    if(objects.length)openRecovery(objects[0])
    notice.value='已读取最新保存版本。原编辑仍在恢复副本中，请先对照后决定。'
  })
}
function closeDialog(){if(busy.value)return;dialog.value=null;queued.value=null;error.value=''}
function modalKeyboard(event:KeyboardEvent){if(event.isComposing||event.keyCode===229){event.stopPropagation();return}if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeDialog();return}if(event.key==='Tab'){const controls=Array.from(dialogElement.value?.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled),[tabindex="0"]')||[]).filter(el=>el.getClientRects().length);if(!controls.length){event.preventDefault();dialogElement.value?.focus();return}if(event.shiftKey&&document.activeElement===controls[0]){event.preventDefault();controls.at(-1)?.focus()}else if(!event.shiftKey&&document.activeElement===controls.at(-1)){event.preventDefault();controls[0].focus()}}if(event.key==='Enter'&&event.target instanceof HTMLInputElement&&(dialog.value==='project'||dialog.value==='chapter')){event.preventDefault();if(!busy.value)void(dialog.value==='project'?createProject():createChapter())}}
watch(dialog,async(value,previous)=>{if(value){if(!previous)returnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null;await nextTick();if(value==='project'||value==='chapter')firstInput.value?.focus({preventScroll:true});else dialogElement.value?.focus({preventScroll:true})}else{await nextTick();if(returnFocus?.isConnected)returnFocus.focus({preventScroll:true});returnFocus=null}})
watch(tasksForView,value=>{if(!value.some(item=>item.id===selectedTaskId.value))selectedTaskId.value=value.at(-1)?.id||''})
watch(()=>selectedTask.value?.id,()=>{selectedFactIds.value=[];for(const key of Object.keys(factEdits))delete factEdits[key];prepareFacts()})
watch(()=>props.sourceReferences,value=>{incoming.value=clone(value||[]);incomingChoices.value=incoming.value.map(item=>item.id)})
function rememberLocation(projectId=project.value?.id,chapter=chapterId.value){
  if(!projectId||!chapter)return
  const editor=bodyEditor.value
  const saved=editor?undefined:writingLocations(props.generation).find(p=>p.project===projectId&&p.chapter===chapter)
  saveWritingLocation(props.generation,{
    project:projectId,chapter,
    scroll:editor?.scrollTop??saved?.scroll??0,
    caret:editor?.selectionStart??saved?.caret??0,
  })
}
function openLastProject(){
  const last=writingLocations(props.generation)[0]
  const target=projects.value.find(p=>p.id===(props.initialProjectId||last?.project))||projects.value[0]
  applyProject(target,props.initialChapterId)
}
async function restoreEditorPosition(){
  // 等待 textarea 的 v-model 写入完成。刚通过引文选中的文字应优先保留。
  await nextTick()
  const editor=bodyEditor.value
  if(!editor||editor.selectionStart!==editor.selectionEnd)return
  const last=writingLocations(props.generation).find(p=>p.project===project.value?.id&&p.chapter===chapterId.value)
  const caret=Math.max(0,Math.min(draft.body.length,last?.caret||0))
  editor.setSelectionRange(caret,caret)
  editor.scrollTop=last?.scroll||0
}
// Vue 复用同一个正文输入框。更新它之前读取原章节，更新后再还原新章节。
watch([()=>project.value?.id,chapterId,section,loading],(_,[previousId,previousChapter,previousSection,wasLoading])=>{
  if(!project.value||loading.value)return
  if(!wasLoading&&previousId&&previousChapter&&previousSection==='chapters'&&bodyEditor.value){
    rememberLocation(previousId,previousChapter)
  }
  if(section.value==='chapters')void restoreEditorPosition()
})
async function flush(){rememberLocation();await saveRecovery();ensureSaved();if(dialog.value)throw new Error('请先完成或关闭写作对话框。')}
async function close(){try{await flush();emit('close',project.value?.id)}catch(e){error.value=workbenchError(e)}}
watch(()=>props.generation,()=>{clearTimeout(timer);clearTimeout(statusTimer);clearTimeout(autosaveTimer);++sequence;++statusSequence;status.value=undefined;tasks.value=[];project.value=null;projects.value=[];chapterId.value='';pendingWrite.value=null;refreshAvailable.value=false;resetRecoveries();dialog.value=null;error.value='数据已恢复或切换，请返回后重新打开原创写作。旧代次的请求不会自动重放。'})
onMounted(async()=>{try{const raw=localStorage.getItem(pendingKey());if(raw){const value=JSON.parse(raw);if(typeof value?.endpoint==='string'&&value.endpoint.startsWith(base)&&value.body?.generation===props.generation)pendingWrite.value=value}projects.value=await workbenchApi<WritingProject[]>(base);if(projects.value[0]){openLastProject();await Promise.all([loadTasks(),loadRecovery('profile'),...(chapterId.value?[loadRecovery(chapterId.value)]:[])])}await loadStatus()}catch(e){error.value=workbenchError(e)}finally{loading.value=false}})
onUnmounted(()=>{disposed=true;++sequence;clearTimeout(timer);clearTimeout(statusTimer);clearTimeout(autosaveTimer)})
defineExpose({flush})
</script>
<template>
<section class="writing-studio" aria-label="个人原创写作">
  <header class="writing-top">
    <div><button class="writing-icon" aria-label="返回上一页" @click="close"><ArrowLeft/></button>
      <h1>{{project?.title||'原创写作'}}</h1>
    </div>
    <div class="writing-save-status" v-if="project" :title="recoveryStatus" role="status">
      <span>{{dirty||profileDirty?'有未保存的修改':'已保存到本机'}}</span>
      <span v-if="activeChapter">{{words.toLocaleString()}} 字</span>
    </div>
    <div class="writing-tools" v-if="project">
      <button class="writing-icon" title="章节目录" aria-label="切换章节目录" @click="togglePane('library')"><PanelLeft/></button>
      <button :disabled="busy" @click="openExport"><Download/>导出</button>
      <button class="writing-icon" title="写作资料" aria-label="切换写作资料" @click="togglePane('assistant')"><PanelRight/></button>
    </div>
  </header>
  <p v-if="error" class="writing-feedback is-error" role="alert">{{error}}</p><p v-if="notice" class="writing-feedback" role="status">{{notice}}</p>
  <p v-if="pendingWrite" class="writing-feedback">有一条写入结果未确认。<button :disabled="busy" @click="retryPending">核对并重试原请求</button></p>
  <p v-if="refreshAvailable" class="writing-feedback">当前编辑的原版本依据保持不变。<button :disabled="busy" @click="previewLatestSaved">预览最新保存版本与当前编辑</button></p>
  <p v-if="incoming.length" class="writing-feedback">从阅读器带来 {{incoming.length}} 项参考。<button :disabled="busy||!project" @click="dialog='reference'">选择并预览参考</button><small v-if="!project">先建立或选择一部作品</small></p>
  <p v-for="[key,record] in availableRecoveries" :key="key" class="writing-feedback">找到{{key==='profile'?'作品资料':project?.chapters.find(c=>c.id===key)?.title||'章节'}}的未保存编辑（{{workbenchTime(record!.saved_at)}}）。<button :disabled="busy" @click="openRecovery(key)">预览恢复差异</button></p>
  <div v-if="loading" class="writing-empty" role="status">正在读取作品资料…</div>
  <div v-else-if="!project" class="writing-empty"><PenLine/><h2>从自己的故事开始</h2><p>准备人物与章纲，写一章，改一章，再确认发生了什么。可以完全手写，也可以让模型给出候选。</p><button class="primary" @click="openCreation('project')"><Plus/>创建第一部作品</button></div>
  <template v-else>
    <nav v-if="referenceTab==='assistant'&&rightVisible" class="writing-flow" aria-label="写作流程"><button v-for="step in stageSteps" :key="step.id" :class="{active:stage===step.id}" :aria-current="stage===step.id?'step':undefined" :disabled="busy" @click="goStage(step.id)">{{step.label}}</button><ChevronRight/><button :disabled="busy||!activeChapter?.confirmation||activeChapter.confirmation.stale" @click="nextChapter">下一章</button></nav>

    <div class="writing-columns" :class="{'no-library':!leftVisible,'no-reference':!rightVisible}">
      <button v-if="panel" class="writing-panel-scrim" aria-label="关闭辅助面板" @click="panel=null"/>
      <aside class="writing-library" :class="{'is-open':panel==='library'}">
        <div class="writing-panel-title"><strong>作品与章节</strong><button class="writing-icon" aria-label="关闭作品目录" @click="panel=null"><X/></button></div>
        <div class="writing-project-picker"><AppSelect :model-value="project.id" :options="projectOptions" label="当前作品" searchable :disabled="busy" @update:model-value="openProject($event)"/><button class="writing-icon" aria-label="新建作品" :disabled="busy" @click="openCreation('project')"><Plus/></button></div>

        <div class="writing-chapter-heading"><div><strong>章节目录</strong><span>{{project.chapters.length}} 章</span></div><button class="writing-add-chapter" aria-label="新建章节" :disabled="busy" @click="openCreation('chapter')"><Plus/><span>新建</span></button></div>
        <div class="writing-chapters"><button v-for="item in project.chapters" :key="item.id" :class="{active:chapterId===item.id&&!preparationSection}" :disabled="busy" @click="selectChapter(item)"><strong>{{item.title}}</strong><span class="chapter-dot" v-if="chapterId===item.id" :title="chapterStatus(item)"/></button><p v-if="!project.chapters.length" class="writing-muted">先规划章纲，再建立第一章。</p></div>
        <details class="ink-sections" :open="section!=='chapters'&&section!=='plan'">
          <summary>作品资料</summary>
          <nav class="writing-material-nav" aria-label="作品资料">
            <button v-for="item in sections" :key="item.value" :class="{active:section===item.value}" :aria-current="section===item.value?'page':undefined" :disabled="busy" @click="switchSection(item.value)">
              <component :is="item.icon"/>{{item.label}}
            </button>
          </nav>
        </details>
      </aside>
      <main class="writing-editor">
        <template v-if="preparationSection"><header class="writing-section-header"><div><h2>{{sections.find(s=>s.value===section)?.label}}</h2><p>你的资料与模型建议分开；候选需要预览并采用。</p></div><button class="primary" :disabled="busy||!profileDirty||!profileDraft.title.trim()" @click="saveProfile"><Save/>保存资料</button></header><div class="writing-profile"><label v-if="section==='goal'">作品名称<input v-model="profileDraft.title" maxlength="200" :disabled="busy"/></label><div v-if="section==='outline'&&!project.chapters.length" class="writing-inline-actions"><button :disabled="busy||profileDirty" @click="createThreeChapterTemplate">建立前三章模板</button><button :disabled="busy" @click="openCreation('chapter')">建立一个章节</button></div><WritingPreparationEditor v-model="preparation" :section="section as 'goal'|'setting'|'characters'|'outline'" :chapters="project.chapters" :disabled="busy"/><details v-if="project.characters||project.outline" class="writing-legacy"><summary>保留的旧人物资料与旧章纲</summary><p>原文仍可编辑。选择作为参考后才用于新生成；不会自动转换成结构化卡片或已发生事实。</p><label class="writing-check"><input v-model="profileDraft.use_legacy_reference" type="checkbox" :disabled="busy"/>明确将旧资料用作参考</label><label>旧人物原文<textarea v-model="profileDraft.characters" rows="5" maxlength="20000" :disabled="busy"/></label><label>旧章纲原文<textarea v-model="profileDraft.outline" rows="5" maxlength="30000" :disabled="busy"/></label></details></div></template>
        <template v-else-if="section==='plan'&&activeChapter"><header class="writing-section-header"><div><h2>{{activeChapter.title}} · 本章规划</h2><p>计划中的事尚未发生，请明确人物行动与结尾悬念。</p></div><button class="primary" :disabled="busy||!profileDirty" @click="saveProfile">保存规划</button></header><div class="writing-profile"><button v-if="!currentPlan" :disabled="busy" @click="ensureChapterPlan">添加本章规划</button><fieldset v-else class="writing-preparation-fields" :disabled="busy"><div class="writing-form-grid"><label class="writing-wide">本章事件<textarea v-model="currentPlan.events" rows="4" maxlength="6000"/></label><fieldset class="writing-character-checks writing-wide"><legend>出场人物与知情范围</legend><div class="writing-character-grid"><label v-for="card in profileDraft.character_cards" :key="card.id" class="writing-character-option" :class="{selected:currentPlan.character_ids.includes(card.id)}"><input v-model="currentPlan.character_ids" type="checkbox" :value="card.id"/><span><strong>{{card.name||'未命名人物'}}</strong><small>{{card.knowledge||'知情范围待填写'}}</small></span></label></div><p v-if="!profileDraft.character_cards.length" class="writing-muted">先在人物卡中填写出场人物。</p></fieldset><label>冲突<textarea v-model="currentPlan.conflict" rows="3" maxlength="3000"/></label><label>人物行动<textarea v-model="currentPlan.actions" rows="3" maxlength="4000"/></label><label class="writing-wide">结尾悬念<textarea v-model="currentPlan.hook" rows="3" maxlength="2000"/></label></div></fieldset><details class="writing-context"><summary>查看本章将使用的已保存资料</summary><p v-for="warning in context?.warnings||[]" :key="warning" class="writing-stale">{{warning}}</p><pre>{{context?.context||'保存规划后可重新打开查看。'}}</pre></details></div></template>
        <template v-else-if="section==='facts'"><header class="writing-section-header"><div><h2>已确认资料</h2><p>来源变化后提示复查；过期资料不会作为有效前情。</p></div></header><div class="writing-confirmed-list"><article v-for="fact in project.facts" :key="fact.id"><small>{{memoryLabels[fact.kind||'fact']}} · {{project.chapters.find(c=>c.id===fact.chapter_id)?.title}}<b v-if="fact.stale"> · 需复查</b></small><p>{{fact.text}}</p><blockquote>{{fact.quote}}</blockquote></article><p v-if="!project.facts.length" class="writing-muted">尚无确认资料。完成一章后，可以逐项确认摘要、人物状态、事件和伏笔。</p></div></template>
        <template v-else-if="section==='references'"><header class="writing-section-header"><div><h2>阅读参考</h2><p>摘录与分析保持来源，独立于本作品正式设定。</p></div><button v-if="incoming.length" :disabled="busy" @click="dialog='reference'">导入待选参考</button></header><div class="writing-confirmed-list"><article v-for="reference in project.references" :key="reference.id"><div class="writing-subheading"><strong>{{reference.title}}</strong><button :disabled="busy" :aria-pressed="reference.enabled" @click="toggleReference(reference)">{{reference.enabled?'用于生成参考':'暂不用于生成'}}</button></div><small>{{reference.kind==='analysis'?'分析结果':reference.kind==='legacy'?'旧资料':'摘录'}} · {{reference.page?'来源位置 '+reference.page:'来源位置未指定'}}</small><blockquote>{{reference.quote}}</blockquote><p class="writing-preserve">{{reference.text}}</p></article><p v-if="!project.references.length" class="writing-muted">在阅读助手中选择摘录或分析结果，再带入创作。参考不会自动成为人物事实。</p></div></template>
        <template v-else-if="activeChapter"><header class="writing-editor-header"><div class="writing-title-row"><div><label class="writing-sr-only" for="writing-chapter-title">当前章节名称</label><input id="writing-chapter-title" v-model="draft.title" maxlength="200" :disabled="busy"/><small>{{chapterStatus(activeChapter)}} · 正文修订 {{activeChapter.revision}}</small></div><div class="writing-inline-actions"><button :disabled="busy" @click="showRevisions()"><History/>历史</button><button class="primary" :disabled="busy||!dirty||!draft.title.trim()" @click="saveChapter"><Save/>保存正文</button></div></div></header><div class="writing-manuscript"><textarea ref="bodyEditor" v-model="draft.body" aria-label="本章正文" :disabled="busy" maxlength="1000000" placeholder="从这里开始写作…" spellcheck="false"/></div></template>
        <div v-else class="writing-empty"><FileText/><h2>准备好第一章</h2><p>先规划人物行动与冲突，再逐章写作。</p><button :disabled="busy" @click="openCreation('chapter')"><Plus/>建立章节</button></div>
      </main>
      <aside class="writing-review" :class="{'is-open':panel==='assistant'}"><div class="writing-panel-title"><strong>{{preparationSection?'准备候选':'本章辅助'}}</strong><button class="writing-icon" aria-label="关闭本章辅助" @click="panel=null"><X/></button></div>
        <nav class="ink-reference-tabs" aria-label="写作资料">
          <button v-for="(title,id) in referenceTabs" :key="id" :aria-pressed="referenceTab===id" @click="openReference(id)">{{title}}</button>
        </nav>
        <div v-if="referenceTab==='outline'" class="ink-reference">
          <section v-if="activeChapter">
            <header><b>本章提纲</b><button @click="switchSection(section==='plan'?'chapters':'plan')">{{section==='plan'?'返回正文':'编辑'}}</button></header>
            <p v-if="currentPlan?.events">{{currentPlan.events}}</p>
            <p v-else class="writing-muted">还没写本章提纲。</p>
            <template v-for="(value,name) in {冲突:currentPlan?.conflict,行动:currentPlan?.actions,悬念:currentPlan?.hook}" :key="name">
              <p v-if="value"><b>{{name}}</b>　{{value}}</p>
            </template>
          </section>
          <section>
            <header><b>全书大纲</b><button @click="switchSection('outline')">编辑</button></header>
            <p>{{profileDraft.outline||profileDraft.goal||'还没填写全书大纲。'}}</p>
          </section>
          <section v-if="profileDraft.characters||profileDraft.character_cards.length">
            <header><b>相关人物</b><button @click="openReference('characters')">查看</button></header>
            <p v-if="profileDraft.characters">{{profileDraft.characters}}</p>
            <p v-for="person in profileDraft.character_cards.filter(c=>!currentPlan?.character_ids.length||currentPlan.character_ids.includes(c.id))" :key="person.id">{{person.name}}　{{person.role}}</p>
          </section>
        </div>
        <div v-else-if="referenceTab==='characters'" class="ink-reference">
          <section><header><b>人物设定</b><button @click="switchSection('characters')">编辑</button></header>
            <p v-if="profileDraft.characters">{{profileDraft.characters}}</p>
            <p v-else-if="!profileDraft.character_cards.length" class="writing-muted">还没有人物设定。</p>
          </section>
          <section v-for="person in profileDraft.character_cards" :key="person.id">
            <b>{{person.name||'未命名人物'}}</b><p>{{[person.aliases,person.role,person.goal,person.knowledge,person.secret].filter(Boolean).join('\n')}}</p>
          </section>
        </div>
        <div v-else-if="referenceTab==='history'" class="ink-reference">
          <section>
            <header><b>本章历史</b><small>{{revisions.length}} 个版本</small></header>
            <button class="version" v-for="v in revisions" :key="v.revision" @click="showRevisions(v.revision)">
              <b>修订 {{v.revision}}</b><small>{{v.body.slice(0,65)||'（空白正文）'}}</small>
            </button>
            <p v-if="!revisions.length" class="writing-muted">本章还没有存档。</p>
          </section>
        </div>
        <template v-else>
          <div class="writing-model"><span>{{status?.phase==='ready'?'模型已启用':status?.phase==='starting'?'模型启用中 · 可继续手工写作':status?.phase==='stopping'?'模型停用中':'可手工写作 · 模型未启用'}}</span><button v-if="status?.phase!=='ready'" :disabled="busy||status?.phase==='starting'||status?.phase==='stopping'" @click="connect">启用模型</button><button class="writing-icon" aria-label="刷新模型状态" @click="loadStatus"><RefreshCw/></button></div>
        <h3 v-if="preparationSection" class="writing-aside-heading">准备候选</h3><nav v-else class="writing-review-tabs" aria-label="本章辅助类型"><button :class="{active:reviewTab==='candidate'}" @click="reviewTab='candidate'">生成候选</button><button :class="{active:reviewTab==='review'}" @click="reviewTab='review'">一致性审阅</button><button :class="{active:reviewTab==='memory'}" @click="reviewTab='memory'">资料变化</button></nav>
        <div class="writing-review-body"><AppSelect v-if="tasksForView.length" v-model="selectedTaskId" :options="tasksForView.map(item=>({value:item.id,label:workbenchTime(item.created_at)+' · '+taskLabel(item)}))" label="历史候选"/><p v-if="staleTask" class="writing-stale">{{selectedTask?.writing_stale_reason||'候选实际使用的依据已变化，需重新核对。'}}旧输出仍保留。</p>
          <template v-if="selectedTask"><div class="writing-generated-meta"><strong>{{taskLabel(selectedTask)}}</strong><button v-if="questionPending(selectedTask)" class="writing-icon" aria-label="停止当前生成" @click="cancelTask(selectedTask)"><Square/></button></div><p v-if="selectedTask.stage_detail" class="writing-muted" role="status">{{selectedTask.stage_detail}}</p><small v-if="selectedTask.stage_total">处理进度 {{selectedTask.stage_completed||0}} / {{selectedTask.stage_total}}</small><small v-if="selectedTask.coverage?.length" class="writing-coverage">已记录 {{selectedTask.coverage.length}} 段实际覆盖；来源范围可展开核对。</small><details v-if="selectedTask.coverage?.length" class="writing-context"><summary>实际覆盖范围</summary><p v-for="(part,index) in selectedTask.coverage" :key="index">第 {{part.page}} 段，位置 {{part.offset||0}} 至 {{part.end_offset??'段末'}}</p></details><p v-if="selectedTask.error" class="writing-feedback is-error">{{selectedTask.error}}</p>
            <template v-if="preparationSection"><p v-if="selectedTask.preparation_candidate" class="writing-muted">方向、人物卡和章纲候选已准备。预览时可逐项编辑，采用后才进入作品资料。</p><button v-if="selectedTask.preparation_candidate" :disabled="busy||staleTask||dirty||profileDirty" @click="openCandidate('preparation')">预览并编辑准备候选</button><details v-if="taskText(selectedTask)" class="writing-context"><summary>{{selectedTask.preparation_candidate?'查看原始输出':'查看待处理输出'}}</summary><pre>{{taskText(selectedTask)}}</pre></details></template>
            <template v-else-if="reviewTab==='candidate'"><div class="writing-generated workbench-markdown" v-html="renderMaterialMarkdown(taskText(selectedTask))"/><p v-if="selectedTask.reviewed_revision" class="writing-muted">人工候选版本 {{selectedTask.reviewed_revision}}，原生成状态保留。</p><div v-if="!questionPending(selectedTask)&&taskText(selectedTask)" class="writing-candidate-actions"><button :disabled="busy||staleTask||dirty||profileDirty||!(selectedTask.status==='completed'||selectedTask.reviewed_revision)" @click="openCandidate('apply-draft')">对照正文并采用</button><button :disabled="busy" @click="openCandidate('candidate-edit')">{{selectedTask.status==='completed'?'编辑为新候选':'保留部分内容并编辑'}}</button><button v-if="selectedTask.reviewed_revision" :disabled="busy||taskRunning||staleTask||dirty||profileDirty" @click="generate('draft',undefined,selectedTask)">基于人工候选接写</button></div><details v-if="selectedTask.reviewed_versions?.length" class="writing-context"><summary>人工候选历史</summary><div v-for="version in selectedTask.reviewed_versions" :key="version.revision"><small>版本 {{version.revision}} · {{workbenchTime(version.saved_at)}}</small><pre>{{version.text}}</pre></div></details></template>
            <template v-else-if="reviewTab==='review'"><article v-for="finding in selectedTask.review_findings||[]" :key="finding.id" class="writing-fact-card"><small>{{reviewLabels[finding.category]}}</small><p>{{finding.issue}}</p><blockquote>{{finding.quote}}</blockquote><p class="writing-muted">依据：{{finding.evidence}}</p><p v-if="finding.suggestion">建议：{{finding.suggestion}}</p><button @click="locateQuote(finding.quote)">定位原文</button></article><p v-if="selectedTask.status==='completed'&&!selectedTask.review_findings?.length" class="writing-muted">本次未返回可定位问题，仍需人工通读；这不代表作品没有问题。</p><details v-if="selectedTask.termination_reason==='parse'" class="writing-context"><summary>结构异常的原始输出</summary><pre>{{taskText(selectedTask)}}</pre></details></template>
            <template v-else><article v-for="fact in factOptions" :key="fact.id" class="writing-fact-card" :class="{selected:selectedFactIds.includes(fact.id)}"><label class="writing-check"><input type="checkbox" :checked="selectedFactIds.includes(fact.id)" :disabled="staleTask||questionPending(selectedTask)" @change="toggleFact(fact.id)"/>{{memoryLabels[factEdits[fact.id]?.kind||fact.kind||'fact']}}候选</label><template v-if="selectedFactIds.includes(fact.id)&&factEdits[fact.id]"><div class="writing-fact-metadata"><label>资料类型<AppSelect :model-value="factEdits[fact.id].kind||'fact'" @update:model-value="factEdits[fact.id].kind=$event" :options="factKindOptions" label="资料类型" :disabled="busy||staleTask"/></label><label>关联人物<AppSelect :model-value="factEdits[fact.id].character_id||''" @update:model-value="factEdits[fact.id].character_id=$event" :options="factCharacterOptions" label="关联人物" :disabled="busy||staleTask"/></label></div><label>确认内容<textarea v-model="factEdits[fact.id].text" rows="3" maxlength="2000"/></label><label>正文逐字依据<textarea v-model="factEdits[fact.id].quote" rows="2" maxlength="2000"/></label></template><template v-else><p>{{fact.text}}</p><blockquote>{{fact.quote}}</blockquote></template><button @click="locateQuote(selectedFactIds.includes(fact.id)?factEdits[fact.id]?.quote||fact.quote:fact.quote)">定位依据</button></article><p v-if="!factOptions.length" class="writing-muted">暂无通过结构核对的资料候选。可纯人工审阅并确认本章。</p><details v-if="selectedTask.termination_reason==='parse'" class="writing-context"><summary>结构异常的原始输出</summary><pre>{{taskText(selectedTask)}}</pre></details></template>
            <button v-if="['failed','cancelled','interrupted'].includes(selectedTask.status)&&!selectedTask.reviewed_revision" :disabled="busy||taskRunning||staleTask||dirty||profileDirty" @click="generate(preparationSection?'preparation':reviewTab==='review'?'review':reviewTab==='memory'?'facts':'draft',selectedTask)">继续未完成任务</button>
          </template><div v-else class="writing-review-empty"><p>{{preparationSection?'先写出你的方向，再让模型给出结构化建议。':reviewTab==='review'?'可以主动检查因果、时间、动机、知情范围、设定和重复内容。':reviewTab==='memory'?'正文改好后，提取摘要与人物、事件、伏笔变化，再逐项确认。':'生成结果独立保存，采用前先与正文对照。'}}</p></div>
          <details v-if="reviewTab==='memory'&&confirmedHere.length" class="writing-context"><summary>本章已有确认资料</summary><p v-for="fact in confirmedHere" :key="fact.id">{{fact.stale?'需复查 · ':''}}{{fact.text}}</p></details>
        </div>
        <div class="writing-generation"><label>{{preparationSection?'准备要求':'本章要求'}}<textarea v-model="instruction" rows="2" maxlength="350" :disabled="busy" placeholder="补充这一步的目标与限制；各步骤由你主动发起。"/></label><template v-if="preparationSection"><button class="primary" :disabled="busy||taskRunning||profileDirty||dirty" @click="generate('preparation')"><Sparkles/>生成准备建议</button></template><template v-else-if="reviewTab==='candidate'"><div class="writing-inline-actions"><button :disabled="busy||taskRunning||!activeChapter||dirty||profileDirty" @click="generate('draft')">单章草稿</button><button :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="generate('rewrite')">润色建议</button></div></template><template v-else-if="reviewTab==='review'"><button :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="generate('review')">检查本章一致性</button><button class="primary" :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="openReview">完成人工审阅</button></template><template v-else><button :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="generate('facts')">提取资料变化</button><button class="primary" :disabled="busy||taskRunning||!activeChapter?.review||activeChapter.review.stale||dirty||profileDirty" @click="openConfirm"><ShieldCheck/>预览并确认本章</button><button v-if="!activeChapter?.review||activeChapter.review.stale" :disabled="busy||!draft.body.trim()||dirty||profileDirty" @click="openReview">先完成人工审阅</button></template><small>生成完成、人工审阅与本章确认分别记录。</small></div>
      </template>
      </aside>
    </div>
    <p v-if="recoveryStatus" class="writing-feedback" role="status">{{recoveryStatus}}</p>
  </template>
  <Teleport to="body"><div v-if="dialog" class="writing-studio writing-dialog-backdrop" @click.self="closeDialog"><section ref="dialogElement" class="writing-dialog" :class="{'is-create':dialog==='project'||dialog==='chapter','is-wide':['preparation','apply-draft','recovery'].includes(dialog)}" role="dialog" aria-modal="true" :aria-label="dialog==='project'?'新建作品':dialog==='chapter'?'新建章节':dialog==='confirm'?'确认本章与资料变化':dialog==='recovery'?'恢复编辑预览':dialog==='manual-review'?'人工审阅确认':'写作操作预览'" tabindex="-1" @keydown="modalKeyboard">
    <header><h2>{{dialog==='project'?'新建作品':dialog==='chapter'?'新建章节':dialog==='apply-draft'?'对照正文与候选':dialog==='preparation'?'准备候选预览':dialog==='candidate-edit'?'编辑独立候选':dialog==='history'?'历史正文':dialog==='manual-review'?'完成人工审阅':dialog==='confirm'?'确认本章与资料变化':dialog==='recovery'?'恢复编辑预览':dialog==='export'?'导出已保存正文':dialog==='reference'?'选择阅读参考':'确认在线生成'}}</h2><button class="writing-icon" aria-label="关闭对话框" :disabled="busy" @click="closeDialog"><X/></button></header>
    <template v-if="dialog==='project'||dialog==='chapter'"><p class="creation-description">{{dialog==='project'?'先确定故事方向，准备好后再逐章写作。':'章节以现有笔记保存，正文可完全手写。'}}</p><label>{{dialog==='project'?'作品名称':'章节名称'}} <span aria-hidden="true">*</span><input ref="firstInput" v-model="dialogTitle" :disabled="busy" maxlength="200" required/></label><label v-if="dialog==='project'">一句话方向（可选）<input v-model="dialogGoal" :disabled="busy" maxlength="2000"/></label></template>
    <template v-else-if="dialog==='apply-draft'"><p>采用后保存为正文的新修订。当前正文仍保留在历史中，事实不会自动写入。</p><div class="writing-compare"><div><h3>当前已保存正文</h3><pre>{{activeChapter?.body||'当前正文为空'}}</pre></div><div><h3>待采用候选{{dialogTask?.reviewed_revision?' · 人工版本 '+dialogTask.reviewed_revision:''}}</h3><pre>{{taskText(dialogTask)}}</pre></div></div></template>
    <template v-else-if="dialog==='preparation'"><p>逐项修改后确认采用。这里保存的章纲仍是计划，不是已发生事件。已有正文不会被替换。</p><WritingPreparationEditor v-model="candidateDraft" :chapters="project?.chapters||[]" allow-new-plans :disabled="busy"/></template>
    <template v-else-if="dialog==='candidate-edit'"><p>保存为独立人工候选版本；原任务内容与“{{dialogTask?taskLabel(dialogTask):''}}”状态保留。后续接写会发起新任务。</p><label>候选正文<textarea v-model="candidateText" rows="16" maxlength="100000" :disabled="busy"/></label></template>
    <template v-else-if="dialog==='history'"><p>放入编辑器后仍需主动保存，历史记录保持只读。</p><AppSelect v-if="revisions.length" v-model="historyRevision" :options="revisions.map(r=>({value:r.revision,label:'正文修订 '+r.revision}))" label="历史修订"/><pre class="writing-history-preview">{{historyBody||'尚无替换前的历史正文。'}}</pre></template>
    <template v-else-if="dialog==='manual-review'"><p>核对当前正文修订 {{dialogContext?.chapter_revision}} 的因果、时间、人物动机、知情范围、设定冲突和重复内容。可以不调用模型。</p><label v-if="dialogTask" class="writing-check"><input v-model="useReviewReport" type="checkbox" :disabled="busy"/>关联这份已完成的审阅报告；取消后仅记录人工审阅。</label><p v-if="useReviewReport&&dialogTask?.writing_stale" class="writing-stale">下列建议来自旧正文。请按当前正文重新核对；旧任务仍保留“需复查”状态。</p><article v-for="finding in useReviewReport?(dialogTask?.review_findings||[]):[]" :key="finding.id" class="writing-fact-card"><small>{{reviewLabels[finding.category]}}</small><p>{{finding.issue}}</p><blockquote>{{finding.quote}}</blockquote><p>依据：{{finding.evidence}}</p><div class="writing-decision-options"><button v-for="option in [{value:'modified',label:'已修改'},{value:'ignored',label:'忽略'},{value:'question',label:'保留疑问'}]" :key="option.value" :aria-pressed="decisions[finding.id]?.resolution===option.value" :disabled="busy" @click="setDecision(finding.id,option.value as ReviewDecision['resolution'])">{{option.label}}</button></div><label v-if="decisions[finding.id]">处理说明（可选）<input v-model="decisions[finding.id].note" maxlength="2000"/></label></article><label class="writing-check"><input v-model="reviewAcknowledged" type="checkbox" :disabled="busy"/>我已通读当前保存版本，核对设定与前情，并记录仍保留的疑问。</label></template>
    <template v-else-if="dialog==='confirm'"><p>将当前正文修订 {{dialogContext?.chapter_revision}}、已核对依据和以下 {{selectedFactIds.length}} 项资料一起保存确认。</p><p v-if="!selectedFactIds.length" class="writing-muted">本次只确认正文，不新增资料。纯手工写作同样可以完成本章。</p><article v-for="id in selectedFactIds" :key="id" class="writing-fact-card"><small>{{memoryLabels[factEdits[id]?.kind||'fact']}}{{factCharacterName(factEdits[id]?.character_id)?' · '+factCharacterName(factEdits[id]?.character_id):''}}</small><p>{{factEdits[id]?.text}}</p><blockquote>{{factEdits[id]?.quote}}</blockquote></article><details class="writing-context"><summary>核对本次正文使用的设定与前情</summary><pre>{{dialogContext?.context}}</pre></details><p v-for="warning in dialogContext?.warnings||[]" :key="warning" class="writing-stale">{{warning}}</p><label class="writing-check"><input v-model="confirmAcknowledged" type="checkbox" :disabled="busy"/>已核对正文与所选资料；没有把计划、猜测或未发生情节写成事实。</label></template>
    <template v-else-if="dialog==='recovery'"><p>恢复副本基于修订 {{recoveryRecord?.base_revision}}，保存于 {{workbenchTime(recoveryRecord?.saved_at||'')}}。{{recoveryRecord?.conflicts?'正式内容或数据代次已有变化，请逐项对照。':''}}</p><p>恢复仅放入编辑器，不自动覆盖正文，不重放生成或确认请求。</p><div class="writing-compare"><div><h3>当前已保存内容</h3><pre>{{recoverySavedText}}</pre></div><div><h3>可恢复编辑</h3><pre>{{recoveryDraftText}}</pre></div></div></template>
    <template v-else-if="dialog==='export'"><div class="writing-export-options"><label>导出范围<AppSelect v-model="exportScope" :disabled="busy" :options="[{value:'chapter',label:'当前章节',disabled:!activeChapter},{value:'book',label:'整部作品'}]" label="导出范围" @change="changeExport"/></label><label>文件格式<AppSelect v-model="exportFormat" :disabled="busy" :options="[{value:'md',label:'Markdown 文档'},{value:'txt',label:'纯文本 TXT'}]" label="文件格式" @change="changeExport"/></label></div><p v-if="dirty||profileDirty" class="writing-stale">当前有未保存编辑。此预览和导出使用已保存内容。</p><p v-if="exportPreview?.unconfirmed.length" class="writing-stale">以下章节尚未确认或需复查：{{exportPreview.unconfirmed.join('、')}}</p><pre class="writing-history-preview">{{exportPreview?.content}}</pre></template>
    <template v-else-if="dialog==='reference'"><p>写入《{{project?.title}}》的独立阅读参考。你可选择使用摘录或分析，不会自动改变正式设定。</p><article v-for="reference in incoming" :key="reference.id" class="writing-fact-card"><label class="writing-check"><input v-model="incomingChoices" type="checkbox" :value="reference.id" :disabled="busy"/>{{reference.title}} · {{reference.kind==='analysis'?'分析结果':'摘录'}}</label><small>来源位置 {{reference.page||'未指定'}}</small><blockquote>{{reference.quote}}</blockquote><pre class="writing-preserve">{{reference.text}}</pre></article></template>
    <template v-else><p>将向已配置在线服务发送本作品设定、相关人物、必要前情与本章正文。较长内容会分段处理，可能产生多次调用和费用。</p><p>本次操作：{{queued?labels[queued.kind]:''}}</p></template>
    <p v-if="error" class="writing-feedback is-error" role="alert">{{error}}</p>
    <footer><button :disabled="busy" @click="closeDialog">{{dialog==='recovery'?'暂不恢复':'取消'}}</button><button v-if="dialog==='recovery'" :disabled="busy" @click="keepSaved">保留当前编辑，不再提示</button><button v-if="dialog==='project'||dialog==='chapter'" class="primary" :disabled="busy||!dialogTitle.trim()" @click="dialog==='project'?createProject():createChapter()">{{dialog==='project'?'创建作品':'创建章节'}}</button><button v-else-if="dialog==='apply-draft'" class="primary" :disabled="busy" @click="applyDraft">确认采用</button><button v-else-if="dialog==='preparation'" class="primary" :disabled="busy" @click="applyPreparation">确认采用准备资料</button><button v-else-if="dialog==='candidate-edit'" class="primary" :disabled="busy||!candidateText.trim()" @click="saveCandidate">保存人工候选</button><button v-else-if="dialog==='history'" class="primary" :disabled="busy||!revisions.length||dirty||profileDirty" @click="useHistory">放入编辑器</button><button v-else-if="dialog==='manual-review'" class="primary" :disabled="busy||!reviewAcknowledged" @click="markReviewed">记录人工审阅</button><button v-else-if="dialog==='confirm'" class="primary" :disabled="busy||!confirmAcknowledged" @click="confirmChapter">确认本章</button><button v-else-if="dialog==='recovery'" class="primary" :disabled="busy||dirty||profileDirty" @click="restoreRecovery">放入编辑器核对</button><button v-else-if="dialog==='export'" class="primary" :disabled="busy||!exportPreview" @click="downloadExport">保存导出文件</button><button v-else-if="dialog==='reference'" class="primary" :disabled="busy||!incomingChoices.length" @click="addReferences">保存所选参考</button><button v-else class="primary" :disabled="busy" @click="consent">确认发送</button></footer>
  </section></div></Teleport>
</section>
</template>
