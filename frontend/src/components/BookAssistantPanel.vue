<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue'
import {MessageCircle,RefreshCw,Send,Square,X,BookOpen,List,Users,ShieldCheck,PenLine,ClipboardList,ChevronDown,Lock,Settings2} from 'lucide-vue-next'
import AppSelect from './AppSelect.vue'
import type {BookDetail,BookSelection} from '../book_types'
import type {WritingReference} from '../writing'
import {pdfText} from '../pdf_reader'
import {renderMaterialMarkdown} from '../materials'
import {api,ApiError} from '../api'
import BookNoteEditor from './BookNoteEditor.vue'
import {verifyBookSource,verifyMaterialSource} from '../source_integrity'
import {workbenchApi,workbenchError,requestId,questionPending,useQuestionPolling,questionStatusLabel,type ReadingQuestion,type AssistantStatus,type AssistantMode,type AssistantTask,type KnowledgeBase} from '../workbench'

const props=defineProps<{generation:string;bankId:string;book:BookDetail;chapter:number;page:number;positionOffset?:number;selection:BookSelection|null;clearSelection:()=>void;jump:(page:number,offset?:number)=>Promise<void>;close:()=>void;initialIntent?:'question'|'outline'|'draft'}>()
const emit=defineEmits<{noteSaved:[];importBatch:[id:string];writing:[references:WritingReference[]];profileChanged:[profile:BookDetail];modelSettings:[];'open-material-source':[id:string,page:number|null,quote:string,offset:number|null];'open-book':[id:string,page:number|null,offset:number|null]}>()
type Scope='selection'|'chapter'|'document'|'progress'|'knowledge'
type Task=AssistantTask
const profile=()=>props.book as BookDetail&{assistant_mode?:AssistantMode|null;assistant_preferences?:string}
const chosenMode=ref<AssistantMode|null>('fiction')
const hasPurpose=computed(()=>chosenMode.value!==null)
const mode=ref<AssistantMode>('fiction')
const preferences=ref(profile().assistant_preferences||''),preferencesOpen=ref(false)
const savedPreferences=ref(preferences.value)
const preferencesChanged=computed(()=>preferences.value!==savedPreferences.value)
const scope=ref<Scope>(mode.value==='fiction'&&props.book.format!=='pdf'?'progress':'chapter')
const knowledgeBases=ref<KnowledgeBase[]>([]),knowledgeBaseId=ref(''),knowledgeError=ref(''),knowledgeLoading=ref(false)
const knowledgeOptions=computed(()=>knowledgeBases.value.map(item=>({value:item.id,label:item.title,description:item.status==='ready'?item.document_count+' 份资料':item.reason,disabled:item.status!=='ready'})))
const input=ref(''),status=ref<AssistantStatus>(),parent=ref<ReadingQuestion|null>(null)
const questionLength=computed(()=>Array.from(input.value.trim()).length)
const questionOver=computed(()=>Math.max(0,questionLength.value-400))
const composing=ref(false)
const conversation=ref<HTMLElement>()
function nearConversationEnd(){const host=conversation.value;return !host||host.scrollHeight-host.scrollTop-host.clientHeight<72}
async function showLatest(follow:boolean){await nextTick();if(follow&&!disposed&&conversation.value&&visibleQuestions.value.length)conversation.value.scrollTop=conversation.value.scrollHeight}
const config=ref<{provider:'local'|'external';base_url:string;model:string;has_key:boolean}>()
const busy=ref(false),error=ref(''),notice=ref(''),confirmation=ref(false)
const quizOpen=ref(props.initialIntent==='draft'&&chosenMode.value==='study'),quizType=ref('short_answer'),quizCount=ref(5),queued=ref<Task>('question'),queuedResume=ref<ReadingQuestion|null>(null)
const discardPending=ref(false)
const quizTypes=[{value:'short_answer',label:'简答'},{value:'single_choice',label:'单选'},{value:'multiple_choice',label:'多选'},{value:'true_false',label:'判断'}]
const quizCounts=[{value:5,label:'5 道'},{value:10,label:'10 道'}]
const noteDraft=ref<ReadingQuestion>()
const reportDraft=ref<{questionId:string;body:string;updatedAt:string}|null>(null)
const reportDialog=ref<HTMLElement>(),onlineDialog=ref<HTMLElement>(),confirmDialog=ref<HTMLElement>()
const activeModal=computed(()=>discardPending.value?'confirm':confirmation.value?'online':reportDraft.value?'report':null)
let modalReturnFocus:HTMLElement|null=null,nestedReturnFocus:HTMLElement|null=null
const pendingRequest=ref<{signature:string;id:string}|null>(null)
const title=computed(()=>!hasPurpose.value?'阅读助手':mode.value==='fiction'?'小说助手':'阅读助手')
const selectionLength=computed(()=>Array.from(props.selection?.quote.replace(/\s/g,'')||'').length)
const shortSelection=computed(()=>scope.value==='selection'&&selectionLength.value<12)
const showFullQuote=ref(false)
const hasMoreText=computed(()=>Array.from(props.selection?.quote||'').length>96)
const selectionPreview=computed(()=>{
  const text=props.selection?.quote||''
  if(showFullQuote.value||!hasMoreText.value)return text
  return Array.from(text).slice(0,96).join('')+'…'
})
const unsent='还有未发送的问题，请先发送或清空。'
watch(input,()=>{if(error.value===unsent)error.value=''})
const modelSource=computed(()=>config.value?.provider==='external'?'在线模型':config.value?.provider==='local'?'本机模型':status.value?.model.location==='external'?'在线模型':'本机模型')
const serviceOrigin=computed(()=>{
  try{return new URL(config.value?.base_url||'').origin}catch{return '已配置的在线服务'}
})
const modelName=computed(()=>status.value?.model.name||config.value?.model||'尚未配置模型')
const modelPhaseLabel=computed(()=>({offline:'未启用',starting:'启用中',ready:'已启用',error:'暂不可用',stopping:'停用中'}[status.value?.phase||'offline']))
const modelTransitioning=computed(()=>status.value?.phase==='starting'||status.value?.phase==='stopping')
const selectedPage=computed(()=>props.book.format==='pdf'?props.page:props.chapter+1)
function openWriting(item?:ReadingQuestion){
  const references:WritingReference[]=[]
  if(props.selection?.quote)references.push({id:requestId(),kind:'excerpt',title:props.book.title,book_id:props.book.id,version:props.book.sha256,page:props.selection.chapter+1,
    offset:props.selection.offset,end_offset:props.selection.offset+(props.book.format==='pdf'?pdfText(props.selection.quote):props.selection.quote).length,
    quote:props.selection.quote,question_id:'',text:'',enabled:true,created_at:''})
  if(item&&item.status==='completed'&&(item.reviewed_text||item.text))references.push({id:requestId(),kind:'analysis',title:(props.book.title+' · '+item.question).slice(0,200),book_id:props.book.id,version:item.version,page:item.page,quote:'',question_id:item.id,text:item.reviewed_text||item.text,enabled:true,created_at:''})
  emit('writing',references)
}
const chapterName=(page:number|null)=>page===null?'资料片段':props.book.format==='pdf'?'第 '+page+' 页':props.book.chapters.find(item=>item.index===page-1)?.title||'章节位置 '+page
const scopeName=computed(()=>scope.value==='knowledge'?'跨资料检索':scope.value==='selection'?'所选文字':scope.value==='chapter'?(props.book.format==='pdf'?'当前页':'当前章节'):scope.value==='progress'?'截至当前阅读位置':'全书')
const currentChapterName=computed(()=>chapterName(selectedPage.value))
const pending=computed(()=>questions.value.some(questionPending))
const visibleQuestions=computed(()=>!hasPurpose.value?questions.value:questions.value.filter(item=>(item.assistant_mode||'study')===mode.value))
const otherCount=computed(()=>questions.value.length-visibleQuestions.value.length)
const scopeOptions=computed(()=>[
  {value:'selection' as Scope,label:'选文',disabled:!props.selection},
  ...(mode.value==='fiction'&&props.book.format!=='pdf'?[{value:'progress' as Scope,label:'截至当前位置',disabled:false}]:[]),
  {value:'chapter' as Scope,label:props.book.format==='pdf'?'当前页':'当前章节',disabled:false},
  {value:'document' as Scope,label:'全书',disabled:false},
])
const tasks=computed(()=>[
  {kind:'plot' as Task,label:'剧情回顾',icon:List,prompt:''},
  {kind:'characters' as Task,label:'人物关系',icon:Users,prompt:''},
  {kind:'preferences' as Task,label:'个人偏好排雷',icon:ShieldCheck,prompt:''},
])
let disposed=false,statusTimer:ReturnType<typeof setTimeout>|undefined,sequence=0
let knowledgeSequence=0
async function loadKnowledgeBases(){
  const current=++knowledgeSequence;knowledgeLoading.value=true;knowledgeError.value=''
  try{const values=await workbenchApi<KnowledgeBase[]>('/knowledge-bases');if(disposed||current!==knowledgeSequence)return;knowledgeBases.value=values;if(!values.some(x=>x.id===knowledgeBaseId.value&&x.status==='ready'))knowledgeBaseId.value=values.find(x=>x.status==='ready')?.id||''}
  catch(e){if(!disposed&&current===knowledgeSequence){knowledgeBases.value=[];knowledgeBaseId.value='';knowledgeError.value=workbenchError(e)}}finally{if(!disposed&&current===knowledgeSequence)knowledgeLoading.value=false}
}
const pendingKey=()=> 'inkdesk.book-assistant.pending.'+props.generation+'.'+props.book.id
const path=()=>'/books/'+encodeURIComponent(props.book.id)+'/questions'
const {items:questions,refresh,warning:questionWarning,reading:readingTasks,reset:resetTasks,submitted}=useQuestionPolling(
  ()=>[path()],()=>{void showLatest(!props.selection&&(!questions.value.length||nearConversationEnd()))})
async function signatureOf(value:unknown){
  const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(value)))
  return Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,'0')).join('')
}
function forgetPending(){pendingRequest.value=null;try{localStorage.removeItem(pendingKey())}catch{}}
function recoverPending(){try{const raw=localStorage.getItem(pendingKey());pendingRequest.value=raw?JSON.parse(raw):null}catch{pendingRequest.value=null}}
async function abandonPending(){await refresh();discardPending.value=true}
function confirmDiscard(){if(busy.value)return;forgetPending();error.value='';discardPending.value=false}
async function refreshStatus(){
  clearTimeout(statusTimer)
  try{const [state,setting]=await Promise.all([workbenchApi<AssistantStatus>('/assistant/status'),workbenchApi<typeof config.value>('/assistant/config')]);if(!disposed){status.value=state;config.value=setting}}
  catch(e){if(!disposed)error.value=workbenchError(e)}
  if(!disposed&&['starting','stopping'].includes(status.value?.phase||''))statusTimer=setTimeout(refreshStatus,1500)
}
async function connect(){if(busy.value||modelTransitioning.value)return;busy.value=true;error.value='';try{status.value=await workbenchApi<AssistantStatus>('/assistant/connect',{generation:props.generation});await refreshStatus()}catch(e){error.value=workbenchError(e)}finally{busy.value=false}}
async function saveProfile(nextMode=mode.value){
  if(busy.value||pending.value||pendingRequest.value){error.value='请先完成当前任务或核对未确认的请求。';return}
  if(nextMode!==mode.value&&(input.value.trim()||noteDraft.value||reportDraft.value)){error.value='还有未发送或未保存的内容，请处理后再切换助手用途。';return}
  busy.value=true;error.value=''
  try{
    const saved=await api<BookDetail>('/books/'+encodeURIComponent(props.book.id)+'/update',{generation:props.generation,title:props.book.title,author:props.book.author,category_id:props.book.category_id,status:props.book.status,assistant_mode:nextMode,assistant_preferences:preferences.value})
    emit('profileChanged',saved)
    mode.value=nextMode;parent.value=null;quizOpen.value=false
    chosenMode.value=nextMode
    preferences.value=savedPreferences.value=saved.assistant_preferences??preferences.value.trim()
    scope.value=nextMode==='fiction'&&props.book.format!=='pdf'?'progress':'chapter'
    preferencesOpen.value=false;notice.value='已保存本书的助手用途和阅读偏好。'
  }catch(e){error.value=workbenchError(e)}finally{busy.value=false}
}
async function consent(){
  if(!status.value||busy.value||!confirmation.value)return
  busy.value=true;error.value=''
  try{status.value=await workbenchApi<AssistantStatus>('/assistant/consent',{generation:props.generation,consent_key:status.value.consent_key});confirmation.value=false}
  catch(e){error.value=workbenchError(e)}finally{busy.value=false}
  if(!status.value?.consent_required&&!confirmation.value)await submit(queued.value,queuedResume.value)
}
function taskText(task:Task){
  if(task==='summary')return '请分析并总结所选内容，区分原文结论、必要前提与需要进一步核对的问题。'
  if(task==='outline')return '请整理学习目标、关键概念、理解顺序和自测问题。'
  if(task==='plot')return '请整理分析范围内的剧情经过、主要冲突、人物目标与尚未解决的伏笔。'
  if(task==='characters')return '请整理人物、别名与关系。分别列出主要女角色、原文明示感情关系及待核候选，附依据；数量只限实际分析范围，不根据名字猜测。'
  if(task==='preferences')return '请依据我的个人偏好逐项核对可能介意的情节，分开写原文事实、个人规则、程度和证据不足之处。未分析范围不下结论。'
  if(task==='rewrite')return input.value.trim()||'请在保留所选内容主要事实的前提下提出改写草稿，并明确标为创作建议。'
  if(task==='quiz')return '生成复习题'
  return input.value.trim()
}
async function taskAction(task:Task,prompt=''){
  if(!hasPurpose.value){error.value='请重新打开这本书。';return}
  if(shortSelection.value){error.value='选文过短，请选择一段完整内容，或改用当前章节后再生成。';return}
  if(task==='preferences'&&!preferences.value.trim()){preferencesOpen.value=true;return}
  if(prompt)input.value=prompt
  await submit(task)
}
async function submit(task:Task='question',resume:ReadingQuestion|null=null){
  if(busy.value||pending.value||composing.value)return
  if(!resume&&(task==='question'||task==='rewrite')&&questionOver.value)return
  if(!hasPurpose.value){error.value='请重新打开这本书。';return}
  if(!resume&&scope.value==='selection'&&!props.selection){error.value='请先在正文中选中文字。';return}
  if(!resume&&shortSelection.value){error.value='选文过短，请选择一段完整内容，或改用当前章节后再生成。';return}
  if(!status.value||status.value.phase!=='ready'){error.value='请先启用'+title.value+'。';return}
  if(resume&&resume.version!==props.book.sha256){error.value='原书版本已变化，旧任务不能直接续做。';return}
  const targetScope=resume?.scope||scope.value
  if(targetScope==='knowledge'&&(task!=='question'||mode.value!=='study')){error.value='跨资料检索仅用于学习问答，请切回当前章节后生成提纲或自测。';return}
  if(targetScope==='knowledge'&&!resume&&(knowledgeLoading.value||knowledgeError.value||!knowledgeBaseId.value)){error.value='请先选择可用知识库。';return}
  if(!resume&&preferencesChanged.value){preferencesOpen.value=true;error.value='请先保存或取消阅读偏好，未保存的部分不会发送。';return}
  const draft=input.value
  const text=resume?.question||taskText(task)
  if(!text){error.value='请输入问题。';return}
  if(task==='quiz'){error.value='不支持此任务。';return}
  if(status.value.consent_required){queued.value=task;queuedResume.value=resume;error.value='';confirmation.value=true;return}
  busy.value=true;error.value='';notice.value=''
  try{
    const requestedScope=resume?.scope||scope.value
    const page=resume?resume.page:scope.value==='selection'?props.selection!.chapter+1:selectedPage.value
    const payload={
      generation:props.generation,version:props.book.sha256,question:text,scope:requestedScope,
      assistant_mode:resume?.assistant_mode||mode.value,preferences:resume?.preferences??preferences.value,
      ...(!['document','knowledge'].includes(requestedScope)?{page}:{}),
      ...(requestedScope==='knowledge'?{knowledge_base_id:resume?.knowledge_base_id||knowledgeBaseId.value}:{}),
      ...(requestedScope==='selection'?{selection:resume?.selection||props.selection!.quote,...(props.book.format!=='pdf'?{offset:resume?.offset??props.selection!.offset}:{})}:{}),
      ...(requestedScope==='progress'?{offset:resume?.offset??Math.max(0,props.positionOffset??0)}:{}),
      ...(resume?{resume_question_id:resume.id,...(resume.parent_question_id?{parent_question_id:resume.parent_question_id}:{})}:{}),
      ...(!resume&&task==='question'&&parent.value&&parent.value.scope===scope.value&&parent.value.page===(['document','knowledge'].includes(scope.value)?null:page)&&(scope.value!=='knowledge'||parent.value.knowledge_base_id===knowledgeBaseId.value)&&(scope.value!=='selection'||parent.value.selection===props.selection?.quote)?{parent_question_id:parent.value.id}:{}),task_kind:task}
    const endpoint=path()
    const body=payload
    const signature=await signatureOf([endpoint,body])
    if(pendingRequest.value&&pendingRequest.value.signature!==signature){error.value='上次发送结果尚未确认，请先核对历史后再决定是否放弃该请求。';return}
    if(!pendingRequest.value){pendingRequest.value={signature,id:requestId()};try{localStorage.setItem(pendingKey(),JSON.stringify(pendingRequest.value))}catch{pendingRequest.value=null;throw new Error('无法保存请求标识，请检查本机存储后再试。')}}
    const result=await workbenchApi<ReadingQuestion>(endpoint,{...body,request_id:pendingRequest.value.id})
    submitted(result);void showLatest(true);forgetPending()
    if(!resume&&(task==='question'||task==='rewrite')&&input.value===draft)input.value=''
    notice.value='请求已提交，可在问答记录中查看进度。'
    parent.value=null;quizOpen.value=false;queuedResume.value=null
  }catch(e){if(!(e instanceof ApiError)||e.responseComplete)forgetPending();error.value=workbenchError(e)+(pendingRequest.value?' 上次请求结果未确认，请使用原内容重试。':'')}finally{busy.value=false}
}
async function cancel(item:ReadingQuestion){try{await workbenchApi('/questions/'+encodeURIComponent(item.id)+'/cancel',{generation:props.generation});await refresh()}catch(e){error.value=workbenchError(e)}}
async function jumpSource(source:ReadingQuestion['sources'][number]){
  if(!source.page)return
  try{const native=source.kind==='knowledge'&&source.knowledge_base_id==='inkdesk:learning:v1';if(source.kind==='knowledge'&&!native)throw new Error('旧知识库仅保留引用快照，没有可确认的本地位置。')
    if(native&&source.material_id){await verifyMaterialSource(source.material_id,source.version);await flush();emit('open-material-source',source.material_id,source.page,source.quote,source.offset??null);return}
    const id=source.book_id||props.book.id;await verifyBookSource(id,source.version)
    if(id===props.book.id)await props.jump(source.page,source.offset??undefined);else{await flush();emit('open-book',id,source.page,source.offset??null)}
  }catch(e){error.value=workbenchError(e)}
}
function sourceGroups(item:ReadingQuestion){
  const groups=new Map<string,{key:string;label:string;items:ReadingQuestion['sources']}>()
  for(const source of item.sources){const key=(source.book_id||source.material_id)+':'+source.version+':'+source.page;const value=groups.get(key)||{key,label:source.kind==='knowledge'?source.title+' · 位置 '+(source.page||'未记录'):chapterName(source.page),items:[]};value.items.push(source);groups.set(key,value)}
  return [...groups.values()]
}
function coverageLabel(item:ReadingQuestion){
  const pages=[...new Set((item.coverage||[]).map(value=>value.page))]
  return pages.length?'实际依据：'+pages.length+' '+(props.book.format==='pdf'?'页':'章')+'，可展开出处核对':'分析范围以本次原文引用为准'
}
function answerText(item:ReadingQuestion){return item.reviewed_text||item.text}
async function continueQuestion(item:ReadingQuestion){
  if(item.scope==='knowledge'){const current=sequence,previousScope=scope.value;await loadKnowledgeBases();if(disposed||current!==sequence||previousScope!==scope.value)return;if(!knowledgeBases.value.some(x=>x.id===item.knowledge_base_id&&x.status==='ready')){error.value='原知识库当前不可用，请开始新话题。';return}knowledgeBaseId.value=item.knowledge_base_id}
  if(item.scope==='selection'&&(!props.selection||props.selection.quote!==item.selection)){error.value='请先重新选择这条问答使用的原文。';return}
  if(item.scope==='chapter'&&item.page!==selectedPage.value){error.value='请先回到这条问答所在的章节。';return}
  if(item.scope==='progress'&&(item.page!==selectedPage.value||item.offset!==(props.positionOffset??0))){error.value='请先回到这条问答所用的阅读位置，或在当前范围开始新话题。';return}
  scope.value=item.scope;parent.value=item;error.value=''
}
function editReport(item:ReadingQuestion){reportDraft.value={questionId:item.id,body:answerText(item),updatedAt:item.updated_at}}
async function saveReport(){
  const draft=reportDraft.value;if(!draft||busy.value)return;busy.value=true;error.value=''
  try{await workbenchApi('/questions/'+encodeURIComponent(draft.questionId)+'/review',{generation:props.generation,text:draft.body,expected_updated_at:draft.updatedAt});reportDraft.value=null;notice.value='已保存校对，原始生成记录仍保留。';await refresh()}
  catch(e){error.value=workbenchError(e)}finally{busy.value=false}
}
function noteSaved(){
  noteDraft.value=undefined
  notice.value='已保存为笔记。'
  emit('noteSaved')
}
function closeModal(){
  if(busy.value)return
  if(discardPending.value)discardPending.value=false
  else if(confirmation.value){confirmation.value=false;queuedResume.value=null}
  else if(reportDraft.value)reportDraft.value=null
}
function modalElement(){return activeModal.value==='confirm'?confirmDialog.value:activeModal.value==='online'?onlineDialog.value:reportDialog.value}
function modalKeyboard(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229){event.stopPropagation();return}
  const dialog=modalElement();if(!dialog||dialog.querySelector(':popover-open'))return
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeModal();return}
  if(event.key!=='Tab')return
  const controls=Array.from(dialog.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled),[tabindex="0"]')).filter(el=>el.getClientRects().length&&el.getAttribute('tabindex')!=='-1')
  if(!controls.length){event.preventDefault();dialog.focus();return}
  const index=controls.indexOf(document.activeElement as HTMLElement)
  if(event.shiftKey&&index<=0){event.preventDefault();controls.at(-1)?.focus()}else if(!event.shiftKey&&(index<0||index===controls.length-1)){event.preventDefault();controls[0]?.focus()}
}
async function flush(){
  if(noteDraft.value||reportDraft.value)throw new Error('还有未保存的整理内容，请先保存或关闭编辑。')
  if(busy.value||confirmation.value||discardPending.value)throw new Error('请先完成当前助手操作。')
  if(preferencesChanged.value){preferencesOpen.value=true;throw new Error('阅读偏好尚未保存，请先保存或取消修改。')}
  if(input.value.trim())throw new Error(unsent)
}
async function closePanel(){try{await flush();props.close()}catch(e){error.value=workbenchError(e)}}
watch(activeModal,async(value,previous)=>{
  if(value&&!previous)modalReturnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null
  if(value==='confirm'&&previous)nestedReturnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null
  await nextTick();if(disposed||value!==activeModal.value)return
  if(value){
    if(previous==='confirm'&&nestedReturnFocus?.isConnected){nestedReturnFocus.focus({preventScroll:true});nestedReturnFocus=null}
    else modalElement()?.focus({preventScroll:true})
  }else{if(modalReturnFocus?.isConnected)modalReturnFocus.focus({preventScroll:true});modalReturnFocus=null;nestedReturnFocus=null}
})
watch(()=>[props.book.id,props.generation],()=>{++sequence;resetTasks();parent.value=null;chosenMode.value='fiction';mode.value=chosenMode.value||'study';preferences.value=profile().assistant_preferences||'';savedPreferences.value=preferences.value;scope.value=mode.value==='fiction'&&props.book.format!=='pdf'?'progress':'chapter';recoverPending();void refresh()})
watch(()=>props.book.assistant_mode,value=>{chosenMode.value='fiction';mode.value='fiction'})
watch(()=>props.selection,value=>{
  showFullQuote.value=false
  if(!value)return
  scope.value='selection'
  if(conversation.value)conversation.value.scrollTop=0
  if(parent.value&&(parent.value.scope!=='selection'||parent.value.selection!==value.quote))parent.value=null
})
watch(scope,value=>{if(value==='knowledge')void loadKnowledgeBases()})
watch(knowledgeBaseId,()=>{parent.value=null})
watch(()=>[props.chapter,props.page],()=>{if(parent.value?.scope==='chapter'&&parent.value.page!==selectedPage.value)parent.value=null})
watch(()=>props.positionOffset,()=>{if(parent.value?.scope==='progress'&&parent.value.offset!==(props.positionOffset??0))parent.value=null})
onMounted(()=>{recoverPending();if(pendingRequest.value)error.value='上次发送结果尚未确认，请核对问答记录，或使用原内容重试。';if(props.selection)scope.value='selection';void refreshStatus();void refresh()})
onUnmounted(()=>{disposed=true;++sequence;clearTimeout(statusTimer)})
defineExpose({flush,refreshStatus})
</script>
<template>
<section class="book-ai" :aria-label="title">
  <header class="assistant-heading">
    <strong>{{title}}</strong>
    <span class="source-info" :title="book.title">《{{book.title}}》</span>
    <button class="icon" :aria-label="'关闭'+title" @click="closePanel"><X/></button>
  </header>
  <div ref="conversation" class="assistant-body">
    <div class="status">
      <div class="status-copy">
        <span><i :class="{ready:status?.phase==='ready'}"/>{{modelSource}} · {{modelPhaseLabel}}</span>
        <small :title="modelName">{{modelName}}</small>
      </div>
      <div class="status-actions">
        <button class="model-settings" :disabled="busy" @click="emit('modelSettings')"><Settings2/>配置模型</button>
        <button class="icon" :disabled="busy" aria-label="刷新模型状态" @click="refreshStatus();refresh()"><RefreshCw/></button>
        <button v-if="status?.phase!=='ready'" :disabled="busy||modelTransitioning" class="primary" @click="connect">{{status?.phase==='starting'?'启用中…':status?.phase==='stopping'?'停用中…':'启用'}}</button>
      </div>
    </div>
    <div v-if="hasPurpose" class="range-area">
      <div class="section-label">
        <span>提问范围</span>
        <small v-if="scope==='document'&&mode==='fiction'" class="spoiler">将包含后续未读情节</small>
        <small v-else-if="scope==='selection'&&selection" class="selection-total">{{selectionLength}} 个有效字符</small>
        <button v-if="selection" type="button" class="text-action unselect" aria-label="取消选文" @mousedown.prevent @click="clearSelection">取消选文</button>
      </div>
      <div class="scopes" role="group" aria-label="资料范围">
        <button v-for="item in scopeOptions" :key="item.value" :class="{active:scope===item.value}" :aria-pressed="scope===item.value"
          :title="item.disabled?'请先在正文中选择文字':undefined"
          :disabled="item.disabled||busy||pending||!hasPurpose" @click="scope=item.value;parent=null">
          <Lock v-if="item.disabled" aria-hidden="true"/>{{item.label}}
        </button>
      </div>
      <template v-if="scope==='selection'">
        <blockquote v-if="selection" :class="{'full-quote':showFullQuote}">{{selectionPreview}}</blockquote>
        <button v-if="hasMoreText" class="text-action"
          :aria-expanded="showFullQuote" @click="showFullQuote=!showFullQuote">{{showFullQuote?'收起原文':'查看完整选文'}}</button>
        <p v-if="shortSelection" class="short-selection" role="status">
          {{selection?'选文不足 12 个有效字符，请再选长一些。':'选文已取消，请重新选择提问范围。'}}
          <button @click="scope='chapter';parent=null">{{book.format==='pdf'?'改用当前页':'改用当前章节'}}</button>
        </p>
      </template>
      <small v-else>{{scope==='knowledge'?'跨资料问答，仅使用所选资料':scope==='progress'?'读至 '+currentChapterName+' · 当前正文位置':scope==='chapter'?currentChapterName:'将从全书中分析或检索，实际覆盖范围随回答显示。'}}</small>
    </div>
    <p v-if="questionWarning" class="feedback error" role="alert">{{questionWarning}} <button :disabled="readingTasks" @click="refresh">重查任务</button></p>
    <div v-if="hasPurpose&&scope!=='knowledge'" class="task-tools">
      <div role="group" aria-label="阅读分析">
        <button v-for="task in tasks" :key="task.label" :disabled="busy||pending||shortSelection"
          @click="taskAction(task.kind,task.prompt)"><component :is="task.icon"/>{{task.label}}</button>
      </div>
      <div role="group" aria-label="创作">
        <button :disabled="busy||pending||shortSelection||questionOver>0" @click="taskAction('rewrite','')"><PenLine/>改写草稿</button>
        <button @click="openWriting()"><PenLine/>个人创作</button>
      </div>
    </div>
  <div v-if="hasPurpose&&mode==='fiction'" class="preference-line"><button class="text-action" :aria-expanded="preferencesOpen" @click="preferencesOpen=!preferencesOpen"><ShieldCheck/>{{preferences.trim()?'查看我的阅读偏好':'设置我的阅读偏好'}}</button><small>按个人规则判断，结论可校对</small></div>
    <div v-if="preferencesOpen" class="preferences-editor"><label>我在意的情节与接受程度<textarea v-model="preferences" :disabled="busy" rows="4" maxlength="4000" placeholder="例如：感情承诺需前后一致；不接受为推动剧情而强行降智。也可写明可接受的条件。"/></label><small>这是你的阅读规则，不代表所有读者的标准。</small><div class="actions"><button :disabled="busy" @click="preferences=savedPreferences;preferencesOpen=false;error=''">取消</button><button class="primary" :disabled="busy||pending" @click="saveProfile()">保存偏好</button></div></div>

    <div class="conversation" aria-live="polite" aria-relevant="additions">
      <div v-if="!visibleQuestions.length&&!questionWarning&&!readingTasks&&!selection" class="empty"><MessageCircle/><p>从人物或情节开始提问</p><small>提问后才会生成回答，请结合原文核对。</small></div>

      <article v-for="item in visibleQuestions" :key="item.id" class="turn">
        <div class="question">{{item.question}}</div>
        <div class="answer"><div class="answer-meta"><span>{{questionStatusLabel[item.status]}}</span><small>生成模型：{{item.model_name||'历史模型未记录'}}</small></div>
          <p v-if="item.stage==='summarizing'" class="stage-status">正在分段整理 {{item.stage_completed||0}} / {{item.stage_total||0}}，最终回答尚未生成。</p>
          <p v-if="item.stage_detail" class="stage-status">{{item.stage_detail}}</p><details v-if="item.partial_summaries?.length" class="checkpoints"><summary>已保留 {{item.partial_summaries.length}} 段整理结果<ChevronDown/></summary><p v-for="(part,index) in item.partial_summaries" :key="index">{{part}}</p></details>
          <div v-if="answerText(item)" class="workbench-markdown" v-html="renderMaterialMarkdown(answerText(item))"/>
          <p v-if="item.reviewed_at" class="reviewed-label">已人工校对 · 原始生成记录保留</p>
          <p v-if="item.error" class="feedback error">{{item.error}}</p>
          <small v-if="item.coverage?.length" class="coverage">{{coverageLabel(item)}}</small>
          <div v-if="item.sources.length" class="sources"><span>参考原文</span><details v-for="group in sourceGroups(item)" :key="group.key"><summary><BookOpen/><strong>{{group.label}}</strong><small>{{group.items.length}} 处</small><ChevronDown/></summary><div v-for="source in group.items" :key="source.id" class="source-excerpt"><blockquote>{{source.quote}}</blockquote><button :disabled="!source.page" @click="jumpSource(source)">定位这段原文</button></div></details></div>
          <div class="actions"><button v-if="questionPending(item)" @click="cancel(item)"><Square/>停止</button><button v-if="item.text&&!questionPending(item)&&!item.quiz_batch_id" :disabled="busy" @click="noteDraft=item">保存为笔记</button><button v-if="item.status==='completed'&&!item.quiz_batch_id" @click="editReport(item)">校对报告</button><button v-if="item.status==='completed'&&item.text&&!item.quiz_batch_id" @click="openWriting(item)">用于创作参考</button><button v-if="hasPurpose&&item.status==='completed'&&!item.quiz_batch_id&&item.version===book.sha256" @click="continueQuestion(item)">继续追问</button><button v-if="['failed','interrupted','cancelled'].includes(item.status)&&item.version===book.sha256&&item.provider!=='legacy'" :disabled="busy||pending||!hasPurpose" @click="submit(item.task_kind||'question',item)">继续未完成部分</button></div>
        </div>
      </article>
    </div>
  </div>
  <p v-if="error" class="feedback error" role="alert">{{error}} <button v-if="pendingRequest" @click="abandonPending">核对历史并放弃</button></p><p v-if="notice" class="feedback" role="status">{{notice}}</p>
  <form class="compose" @submit.prevent="submit('question')"><div v-if="parent" class="parent-hint"><span>继续追问，沿用当前范围</span><button type="button" class="text-action" @click="parent=null">新话题</button></div><div class="compose-box"><textarea v-model="input" :disabled="!hasPurpose" rows="2" :aria-label="'剧情与人物问题'" placeholder="针对所选范围提问，也可写明改写要求。" :aria-invalid="questionOver>0" aria-describedby="question-count" @compositionstart="composing=true" @compositionend="composing=false"/>
    <small id="question-count" :class="{error:questionOver}" aria-live="polite">{{questionOver?'超出 '+questionOver+' 字，请精简问题或把原文放进选文范围。':questionLength+' / 400 字'}}</small>
    <div class="compose-footer">
      <span><Lock/>{{status?.phase==='ready'?status.model.location==='external'?(status.consent_required?'在线发送待确认':'已确认在线服务'):'本机模型':'模型未启用'}} · {{scopeName}}</span>
      <button class="primary" :disabled="busy||pending||!hasPurpose||shortSelection||composing||questionOver>0||!questionLength"><Send/>发送</button>
    </div>
  </div>
  <small>{{scope==='document'?'全书范围可能包含后续情节。':'仅使用选定范围及必要对话。'}}</small></form>
  <div v-if="reportDraft" class="book-ai-overlay"><section ref="reportDialog" role="dialog" aria-modal="true" aria-label="校对分析报告" tabindex="-1" @keydown="modalKeyboard"><header class="book-ai-modal-header"><h2>校对分析报告</h2><button class="icon" :disabled="busy" aria-label="关闭报告校对" @click="closeModal"><X/></button></header><p>修正人物别名、关系与误报；原始回答仍保留。这里只更新本次报告。</p><label>校对内容<textarea v-model="reportDraft.body" :disabled="busy" rows="14"/></label><p v-if="error" class="feedback error" role="alert">{{error}}</p><div class="actions"><button :disabled="busy" @click="closeModal">取消修改</button><button class="primary" :disabled="busy||!reportDraft.body.trim()" @click="saveReport">保存校对</button></div></section></div>
  <div v-if="confirmation" class="book-ai-overlay"><section ref="onlineDialog" role="dialog" aria-modal="true" aria-label="确认在线发送" tabindex="-1" @keydown="modalKeyboard"><header class="book-ai-modal-header"><h2>确认在线发送</h2><button class="icon" :disabled="busy" aria-label="关闭在线发送确认" @click="closeModal"><X/></button></header><p>服务：{{serviceOrigin}}</p><p>资料：《{{book.title}}》 · {{queuedResume?(queuedResume.scope==='knowledge'?'跨资料检索':queuedResume.scope==='progress'?'截至原阅读位置':queuedResume.scope==='selection'?'原选文':queuedResume.scope==='chapter'?'原章节':'全书'):scopeName}}</p><p>将发送范围内的片段、问题、阅读偏好及必要对话。较长内容可能分段处理，产生多次调用及费用。</p><p v-if="error" class="feedback error" role="alert">{{error}}</p><div class="actions"><button :disabled="busy" @click="closeModal">取消</button><button class="primary" :disabled="busy" @click="consent">确认发送</button></div></section></div>
  <div v-if="discardPending" class="book-ai-overlay confirm-overlay"><section ref="confirmDialog" role="alertdialog" aria-modal="true" aria-label="放弃未确认的请求" tabindex="-1" @keydown="modalKeyboard"><header class="book-ai-modal-header"><h2>放弃未确认的请求？</h2><button class="icon" :disabled="busy" aria-label="关闭放弃确认" @click="closeModal"><X/></button></header><p>请先核对问答记录。若上次请求仍在处理，放弃后再次发送可能产生重复调用。</p><div class="actions"><button :disabled="busy" @click="closeModal">继续保留</button><button class="primary" :disabled="busy" @click="confirmDiscard">确认放弃</button></div></section></div>
</section>
<BookNoteEditor v-if="noteDraft" :book="book" :generation="generation" :question-id="noteDraft.id"
  :answer="answerText(noteDraft)" @cancel="noteDraft=undefined" @saved="noteSaved"/>
</template>
<style scoped>
.book-ai{height:100%;min-height:0;min-width:0;display:flex;flex-direction:column;position:relative;overflow:hidden;background:var(--ui-control);color:var(--ui-ink);font-size:calc(13px * var(--font-scale,1))}
.book-ai svg{width:15px;height:15px;flex:none}.book-ai small,.book-ai .muted{color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1));line-height:1.6}.book-ai button:not(.icon){min-height:36px;border-radius:6px!important;font:inherit;font-size:calc(12px * var(--font-scale,1))}.book-ai .icon{display:grid;place-items:center;width:32px;height:32px;min-width:32px;min-height:32px;padding:6px;border:0;border-radius:6px!important;background:transparent;box-shadow:none}.book-ai button:focus-visible,.book-ai summary:focus-visible{outline:2px solid var(--ui-ink);outline-offset:2px}
.assistant-heading{display:flex;align-items:center;gap:8px;padding:9px 14px;border-bottom:1px solid var(--ui-line);flex:none}
.assistant-heading>strong{font:600 17px/1.45 var(--ink-serif);white-space:nowrap}
.assistant-heading .source-info{margin:0 auto 0 0;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13px;color:var(--ui-muted)}
.knowledge-picker{display:grid;gap:8px;margin:0 14px 12px;font-size:calc(12px * var(--font-scale,1))}.knowledge-picker small{color:var(--ui-muted);line-height:1.6}
.status{display:flex;align-items:center;gap:6px;padding:10px 14px;border-bottom:1px solid var(--ui-line);flex:none}.status>span{flex:1;min-width:0;line-height:1.5;font-size:calc(12px * var(--font-scale,1))}.status small{display:block;padding-left:12px;overflow-wrap:anywhere}.status i{display:inline-block;width:5px;height:5px;border-radius:50%;background:var(--ui-muted);margin:0 7px 1px 0}.status i.ready{background:var(--ui-ink)}
.range-area{padding:10px 14px;border-bottom:1px solid var(--ui-line);flex:none}.range-area>small{display:block;margin-top:7px;overflow-wrap:anywhere}.section-label{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:7px;font-size:calc(11px * var(--font-scale,1));color:var(--ui-muted)}.section-label small{text-align:right}.scopes{display:flex;gap:3px;padding:3px;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-surface)}.scopes button{flex:1;min-width:0;padding:5px 3px;border:0!important;background:transparent;color:var(--ui-muted);box-shadow:none;white-space:normal;line-height:1.4}.scopes button.active{background:var(--ui-control)!important;color:var(--ui-ink)!important;font-weight:600;box-shadow:0 0 0 1px var(--ui-line)}.scopes button:hover:not(:disabled):not(.active){background:var(--ui-hover)}
.assistant-body{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain}.task-tools{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;padding:12px 14px;border-bottom:1px solid var(--ui-line)}.task-tools>div>button{display:flex;align-items:center;justify-content:center;gap:5px;padding:5px 4px;white-space:normal;line-height:1.4}.task-tools svg{width:14px;height:14px}.preference-line{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 14px}.preference-line>small{text-align:right}.book-ai .text-action{display:inline-flex;align-items:center;gap:4px;border:0!important;background:transparent!important;box-shadow:none!important;padding:4px 0;color:var(--ui-muted);min-height:32px}.text-action:hover{color:var(--ui-ink)}
.preferences-editor{display:grid;gap:8px;padding:0 14px 12px;border-bottom:1px solid var(--ui-line)}.preferences-editor>label{display:grid;gap:6px;font-weight:500;font-size:calc(12px * var(--font-scale,1))}.preferences-editor textarea{width:100%;padding:10px;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-control);font:inherit;line-height:1.6;resize:vertical}
.conversation{padding:14px;min-height:100px}.empty{display:flex;flex-direction:column;align-items:center;gap:8px;padding:28px 8px;text-align:center;color:var(--ui-muted);line-height:1.7}.empty>svg{width:22px;height:22px}.empty>p{margin:0}.history-hint{font-size:calc(11px * var(--font-scale,1));color:var(--ui-muted);padding-bottom:10px;border-bottom:1px solid var(--ui-line)}.turn{display:flex;flex-direction:column;gap:10px;margin:0 0 20px}.question{align-self:flex-end;max-width:92%;padding:10px 12px;line-height:1.65;background:var(--ui-surface);border:1px solid var(--ui-line);border-radius:6px;overflow-wrap:anywhere;white-space:pre-wrap}.answer{padding:12px;border:1px solid var(--ui-line);border-radius:6px;background:var(--ui-control);line-height:1.7;overflow-wrap:anywhere;min-width:0}.answer-meta{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px;margin-bottom:8px;color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1))}.answer .workbench-markdown{font-size:calc(12px * var(--font-scale,1));font-weight:400}.answer :deep(pre){white-space:pre-wrap;overflow-wrap:anywhere}.answer :deep(table){display:block;max-width:100%;overflow:auto}.stage-status,.reviewed-label,.coverage{font-size:calc(11px * var(--font-scale,1));color:var(--ui-muted);line-height:1.6}.checkpoints{margin:8px 0;border:1px solid var(--ui-line);border-radius:6px}.checkpoints summary{display:flex;align-items:center;justify-content:space-between;padding:8px;font-size:calc(11px * var(--font-scale,1));cursor:pointer;color:var(--ui-muted)}.checkpoints p{padding:0 10px;white-space:pre-wrap;font-size:calc(11px * var(--font-scale,1))}
.sources{display:grid;gap:6px;margin-top:12px;padding-top:10px;border-top:1px solid var(--ui-line)}.sources>span{color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1))}.sources details{min-width:0;border:1px solid var(--ui-line);border-radius:6px}.sources summary{display:flex;align-items:center;gap:6px;padding:8px;cursor:pointer;font-size:calc(11px * var(--font-scale,1));min-width:0}.sources summary strong{flex:1;min-width:0;overflow-wrap:anywhere;font-weight:500}.sources summary>small{white-space:nowrap}.source-excerpt{padding:0 10px 10px;border-top:1px solid var(--ui-line)}.source-excerpt blockquote{margin:8px 0;color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1));white-space:pre-wrap}.source-excerpt>button{width:100%;text-align:left}.actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}.actions>button{padding:6px 9px}.quiz{display:flex;align-items:end;gap:8px;flex-wrap:wrap;margin:0 14px 12px;padding:12px 0;border-bottom:1px solid var(--ui-line)}.quiz label{display:grid;gap:6px;min-width:0;flex:1 1 80px;font-size:calc(12px * var(--font-scale,1))}.quiz small{flex-basis:100%;line-height:1.6}.quiz :deep(.app-select){width:100%}
.compose{flex:none;display:grid;gap:6px;padding:12px 14px 10px;border-top:1px solid var(--ui-line);min-width:0;background:var(--ui-control)}.compose>small{text-align:center}.compose-box{min-width:0;border:1px solid var(--ui-line);border-radius:6px;overflow:hidden}.compose-box:focus-within{border-color:var(--ui-muted)}.compose textarea{display:block;width:100%;min-width:0;min-height:62px;max-height:140px;resize:vertical;border:0!important;box-shadow:none!important;outline:0!important;border-radius:0!important;padding:10px;font:inherit;line-height:1.6;background:var(--ui-control)}.compose-footer{display:flex;align-items:center;gap:8px;padding:6px 8px;border-top:1px solid var(--ui-line)}.compose-footer>span{flex:1;display:flex;align-items:center;gap:5px;min-width:0;color:var(--ui-muted);font-size:calc(10px * var(--font-scale,1));line-height:1.4}.compose-footer svg{width:13px;height:13px}.compose-footer button{display:flex;gap:5px;align-items:center;padding:5px 10px}.parent-hint{display:flex;align-items:center;justify-content:space-between;gap:8px;color:var(--ui-muted);font-size:calc(11px * var(--font-scale,1))}
.feedback{flex:none;padding:6px 14px;margin:0;color:var(--ui-muted);font-size:calc(12px * var(--font-scale,1));line-height:1.65;overflow-wrap:anywhere}.feedback.error{color:var(--danger,#a33d35)}.answer .feedback{padding:6px 0}.book-ai-overlay{position:absolute;inset:0;z-index:10;display:grid;place-items:center;overflow:auto;padding:14px;background:#0006}.book-ai-overlay section{width:100%;max-height:100%;overflow:auto;padding:0 20px 20px;border:1px solid var(--ui-line);border-radius:8px;background:var(--ui-control);box-shadow:0 8px 22px #0002}.book-ai-overlay h2{margin:0 0 12px;font-size:calc(16px * var(--font-scale,1))}.book-ai-overlay p{overflow-wrap:anywhere}.book-ai-overlay label{display:grid;gap:6px;margin:12px 0}.book-ai-overlay input,.book-ai-overlay textarea{width:100%;min-width:0;padding:10px 12px;border:1px solid var(--ui-line);border-radius:6px!important;background:var(--ui-control);font:inherit;line-height:1.6}.book-ai-overlay textarea{resize:vertical;min-height:100px}.book-ai-overlay .actions{justify-content:flex-end}.book-ai-overlay .feedback{padding:0}.confirm-overlay{z-index:11}
.book-ai-modal-header{position:sticky;top:0;z-index:1;display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 -20px 16px;padding:12px 14px;background:var(--ui-control);border-bottom:1px solid var(--ui-line)}.book-ai-overlay .book-ai-modal-header h2{min-width:0;margin:0;overflow-wrap:anywhere}.book-ai-overlay .book-ai-modal-header .icon{width:36px;height:36px;min-height:36px;min-width:36px;flex:none}.book-ai-overlay input:not([type=checkbox]):not([type=radio]){min-height:36px;padding:6px 10px;line-height:1.5}
.status{align-items:flex-start;flex-wrap:wrap}.status-copy{flex:1 1 120px;min-width:0;line-height:1.5;font-size:calc(12px * var(--font-scale,1))}.status-copy small{padding-left:12px;overflow-wrap:anywhere;display:block;margin-top:3px}.status-actions{display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:4px;min-width:0;flex:0 1 auto}.status-actions .model-settings{display:inline-flex;align-items:center;gap:5px;padding:6px 9px;background:var(--ui-control);border:1px solid var(--ui-line);box-shadow:none}.purpose-first{flex:none;display:grid;gap:8px;padding:14px;border-bottom:1px solid var(--ui-line);background:var(--ui-control)}.purpose-first>strong{font-size:calc(13px * var(--font-scale,1));font-weight:600}.purpose-first>p{font-size:calc(11px * var(--font-scale,1));color:var(--ui-muted);line-height:1.7;margin:0}.purpose-first>div{display:flex;gap:8px}.purpose-first button{display:flex;flex:1;align-items:center;justify-content:center;gap:6px;min-width:0;padding:7px;background:var(--ui-control);border:1px solid var(--ui-line);box-shadow:none}.purpose-first button:hover:not(:disabled){background:var(--ui-surface)}.short-selection{border-bottom:1px solid var(--ui-line)}.short-selection button{margin:4px 3px;min-height:32px!important;padding:4px 8px}.compose textarea:disabled{color:var(--ui-muted);background:var(--ui-control);cursor:not-allowed}
@media(max-height:720px){.assistant-heading{padding:6px 12px}.knowledge-picker{display:grid;gap:8px;margin:0 14px 12px;font-size:calc(12px * var(--font-scale,1))}.knowledge-picker small{color:var(--ui-muted);line-height:1.6}.status{padding:7px 12px}.range-area{padding:7px 12px}.task-tools{padding:8px 12px}.compose{padding:8px 12px}.compose textarea{min-height:46px;max-height:80px}.section-label{margin-bottom:5px}.purpose-first{padding:10px 12px;gap:6px}}
.book-ai .section-label,.book-ai small{font-size:12px}
.book-ai .section-label .selection-total{margin-left:auto}
.book-ai .section-label .unselect{min-height:24px;padding:0 2px;color:var(--ui-accent);font-size:12px}
.book-ai .section-label .unselect:hover{text-decoration:underline}
.book-ai button:not(.icon){font-size:13px;min-height:32px}
.book-ai .scopes button{font-size:12px;gap:3px}
.book-ai .scopes button svg{width:12px;height:12px;flex:none}
.book-ai .scopes button:nth-child(2):not(:last-child){flex:1.35}
.book-ai .range-area blockquote{
  margin:12px 0 0;padding:8px 12px;border-left:2px solid var(--folio-rust,var(--ui-accent));background:var(--ui-surface);
  font:15px/1.8 var(--ink-serif);overflow-wrap:anywhere;white-space:pre-wrap;user-select:text
}
.book-ai .range-area .full-quote{max-height:26vh;overflow:auto}
.range-area .spoiler{color:var(--folio-rust,var(--danger))}
.range-area .short-selection{padding:8px 0 0;margin:0;border:0;font-size:13px;line-height:1.65}
.book-ai .status-copy small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.book-ai .task-tools{display:flex;flex-direction:column;gap:9px;container-type:inline-size}
.book-ai .task-tools>div{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:6px}
.book-ai .task-tools>div:first-child{grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,1.25fr)}
.book-ai .task-tools>div>button{min-height:34px;gap:4px;padding-inline:4px}
@container(max-width:360px){.book-ai .task-tools>div:first-child svg{display:none}}
@container(max-width:292px){
  .book-ai .task-tools>div:first-child{grid-auto-flow:row;grid-template-columns:1fr}
}
.book-ai .task-tools button{background:none;border:1px solid var(--ui-line)}
.book-ai .task-tools button:enabled:hover{background:var(--ui-hover)}
.book-ai .preference-line{flex-wrap:wrap;gap:4px 10px}
.book-ai>.feedback{max-height:13vh;overflow:auto;background:var(--ui-surface)}
.book-ai .compose-box:focus-within{border-color:var(--ui-accent);outline:1px solid var(--ui-accent)}
.book-ai .compose textarea{font:14px/1.65 var(--font-ui);padding:8px 10px}
.book-ai #question-count{display:block;text-align:right;padding:1px 10px}
.book-ai .compose-footer>span{font-size:12px}
.book-ai .compose-footer{padding:6px 10px}
@media(max-height:720px){
  .book-ai .compose{gap:2px}
  .book-ai .compose textarea{height:48px}
  .book-ai .compose-footer{padding:3px 8px}
  .book-ai .range-area blockquote{margin-top:8px}
  .book-ai .empty{padding:10px 6px}
}
</style>
