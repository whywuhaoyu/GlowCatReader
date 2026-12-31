<script setup lang="ts">
import {computed,nextTick,onMounted,onUnmounted,reactive,ref,watch} from 'vue'
import {ArrowLeft,Plus,PenLine,BookOpen,Users,List,FileText,Save,Sparkles,Check,X,RefreshCw,Square,ShieldCheck,ChevronRight,ChevronDown,ChevronUp,Undo2,PanelLeft,PanelRight,Download,History,Link,Type,Maximize2,Minimize2,Search} from 'lucide-vue-next'
import AppSelect from './AppSelect.vue'
import WritingPreparationEditor from './WritingPreparationEditor.vue'
import WritingCharacters from './WritingCharacters.vue'
import {ApiError,native} from '../api'
import {workbenchApi as requestWriting,workbenchError,requestId,questionPending,useQuestionPolling,questionStatusLabel,workbenchTime,type ReadingQuestion,type AssistantStatus} from '../workbench'
import {UnsavedWriting,referencedCards,sameExcerpt,type ChapterSaved,type ProjectSummary,type ReviewFinding,memoryLabels,reviewLabels,preparationChanges,resumeChapter,saveWritingLocation,writingLocations,type WritingProject,type WritingChapter,type PreparationCandidate,type CharacterCard,type ChapterPlan,type ChapterContext,type RecoveryDraft,type DraftContent,type WritingReference,type WritingExport,type ReviewDecision,type FactCandidate} from '../writing'
import {renderMaterialMarkdown} from '../materials'
import {normalize} from '../book_shelf'
import '../writing.css'
const props=defineProps<{generation:string;initialProjectId?:string;initialChapterId?:string;sourceBookId?:string;sourceReferences?:WritingReference[]}>()
const emit=defineEmits<{close:[projectId?:string];referencesConsumed:[];saved:[id:string]}>()
type Section='goal'|'setting'|'characters'|'outline'|'plan'|'chapters'|'facts'|'references'
type GenerateKind='draft'|'rewrite'|'facts'|'review'|'preparation'
type Dialog='leave'|'undo-preparation'|'project'|'chapter'|'apply-draft'|'preparation'|'candidate-edit'|'history'|'manual-review'|'confirm'|'recovery'|'export'|'reference'|'online'|null
const clone=<T,>(value:T):T=>JSON.parse(JSON.stringify(value))
const emptyProfile=()=>({title:'',goal:'',setting:'',characters:'',outline:'',character_cards:[] as CharacterCard[],chapter_plans:[] as ChapterPlan[],use_legacy_reference:false})
const projects=ref<Pick<WritingProject,'id'|'title'>[]>([]),project=ref<WritingProject|null>(null),chapterId=ref(''),section=ref<Section>('chapters')
const profileDraft=reactive(emptyProfile()),draft=reactive({title:'',body:''})
const profileContent=()=>clone(profileDraft)
const activeChapter=computed(()=>project.value?.chapters.find(item=>item.id===chapterId.value))
const dirty=computed(()=>!!activeChapter.value&&(draft.title!==activeChapter.value.title||draft.body!==activeChapter.value.body))
const savedProfile=(value:WritingProject)=>({title:value.title,goal:value.goal,setting:value.setting,characters:value.characters,outline:value.outline,character_cards:value.character_cards||[],chapter_plans:value.chapter_plans||[],use_legacy_reference:value.use_legacy_reference||false})
const profileDirty=computed(()=>!!project.value&&JSON.stringify(profileDraft)!==JSON.stringify(savedProfile(project.value)))
const preparation=computed<PreparationCandidate>({get:()=>profileDraft,set:value=>Object.assign(profileDraft,value)})
const preparationSection=computed(()=>['goal','setting','characters','outline'].includes(section.value))
const legacyFields=ref<HTMLDetailsElement>(),oldPeople=ref<HTMLTextAreaElement>(),oldOutline=ref<HTMLTextAreaElement>()
const currentPlan=computed(()=>profileDraft.chapter_plans.find(item=>item.chapter_id===chapterId.value))
const busy=ref(false),loading=ref(true),error=ref(''),notice=ref(''),recoveryStatus=ref(''),status=ref<AssistantStatus>()
const panel=ref<'library'|'assistant'|null>(null),reviewTab=ref<'candidate'|'review'|'memory'>('candidate'),instruction=ref('')
type ReferenceTab='materials'|'outline'|'characters'|'history'|'assistant'
const referenceTab=ref<ReferenceTab>('materials')
const referenceTabs={materials:'素材',characters:'人物',outline:'章纲',history:'历史',assistant:'助手'} as const
const leftVisible=ref(true),rightVisible=ref(true),focused=ref(false)
const writingFonts={serif:'宋体',sans:'黑体',kai:'楷体'}
const writingFace=ref<keyof typeof writingFonts>('serif'),writingSize=ref(20),typesetting=ref(false)
const chapterQuery=ref(''),chapterSearch=ref<HTMLInputElement>()
const chapterRows=computed(()=>(project.value?.chapters||[]).map((item,index)=>({
  item,key:normalize(item.title.normalize('NFKC')),order:index+1
})))
const chapterNumber=computed(()=>chapterRows.value.find(row=>row.item.id===chapterId.value)?.order)
const matchingChapters=computed(()=>{
  const term=normalize(chapterQuery.value.normalize('NFKC'))
  return chapterRows.value.filter(row=>!term||row.key.includes(term)||String(row.order)===term).map(row=>row.item)
})
function searchChapterKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  if(event.key==='Escape'&&chapterQuery.value){
    event.preventDefault();event.stopPropagation()
    chapterQuery.value=''
  }else if(event.key==='Enter'&&matchingChapters.value.length===1&&!busy.value){
    event.preventDefault()
    void selectChapter(matchingChapters.value[0])
  }else if(event.key==='ArrowDown'&&matchingChapters.value.length){
    event.preventDefault()
    library.value?.querySelector<HTMLButtonElement>('.writing-chapters button')?.focus()
  }
}
function moveChapter(event:KeyboardEvent){
  if(event.isComposing||busy.value||!(event.target instanceof HTMLButtonElement))return
  event.preventDefault()
  const rows=Array.from(library.value?.querySelectorAll<HTMLButtonElement>('.writing-chapters>button')||[])
  const row=rows[rows.indexOf(event.target)+(event.key==='ArrowDown'?1:-1)]
  if(row)row.focus()
  else if(event.key==='ArrowUp')chapterSearch.value?.focus()
}
const studio=ref<HTMLElement>(),compact=ref(false)
const showLibrary=computed(()=>compact.value?panel.value==='library':leftVisible.value&&!focused.value)
const showReference=computed(()=>compact.value?panel.value==='assistant':rightVisible.value&&!focused.value)
const libraryToggle=ref<HTMLButtonElement>(),assistantToggle=ref<HTMLButtonElement>()
const library=ref<HTMLElement>(),assistant=ref<HTMLElement>()
// 与 writing.css 的容器断点一致，窗口边框和系统缩放不参与栏宽判断。
let layout:ResizeObserver
onMounted(()=>{
  layout=new ResizeObserver(([entry])=>{
    compact.value=entry.contentRect.width<1061
    if(!compact.value&&panel.value){
      if(panel.value==='library')leftVisible.value=true
      else rightVisible.value=true
      panel.value=null
    }
  })
  layout.observe(studio.value!)
})
onUnmounted(()=>layout.disconnect())
function focusDrawer(side:'library'|'assistant'){
  const drawer=side==='library'?library.value:assistant.value
  if(drawer?.contains(document.activeElement))return
  drawer?.querySelector<HTMLButtonElement>('.writing-panel-title button')?.focus({preventScroll:true})
}
watch(panel,async(side,previous)=>{
  await nextTick()
  if(dialog.value||disposed||panel.value!==side)return
  if(side){
    focusDrawer(side)
    if(side==='library')revealChapter()
  }else if(previous&&compact.value&&(!document.activeElement||document.activeElement===document.body)){
    const trigger=previous==='library'?libraryToggle.value:assistantToggle.value
    trigger?.focus({preventScroll:true})
  }
})
function revealChapter(){
  library.value?.querySelector('.writing-chapters [aria-current]')?.scrollIntoView({block:'nearest'})
}
watch([()=>project.value?.id,chapterId],()=>{chapterQuery.value=''})
watch(chapterQuery,async term=>{
  await nextTick()
  if(term)library.value?.querySelector('.writing-chapters')?.scrollTo(0,0)
  else revealChapter()
})
watch([chapterId,loading,showLibrary],()=>{
  if(!loading.value&&showLibrary.value)void nextTick(revealChapter)
})
watch(section,current=>{typesetting.value=false;if(current!=='chapters')focused.value=false})
async function openReference(tab:ReferenceTab){
  referenceTab.value=tab
  rightVisible.value=true
  if(tab==='history'){
    if(historyFailed.value){
      error.value=''
      assistant.value?.querySelector<HTMLButtonElement>('.ink-reference-tabs [aria-pressed=true]')?.focus({preventScroll:true})
    }
    await listVersions().catch(e=>error.value=workbenchError(e))
  }
}
let historySequence=0
async function listVersions(more=false){
  if(!activeChapter.value||more&&(!hasEarlier.value||historyLoading.value))return
  const url=chapterPath(),serial=++historySequence
  const cursor=more?revisions.value.at(-1)?.revision:undefined
  historyLoading.value=true;historyFailed.value=false
  try{
    const result=await workbenchApi<RevisionPage>(url+'/revisions/page'+(cursor===undefined?'':'?before_revision='+cursor))
    if(disposed||serial!==historySequence||!project.value||url!==chapterPath())return
    revisions.value=more?[...revisions.value,...result.items]:result.items
    historyTotal.value=result.total
    hasEarlier.value=result.has_more
    return true
  }catch(e){
    if(serial!==historySequence||disposed)return
    historyFailed.value=true
    throw e
  }finally{if(serial===historySequence)historyLoading.value=false}
}
function loadEarlier(){void listVersions(true).catch(e=>error.value=workbenchError(e))}
watch([()=>project.value?.id,chapterId,()=>activeChapter.value?.revision],()=>{
  ++historySequence
  revisions.value=[];historyTotal.value=0;hasEarlier.value=false;historyLoading.value=historyFailed.value=false
  selectedRevision.value=undefined;historyRevision.value=0
  if(referenceTab.value==='history')void listVersions().catch(e=>error.value=workbenchError(e))
})
function togglePane(side:'library'|'assistant'){
  if(busy.value||dialog.value)return
  const inFocus=focused.value
  focused.value=false
  if(compact.value){panel.value=panel.value===side?null:side;return}
  if(side==='library')leftVisible.value=inFocus||!leftVisible.value
  else rightVisible.value=inFocus||!rightVisible.value
}
function toggleFocus(){
  typesetting.value=false
  focused.value=!focused.value
  if(focused.value)panel.value=null
  // 不重建 textarea，保留系统撤销栈、选区与输入法状态。
  void nextTick(()=>bodyEditor.value?.focus({preventScroll:true}))
}
function undoBody(){
  const editor=bodyEditor.value
  if(!editor||editor.readOnly)return
  editor.focus({preventScroll:true})
  if(document.activeElement===editor)document.execCommand('undo')
}
async function editorShortcut(event:KeyboardEvent){
  if(event.defaultPrevented||event.isComposing||event.keyCode===229||dialog.value||panel.value)return
  if(typesetting.value&&event.key==='Escape'){event.preventDefault();typesetting.value=false;return}
  const inText=event.target===bodyEditor.value
  const inFind=event.target instanceof HTMLElement&&!!event.target.closest('.writing-find')
  if(findOpen.value&&(inText||inFind)&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
    if(event.key==='Escape'){event.preventDefault();closeFind();return}
    if(event.key==='F3'||event.key==='Enter'&&event.target===findField.value){
      event.preventDefault()
      if(findQuery.value)findInDraft(event.shiftKey)
      else findField.value?.focus()
      return
    }
  }
  if(event.key==='Escape'&&focused.value){
    event.preventDefault()
    toggleFocus()
    return
  }
  if(event.ctrlKey&&!event.shiftKey&&!event.altKey&&!event.metaKey&&event.key.toLowerCase()==='f'&&!busy.value&&chapterRows.value.length){
    event.preventDefault()
    if(inText||inFind){openFind();return}
    if(!showLibrary.value)togglePane('library')
    await nextTick()
    chapterSearch.value?.focus()
    chapterSearch.value?.select()
    return
  }
  if(!event.ctrlKey||event.shiftKey||event.altKey||event.metaKey||event.key.toLowerCase()!=='s')return
  const field=event.target
  if(!(field instanceof HTMLTextAreaElement||field instanceof HTMLInputElement)||!field.closest('.writing-editor'))return
  event.preventDefault()
  if(busy.value||pendingWrite.value||event.repeat)return
  if(section.value==='chapters'&&dirty.value&&draft.title.trim())await saveChapter()
  else if((preparationSection.value||section.value==='plan')&&profileDirty.value&&profileDraft.title.trim())await saveProfile()
  // 资料字段保存时暂时禁用。没有移到其他控件时才交还焦点。
  await nextTick()
  if(field.isConnected&&!dialog.value&&!panel.value&&document.activeElement===document.body)field.focus({preventScroll:true})
}
const selectedTaskId=ref('')
const {items:tasks,refresh:loadTasks,reset:resetTasks,warning:taskWarning,reading:readingTasks,submitted}=useQuestionPolling(
  ()=>!project.value?[]:[projectPath()+'/questions',...(chapterId.value?[chapterPath()+'/questions']:[])])
const relatedCards=computed(()=>referencedCards(currentPlan.value,profileDraft.character_cards))
const characterQuery=ref('')
const matchingCharacters=computed(()=>{
  const term=normalize(characterQuery.value.normalize('NFKC'))
  return term?profileDraft.character_cards.filter(card=>
    normalize([card.name,card.aliases,card.role].join(' ').normalize('NFKC')).includes(term)
  ):profileDraft.character_cards
})
watch(()=>project.value?.id,()=>{characterQuery.value=''})
watch(()=>profileDraft.character_cards.length,count=>{if(count<=5)characterQuery.value=''})
function clearPersonSearch(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229||!characterQuery.value)return
  event.preventDefault();event.stopPropagation()
  characterQuery.value=''
}
const sentCards=computed(()=>queued.value?.kind==='preparation'?project.value?.character_cards||[]:
  referencedCards(project.value?.chapter_plans.find(p=>p.chapter_id===chapterId.value),project.value?.character_cards||[]))
const tasksForView=computed(()=>tasks.value.filter(task=>preparationSection.value?task.task_kind==='writing_preparation':task.writing_chapter_id===chapterId.value&&task.task_kind===(reviewTab.value==='review'?'writing_review':reviewTab.value==='memory'?'writing_facts':'writing_draft')))
const selectedTask=computed(()=>tasksForView.value.find(item=>item.id===selectedTaskId.value)||tasksForView.value.at(-1))
const taskRunning=computed(()=>tasks.value.some(questionPending)),staleTask=computed(()=>!!selectedTask.value?.writing_stale)
const context=ref<ChapterContext|null>(null)
// 与原生编辑区统一换行和 UTF-16 光标位置，扩展汉字计一个字。段首仅供跳转，不改草稿。
const draftStats=computed(()=>{
  const text=draft.body.replace(/\r\n?/g,'\n')
  let words=0,offset=0,newLine=true
  const starts:number[]=[]
  for(const c of text){
    if(c==='\n')newLine=true
    else if(!/\s/u.test(c)){
      if(newLine)starts.push(offset)
      newLine=false
      words++
    }
    offset+=c.length
  }
  const stops=starts.length<2?[]:[...new Set([0,Math.floor(starts.length/2),starts.length-1])].map(index=>{
    const start=starts[index],line=text.slice(start,start+64).split('\n',1)[0]
    return {index:index+1,start,lead:Array.from(line).slice(0,18).join('')}
  })
  return {words,stops}
})
async function jumpParagraph(offset:number){
  const editor=bodyEditor.value
  if(!editor||busy.value)return
  if(findOpen.value)closeFind()
  panel.value=null
  await nextTick()
  if(editor!==bodyEditor.value||editor.value!==draft.body.replace(/\r\n?/g,'\n'))return
  editor.focus({preventScroll:true})
  editor.setSelectionRange(offset,offset)
  revealCaret(editor,offset,true)
}
const customChapterTitle=computed(()=>!/^\s*第\s*[0-9０-９〇一二两三四五六七八九十百千万零]+\s*[章回节卷部]/.test(draft.title))
const confirmedHere=computed(()=>project.value?.facts.filter(item=>item.chapter_id===chapterId.value)||[])
const dialog=ref<Dialog>(null),dialogElement=ref<HTMLElement>(),firstInput=ref<HTMLInputElement>(),bodyEditor=ref<HTMLTextAreaElement>()
// 只在正文编辑区内查找草稿。目录搜索保留原有入口，查找内容不写入偏好、恢复记录或助手。
const findOpen=ref(false),findField=ref<HTMLInputElement>(),findQuery=ref(''),findStatus=ref('')
const findContext=ref<{before:string;hit:string;after:string}>()
const findStart=ref<{start:number;end:number;scroll:number;direction:'forward'|'backward'|'none'}>()
function openFind(){
  const editor=bodyEditor.value
  if(!editor)return
  if(!findOpen.value){
    findStart.value={start:editor.selectionStart,end:editor.selectionEnd,scroll:editor.scrollTop,direction:editor.selectionDirection}
    const selected=editor.value.slice(editor.selectionStart,editor.selectionEnd)
    findQuery.value=selected.length<=300&&!/[\r\n]/.test(selected)?selected:''
    findStatus.value=''
    findOpen.value=true
  }
  void nextTick(()=>{findField.value?.focus();findField.value?.select()})
}
function closeFind(restore=false){
  const editor=bodyEditor.value,place=restore?findStart.value:undefined
  findOpen.value=false
  findQuery.value='';findStatus.value='';findStart.value=undefined
  void nextTick(()=>{
    if(!editor||editor!==bodyEditor.value||dialog.value||panel.value)return
    editor.focus({preventScroll:true})
    if(place){
      editor.setSelectionRange(place.start,place.end,place.direction)
      editor.scrollTop=place.scroll
      revealCaret(editor,place.start)
    }
  })
}
function findInDraft(back=false){
  const editor=bodyEditor.value,query=findQuery.value
  if(!editor||!query)return
  // 直接使用原始字符串的 UTF-16 索引。大小写转换可能改变长度，不能拿转换后的下标去定位原稿。
  const literal=new RegExp(query.replace(/[.*+?^$()|[\]{}\\]/g,'\\$&'),'giu')
  const text=editor.value,origin=back?editor.selectionStart:editor.selectionEnd
  let total=0,rank=0,index=-1,end=-1,first=-1,last=-1
  for(let hit=literal.exec(text);hit;hit=literal.exec(text)){
    total++
    if(first<0)first=hit.index
    last=hit.index
    if(back?literal.lastIndex<=origin:index<0&&hit.index>=origin){
      rank=total;index=hit.index;end=literal.lastIndex
    }
  }
  if(!total){findStatus.value='没有匹配';findContext.value=undefined;findField.value?.focus();return}
  if(index<0){
    rank=back?total:1
    index=back?last:first
    literal.lastIndex=index;literal.exec(text);end=literal.lastIndex
  }
  findStatus.value=rank+' / '+total
  findContext.value={before:text.slice(Math.max(0,index-16),index),hit:text.slice(index,end),after:text.slice(end,end+20)}
  // 连按回车只继续查找，不把回车写进选中的正文。
  findField.value?.focus({preventScroll:true})
  editor.setSelectionRange(index,end)
  void nextTick(()=>{if(bodyEditor.value===editor)revealCaret(editor,index,true)})
}
watch([chapterId,section,()=>project.value?.id],()=>{
  findOpen.value=false
  findStart.value=undefined;findStatus.value='';findQuery.value=''
})
watch(()=>draft.body,()=>{if(findOpen.value){findStart.value=undefined;findStatus.value='';findContext.value=undefined}})
watch(findQuery,()=>{findStatus.value='';findContext.value=undefined})
const dialogTitle=ref(''),dialogGoal=ref(''),dialogTask=ref<ReadingQuestion|null>(null),candidateText=ref(''),candidateDraft=ref<PreparationCandidate>({goal:'',setting:'',character_cards:[],chapter_plans:[]})
const replaceMissing=ref(false),discardCandidate=ref(false),keepEditing=ref<HTMLButtonElement>()
let candidateOriginal=''
function candidateValue(kind:Dialog){
  return kind==='candidate-edit'?candidateText.value:kind==='preparation'?JSON.stringify(candidateDraft.value):''
}
const preparationDiff=computed(()=>project.value&&dialog.value==='preparation'
  ?preparationChanges(project.value,candidateDraft.value):{added:[],changed:[],removed:[]})
watch(candidateDraft,()=>{replaceMissing.value=false},{deep:true,flush:'sync'})
const hasPreparationChanges=computed(()=>preparationDiff.value.added.length>0||preparationDiff.value.changed.length>0||
  replaceMissing.value&&preparationDiff.value.removed.length>0)
const dialogContext=ref<ChapterContext|null>(null),reviewAcknowledged=ref(false),useReviewReport=ref(true),confirmAcknowledged=ref(false)
const decisions=reactive<Record<string,ReviewDecision>>({}),selectedFactIds=ref<string[]>([]),factEdits=reactive<Record<string,FactCandidate>>({})
const factOptions=computed(()=>selectedTask.value?.fact_candidates||[])
const factKindOptions=Object.entries(memoryLabels).map(([value,label])=>({value:value as NonNullable<FactCandidate['kind']>,label}))
const factCharacterOptions=computed(()=>[{value:'',label:'不关联人物'},...(project.value?.character_cards||[]).map(card=>({value:card.id,label:card.name||'未命名人物'}))])
function factCharacterName(id?:string){if(!id)return '';const card=project.value?.character_cards.find(item=>item.id===id);return card?card.name||'未命名人物':'关联人物已移除'}
type ChapterRevision={revision:number;body:string;error?:string}
type RevisionPage={items:{revision:number;preview:string;error?:string}[];total:number;has_more:boolean}
const revisions=ref<RevisionPage['items']>([]),historyRevision=ref(0),selectedRevision=ref<ChapterRevision>()
const historyTotal=ref(0),hasEarlier=ref(false),historyLoading=ref(false),historyFailed=ref(false)
const historyUnavailable=computed(()=>!!revisions.value.length&&!hasEarlier.value&&revisions.value.every(item=>item.error))
const exportScope=ref<'chapter'|'book'>('chapter'),exportFormat=ref<'md'|'txt'>('md'),exportPreview=ref<WritingExport|null>(null)
const incoming=ref<WritingReference[]>(clone(props.sourceReferences||[])),incomingChoices=ref<string[]>(incoming.value.map(item=>item.id))
const drafts=reactive<Record<string,RecoveryDraft|null>>({}),draftLoaded=reactive<Record<string,boolean>>({}),draftSeen=reactive<Record<string,boolean>>({}),recoveryTarget=ref('')
const recoveryRecord=computed(()=>drafts[recoveryTarget.value]||null),availableRecoveries=computed(()=>Object.entries(drafts).filter(([key,value])=>value&&!value.dismissed&&!draftSeen[key]&&key!==pendingWrite.value?.recovery?.chapterId))
const recoveryChapter=computed(()=>project.value?.chapters.find(c=>c.id===recoveryTarget.value))
const chapterDescription=(value?:Partial<DraftContent>)=>'章名：'+(value?.title??'（未记录）')+'\n\n正文：\n'+(value?.body||'（空白正文）')
const recoverySavedText=computed(()=>recoveryTarget.value==='profile'?profileDescription(savedProfile(project.value!)):chapterDescription(recoveryChapter.value))
const recoveryDraftText=computed(()=>recoveryTarget.value==='profile'?profileDescription(recoveryRecord.value?.content||{}):chapterDescription(recoveryRecord.value?.content))
const queued=ref<{kind:GenerateKind;resume?:ReadingQuestion;continuation?:ReadingQuestion}|null>(null)
type ChapterPending={projectId:string;chapterId:string;savedAt:string}
type PendingWrite={endpoint:string;body:Record<string,unknown>;recovery?:ChapterPending}
const pendingWrite=ref<PendingWrite|null>(null),refreshAvailable=ref(false)
const chapterSavedNotice='正文已保存。已确认资料和后续审阅按实际依赖提示复查。'
const profileSavedNotice='作品资料已保存。尚未采用的模型候选保持独立。'
const isSaveNotice=computed(()=>notice.value===chapterSavedNotice||notice.value===profileSavedNotice)
const saveState=computed(()=>{
  if(pendingWrite.value)return busy.value?'dirty':'pending'
  if(refreshAvailable.value)return 'pending'
  return dirty.value||profileDirty.value?'dirty':'saved'
})
const saveLabel=computed(()=>{
  if(pendingWrite.value)return busy.value?'正在核对写入…':'写入待确认'
  if(refreshAvailable.value)return '版本待核对'
  return saveState.value==='dirty'?'有未保存的修改':'已保存到本机'
})
const projectOptions=computed(()=>projects.value.map(item=>({value:item.id,label:item.title})))
const sections:{value:Section;label:string;icon:typeof PenLine}[]=[{value:'goal',label:'故事方向',icon:PenLine},{value:'setting',label:'世界与设定',icon:BookOpen},{value:'characters',label:'人物卡',icon:Users},{value:'outline',label:'逐章章纲',icon:List},{value:'references',label:'阅读参考',icon:Link},{value:'facts',label:'已确认资料',icon:ShieldCheck}]
const stage=computed(()=>preparationSection.value||section.value==='references'?'prepare':section.value==='plan'?'plan':reviewTab.value==='review'?'review':reviewTab.value==='memory'||section.value==='facts'?'confirm':'draft')
const stageSteps=[{id:'prepare',label:'故事准备'},{id:'plan',label:'本章规划'},{id:'draft',label:'生成草稿'},{id:'review',label:'人工审阅'},{id:'confirm',label:'确认资料'}]
const flowOpen=ref(false),flowToggle=ref<HTMLButtonElement>(),candidateBody=ref<HTMLElement>()
const currentStep=computed(()=>stageSteps.find(step=>step.id===stage.value)?.label)
function collapseFlow(event?:KeyboardEvent){
  if(!flowOpen.value||event?.isComposing||event?.keyCode===229)return
  event?.preventDefault()
  event?.stopPropagation()
  flowOpen.value=false
  flowToggle.value?.focus({preventScroll:true})
}
watch([showReference,referenceTab,chapterId],()=>{flowOpen.value=false})
// 换候选时从开头显示。任务轮询刷新同一候选时保留阅读位置。
watch([selectedTaskId,reviewTab,preparationSection,chapterId],()=>{
  candidateBody.value?.scrollTo(0,0)
},{flush:'post'})
const labels:Record<GenerateKind,string>={preparation:'准备建议',draft:'单章草稿',rewrite:'润色建议',review:'一致性审阅',facts:'资料变化提取'}
const endingLabels:Record<string,string>={normal:'生成完成',length:'输出达到上限',network:'网络中断',cancelled:'已取消',interrupted:'程序中断',parse:'结构待处理',error:'生成失败',filtered:'服务未提供完整内容',tool_call:'服务返回了工具调用',incomplete:'未收到完整结束标记'}
const taskLabel=(item:ReadingQuestion)=>(item.writing_operation?labels[item.writing_operation]+' · ':'')+(endingLabels[item.termination_reason||'']||questionStatusLabel[item.status])
const needsRestart=(item:ReadingQuestion)=>!item.sources?.length&&!item.text&&!item.stage_draft&&!item.coverage?.length&&!item.partial_summaries?.length&&!item.stage_completed&&!item.stage_total&&!item.reduced_summaries?.length&&item.stage==='preparing'
const chapterStatus=(item:WritingChapter)=>item.confirmation?(item.confirmation.stale?'确认后有变化 · 需复查':'本章已确认'):item.review?(item.review.stale?'审阅后有变化 · 需复查':'人工审阅完成'):item.body?'正文草稿 · 待审阅':'尚未开始'
const taskText=(item?:ReadingQuestion|null)=>item?.reviewed_text||item?.text||item?.stage_draft||''
const candidateContent=computed(()=>taskText(selectedTask.value))
const candidateMarkdown=computed(()=>renderMaterialMarkdown(candidateContent.value))
const base='/writing/projects',projectPath=()=>base+'/'+encodeURIComponent(project.value!.id),chapterPath=()=>projectPath()+'/chapters/'+encodeURIComponent(chapterId.value)
let disposed=false,statusSequence=0,hydrating=false,statusTimer:ReturnType<typeof setTimeout>|undefined,autosaveTimer:ReturnType<typeof setTimeout>|undefined,autosavePromise:Promise<void>|null=null,returnFocus:HTMLElement|null=null
// 书库切换后，旧窗口的异步回执不能写入新代次，也不能清除新代次的待核对请求。
let session=0
const changedLibrary='数据已恢复或切换，请返回后重新打开原创写作。旧代次的请求不会自动重放。'
async function workbenchApi<T>(path:string,body?:unknown){
  const started=session
  try{
    const result=await requestWriting<T>(path,body)
    if(!disposed&&session===started)return result
  }catch(e){
    if(!disposed&&session===started)throw e
  }
  throw new Error(changedLibrary)
}
const pendingChapter=computed(()=>!!pendingWrite.value?.recovery&&pendingWrite.value.endpoint===(
  project.value&&chapterId.value?chapterPath():''))
const pendingPreparation=computed(()=>{
  if(!project.value||!pendingWrite.value)return false
  const action=dialog.value==='preparation'?'apply':dialog.value==='undo-preparation'?'undo':''
  return !!action&&pendingWrite.value.endpoint===projectPath()+'/preparation/'+action&&
    (action==='undo'||pendingWrite.value.body.question_id===dialogTask.value?.id)
})
const pendingKey=()=> 'inkdesk.writing.pending.'+props.generation
function rememberPending(value:typeof pendingWrite.value){try{if(value)localStorage.setItem(pendingKey(),JSON.stringify(value));else localStorage.removeItem(pendingKey())}catch{if(value)throw new Error('无法保存请求恢复信息，请检查本机存储。')}pendingWrite.value=value}
async function write<T>(endpoint:string,body:Record<string,unknown>):Promise<T>{
  if(pendingWrite.value&&JSON.stringify(pendingWrite.value)!==JSON.stringify({endpoint,body}))throw new Error('上次写入结果尚未确认，请先核对并重试原请求。')
  const started=session
  rememberPending({endpoint,body})
  try{
    const value=await workbenchApi<T>(endpoint,body)
    rememberPending(null)
    return value
  }catch(e){
    if(!disposed&&started===session&&(!(e instanceof ApiError)||e.responseComplete))rememberPending(null)
    throw e
  }
}
async function perform(action:()=>Promise<void>){
  if(busy.value||disposed)return
  const started=session
  busy.value=true;error.value='';notice.value=''
  try{await action()}catch(e){if(!disposed&&session===started)error.value=workbenchError(e)}
  finally{busy.value=false}
}
function ensureSaved(){if(dirty.value||profileDirty.value)throw new UnsavedWriting(project.value!.id)}
let pendingNavigation:(()=>void)|undefined
function confirmEdited(next:()=>void){
  if(busy.value||dialog.value)return true
  if(!dirty.value&&!profileDirty.value)return false
  pendingNavigation=next
  error.value=''
  dialog.value='leave'
  return true
}
async function saveThenContinue(){
  const next=pendingNavigation
  if(!next||busy.value||pendingWrite.value||refreshAvailable.value)return
  if(dirty.value)await saveChapter()
  else if(profileDirty.value)await saveProfile()
  if(error.value||dirty.value||profileDirty.value||pendingWrite.value||refreshAvailable.value||pendingNavigation!==next)return
  pendingNavigation=undefined
  dialog.value=null
  await nextTick()
  if(!disposed)next()
}
function notifySaved(){
  if(project.value&&!dirty.value&&!profileDirty.value)emit('saved',project.value.id)
}
function applyProject(value:WritingProject,requested=chapterId.value){hydrating=true;recoveryStatus.value='';if(project.value?.id!==value.id)refreshAvailable.value=false;project.value=value;const index=projects.value.findIndex(p=>p.id===value.id);if(index<0)projects.value.unshift(value);else projects.value[index]=value;Object.assign(profileDraft,clone(savedProfile(value)));chapterId.value=value.chapters.some(c=>c.id===requested)?requested:resumeChapter(value,writingLocations(props.generation))?.id||'';const chapter=activeChapter.value;draft.title=chapter?.title||'';draft.body=chapter?.body||'';context.value=null;void nextTick(()=>{hydrating=false})}
async function loadStatus(){
  clearTimeout(statusTimer);const serial=++statusSequence,generation=props.generation
  const current=()=>!disposed&&serial===statusSequence&&generation===props.generation
  try{const value=await workbenchApi<AssistantStatus>('/assistant/status');if(!current())return;status.value=value}catch(e){if(!current())return;error.value=workbenchError(e)}
  if(current()&&['starting','stopping'].includes(status.value?.phase||''))statusTimer=setTimeout(loadStatus,1500)
}
async function connect(){await perform(async()=>{clearTimeout(statusTimer);++statusSequence;const generation=props.generation;const value=await workbenchApi<AssistantStatus>('/assistant/connect',{generation});if(disposed||generation!==props.generation)return;status.value=value;await loadStatus()})}
let contextSequence=0
async function loadContext(){
  const request=++contextSequence
  if(!activeChapter.value){context.value=null;return}
  const url=chapterPath(),revision=project.value?.revision
  const value=await workbenchApi<ChapterContext>(url+'/context')
  if(request!==contextSequence||!project.value||url!==chapterPath()||revision!==project.value.revision||
    value.chapter_revision!==activeChapter.value?.revision)return
  context.value=value
}
function resetRecoveries(){for(const key of Object.keys(drafts))delete drafts[key];for(const key of Object.keys(draftLoaded))delete draftLoaded[key];for(const key of Object.keys(draftSeen))delete draftSeen[key]}
async function loadRecovery(objectId:string){if(!project.value||draftLoaded[objectId])return;const pid=project.value.id;const value=await workbenchApi<RecoveryDraft|null>(projectPath()+'/drafts/'+encodeURIComponent(objectId));if(project.value?.id!==pid)return;drafts[objectId]=value;draftLoaded[objectId]=true}
async function saveRecovery(){clearTimeout(autosaveTimer);if(autosavePromise){await autosavePromise;return saveRecovery()}if(!project.value||hydrating||disposed)return;const pid=project.value.id,generation=props.generation,url=projectPath(),items:{id:string;base:number;content:DraftContent}[]=[];if(profileDirty.value)items.push({id:'profile',base:project.value.revision,content:profileContent()});if(dirty.value&&activeChapter.value&&!pendingChapter.value)items.push({id:chapterId.value,base:activeChapter.value.revision,content:clone(draft)});autosavePromise=(async()=>{for(const item of items){await loadRecovery(item.id);if(project.value?.id!==pid||props.generation!==generation)return;if(drafts[item.id]&&!drafts[item.id]!.dismissed&&!draftSeen[item.id]){recoveryStatus.value='有旧恢复副本待核对，请先预览；当前编辑仍在此页。';throw new Error(recoveryStatus.value)}const value=await workbenchApi<RecoveryDraft>(url+'/drafts/'+encodeURIComponent(item.id),{generation,base_revision:item.base,content:item.content,expected_saved_at:drafts[item.id]?.saved_at||'',dismissed:false});if(project.value?.id===pid&&props.generation===generation){drafts[item.id]=value;draftSeen[item.id]=true;recoveryStatus.value='编辑恢复副本已保存 '+workbenchTime(value.saved_at)}}})();try{await autosavePromise}catch(e){recoveryStatus.value='恢复副本未保存：'+workbenchError(e);throw e}finally{autosavePromise=null}}
function scheduleRecovery(){
  if(hydrating||loading.value||disposed)return
  clearTimeout(autosaveTimer)
  if(!dirty.value&&!profileDirty.value){recoveryStatus.value='';return}
  if(isSaveNotice.value)notice.value=''
  recoveryStatus.value='正在保存编辑恢复副本…'
  autosaveTimer=setTimeout(()=>{void saveRecovery().catch(()=>{})},800)
}
// 正文输入不再逐键序列化整部章纲和人物资料。
watch([draft,profileDraft],scheduleRecovery,{deep:true})
async function dismissRecovery(objectId:string){const old=drafts[objectId];if(!old||old.dismissed)return;const value=await workbenchApi<RecoveryDraft>(projectPath()+'/drafts/'+encodeURIComponent(objectId),{generation:props.generation,base_revision:old.base_revision,content:old.content,expected_saved_at:old.saved_at,dismissed:true});drafts[objectId]=value;draftSeen[objectId]=true}
async function openProject(id:string){
  if(id===project.value?.id||confirmEdited(()=>void openProject(id)))return
  await perform(async()=>{
    ensureSaved()
    await saveRecovery()
    const next=await workbenchApi<WritingProject>(base+'/'+encodeURIComponent(id))
    resetRecoveries()
    applyProject(next,'')
    section.value='chapters'
    tasks.value=[];selectedTaskId.value='';selectedFactIds.value=[];instruction.value=''
    await Promise.all([loadTasks(),loadRecovery('profile'),...(chapterId.value?[loadRecovery(chapterId.value)]:[])])
    panel.value=null
  })
}
async function selectChapter(item:WritingChapter,planning=false){
  if(busy.value||dialog.value)return
  if(item.id===chapterId.value&&section.value==='chapters'&&!planning){
    panel.value=null;chapterQuery.value=''
    await nextTick()
    bodyEditor.value?.focus({preventScroll:true})
    return
  }
  if(confirmEdited(()=>void selectChapter(item,planning)))return
  const chapter=project.value?.chapters.find(c=>c.id===item.id)
  if(!chapter)return
  await perform(async()=>{
    ensureSaved()
    chapterId.value=chapter.id
    recoveryStatus.value='';hydrating=true
    draft.title=chapter.title;draft.body=chapter.body
    section.value=planning&&!chapter.body.trim()?'plan':'chapters'
    reviewTab.value='candidate';context.value=null;selectedTaskId.value='';selectedFactIds.value=[]
    panel.value=null
    await nextTick()
    hydrating=false
    await Promise.all([loadTasks(),loadRecovery(chapter.id),...(section.value==='plan'?[loadContext()]:[])])
  })
  await nextTick()
  if(chapterId.value===chapter.id&&!dialog.value&&!panel.value&&section.value==='chapters')bodyEditor.value?.focus({preventScroll:true})
}
function switchSection(value:Section){
  if(busy.value||dialog.value)return
  if(value===section.value){panel.value=null;return}
  if(confirmEdited(()=>switchSection(value)))return
  section.value=value;panel.value=null
  if(value==='plan')void loadContext().catch(e=>error.value=workbenchError(e))
  if(value==='chapters')void nextTick(()=>bodyEditor.value?.focus({preventScroll:true}))
}
async function writeBody(){
  switchSection('chapters')
  if(section.value!=='chapters')return
  notice.value=''
  await nextTick()
  bodyEditor.value?.focus({preventScroll:true})
}
async function editLegacy(field:'characters'|'outline'){
  try{
    ensureSaved()
    switchSection(field)
    await nextTick()
    if(legacyFields.value)legacyFields.value.open=true
    const target=field==='characters'?oldPeople.value:oldOutline.value
    target?.focus()
    target?.scrollIntoView({block:'center'})
  }catch(e){error.value=workbenchError(e)}
}
function goStage(value:string){if(confirmEdited(()=>goStage(value)))return;try{ensureSaved();panel.value=null;if(value==='prepare')section.value='goal';else if(!activeChapter.value){section.value='outline';notice.value='请先建立一个章节。'}else{section.value=value==='plan'?'plan':'chapters';reviewTab.value=value==='review'?'review':value==='confirm'?'memory':'candidate';if(value==='plan')void loadContext().catch(e=>error.value=workbenchError(e))}}catch(e){error.value=workbenchError(e)}}
function openCreation(kind:'project'|'chapter'){if(confirmEdited(()=>openCreation(kind)))return;try{ensureSaved();dialogTitle.value='';dialogGoal.value='';dialog.value=kind;error.value=''}catch(e){error.value=workbenchError(e)}}
async function createProject(){if(!dialogTitle.value.trim())return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(base,{generation:props.generation,request_id:requestId(),title:dialogTitle.value.trim(),goal:dialogGoal.value.trim()});resetRecoveries();applyProject(value);dialog.value=null;panel.value=null;section.value='goal';tasks.value=[];await loadRecovery('profile');notice.value='作品已建立，可手填故事资料或主动生成准备建议。'})}
async function createChapter(){if(!dialogTitle.value.trim())return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(projectPath()+'/chapters',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,title:dialogTitle.value.trim(),body:''});applyProject(value,value.chapters.at(-1)?.id);dialog.value=null;panel.value=null;section.value='plan';tasks.value=[];await loadRecovery(chapterId.value);notice.value='章节已建立。先规划本章要发生什么，也可以直接手写正文。'})}
async function createThreeChapterTemplate(){await perform(async()=>{ensureSaved();if(project.value!.chapters.length)throw new Error('已有章节时请使用新增章节，原目录保持不变。');for(let n=1;n<=3;n++){const value=await write<WritingProject>(projectPath()+'/chapters',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,title:'第 '+n+' 章',body:''});applyProject(value)}profileDraft.chapter_plans=project.value!.chapters.map(c=>({chapter_id:c.id,title:c.title,events:'',character_ids:[],conflict:'',actions:'',hook:''}));section.value='outline';notice.value='前三章已建立。章纲模板尚未保存，请填写后保存。';await loadRecovery('profile')})}
function ensureChapterPlan(){if(!activeChapter.value||currentPlan.value)return;profileDraft.chapter_plans.push({chapter_id:chapterId.value,title:activeChapter.value.title,events:'',character_ids:[],conflict:'',actions:'',hook:''})}
async function saveChapter(){
  if(!activeChapter.value||!draft.title.trim()||pendingWrite.value)return
  await perform(async()=>{
    await saveRecovery()
    const copy=drafts[chapterId.value]
    if(!copy||copy.dismissed||copy.content.title!==draft.title||copy.content.body!==draft.body)
      throw new Error('未能核实本次恢复副本，请保留正文后重试。')
    // 浏览器只持请求标识及恢复记录的时间。正文始终来自对应章节的同一份恢复副本。
    const action={endpoint:chapterPath(),body:{generation:props.generation,request_id:requestId(),expected_revision:copy.base_revision},
      recovery:{projectId:copy.project_id,chapterId:copy.object_id,savedAt:copy.saved_at}}
    rememberPending(action)
    await submitChapter(action,copy)
  })
}
async function submitChapter(action:PendingWrite,copy:RecoveryDraft){
  const target=action.recovery!
  const here=()=>project.value?.id===target.projectId&&chapterId.value===target.chapterId
  let result:ChapterSaved
  try{
    result=await workbenchApi<ChapterSaved>(action.endpoint,{...action.body,title:copy.content.title.trim(),body:copy.content.body||''})
  }catch(e){
    if(e instanceof ApiError&&e.responseComplete){
      rememberPending(null)
      if(e.status===409&&here()){
        refreshAvailable.value=true
        await compareSaved([target.chapterId])
      }
    }
    throw e
  }
  rememberPending(null)
  if(!here()){notice.value='已核对原章节的保存结果，当前编辑保持不变。';return}
  const current=project.value!
  if(result.project_id!==current.id||result.chapter.id!==chapterId.value)throw new Error('保存回执与当前章节不符，请重新打开作品核对。')
  if(result.saved_revision!==result.chapter.revision){
    await compareSaved([target.chapterId])
    notice.value='原请求已保存为修订 '+result.saved_revision+'，之后又有新版本。请核对最新正文和原稿。'
    return
  }
  if(profileDirty.value||dirty.value&&(draft.body!==copy.content.body||draft.title!==copy.content.title)){
    refreshAvailable.value=true
    notice.value='原请求已保存，当前编辑仍保留。请预览最新保存版本再处理差异。'
    return
  }
  if(result.revision!==current.revision+1||activeChapter.value?.revision!==copy.base_revision){
    applyProject(await workbenchApi<WritingProject>(projectPath()))
  }else{
    // 普通保存按稳定 ID 更新单章及复查标记。只有其它写入跨过了本地基线才重新取整部作品。
    current.revision=result.revision;current.updated_at=result.updated_at
    current.can_undo_preparation=result.can_undo_preparation
    const reviews=new Set(result.stale_reviews),confirmations=new Set(result.stale_confirmations),facts=new Set(result.stale_facts)
    for(const ch of current.chapters){
      if(ch.id===result.chapter.id)Object.assign(ch,result.chapter)
      if(ch.review)ch.review.stale=reviews.has(ch.id)
      if(ch.confirmation)ch.confirmation.stale=confirmations.has(ch.id)
    }
    for(const item of current.facts)item.stale=facts.has(item.id)
    const plan=current.chapter_plans.find(p=>p.chapter_id===target.chapterId)
    if(plan&&result.plan_title!==null)plan.title=result.plan_title
    applyProject(current)
  }
  refreshAvailable.value=false
  notifySaved()
  await dismissRecovery(target.chapterId)
  await loadTasks()
  notice.value=chapterSavedNotice
}
async function saveProfile(){
  if(!project.value||!profileDraft.title.trim())return
  await perform(async()=>{
    const current=project.value!,started=session
    const here=()=>!disposed&&started===session&&project.value?.id===current.id
    await saveRecovery()
    if(!here())return
    const content=profileContent()
    const matches=()=>JSON.stringify(profileDraft)===JSON.stringify(content)
    let value:WritingProject
    try{
      value=await write<WritingProject>(projectPath(),{generation:props.generation,request_id:requestId(),expected_revision:current.revision,...content})
    }catch(e){
      if(here()&&e instanceof ApiError&&e.responseComplete&&e.status===409){
        refreshAvailable.value=true
        if(matches()&&!dirty.value)await compareSaved(['profile'])
      }
      throw e
    }
    if(!here())return
    if(!matches()||dirty.value){
      refreshAvailable.value=true
      notice.value='资料已保存。编辑器中还有改动，请对照最新版本后继续。'
      return
    }
    applyProject(value)
    notifySaved()
    await dismissRecovery('profile')
    await loadTasks()
    if(section.value==='plan')await loadContext()
    notice.value=profileSavedNotice
  })
}
async function generate(kind:GenerateKind,resume?:ReadingQuestion,continuation?:ReadingQuestion){
  if(busy.value||taskRunning.value||!project.value)return
  try{ensureSaved();if(kind!=='preparation'&&!activeChapter.value)throw new Error('请先建立章节。');if(kind!=='preparation'&&kind!=='draft'&&!draft.body.trim())throw new Error('请先写好并保存本章正文。');if(status.value?.phase!=='ready')throw new Error('请先启用当前模型。')}catch(e){error.value=workbenchError(e);return}
  if(status.value?.consent_required){queued.value={kind,resume,continuation};dialog.value='online';return}
  await perform(async()=>{const body:Record<string,unknown>={generation:props.generation,request_id:requestId(),expected_revision:kind==='preparation'?project.value!.revision:activeChapter.value!.revision,instruction:resume?.question||instruction.value};if(resume)body.resume_question_id=resume.id;if(kind!=='preparation'){body.kind=kind;body.project_revision=project.value!.revision;if(continuation){body.continue_question_id=continuation.id;body.continue_reviewed_revision=continuation.reviewed_revision}}
    const result=await write<ReadingQuestion>(kind==='preparation'?projectPath()+'/preparation/generate':chapterPath()+'/generate',body)
    submitted(result);selectedTaskId.value=result.id
    if(kind==='preparation')section.value='goal'
    else{
      section.value='chapters'
      reviewTab.value=kind==='review'?'review':kind==='facts'?'memory':'candidate'
    }
    selectedFactIds.value=[];dialog.value=null
    // 只有窄窗使用模态抽屉，宽窗始终可以继续编辑正文。
    focused.value=false;referenceTab.value='assistant'
    if(compact.value)panel.value='assistant'
    else{panel.value=null;rightVisible.value=true}
    await loadTasks()
  })
}
async function consent(){await perform(async()=>{await workbenchApi('/assistant/consent',{generation:props.generation,consent_key:status.value!.consent_key});await loadStatus();dialog.value=null});if(queued.value&&!status.value?.consent_required&&dialog.value!=='online'){const job=queued.value;queued.value=null;await generate(job.kind,job.resume,job.continuation)}}
async function cancelTask(item:ReadingQuestion){await perform(async()=>{await workbenchApi('/questions/'+encodeURIComponent(item.id)+'/cancel',{generation:props.generation});await loadTasks()})}
function openCandidate(kind:'apply-draft'|'candidate-edit'|'preparation'){
  try{
    ensureSaved()
    const item=selectedTask.value
    if(!item)return
    if(item.writing_stale&&kind!=='candidate-edit')throw new Error('候选依据已变化，请保留内容并重新核对。')
    dialogTask.value=clone(item)
    candidateText.value=taskText(item)
    if(kind==='preparation'){
      if(!item.preparation_candidate)throw new Error('准备结果尚未通过结构检查。')
      const candidate=clone(item.preparation_candidate)
      // 局部建议可只引用原有人物。显示被引用的原卡，避免预览时看不到已有的出场关联。
      const references=new Set(candidate.chapter_plans.flatMap(plan=>plan.character_ids))
      const included=new Set(candidate.character_cards.map(card=>card.id))
      for(const card of project.value!.character_cards){
        if(references.has(card.id)&&!included.has(card.id))candidate.character_cards.push(clone(card))
      }
      replaceMissing.value=false
      candidateDraft.value=candidate
    }
    candidateOriginal=candidateValue(kind)
    discardCandidate.value=false
    dialog.value=kind
    error.value=''
  }catch(e){error.value=workbenchError(e)}
}
async function saveCandidate(){const item=dialogTask.value;if(!item||!candidateText.value.trim())return;await perform(async()=>{const saved=await workbenchApi<ReadingQuestion>('/questions/'+encodeURIComponent(item.id)+'/review',{generation:props.generation,expected_updated_at:item.updated_at,text:candidateText.value});selectedTaskId.value=saved.id;dialog.value=null;await loadTasks();notice.value='已保存独立的人工候选版本，原生成内容和结束状态保留。'})}
async function applyDraft(){const item=dialogTask.value;if(!item||!activeChapter.value)return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(chapterPath()+'/apply-draft',{generation:props.generation,request_id:requestId(),question_id:item.id,expected_revision:activeChapter.value!.revision,expected_reviewed_revision:item.reviewed_revision||0});applyProject(value);dialog.value=null;await dismissRecovery(chapterId.value);await loadTasks();notice.value='候选已采用为正文。可继续改稿，尚未确认人物与事件变化。'})}
async function applyPreparation(){
  if(!dialogTask.value||!hasPreparationChanges.value)return
  await perform(async()=>{
    ensureSaved()
    const value=await write<WritingProject>(projectPath()+'/preparation/apply',{
      generation:props.generation,request_id:requestId(),question_id:dialogTask.value!.id,
      expected_revision:project.value!.revision,candidate:clone(candidateDraft.value),
      replace_missing:replaceMissing.value&&preparationDiff.value.removed.length>0,
    })
    applyProject(value);dialog.value=null;await loadTasks()
    notice.value='已采用准备资料。章纲仍是计划，正文保持原样。'
  })
}
async function undoPreparation(){
  if(!project.value?.can_undo_preparation)return
  await perform(async()=>{
    ensureSaved()
    const value=await write<WritingProject>(projectPath()+'/preparation/undo',{
      generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,
    })
    applyProject(value);dialog.value=null;await loadTasks()
    notice.value='已撤回上一次采用，保留现有章节和正文。'
  })
}
function setDecision(id:string,resolution:ReviewDecision['resolution']){decisions[id]={finding_id:id,resolution,note:decisions[id]?.note||''}}
const quoteChoices=ref<{finding:string;offsets:number[]}>()
async function locateQuote(target:ReviewFinding|string,chosen?:number){
  if(profileDirty.value){error.value='请先保存作品资料，再定位正文。';return}
  const finding=typeof target==='string'?undefined:target
  const quote=typeof target==='string'?target:target.quote
  const revision=finding?.chapter_revision??selectedTask.value?.writing_chapter_revision
  const text=draft.body
  error.value='';notice.value='';quoteChoices.value=undefined
  if(finding&&(dirty.value||revision!=null&&revision!==activeChapter.value?.revision)){
    error.value='正文已变化，请重新核对审阅引文。'
    return
  }
  let start=chosen
  if(start===undefined&&finding?.end_offset!=null&&finding.chapter_revision!=null&&
    text.slice(finding.offset,finding.end_offset)===quote)start=finding.offset
  if(start===undefined){
    const hits:number[]=[]
    for(let i=text.indexOf(quote);quote&&i>=0&&hits.length<20;i=text.indexOf(quote,i+1))hits.push(i)
    if(!hits.length){error.value='当前编辑内容中已找不到这段引文，请对照已保存正文或历史修订。';return}
    if(hits.length>1){
      if(finding)quoteChoices.value={finding:finding.id,offsets:hits}
      error.value=finding?'引文出现多次，请按上下文选择位置。':'引文出现多次，请核对完整上下文。'
      return
    }
    start=hits[0]
  }
  if(!text.startsWith(quote,start))return
  section.value='chapters';panel.value=null
  await nextTick()
  const editor=bodyEditor.value
  if(!editor||text!==draft.body)return
  const index=text.slice(0,start).replace(/\r\n?/g,'\n').length,visible=quote.replace(/\r\n?/g,'\n')
  if(editor.value.slice(index,index+visible.length)!==visible){error.value='正文已变化，请重新核对审阅引文。';return}
  editor.focus({preventScroll:true})
  editor.setSelectionRange(index,index+visible.length)
  revealCaret(editor,index,true)
  notice.value='已选中原文，请核对上下文后修改。'
}
async function openReview(){await perform(async()=>{ensureSaved();if(!activeChapter.value?.body.trim())throw new Error('请先写好并保存本章正文。');await loadContext();dialogContext.value=clone(context.value!);const task=selectedTask.value?.task_kind==='writing_review'&&selectedTask.value.status==='completed'?selectedTask.value:tasks.value.filter(t=>t.task_kind==='writing_review'&&t.status==='completed').at(-1);dialogTask.value=task?clone(task):null;useReviewReport.value=!!task;for(const key of Object.keys(decisions))delete decisions[key];const prior=activeChapter.value.review;for(const decision of prior?.question_id===task?.id?prior?.decisions||[]:[])decisions[decision.finding_id]=clone(decision);reviewAcknowledged.value=false;dialog.value='manual-review'})}
async function markReviewed(){if(!dialogContext.value||!activeChapter.value||!reviewAcknowledged.value)return;await perform(async()=>{ensureSaved();const findings=useReviewReport.value?dialogTask.value?.review_findings||[]:[];if(findings.some(f=>!decisions[f.id]))throw new Error('请为每条建议选择“已修改”“忽略”或“保留疑问”。');const value=await write<WritingProject>(chapterPath()+'/review',{generation:props.generation,request_id:requestId(),expected_revision:dialogContext.value!.chapter_revision,dependencies:dialogContext.value!.dependencies,question_id:useReviewReport.value?dialogTask.value?.id||'':'',decisions:findings.map(f=>decisions[f.id])});applyProject(value);dialog.value=null;reviewTab.value='memory';notice.value='人工审阅已记录，可提取资料变化或直接确认本章。'})}
function prepareFacts(){for(const item of factOptions.value)factEdits[item.id]??=clone({...item,kind:item.kind||'fact',character_id:item.character_id||''})}
function toggleFact(id:string){prepareFacts();selectedFactIds.value=selectedFactIds.value.includes(id)?selectedFactIds.value.filter(v=>v!==id):[...selectedFactIds.value,id]}
async function openConfirm(){await perform(async()=>{ensureSaved();if(!activeChapter.value?.review||activeChapter.value.review.stale)throw new Error('请先完成人工审阅，再确认本章。');await loadContext();dialogContext.value=clone(context.value!);const task=selectedTask.value;if(selectedFactIds.value.length&&(!task||task.task_kind!=='writing_facts'||task.writing_stale))throw new Error('所选资料候选的依据已变化，请重新提取或取消选择。');prepareFacts();dialogTask.value=selectedFactIds.value.length?clone(task!):null;confirmAcknowledged.value=false;dialog.value='confirm'})}
async function confirmChapter(){if(!dialogContext.value||!confirmAcknowledged.value)return;await perform(async()=>{ensureSaved();const value=await write<WritingProject>(chapterPath()+'/confirm',{generation:props.generation,request_id:requestId(),expected_revision:dialogContext.value!.chapter_revision,dependencies:dialogContext.value!.dependencies,question_id:dialogTask.value?.id||'',selected_ids:selectedFactIds.value,edited_facts:selectedFactIds.value.map(id=>({id,text:factEdits[id].text,quote:factEdits[id].quote,kind:factEdits[id].kind||'fact',character_id:factEdits[id].character_id||''}))});applyProject(value);dialog.value=null;selectedFactIds.value=[];await loadTasks();notice.value='本章正文与所选资料已一起确认。现在可以继续下一章。'})}
async function nextChapter(){try{ensureSaved();if(!activeChapter.value?.confirmation||activeChapter.value.confirmation.stale)throw new Error('请先确认当前正文与资料。');const next=project.value!.chapters[project.value!.chapters.findIndex(c=>c.id===chapterId.value)+1];if(next)await selectChapter(next,true);else openCreation('chapter')}catch(e){error.value=workbenchError(e)}}
async function selectRevision(revision:number){
  const url=chapterPath(),serial=historySequence
  historyRevision.value=revision
  selectedRevision.value=undefined
  const item=revisions.value.find(row=>row.revision===revision)
  if(!item)return false
  const result=item.error?{revision,body:'',error:item.error}:
    await workbenchApi<ChapterRevision>(url+'/revisions/'+revision)
  if(disposed||serial!==historySequence||!project.value||chapterPath()!==url||historyRevision.value!==revision)return false
  if(result.revision!==revision)throw new Error('历史修订号不一致，请重新打开历史核对。')
  selectedRevision.value=result
  if(result.error)item.error=result.error
  return true
}
async function showRevisions(requested?:number){
  if(!activeChapter.value)return
  await perform(async()=>{
    if(requested===undefined&&!await listVersions())return
    const revision=requested??revisions.value.find(item=>!item.error)?.revision??revisions.value[0]?.revision
    if(revision!==undefined&&!await selectRevision(revision))return
    dialog.value='history'
  })
}
async function focusRestoredBody(){
  const id=chapterId.value,original=activeChapter.value?.body||''
  // 等待抽屉和对话框交还焦点、旧章节定位完成，再定位本次恢复的首处差异。
  await nextTick()
  await nextTick()
  const editor=bodyEditor.value
  if(!editor||disposed||chapterId.value!==id||dialog.value||panel.value)return
  const source=original.replace(/\r\n?/g,'\n'),restored=editor.value
  let pos=0
  while(pos<source.length&&source[pos]===restored[pos])pos++
  if(pos===source.length&&pos===restored.length)pos=0
  if(pos>0&&/[\uDC00-\uDFFF]/.test(restored.charAt(pos)))pos--
  editor.focus({preventScroll:true})
  editor.setSelectionRange(pos,pos)
  revealCaret(editor,pos,true)
}
function useHistory(){
  const item=selectedRevision.value
  if(!item||item.error||!activeChapter.value||item.revision!==historyRevision.value||
    busy.value||pendingWrite.value||refreshAvailable.value)return
  try{
    ensureSaved()
    draft.body=item.body
    section.value='chapters'
    returnFocus=null;dialog.value=null;panel.value=null
    notice.value=dirty.value?'历史正文已放入编辑器，请核对后保存。':'此版本与已保存的正文一致。'
    void focusRestoredBody()
  }catch(e){error.value=workbenchError(e)}
}
function profileDescription(value:Partial<DraftContent>){
  const cards=value.character_cards||[]
  // 两栏沿用同一人物顺序，重名、改名或只在一侧存在时也能核对身份。
  const both=[...(project.value?.character_cards||[]),...(recoveryRecord.value?.content.character_cards||[])]
  const order=[...new Set(both.map(c=>c.id))]
  const name=(id:string)=>{
    const card=cards.find(c=>c.id===id)
    if(!card)return '已移除人物'
    const label=card.name.trim()||'未命名人物'
    const ambiguous=!card.name.trim()||both.some(c=>c.id!==id&&c.name.trim()===label)
    return ambiguous?label+'（人物卡 '+(order.indexOf(id)+1)+'）':label
  }
  const chapters=project.value?.chapters||[]
  const titles=new Map<string,number>()
  for(const chapter of chapters)titles.set(chapter.title,(titles.get(chapter.title)||0)+1)
  const plans=(value.chapter_plans||[]).map(p=>{
    const people=p.exclude_characters?'不引用人物':p.character_ids?.length?p.character_ids.map(name).join('、'):'沿用全部人物'
    const index=chapters.findIndex(ch=>ch.id===p.chapter_id)
    const official=chapters[index]?.title||'原章节已移除'
    const chapterLabel=(titles.get(official)||0)>1?official+'（目录第 '+(index+1)+' 项）':official
    return [chapterLabel,'计划标题：'+p.title,'出场人物：'+people,'事件：'+p.events,'冲突：'+p.conflict,'行动：'+p.actions,'结尾：'+p.hook].join('\n')
  })
  return ['作品：'+(value.title||''),'将旧资料用作参考：'+(value.use_legacy_reference?'开启':'关闭'),
    '逐章章纲：\n'+plans.join('\n\n'),'故事方向：\n'+(value.goal||''),'世界设定：\n'+(value.setting||''),
    '人物卡：\n'+cards.map(c=>[name(c.id),'别名：'+c.aliases,'角色：'+c.role,'目标：'+c.goal,'秘密：'+c.secret,'知情范围：'+c.knowledge].join('\n')).join('\n\n'),
    '旧人物资料：\n'+(value.characters||''),'旧章纲：\n'+(value.outline||'')].join('\n\n')
}
const confirmingIgnore=ref(false),ignoreButton=ref<HTMLButtonElement>()
function openRecovery(id:string){
  confirmingIgnore.value=false
  recoveryTarget.value=id;dialog.value='recovery'
}
async function confirmIgnore(confirm:boolean){
  if(busy.value)return
  confirmingIgnore.value=confirm
  await nextTick()
  if(confirm)keepEditing.value?.focus()
  else ignoreButton.value?.focus()
}
async function restoreRecovery(){
  const saved=recoveryRecord.value
  if(!saved||pendingWrite.value||refreshAvailable.value||saved.project_id!==project.value?.id)return
  await perform(async()=>{
    ensureSaved()
    if(saved.object_id==='profile'){
      Object.assign(profileDraft,Object.fromEntries(Object.keys(emptyProfile())
        .filter(key=>key in saved.content).map(key=>[key,clone((saved.content as unknown as Record<string,unknown>)[key])])))
      section.value='goal'
    }else{
      const chapter=project.value!.chapters.find(c=>c.id===saved.object_id)
      if(!chapter)throw new Error('恢复草稿对应的章节已不存在。')
      chapterId.value=chapter.id;context.value=null
      draft.title=saved.content.title;draft.body=saved.content.body||''
      section.value='chapters';reviewTab.value='candidate'
    }
    draftSeen[saved.object_id]=true
    returnFocus=null;dialog.value=null;panel.value=null
    notice.value='已恢复到编辑器。请核对后保存，正式版本仍保留。'
    scheduleRecovery()
    if(saved.object_id!=='profile')await loadTasks()
  })
  if(saved.object_id!=='profile'&&!dialog.value)await focusRestoredBody()
}
async function keepSaved(){await perform(async()=>{await dismissRecovery(recoveryTarget.value);dialog.value=null;notice.value='已忽略这份恢复副本，已保存的版本和编辑器内容均未改动。'})}
async function loadExport(){if(!project.value)return;exportPreview.value=null;exportPreview.value=await workbenchApi<WritingExport>(projectPath()+'/export?format='+exportFormat.value+(exportScope.value==='chapter'?'&chapter_id='+encodeURIComponent(chapterId.value):''))}
async function openExport(){await perform(async()=>{exportScope.value=activeChapter.value?'chapter':'book';await loadExport();dialog.value='export'})}
async function changeExport(){await perform(loadExport)}
async function downloadExport(){const result=exportPreview.value;if(!result)return;await perform(async()=>{let saved:string|null|boolean;if(window.__TAURI__)saved=await native<string|null>('save_markdown_export',{filename:result.filename,body:result.content,format:result.format});else{const url=URL.createObjectURL(new Blob([result.content],{type:result.format==='md'?'text/markdown;charset=utf-8':'text/plain;charset=utf-8'})),link=document.createElement('a');link.href=url;link.download=result.filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);saved=true}if(saved){
    dialog.value=null
    notice.value=(typeof saved==='string'?'正文已保存为「'+saved.split(/[\\/]/).pop()+'」。':'已发起正文下载，请在浏览器中查看。')+'未采用候选未加入导出。'
  }else{dialog.value=null;notice.value='已取消导出。'}})}
function knownExcerpt(item:WritingReference){
  return project.value?.references.find(r=>sameExcerpt(item,r)&&r.offset!=null&&r.offset===item.offset&&r.end_offset===item.end_offset)
}
function legacyExcerpt(item:WritingReference){
  return project.value?.references.find(r=>sameExcerpt(item,r)&&(r.offset==null||r.end_offset==null))
}
function openReferences(){
  incomingChoices.value=incoming.value.filter(r=>knownExcerpt(r)||!legacyExcerpt(r)).map(r=>r.id)
  dialog.value='reference'
}
async function addReferences(){
  await perform(async()=>{
    ensureSaved()
    const messages:string[]=[]
    for(const reference of incoming.value.filter(item=>incomingChoices.value.includes(item.id))){
      const existing=knownExcerpt(reference)
      const value=await write<WritingProject>(projectPath()+'/references',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,reference})
      applyProject(value)
      if(existing)messages.push(existing.enabled?'这段摘录已添加，未重复保存。':'已重新启用原摘录。')
      else messages.push('已保存独立阅读参考。')
    }
    incoming.value=[];incomingChoices.value=[];emit('referencesConsumed');dialog.value=null;section.value='references'
    notice.value=[...new Set(messages)].join('')+'未写入作品事实或正式设定。'
  })
}
async function toggleReference(reference:WritingReference){await perform(async()=>{ensureSaved();applyProject(await write<WritingProject>(projectPath()+'/references',{generation:props.generation,request_id:requestId(),expected_revision:project.value!.revision,reference:{...reference,enabled:!reference.enabled}}));notice.value='参考使用状态已保存。'})}
async function retryPending(){
  const value=pendingWrite.value;if(!value)return
  await perform(async()=>{
    if(value.recovery){
      const {projectId,chapterId:id,savedAt}=value.recovery
      const copy=await workbenchApi<RecoveryDraft|null>(base+'/'+encodeURIComponent(projectId)+'/drafts/'+encodeURIComponent(id))
      if(!copy||copy.saved_at!==savedAt||copy.project_id!==projectId||copy.object_id!==id||copy.generation!==props.generation||
        copy.base_revision!==value.body.expected_revision||copy.dismissed){
        rememberPending(null)
        refreshAvailable.value=true
        throw new Error('原请求的恢复副本已变化，未重复提交。请对照最新保存版本核对。')
      }
      await submitChapter(value,copy)
      return
    }
    const preserveEditing=dirty.value||profileDirty.value
    if(preserveEditing)await saveRecovery()
    const result=await write<WritingProject|ReadingQuestion>(value.endpoint,value.body)
    if('chapters'in result){
      const otherProject=project.value&&project.value.id!==result.id&&value.endpoint!==base
      if(preserveEditing||otherProject){
        const index=projects.value.findIndex(item=>item.id===result.id)
        if(index<0)projects.value.unshift(result);else projects.value[index]=result
        // 不切换作品，也不能把另一部作品的草稿或恢复副本带到操作结果上。
        if(otherProject){notice.value='已核对《'+result.title+'》的操作，当前作品未切换。';return}
        refreshAvailable.value=true
      }else applyProject(result)
      dialog.value=null
    }else selectedTaskId.value=result.id
    await loadTasks()
    notice.value=preserveEditing?'请求结果已核对，当前编辑与原版本依据仍保留。可预览最新保存内容后再处理差异。':'已核对上次请求的结果。'
  })
}
async function compareSaved(objects:string[]){
  const started=session,id=project.value?.id
  const before=JSON.stringify([profileDraft,chapterId.value,draft])
  const latest=await workbenchApi<WritingProject>(projectPath())
  if(disposed||started!==session||project.value?.id!==id||latest.id!==id)return
  if(before!==JSON.stringify([profileDraft,chapterId.value,draft])){
    refreshAvailable.value=true
    throw new Error('对照期间编辑内容发生了变化，已保留当前输入。请重新预览。')
  }
  applyProject(latest);refreshAvailable.value=false
  for(const objectId of objects)draftSeen[objectId]=false
  if(objects.length)openRecovery(objects[0])
  notice.value='已读取最新保存版本。原编辑仍在恢复副本中，请先对照后决定。'
}
async function previewLatestSaved(){
  await perform(async()=>{
    const objects=[...(profileDirty.value?['profile']:[]),...(dirty.value?[chapterId.value]:[])]
    await saveRecovery()
    await compareSaved(objects)
  })
}
function discardChanges(){
  if(dialog.value==='leave'){
    pendingNavigation=undefined
    panel.value=null
    if(dirty.value)returnFocus=bodyEditor.value||null
  }
  discardCandidate.value=false;dialog.value=null;queued.value=null;error.value=''
}
function continueCandidate(){
  discardCandidate.value=false
  void nextTick(()=>{
    const panel=dialogElement.value
    if(panel)(panel.querySelector<HTMLElement>('textarea:not(:disabled)')||panel).focus({preventScroll:true})
  })
}
function closeDialog(){
  if(busy.value)return
  if(dialog.value==='recovery'&&confirmingIgnore.value){void confirmIgnore(false);return}
  if(discardCandidate.value){continueCandidate();return}
  if(!pendingPreparation.value&&(dialog.value==='preparation'||dialog.value==='candidate-edit')&&candidateValue(dialog.value)!==candidateOriginal){
    discardCandidate.value=true
    void nextTick(()=>keepEditing.value?.focus())
    return
  }
  discardChanges()
}
function cycleFocus(event:KeyboardEvent,container:HTMLElement){
  const controls=Array.from(container.querySelectorAll<HTMLElement>('button,input,textarea,select,summary,[tabindex]'))
    // WebView2 会为已折叠 details 中的按钮返回布局框，实际可聚焦的只有 summary。
    .filter(el=>el.tabIndex>=0&&!el.matches(':disabled')&&el.getClientRects().length&&!el.closest('details:not([open]) > :not(summary)'))
  const first=controls[0],last=controls.at(-1)
  if(!first){event.preventDefault();container.focus();return}
  if(document.activeElement===container||document.activeElement===(event.shiftKey?first:last)){
    event.preventDefault()
    const next=event.shiftKey?last:first
    next?.focus()
  }
}
function drawerKeyboard(event:KeyboardEvent){
  if(!panel.value||dialog.value||event.defaultPrevented||event.isComposing||event.keyCode===229)return
  if(event.key==='Escape'){
    event.preventDefault();event.stopPropagation();panel.value=null
  }else if(event.key==='Tab')cycleFocus(event,event.currentTarget as HTMLElement)
}
function modalKeyboard(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229){event.stopPropagation();return}
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeDialog();return}
  if(event.key==='Tab'&&dialogElement.value)cycleFocus(event,dialogElement.value)
  if(event.key==='Enter'&&event.target instanceof HTMLInputElement&&(dialog.value==='project'||dialog.value==='chapter')){
    event.preventDefault()
    if(!busy.value)void(dialog.value==='project'?createProject():createChapter())
  }
}
watch(dialog,async(value,previous)=>{
  if(value){
    if(!previous)returnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null
    await nextTick()
    if(value!==dialog.value||disposed)return
    if(value==='project'||value==='chapter')firstInput.value?.focus({preventScroll:true})
    else if(value==='leave')keepEditing.value?.focus({preventScroll:true})
    else dialogElement.value?.focus({preventScroll:true})
  }else{
    await nextTick()
    if(dialog.value||disposed)return
    if(returnFocus?.isConnected)returnFocus.focus({preventScroll:true})
    // 异步请求期间入口可能被禁用，关闭内层弹窗后仍应能用 Esc 收起抽屉。
    if(panel.value&&(!document.activeElement||document.activeElement===document.body))focusDrawer(panel.value)
    returnFocus=null
  }
})
watch(tasksForView,value=>{if(!value.some(item=>item.id===selectedTaskId.value))selectedTaskId.value=value.at(-1)?.id||''})
watch(()=>selectedTask.value?.id,()=>{quoteChoices.value=undefined;selectedFactIds.value=[];for(const key of Object.keys(factEdits))delete factEdits[key];prepareFacts()})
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
async function openLastProject(){
  const last=writingLocations(props.generation)[0]
  const selected=projects.value.find(p=>p.id===(props.initialProjectId||last?.project))
  if(props.initialProjectId&&!selected)throw new Error('原作品不在当前书库中，请返回作品列表重新选择。')
  const target=selected||projects.value[0]
  const work=await workbenchApi<WritingProject>(base+'/'+encodeURIComponent(target.id))
  if(props.initialChapterId&&!work.chapters.some(chapter=>chapter.id===props.initialChapterId))
    throw new Error('原章节已不在目录中，请返回作品列表重新选择。')
  applyProject(work,props.initialChapterId)
}
// WebView2 的原生编辑区与普通 div 对硬换行、逐段缩进的折行结果不同。
// 只在重排和定位时临时测量同宽的 textarea，不改正文、选区和原生撤销栈。
function revealCaret(editor:HTMLTextAreaElement,index:number,center=false){
  if(!editor.clientWidth||!editor.clientHeight||editor.scrollHeight<=editor.clientHeight)return
  const style=getComputedStyle(editor),line=parseFloat(style.lineHeight)
  const mirror=editor.cloneNode(false) as HTMLTextAreaElement
  mirror.inert=true
  mirror.removeAttribute('aria-label')
  mirror.style.cssText='position:fixed;inset:0 auto auto 0;visibility:hidden;pointer-events:none;box-sizing:border-box;height:1px;min-height:0;overflow:hidden'
  // clientWidth 已扣除当前滚动条，测量副本不再占用一条滚动槽。
  mirror.style.width=editor.clientWidth+'px'
  mirror.value=editor.value.slice(0,index)+'\u200b'
  editor.after(mirror)
  try{
    const row=mirror.scrollHeight-parseFloat(style.paddingBottom)-line
    if(center||row<editor.scrollTop||row+line>editor.scrollTop+editor.clientHeight){
      const leading=Math.floor(editor.clientHeight/3/line)
      editor.scrollTop=Math.max(0,row-leading*line-parseFloat(style.paddingTop))
    }
  }finally{mirror.remove()}
}
watch(bodyEditor,(editor,_,cleanup)=>{
  if(!editor)return
  let width=editor.clientWidth,height=editor.clientHeight,frame=0,atEnd=false
  // 点过工具栏后缩窗仍跟住刚写完的末行。手动上滚查看前文时不要拉回章末。
  const trackEnd=()=>{
    if(width!==editor.clientWidth||height!==editor.clientHeight)return
    atEnd=editor.scrollHeight-editor.scrollTop-height<=parseFloat(getComputedStyle(editor).lineHeight)+8
  }
  trackEnd()
  editor.addEventListener('scroll',trackEnd)
  editor.addEventListener('blur',trackEnd)
  const observer=new ResizeObserver(()=>{
    if(width===editor.clientWidth&&height===editor.clientHeight)return
    width=editor.clientWidth;height=editor.clientHeight
    cancelAnimationFrame(frame)
    frame=requestAnimationFrame(()=>{
      if(editor!==bodyEditor.value)return
      if(editor.selectionStart===editor.value.length){
        if(atEnd)editor.scrollTop=editor.scrollHeight
      }else if(document.activeElement===editor)revealCaret(editor,editor.selectionEnd)
      trackEnd()
    })
  })
  observer.observe(editor)
  cleanup(()=>{
    observer.disconnect();cancelAnimationFrame(frame)
    editor.removeEventListener('scroll',trackEnd)
    editor.removeEventListener('blur',trackEnd)
  })
},{flush:'post'})
async function restoreEditorPosition(){
  const id=chapterId.value,work=project.value?.id
  await nextTick()
  const editor=bodyEditor.value
  if(!editor||disposed||project.value?.id!==work||chapterId.value!==id||editor.selectionStart!==editor.selectionEnd)return
  const last=writingLocations(props.generation).find(p=>p.project===project.value?.id&&p.chapter===id)
  const caret=Math.max(0,Math.min(editor.value.length,last?.caret||0))
  editor.setSelectionRange(caret,caret)
  editor.scrollTop=last?.scroll||0
  if(caret)revealCaret(editor,caret)
  // 前一个编辑区的位置已保存。新章就绪后立刻更新续写目标，避免意外重载仍指向上一章。
  rememberLocation(work,id)
}
// Vue 复用同一个正文输入框。更新它之前读取原章节，更新后再还原新章节。
watch([()=>project.value?.id,chapterId,section,loading],(_,[previousId,previousChapter,previousSection,wasLoading])=>{
  if(!project.value||loading.value)return
  if(!wasLoading&&previousId&&previousChapter&&previousSection==='chapters'&&bodyEditor.value){
    rememberLocation(previousId,previousChapter)
  }
  if(section.value==='chapters')void restoreEditorPosition()
})
async function flush(){
  if(busy.value)throw new Error('写作操作还未完成，请稍候。')
  if(dialog.value)throw new Error('请先完成或关闭写作对话框。')
  rememberLocation()
  await saveRecovery()
  ensureSaved()
}
async function close(){
  if(confirmEdited(()=>void close()))return
  try{await flush();emit('close',project.value?.id)}catch(e){error.value=workbenchError(e)}
}
watch(()=>props.generation,()=>{
  ++session;++statusSequence;++contextSequence;++historySequence
  resetTasks();clearTimeout(statusTimer);clearTimeout(autosaveTimer)
  status.value=undefined;tasks.value=[];project.value=null;projects.value=[];chapterId.value=''
  pendingWrite.value=null;refreshAvailable.value=false;pendingNavigation=undefined
  resetRecoveries();dialog.value=null;panel.value=null;error.value=changedLibrary
},{flush:'sync'})
const projectFailed=ref(false)
async function loadStudio(){
  loading.value=true;projectFailed.value=false;error.value=''
  try{
    const raw=localStorage.getItem(pendingKey())
    if(raw){
      const value=JSON.parse(raw)
      if(typeof value?.endpoint==='string'&&value.endpoint.startsWith(base)&&value.body?.generation===props.generation)pendingWrite.value=value
    }
    projects.value=await workbenchApi<ProjectSummary[]>(base)
    if(projects.value[0]){
      await openLastProject()
      await Promise.all([loadTasks(),loadRecovery('profile'),...(chapterId.value?[loadRecovery(chapterId.value)]:[])])
    }
    await loadStatus()
  }catch(e){projectFailed.value=!project.value;error.value=workbenchError(e)}
  finally{loading.value=false}
}
onMounted(loadStudio)
onUnmounted(()=>{disposed=true;++session;pendingNavigation=undefined;clearTimeout(statusTimer);clearTimeout(autosaveTimer)})
defineExpose({flush})
</script>
<template>
<section ref="studio" class="writing-studio" :class="{'is-focused':focused}" :inert="!!dialog" aria-label="个人原创写作" @keydown="editorShortcut">
  <header class="writing-top">
    <div class="writing-work">
      <button class="writing-return" aria-label="返回上一页" title="返回上一页" :disabled="busy" @click="close">
        <ArrowLeft/><span>{{focused?'返回':sourceBookId?'返回阅读':'返回作品'}}</span>
      </button>
      <h1 :title="project?.title">{{project?.title||'原创写作'}}<span v-if="focused&&chapterNumber"> · 第 {{chapterNumber}} 章</span></h1>
    </div>
    <div class="writing-tools" v-if="project">
      <template v-if="section==='chapters'&&activeChapter">
        <button title="撤销正文输入　Ctrl + Z" aria-label="撤销正文输入" :disabled="busy||pendingChapter||draft.body===activeChapter.body" @mousedown.prevent @click="undoBody"><Undo2/><span>撤销</span></button>
        <button title="写作字体" aria-label="写作字体" :aria-expanded="typesetting" @click="typesetting=!typesetting"><Type/><span>字体</span></button>
      </template>
      <button ref="libraryToggle" title="章节目录与作品资料" aria-label="切换章节目录" aria-controls="writing-library"
        :aria-expanded="showLibrary" :disabled="loading||busy" @click="togglePane('library')"><PanelLeft/><span>章节</span></button>
      <button v-if="section==='chapters'&&activeChapter" :title="focused?'退出专注写作  Esc':'专注写作'"
        :aria-label="focused?'退出专注写作':'专注写作'" :aria-pressed="focused" :disabled="loading" @click="toggleFocus">
        <component :is="focused?Minimize2:Maximize2"/><span>{{focused?'退出专注':'专注写作'}}</span>
      </button>
      <button v-else-if="activeChapter && section!=='plan'" aria-label="返回正文" :title="'返回正文 · '+activeChapter.title"
        :disabled="busy" @click="writeBody"><PenLine/><span>正文</span></button>
      <button aria-label="导出" title="导出已保存正文" :disabled="busy" @click="openExport"><Download/><span>导出</span></button>
      <button ref="assistantToggle" title="人物、章纲、历史与助手" aria-label="切换写作资料" aria-controls="writing-assistant"
        :aria-expanded="showReference" :disabled="loading||busy" @click="togglePane('assistant')"><PanelRight/><span>素材</span></button>
    </div>
  </header>
  <div class="writing-typebar" v-if="typesetting&&activeChapter&&section==='chapters'" role="group" aria-label="正文显示设置">
    <button v-for="(label,key) in writingFonts" :key="key" :aria-pressed="writingFace===key" @click="writingFace=key">{{label}}</button>
    <button :disabled="writingSize<=16" aria-label="减小正文字号" @click="writingSize--">−</button>
    <span>{{writingSize}}</span>
    <button :disabled="writingSize>=32" aria-label="增大正文字号" @click="writingSize++">+</button>
    <button aria-label="关闭字体设置" @click="typesetting=false"><X/></button>
  </div>
  <p v-if="error&&!pendingWrite" class="writing-feedback is-error" role="alert">{{error}}</p>
  <p v-if="notice&&!isSaveNotice" class="writing-feedback" role="status">{{notice}}</p>
  <p v-if="pendingWrite&&!busy" class="writing-feedback" role="alert">{{error||'有一条写入结果未确认。'}}<button :disabled="busy" @click="retryPending">核对并重试原请求</button></p>
  <p v-if="refreshAvailable" class="writing-feedback">当前编辑的原版本依据保持不变。<button :disabled="busy" @click="previewLatestSaved">预览最新保存版本与当前编辑</button></p>
  <p v-if="incoming.length" class="writing-feedback">从阅读器带来 {{incoming.length}} 项参考。<button :disabled="busy||!project" @click="openReferences">选择并预览参考</button><small v-if="!project">先建立或选择一部作品</small></p>
  <p v-for="[key,record] in availableRecoveries" :key="key" class="writing-feedback">找到{{key==='profile'?'作品资料':project?.chapters.find(c=>c.id===key)?.title||'章节'}}的未保存编辑（{{workbenchTime(record!.saved_at)}}）。<button :disabled="busy" @click="openRecovery(key)">预览恢复差异</button></p>
  <div v-if="loading" class="writing-empty" role="status">正在读取作品资料…</div>
  <div v-else-if="projectFailed" class="writing-empty"><h2>作品资料未能加载</h2><button @click="loadStudio"><RefreshCw/>重新读取</button></div>
  <div v-else-if="!project" class="writing-empty"><PenLine/><h2>从自己的故事开始</h2><p>准备人物与章纲，写一章，改一章，再确认发生了什么。可以完全手写，也可以让模型给出候选。</p><button class="primary" @click="openCreation('project')"><Plus/>创建第一部作品</button></div>
  <template v-else>

    <div class="writing-columns" :class="{'no-library':!showLibrary,'no-reference':!showReference}">
      <button v-if="panel" tabindex="-1" class="writing-panel-scrim" aria-label="关闭辅助面板" @click="panel=null"/>
      <aside ref="library" id="writing-library" class="writing-library" :class="{'is-open':panel==='library'}"
        aria-label="作品与章节" :role="panel==='library'?'dialog':undefined" @keydown="drawerKeyboard">
        <div class="writing-panel-title"><strong>作品与章节</strong><button class="writing-icon" aria-label="关闭作品目录" @click="panel=null"><X/></button></div>

        <div class="writing-chapter-heading"><div><strong>章节目录</strong><span>{{project.chapters.length}} 章</span></div><button class="writing-add-chapter" aria-label="新建章节" :disabled="busy" @click="openCreation('chapter')"><Plus/><span>新建</span></button></div>
        <div v-if="project.chapters.length" class="writing-chapter-search">
          <Search aria-hidden="true"/>
          <input ref="chapterSearch" v-model="chapterQuery" type="search" aria-label="查找章节" placeholder="查找章节"
            title="查找章节  Ctrl + F" aria-keyshortcuts="Control+F" @keydown="searchChapterKey">
          <button v-if="chapterQuery" class="writing-icon" aria-label="清空章节搜索" @click="chapterQuery='';chapterSearch?.focus()"><X/></button>
        </div>
        <div class="writing-chapters" @keydown.up="moveChapter" @keydown.down="moveChapter" aria-label="章节列表">
          <template v-for="item in matchingChapters" :key="item.id">
            <button
              :class="{active:chapterId===item.id&&(section==='chapters'||section==='plan')}"
              :aria-current="chapterId===item.id?'true':undefined" :title="item.title" :disabled="busy" @click="selectChapter(item)">
              <strong>{{item.id===chapterId && section==='chapters'&&draft.title.trim()?draft.title:item.title}}</strong>
              <span v-if="chapterId===item.id" class="chapter-dot" :class="{'is-edited':dirty}" :title="dirty?'本章有未保存修改':chapterStatus(item)"/>
            </button>
            <nav v-if="chapterId===item.id&&section==='chapters'&&!chapterQuery.trim()&&draftStats.stops.length"
              class="writing-paragraphs" aria-label="本章段落">
              <button v-for="part in draftStats.stops" :key="part.index" :disabled="busy"
                :title="'定位到第 '+part.index+' 段 · '+part.lead" :aria-label="'定位到第 '+part.index+' 段'"
                @click="jumpParagraph(part.start)"><span>{{part.lead}}</span></button>
            </nav>
          </template>
          <p v-if="!project.chapters.length" class="writing-muted">还没有章节。</p>
          <p v-else-if="!matchingChapters.length" class="writing-muted" role="status">没有匹配的章节。</p>
        </div>
        <details class="ink-sections" :open="section!=='chapters' && section!=='plan'">
          <summary>作品资料</summary>
          <div class="writing-project-picker"><AppSelect :model-value="project.id" :options="projectOptions" label="当前作品" searchable :disabled="busy" @update:model-value="openProject($event)"/><button class="writing-icon" aria-label="新建作品" :disabled="busy" @click="openCreation('project')"><Plus/></button></div>
          <nav class="writing-material-nav" aria-label="作品资料">
            <button v-for="item in sections" :key="item.value" :class="{active:section===item.value}" :aria-current="section===item.value?'page':undefined" :disabled="busy" @click="switchSection(item.value)">
              <component :is="item.icon"/>{{item.label}}
            </button>
          </nav>
        </details>
      </aside>
      <main class="writing-editor" :inert="compact&&!!panel">
        <template v-if="preparationSection"><header class="writing-section-header"><div><h2>{{sections.find(s=>s.value===section)?.label}}</h2><p>助手建议只在预览并采用后写入资料。</p></div><button class="primary" :disabled="busy||!profileDirty||!profileDraft.title.trim()" title="保存资料  Ctrl + S" aria-keyshortcuts="Control+S" @click="saveProfile"><Save/>保存资料</button></header><div class="writing-profile">
          <div v-if="project.can_undo_preparation" class="writing-inline-actions preparation-undo">
            <button :disabled="busy||dirty||profileDirty||!!pendingWrite" @click="dialog='undo-preparation'">撤回上一次采用</button>
            <span class="writing-muted">只撤回准备资料，保留现有章节和正文。</span>
          </div>
          <label v-if="section==='goal'">作品名称<input v-model="profileDraft.title" maxlength="200" :disabled="busy"/></label><div v-if="section==='outline'&&!project.chapters.length" class="writing-inline-actions"><button :disabled="busy||profileDirty" @click="createThreeChapterTemplate">建立前三章模板</button><button :disabled="busy" @click="openCreation('chapter')">建立一个章节</button></div><WritingPreparationEditor v-model="preparation" :section="section as 'goal'|'setting'|'characters'|'outline'" :chapters="project.chapters" :disabled="busy"/><details v-if="project.characters||project.outline||profileDraft.characters||profileDraft.outline" ref="legacyFields" class="writing-legacy"><summary>保留的旧人物资料与旧章纲</summary><p>原文仍可编辑。选择作为参考后才用于新生成；不会自动转换成结构化卡片或已发生事实。</p><label class="writing-check"><input v-model="profileDraft.use_legacy_reference" type="checkbox" :disabled="busy"/>明确将旧资料用作参考</label><label>旧人物原文<textarea ref="oldPeople" v-model="profileDraft.characters" rows="5" maxlength="20000" :disabled="busy"/></label><label>旧章纲原文<textarea ref="oldOutline" v-model="profileDraft.outline" rows="5" maxlength="30000" :disabled="busy"/></label></details></div></template>
        <template v-else-if="section==='plan'&&activeChapter">
          <header class="writing-section-header">
            <div><h2>本章规划</h2><p class="writing-plan-name" :title="activeChapter.title">{{activeChapter.title}}</p></div>
            <div class="writing-inline-actions">
              <button :disabled="busy||profileDirty||!!pendingWrite" :title="profileDirty?'先保存规划，再写正文':undefined" @click="writeBody"><PenLine/>写正文</button>
              <button class="primary" :disabled="busy||!profileDirty" title="保存规划  Ctrl + S" aria-keyshortcuts="Control+S" @click="saveProfile">保存规划</button>
            </div>
          </header>
          <div class="writing-profile"><button v-if="!currentPlan" :disabled="busy" @click="ensureChapterPlan">添加本章规划</button><fieldset v-else class="writing-preparation-fields" :disabled="busy"><div class="writing-form-grid"><label class="writing-wide">本章事件<textarea v-model="currentPlan.events" rows="4" maxlength="6000"/></label><WritingCharacters :plan="currentPlan" :cards="profileDraft.character_cards"/><label>冲突<textarea v-model="currentPlan.conflict" rows="3" maxlength="3000"/></label><label>人物行动<textarea v-model="currentPlan.actions" rows="3" maxlength="4000"/></label><label class="writing-wide">结尾悬念<textarea v-model="currentPlan.hook" rows="3" maxlength="2000"/></label></div></fieldset><details class="writing-context"><summary>查看本章将使用的已保存资料</summary><p v-for="warning in context?.warnings||[]" :key="warning" class="writing-stale">{{warning}}</p><pre>{{context?.context||'保存规划后可重新打开查看。'}}</pre></details></div></template>
        <template v-else-if="section==='facts'"><header class="writing-section-header"><div><h2>已确认资料</h2><p>来源变化后提示复查；过期资料不会作为有效前情。</p></div></header><div class="writing-confirmed-list"><article v-for="fact in project.facts" :key="fact.id"><small>{{memoryLabels[fact.kind||'fact']}} · {{project.chapters.find(c=>c.id===fact.chapter_id)?.title}}<b v-if="fact.stale"> · 需复查</b></small><p>{{fact.text}}</p><blockquote>{{fact.quote}}</blockquote></article><p v-if="!project.facts.length" class="writing-muted">尚无确认资料。完成一章后，可以逐项确认摘要、人物状态、事件和伏笔。</p></div></template>
        <template v-else-if="section==='references'"><header class="writing-section-header"><div><h2>阅读参考</h2><p>摘录与分析保持来源，独立于本作品正式设定。</p></div><button v-if="incoming.length" :disabled="busy" @click="openReferences">导入待选参考</button></header><div class="writing-confirmed-list"><article v-for="reference in project.references" :key="reference.id"><div class="writing-subheading"><strong>{{reference.title}}</strong><button :disabled="busy" :aria-pressed="reference.enabled" @click="toggleReference(reference)">{{reference.enabled?'用于生成参考':'暂不用于生成'}}</button></div><small>{{reference.kind==='analysis'?'分析结果':reference.kind==='legacy'?'旧资料':'摘录'}} · {{reference.page?'来源位置 '+reference.page:'来源位置未指定'}}<span v-if="reference.kind==='excerpt'"> · {{reference.offset!=null?'选区 '+reference.offset+' 至 '+reference.end_offset:'旧参考未记录选区'}}</span></small><blockquote>{{reference.quote}}</blockquote><p class="writing-preserve">{{reference.text}}</p></article><p v-if="!project.references.length" class="writing-muted">在阅读助手中选择摘录或分析结果，再带入创作。参考不会自动成为人物事实。</p></div></template>
        <template v-else-if="activeChapter">
          <header class="writing-editor-header">
            <div class="writing-title-row">
              <div>
                <small v-if="draft.title.trim()" class="writing-chapter-status">
                  <span v-if="customChapterTitle&&chapterNumber">第 {{chapterNumber}} 章</span>
                  <span class="writing-revision">{{chapterStatus(activeChapter)}} · 正文修订 {{activeChapter.revision}}</span>
                </small>
                <small v-else class="is-error" role="alert">填写章节名称后才能保存。</small>
                <label class="writing-sr-only" for="writing-chapter-title">当前章节名称</label>
                <input id="writing-chapter-title" :key="activeChapter.id" v-model="draft.title" maxlength="200"
                  :readonly="busy||pendingChapter" :title="draft.title" :aria-invalid="!draft.title.trim()" placeholder="填写章节名称"
                  @keydown.enter="!$event.isComposing&&$event.keyCode!==229&&bodyEditor?.focus()">
              </div>
              <div class="writing-inline-actions">
                <button class="writing-icon" aria-label="查找本章正文" title="查找本章正文 (Ctrl+F)" aria-keyshortcuts="Control+F"
                  :aria-expanded="findOpen" :disabled="busy" @click="findOpen?closeFind():openFind()"><Search/></button>
                <button :disabled="busy" @click="showRevisions()"><History/>历史</button>
                <button class="primary" title="保存正文  Ctrl + S" aria-keyshortcuts="Control+S"
                  :disabled="busy||!!pendingWrite||!dirty||!draft.title.trim()" @click="saveChapter"><Save/>保存正文</button>
              </div>
            </div>
          </header>
          <div v-if="findOpen" class="writing-find" role="search" aria-label="查找当前草稿">
            <input ref="findField" v-model="findQuery" type="search" maxlength="300" placeholder="在本章中查找" aria-label="查找正文文字"
              aria-keyshortcuts="F3 Shift+F3" spellcheck="false" autocomplete="off">
            <small role="status">{{findStatus}}</small>
            <button class="writing-icon" aria-label="上一处" title="上一处 (Shift+F3)" :disabled="!findQuery" @click="findInDraft(true)"><ChevronUp/></button>
            <button class="writing-icon" aria-label="下一处" title="下一处 (F3)" :disabled="!findQuery" @click="findInDraft()"><ChevronDown/></button>
            <button class="writing-icon" aria-label="回到查找前" :title="findStart?'回到查找前':'正文已更改，起点已失效'" :disabled="!findStart" @click="closeFind(true)"><Undo2/></button>
            <button class="writing-icon" aria-label="关闭正文查找" title="关闭查找 (Esc)" @click="closeFind()"><X/></button>
            <button v-if="findContext" class="writing-find-context" title="回到正文并选中此处 (Esc)" @click="closeFind()">
              <span>{{findContext.before}}<mark>{{findContext.hit}}</mark>{{findContext.after}}</span>
            </button>
          </div>
          <div class="writing-manuscript" :data-font="writingFace" :style="{'--writing-size':writingSize+'px'}">
            <textarea ref="bodyEditor" :key="activeChapter.id" v-model="draft.body" aria-label="本章正文"
              :readonly="busy||pendingChapter"
              maxlength="1000000" placeholder="从这里开始写作…" spellcheck="false"/>
          </div>
        </template>
        <div v-else class="writing-empty">
          <FileText/><h2>从第一章开始</h2><p>可以直接写正文，也可以先整理故事里的人物。</p>
          <div class="writing-inline-actions">
            <button class="primary" :disabled="busy" @click="openCreation('chapter')"><Plus/>建立章节</button>
            <button :disabled="busy" @click="switchSection('characters')"><Users/>整理人物卡</button>
          </div>
        </div>
        <footer class="writing-footer">
          <div class="writing-save-status" :data-save="saveState"><span role="status">{{saveLabel}}</span></div>
          <p class="writing-feedback writing-recovery" role="status" :title="recoveryStatus||(isSaveNotice?notice:'')">
            {{recoveryStatus||(isSaveNotice?notice:'')}}
          </p>
          <span v-if="activeChapter&&section==='chapters'" class="writing-length">{{draftStats.words.toLocaleString()}} 字<template v-if="draftStats.words">
            <span title="按每分钟约 400 字估算">约 {{Math.ceil(draftStats.words/400)}} 分钟读完</span>
          </template></span>
        </footer>
      </main>
      <aside ref="assistant" id="writing-assistant" class="writing-review" :class="{'is-open':panel==='assistant'}"
        aria-label="写作资料" :role="panel==='assistant'?'dialog':undefined" @keydown="drawerKeyboard">
        <div class="writing-panel-title"><strong>写作资料</strong><button class="writing-icon" aria-label="关闭本章辅助" @click="panel=null"><X/></button></div>
        <nav class="ink-reference-tabs" aria-label="写作资料">
          <button v-for="(title,id) in referenceTabs" :key="id" :aria-pressed="referenceTab===id" :disabled="busy" @click="openReference(id)">{{title}}</button>
        </nav>
        <div v-if="referenceTab==='materials'" class="ink-reference writing-notes">
          <h2>素材与便笺</h2>
          <section v-if="activeChapter">
            <header><b>本章构思</b><button :disabled="busy" @click="switchSection(section==='plan'?'chapters':'plan')">{{section==='plan'?'返回正文':'编辑'}}</button></header>
            <p v-if="currentPlan?.events">{{currentPlan.events}}</p>
            <p v-else-if="profileDraft.goal">{{profileDraft.goal}}</p>
            <p v-else class="writing-muted">写下这一章要发生的事。</p>
            <p v-if="currentPlan?.hook">{{currentPlan.hook}}</p>
          </section>
          <section v-if="profileDraft.setting">
            <header><b>世界与设定</b><button :disabled="busy" @click="switchSection('setting')">编辑</button></header>
            <p>{{profileDraft.setting}}</p>
          </section>
          <section v-if="confirmedHere.some(f=>!f.stale)">
            <header><b>本章便笺</b><button :disabled="busy" @click="switchSection('facts')">全部资料</button></header>
            <p v-for="f in confirmedHere.filter(f=>!f.stale).slice(0,5)" :key="f.id">· {{f.text}}</p>
          </section>
          <div class="writing-cast" v-if="relatedCards.length">
            <button v-for="card in relatedCards" :key="card.id" :disabled="busy" @click="openReference('characters')">#{{card.name}}</button>
          </div>
          <button class="writing-reference-link" :disabled="busy" @click="switchSection('references')">阅读参考 <span v-if="project.references.length">{{project.references.length}}</span><ChevronRight/></button>
          <svg class="writing-coast" viewBox="0 0 248 185" aria-hidden="true" fill="none" stroke="currentColor" stroke-width=".95" stroke-linecap="round" stroke-linejoin="round">
            <path d="M0 72h105m-25-5h48m36 4h84M0 78h54m113 3h44m-37-5h24M58 82l27-1m-49 5h26m23 3h10"/>
            <path d="M153 70l3-42h8l4 41m-13-41h10m-10-3h10v3h-10zM157 25v-7h6v7m-8-7l5-5 5 5zM160 13v-3m-2 59v-6h3v6m-2-28v3m1 7v3m1-34v4m2 18l1 22m-9-25h10m-11 3h11"/>
            <path d="M248 56l-13-3-12 4-4-2-16 8-7-3-9 2-5 5-18 2-15 2-4 3-12 1-19 6-5 5-19 4-8 5-17 1-10 3-14-1-9 5-32 2m62 73l42-27 9-13 29-8 11-13 24-3 20-8 31-2 20-7"/>
            <path d="M243 72l-47 2-12 5-26 2-3 4-25 3-19 7-3 6-15 2-11 6-22 1-3 4-38 6m217-33-30 2-14 4-15 5-27 4-16 5-16 1-11 9-16 4M17 156c4-14 30-13 36-24s-8-12-21-13m-32 29c32-18 41-20 17-25l-9-1m22 53c2-13 35-18 33-31s36-18 31-22"/>
            <path d="M182 67l14-5 4 2m-65 15 27-5 4-3m-61 24 14-6m-77 43 6-5m22-31 8 1m-54 12 10-2h23m73-4 10-2 9-5 25-3m2 17 23-11 12-1m-121 44 13-7 14-9m-59 14 9-12m-17-39h10m43-20h18m-53 6h8M86 45q5-2 7 1t6-2m5-4q4-2 6 1l5-3"/>
          </svg>
        </div>
        <div v-else-if="referenceTab==='outline'" class="ink-reference">
          <section v-if="activeChapter">
            <header><b>本章提纲</b><button :disabled="busy" @click="switchSection(section==='plan'?'chapters':'plan')">{{section==='plan'?'返回正文':'编辑'}}</button></header>
            <p v-if="currentPlan?.events">{{currentPlan.events}}</p>
            <p v-else class="writing-muted">还没写本章提纲。</p>
            <template v-for="(value,name) in {冲突:currentPlan?.conflict,行动:currentPlan?.actions,悬念:currentPlan?.hook}" :key="name">
              <p v-if="value"><b>{{name}}</b>　{{value}}</p>
            </template>
          </section>
          <section>
            <header><b>故事方向</b><button :disabled="busy" @click="switchSection('goal')">编辑</button></header>
            <p>{{profileDraft.goal||'还没填写故事方向。'}}</p>
          </section>
          <section v-if="profileDraft.outline">
            <header><b>旧大纲</b><button :disabled="busy" @click="editLegacy('outline')">编辑</button></header>
            <p>{{profileDraft.outline}}</p>
          </section>
          <section>
            <header><b>逐章章纲</b><button :disabled="busy" @click="switchSection('outline')">编辑</button></header>
            <p v-if="currentPlan?.title&&currentPlan.title!==activeChapter?.title">计划标题 · {{currentPlan.title}}</p>
          </section>
          <section v-if="profileDraft.characters||profileDraft.character_cards.length">
            <header><b>本章引用人物卡 · {{relatedCards.length}} 人</b><button @click="openReference('characters')">查看</button></header>
            <p v-for="person in relatedCards" :key="person.id">{{person.name}}　{{person.role}}</p>
            <p v-if="profileDraft.characters&&profileDraft.use_legacy_reference">另引用旧人物原文</p>
          </section>
        </div>
        <div v-else-if="referenceTab==='characters'" class="ink-reference">
          <section v-if="profileDraft.characters">
            <header><b>旧人物原文</b><button :disabled="busy" @click="editLegacy('characters')">编辑</button></header>
            <p>{{profileDraft.characters}}</p>
          </section>
          <section>
            <header><b>人物卡 · {{profileDraft.character_cards.length}}</b><button :disabled="busy" @click="switchSection('characters')">编辑</button></header>
            <input v-if="profileDraft.character_cards.length>5" v-model="characterQuery" class="writing-person-search"
              type="search" aria-label="查找人物" placeholder="姓名、别名或角色" @keydown.esc="clearPersonSearch">
            <p v-if="!profileDraft.character_cards.length" class="writing-muted">{{profileDraft.characters?'旧人物原文已保留，尚未建立人物卡。':'还没有人物卡。'}}</p>
            <p v-else-if="!matchingCharacters.length" class="writing-muted" role="status">没有匹配的人物。</p>
          </section>
          <section v-for="person in matchingCharacters" :key="person.id" class="writing-person">
            <b>{{person.name||'未命名人物'}}</b>
            <p v-if="person.aliases"><b>别名</b>　{{person.aliases}}</p>
            <p v-if="person.role">{{person.role}}</p>
            <p v-if="person.goal"><b>目标</b>　{{person.goal}}</p>
            <p v-if="person.knowledge"><b>知情范围</b>　{{person.knowledge}}</p>
            <details v-if="person.secret" class="writing-context"><summary>人物秘密</summary><p>{{person.secret}}</p></details>
          </section>
        </div>
        <div v-else-if="referenceTab==='history'" class="ink-reference">
          <section>
            <header><b>本章历史</b><small v-if="revisions.length||(!historyLoading&&!historyFailed)">共 {{historyTotal}} 个版本</small></header>
            <p v-if="historyLoading" class="writing-muted" role="status">正在读取历史版本…</p>
            <p v-else-if="historyFailed&&!revisions.length" class="writing-muted">历史版本读取失败。<button @click="openReference('history')">重新读取</button></p>
            <button class="version" v-for="v in revisions" :key="v.revision" :disabled="busy||historyLoading" @click="showRevisions(v.revision)">
              <b>修订 {{v.revision}}</b><small>{{v.error||v.preview||'（空白正文）'}}</small>
            </button>
            <button v-if="hasEarlier" :disabled="historyLoading||busy" @click="loadEarlier">加载更早版本</button>
            <p v-if="historyUnavailable" class="writing-stale">历史原件均不可用，请从完好备份恢复。</p>
            <p v-if="!revisions.length&&!historyLoading&&!historyFailed" class="writing-muted">本章还没有存档。</p>
          </section>
        </div>
        <template v-else>
          <div class="writing-flow-area" @keydown.esc="collapseFlow">
            <div class="writing-model">
              <button ref="flowToggle" class="writing-flow-toggle" aria-controls="writing-flow-steps"
                :aria-expanded="flowOpen" :title="'写作流程 · 当前为'+currentStep" @click="flowOpen=!flowOpen">
                写作流程<ChevronRight aria-hidden="true"/>
              </button>
              <span role="status" :title="status?.phase==='ready'?undefined:'仍可继续手工写作'">
                {{status?.phase==='ready'?'模型已启用':status?.phase==='starting'?'模型启用中':status?.phase==='stopping'?'模型停用中':'模型未启用'}}
              </span>
              <button v-if="status?.phase!=='ready'" :disabled="busy||status?.phase==='starting'||status?.phase==='stopping'"
                @click="connect">启用模型</button>
              <button class="writing-icon" aria-label="刷新模型状态" title="刷新模型状态" @click="loadStatus();loadTasks()"><RefreshCw/></button>
            </div>
            <nav v-show="flowOpen" class="writing-flow" id="writing-flow-steps" aria-label="写作流程">
              <button v-for="step in stageSteps" :key="step.id" :class="{active:stage===step.id}"
                :aria-current="stage===step.id?'step':undefined" :disabled="busy" @click="collapseFlow();goStage(step.id)">{{step.label}}</button>
              <button :disabled="busy||!activeChapter?.confirmation||activeChapter.confirmation.stale"
                @click="collapseFlow();nextChapter()">下一章<ChevronRight/></button>
            </nav>
          </div>
          <h3 v-if="preparationSection" class="writing-aside-heading">准备候选</h3>
          <nav v-else class="writing-review-tabs" aria-label="本章辅助类型">
            <button :class="{active:reviewTab==='candidate'}" :aria-pressed="reviewTab==='candidate'" @click="reviewTab='candidate'">生成候选</button>
            <button :class="{active:reviewTab==='review'}" :aria-pressed="reviewTab==='review'" @click="reviewTab='review'">一致性审阅</button>
            <button :class="{active:reviewTab==='memory'}" :aria-pressed="reviewTab==='memory'" @click="reviewTab='memory'">资料变化</button>
          </nav>
          <div ref="candidateBody" class="writing-review-body" role="region" aria-label="候选内容" :tabindex="selectedTask?0:undefined">
            <p v-if="taskWarning" class="writing-feedback is-error" role="alert">
              {{taskWarning}} <button :disabled="readingTasks" @click="loadTasks">重查任务</button>
            </p>
            <div v-if="tasksForView.length" class="writing-generated-meta">
              <AppSelect v-model="selectedTaskId" :options="tasksForView.map(item=>({value:item.id,label:workbenchTime(item.created_at)+' · '+taskLabel(item)}))" label="历史候选"/>
              <button v-if="selectedTask&&questionPending(selectedTask)" class="writing-icon" aria-label="停止当前生成" title="停止当前生成"
                @click="cancelTask(selectedTask)"><Square/></button>
            </div>
            <p v-if="staleTask" class="writing-stale">{{selectedTask?.writing_stale_reason||'候选实际使用的依据已变化，需重新核对。'}}旧输出仍保留。</p>
            <template v-if="selectedTask">
              <p v-if="selectedTask.stage_detail" class="writing-muted" role="status">{{selectedTask.stage_detail}}</p>
              <small v-if="selectedTask.stage_total">处理进度 {{selectedTask.stage_completed||0}} / {{selectedTask.stage_total}}</small>
              <details v-if="selectedTask.coverage?.length" class="writing-context">
                <summary>实际覆盖范围 · {{selectedTask.coverage.length}} 段</summary>
                <p v-for="(part,index) in selectedTask.coverage" :key="index">第 {{part.page}} 段，位置 {{part.offset||0}} 至 {{part.end_offset??'段末'}}</p>
              </details>
              <p v-if="selectedTask.error" class="writing-feedback is-error">{{selectedTask.error}}</p>
            <template v-if="preparationSection"><p v-if="selectedTask.preparation_candidate" class="writing-muted">方向、人物卡和章纲候选已准备。预览时可逐项编辑，采用后才进入作品资料。</p><button v-if="selectedTask.preparation_candidate" :disabled="busy||staleTask||dirty||profileDirty||!!pendingWrite" @click="openCandidate('preparation')">预览并编辑准备候选</button><details v-if="taskText(selectedTask)" class="writing-context"><summary>{{selectedTask.preparation_candidate?'查看原始输出':'查看待处理输出'}}</summary><pre>{{taskText(selectedTask)}}</pre></details></template>
            <template v-else-if="reviewTab==='candidate'"><div class="writing-generated workbench-markdown" v-html="candidateMarkdown"/><p v-if="selectedTask.reviewed_revision" class="writing-muted">人工候选版本 {{selectedTask.reviewed_revision}}，原生成状态保留。</p><div v-if="!questionPending(selectedTask)&&taskText(selectedTask)" class="writing-candidate-actions"><button :disabled="busy||staleTask||dirty||profileDirty||!(selectedTask.status==='completed'||selectedTask.reviewed_revision)" @click="openCandidate('apply-draft')">对照正文并采用</button><button :disabled="busy" @click="openCandidate('candidate-edit')">{{selectedTask.status==='completed'?'编辑为新候选':'保留部分内容并编辑'}}</button><button v-if="selectedTask.reviewed_revision" :disabled="busy||taskRunning||staleTask||dirty||profileDirty" @click="generate('draft',undefined,selectedTask)">基于人工候选接写</button></div><details v-if="selectedTask.reviewed_versions?.length" class="writing-context"><summary>人工候选历史</summary><div v-for="version in selectedTask.reviewed_versions" :key="version.revision"><small>版本 {{version.revision}} · {{workbenchTime(version.saved_at)}}</small><pre>{{version.text}}</pre></div></details></template>
            <template v-else-if="reviewTab==='review'"><article v-for="finding in selectedTask.review_findings||[]" :key="finding.id" class="writing-fact-card"><small>{{reviewLabels[finding.category]}}</small><p>{{finding.issue}}</p><blockquote>{{finding.quote}}</blockquote><p class="writing-muted">依据：{{finding.evidence}}</p><p v-if="finding.suggestion">建议：{{finding.suggestion}}</p><button @click="locateQuote(finding)">定位原文</button>
              <div v-if="quoteChoices?.finding===finding.id">
                <button v-for="index in quoteChoices.offsets" :key="index" @click="locateQuote(finding,index)">位置 {{index+1}} · {{draft.body.slice(Math.max(0,index-12),index+finding.quote.length+12)}}</button>
              </div></article><p v-if="selectedTask.status==='completed'&&!selectedTask.review_findings?.length" class="writing-muted">本次未返回可定位问题，仍需人工通读；这不代表作品没有问题。</p><details v-if="selectedTask.termination_reason==='parse'" class="writing-context"><summary>结构异常的原始输出</summary><pre>{{taskText(selectedTask)}}</pre></details></template>
            <template v-else><article v-for="fact in factOptions" :key="fact.id" class="writing-fact-card" :class="{selected:selectedFactIds.includes(fact.id)}"><label class="writing-check"><input type="checkbox" :checked="selectedFactIds.includes(fact.id)" :disabled="staleTask||questionPending(selectedTask)" @change="toggleFact(fact.id)"/>{{memoryLabels[factEdits[fact.id]?.kind||fact.kind||'fact']}}候选</label><template v-if="selectedFactIds.includes(fact.id)&&factEdits[fact.id]"><div class="writing-fact-metadata"><label>资料类型<AppSelect :model-value="factEdits[fact.id].kind||'fact'" @update:model-value="factEdits[fact.id].kind=$event" :options="factKindOptions" label="资料类型" :disabled="busy||staleTask"/></label><label>关联人物<AppSelect :model-value="factEdits[fact.id].character_id||''" @update:model-value="factEdits[fact.id].character_id=$event" :options="factCharacterOptions" label="关联人物" :disabled="busy||staleTask"/></label></div><label>确认内容<textarea v-model="factEdits[fact.id].text" rows="3" maxlength="2000"/></label><label>正文逐字依据<textarea v-model="factEdits[fact.id].quote" rows="2" maxlength="2000"/></label></template><template v-else><p>{{fact.text}}</p><blockquote>{{fact.quote}}</blockquote></template><button @click="locateQuote(selectedFactIds.includes(fact.id)?factEdits[fact.id]?.quote||fact.quote:fact.quote)">定位依据</button></article><p v-if="!factOptions.length" class="writing-muted">暂无通过结构核对的资料候选。可纯人工审阅并确认本章。</p><details v-if="selectedTask.termination_reason==='parse'" class="writing-context"><summary>结构异常的原始输出</summary><pre>{{taskText(selectedTask)}}</pre></details></template>
            <button v-if="['failed','cancelled','interrupted'].includes(selectedTask.status)&&!selectedTask.reviewed_revision" :disabled="busy||taskRunning||staleTask||dirty||profileDirty" @click="generate(preparationSection?'preparation':reviewTab==='review'?'review':reviewTab==='memory'?'facts':selectedTask.writing_operation||'draft',selectedTask)">{{needsRestart(selectedTask)?'从头准备并重新发起':'继续未完成任务'}}</button>
            </template>
            <div v-else-if="!taskWarning" class="writing-review-empty">
              <p v-if="readingTasks" role="status">正在读取候选记录…</p>
              <p v-else>{{preparationSection?'写下故事方向后，可以生成供你挑选的人物和章纲。':reviewTab==='review'?'检查因果、时间、人物动机和设定，也可以直接进行人工审阅。':reviewTab==='memory'?'改好正文后，逐项核对人物、事件和伏笔的变化。':'候选单独保存。对照后采用，才会改动正文。'}}</p>
            </div>
            <details v-if="reviewTab==='memory'&&confirmedHere.length" class="writing-context"><summary>本章已有确认资料</summary><p v-for="fact in confirmedHere" :key="fact.id">{{fact.stale?'需复查 · ':''}}{{fact.text}}</p></details>
          </div>
          <div class="writing-generation">
            <label>
              <span class="writing-sr-only">{{preparationSection?'准备要求':'本章要求'}}</span>
              <textarea v-model="instruction" rows="2" maxlength="350" :disabled="busy"
                :placeholder="preparationSection?'补充准备要求（选填）':'补充本章要求（选填）'"/>
            </label>
            <button v-if="preparationSection" class="primary" :disabled="busy||taskRunning||profileDirty||dirty"
              @click="generate('preparation')"><Sparkles/>生成准备建议</button>
            <div v-else-if="reviewTab==='candidate'" class="writing-inline-actions">
              <button :disabled="busy||taskRunning||!activeChapter||dirty||profileDirty" @click="generate('draft')">单章草稿</button>
              <button :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="generate('rewrite')">润色建议</button>
            </div>
            <div v-else-if="reviewTab==='review'" class="writing-inline-actions">
              <button :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="generate('review')">检查本章一致性</button>
              <button class="primary" :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="openReview">完成人工审阅</button>
            </div>
            <template v-else>
              <div class="writing-inline-actions">
                <button :disabled="busy||taskRunning||!draft.body.trim()||dirty||profileDirty" @click="generate('facts')">提取资料变化</button>
                <button class="primary" :disabled="busy||taskRunning||!activeChapter?.review||activeChapter.review.stale||dirty||profileDirty" @click="openConfirm">
                  <ShieldCheck/>预览并确认本章
                </button>
              </div>
              <button v-if="!activeChapter?.review||activeChapter.review.stale" :disabled="busy||!draft.body.trim()||dirty||profileDirty"
                @click="openReview">先完成人工审阅</button>
            </template>
            <small>生成完成、人工审阅与本章确认分别记录。</small>
          </div>
        </template>
      </aside>
    </div>

  </template>
  <Teleport to="body"><div v-if="dialog" class="writing-studio writing-dialog-backdrop" @click.self="closeDialog"><section ref="dialogElement" class="writing-dialog" :class="{'is-export':dialog==='export','is-create':dialog==='project'||dialog==='chapter','is-wide':['preparation','apply-draft','recovery'].includes(dialog)}" role="dialog" aria-modal="true" aria-labelledby="writing-action-heading" tabindex="-1" @keydown="modalKeyboard">
    <header><h2 id="writing-action-heading">{{dialog==='leave'?'保存当前修改？':dialog==='undo-preparation'?'撤回上一次采用':dialog==='project'?'新建作品':dialog==='chapter'?'新建章节':dialog==='apply-draft'?'对照正文与候选':dialog==='preparation'?'准备候选预览':dialog==='candidate-edit'?'编辑独立候选':dialog==='history'?'历史正文':dialog==='manual-review'?'完成人工审阅':dialog==='confirm'?'确认本章与资料变化':dialog==='recovery'?'恢复编辑预览':dialog==='export'?'导出已保存正文':dialog==='reference'?'选择阅读参考':'确认在线生成'}}</h2><button class="writing-icon" aria-label="关闭对话框" :disabled="busy" @click="closeDialog"><X/></button></header>
    <template v-if="dialog==='leave'">
      <p>{{dirty?'本章有未保存的正文或章名。':'作品资料有未保存的修改。'}}保存成功后再继续，取消会保留当前编辑。</p>
      <p v-if="pendingWrite||refreshAvailable" class="writing-stale">写入状态待核对，请返回编辑器处理后再继续。</p>
      <p v-else-if="dirty&&!draft.title.trim()||profileDirty&&!profileDraft.title.trim()" class="writing-stale">请先补全{{dirty?'章节':'作品'}}名称。</p>
      <p v-if="error" class="writing-feedback is-error" role="alert">{{error}}</p>
      <footer>
        <button ref="keepEditing" :disabled="busy" @click="closeDialog">继续编辑</button>
        <button class="primary" :disabled="busy||!!pendingWrite||refreshAvailable||dirty&&!draft.title.trim()||profileDirty&&!profileDraft.title.trim()"
          @click="saveThenContinue">{{busy?'正在保存…':'保存并继续'}}</button>
      </footer>
    </template>
    <template v-else-if="discardCandidate">
      <p role="alert">候选还有未保存的修改。放弃后将恢复原候选，不会改动正式作品。</p>
      <footer><button ref="keepEditing" class="primary" @click="continueCandidate">继续编辑</button><button @click="discardChanges">放弃修改</button></footer>
    </template>
    <template v-else>
    <template v-if="dialog==='project'||dialog==='chapter'">
      <label>{{dialog==='project'?'作品名称':'章节名称'}}
        <input ref="firstInput" v-model="dialogTitle" :disabled="busy" maxlength="200" required>
      </label>
      <label v-if="dialog==='project'">创作想法（选填）<textarea v-model="dialogGoal" :disabled="busy" rows="4" maxlength="2000"/></label>
      <p class="creation-description">{{dialog==='project'?'作品保存在本机，稍后可以补充人物和章纲。':'章节保存在本机。创建后可以直接写正文，或先规划本章。'}}</p>
    </template>
    <template v-else-if="dialog==='apply-draft'"><p>采用后保存为正文的新修订。当前正文仍保留在历史中，事实不会自动写入。</p><div class="writing-compare"><div><h3>当前已保存正文</h3><pre>{{activeChapter?.body||'当前正文为空'}}</pre></div><div><h3>待采用候选{{dialogTask?.reviewed_revision?' · 人工版本 '+dialogTask.reviewed_revision:''}}</h3><pre>{{taskText(dialogTask)}}</pre></div></div></template>
    <template v-else-if="dialog==='preparation'">
        <p>默认保留未提及的资料和已有出场人物。章纲仍是计划，已有正文不会被替换。</p>
        <div class="preparation-changes">
          <strong aria-live="polite">新增 {{preparationDiff.added.length}} 项 · 修改 {{preparationDiff.changed.length}} 项 · {{replaceMissing?'将移除':'保留'}} {{preparationDiff.removed.length}} 项</strong>
          <details v-if="preparationDiff.added.length||preparationDiff.changed.length">
            <summary>核对新增与修改</summary>
            <p v-if="preparationDiff.added.length">新增　{{preparationDiff.added.join('、')}}</p>
            <p v-if="preparationDiff.changed.length">修改　{{preparationDiff.changed.join('、')}}</p>
          </details>
          <template v-if="preparationDiff.removed.length">
            <p class="preparation-removals">{{preparationDiff.removed.join('、')}}</p>
            <label class="preparation-choice"><input v-model="replaceMissing" type="checkbox" :disabled="busy||pendingPreparation"/>我已核对，采用时移除以上 {{preparationDiff.removed.length}} 项</label>
          </template>
          <p v-if="!hasPreparationChanges" class="writing-muted">当前没有要应用的变更，原有资料将保留。</p>
        </div>
        <WritingPreparationEditor v-model="candidateDraft" :chapters="project?.chapters||[]" allow-new-plans :disabled="busy||pendingPreparation"/>
      </template>
      <template v-else-if="dialog==='undo-preparation'">
        <p>将故事方向、作品设定、人物卡和章纲恢复到上一次采用前的版本。新增章节和之后编辑的正文都会保留。</p>
      </template>
    <template v-else-if="dialog==='candidate-edit'"><p>保存为独立人工候选版本；原任务内容与“{{dialogTask?taskLabel(dialogTask):''}}”状态保留。后续接写会发起新任务。</p><label>候选正文<textarea v-model="candidateText" rows="16" maxlength="100000" :disabled="busy"/></label></template>
    <template v-else-if="dialog==='history'">
      <p v-if="historyTotal" class="writing-history-note">已显示 {{revisions.length}} / {{historyTotal}} 个版本。放入编辑器后仍需主动保存，历史记录保持只读。</p>
      <div v-else class="writing-no-history">
        <strong>本章还没有存档。</strong>
        <p>保存正文修改后，可以在这里查看上一版。</p>
      </div>
      <p v-if="dirty||profileDirty||pendingWrite||refreshAvailable" class="writing-stale">请先保存当前修改并核对写入结果，再放入历史正文。</p>
      <AppSelect v-if="revisions.length" :model-value="historyRevision" :disabled="busy" :options="revisions.map(r=>({value:r.revision,label:'正文修订 '+r.revision+(r.error?' · 不可用':'')}))" label="历史修订" @update:model-value="showRevisions"/>
      <button v-if="hasEarlier" :disabled="historyLoading||busy" @click="loadEarlier">加载更早版本</button>
      <p v-if="historyUnavailable" class="writing-stale">历史原件均不可用，请从完好备份恢复。</p>
      <pre v-if="historyTotal" class="writing-history-preview" :class="{'has-manuscript':selectedRevision?.body&&!selectedRevision.error}" :role="selectedRevision?.error?'alert':undefined">{{selectedRevision?.error||(selectedRevision?selectedRevision.body||'（空白正文）':'未能读取该修订，请重试。')}}</pre>
    </template>
    <template v-else-if="dialog==='manual-review'"><p>核对当前正文修订 {{dialogContext?.chapter_revision}} 的因果、时间、人物动机、知情范围、设定冲突和重复内容。可以不调用模型。</p><label v-if="dialogTask" class="writing-check"><input v-model="useReviewReport" type="checkbox" :disabled="busy"/>关联这份已完成的审阅报告；取消后仅记录人工审阅。</label><p v-if="useReviewReport&&dialogTask?.writing_stale" class="writing-stale">下列建议来自旧正文。请按当前正文重新核对；旧任务仍保留“需复查”状态。</p><article v-for="finding in useReviewReport?(dialogTask?.review_findings||[]):[]" :key="finding.id" class="writing-fact-card"><small>{{reviewLabels[finding.category]}}</small><p>{{finding.issue}}</p><blockquote>{{finding.quote}}</blockquote><p>依据：{{finding.evidence}}</p><div class="writing-decision-options"><button v-for="option in [{value:'modified',label:'已修改'},{value:'ignored',label:'忽略'},{value:'question',label:'保留疑问'}]" :key="option.value" :aria-pressed="decisions[finding.id]?.resolution===option.value" :disabled="busy" @click="setDecision(finding.id,option.value as ReviewDecision['resolution'])">{{option.label}}</button></div><label v-if="decisions[finding.id]">处理说明（可选）<input v-model="decisions[finding.id].note" maxlength="2000"/></label></article><label class="writing-check"><input v-model="reviewAcknowledged" type="checkbox" :disabled="busy"/>我已通读当前保存版本，核对设定与前情，并记录仍保留的疑问。</label></template>
    <template v-else-if="dialog==='confirm'"><p>将当前正文修订 {{dialogContext?.chapter_revision}}、已核对依据和以下 {{selectedFactIds.length}} 项资料一起保存确认。</p><p v-if="!selectedFactIds.length" class="writing-muted">本次只确认正文，不新增资料。纯手工写作同样可以完成本章。</p><article v-for="id in selectedFactIds" :key="id" class="writing-fact-card"><small>{{memoryLabels[factEdits[id]?.kind||'fact']}}{{factCharacterName(factEdits[id]?.character_id)?' · '+factCharacterName(factEdits[id]?.character_id):''}}</small><p>{{factEdits[id]?.text}}</p><blockquote>{{factEdits[id]?.quote}}</blockquote></article><details class="writing-context"><summary>核对本次正文使用的设定与前情</summary><pre>{{dialogContext?.context}}</pre></details><p v-for="warning in dialogContext?.warnings||[]" :key="warning" class="writing-stale">{{warning}}</p><label class="writing-check"><input v-model="confirmAcknowledged" type="checkbox" :disabled="busy"/>已核对正文与所选资料；没有把计划、猜测或未发生情节写成事实。</label></template>
    <template v-else-if="dialog==='recovery'">
      <p>恢复副本基于修订 {{recoveryRecord?.base_revision}}，保存于 {{workbenchTime(recoveryRecord?.saved_at||'')}}。{{recoveryRecord?.conflicts?'正式内容或数据代次已有变化，请逐项对照。':''}}</p><p>放入编辑器后仍需手动保存。已保存的版本不会自动更改。</p><div class="writing-compare"><div><h3>当前已保存内容</h3><pre>{{recoverySavedText}}</pre></div><div><h3>恢复副本</h3><p v-if="dirty||profileDirty" class="writing-stale">编辑器中还有修改。请先保存当前修改，再核对恢复副本。</p><pre>{{recoveryDraftText}}</pre></div></div></template>
    <div v-else-if="dialog==='export'" class="writing-export-body" tabindex="0" role="region" aria-label="导出设置与正文预览">
      <div class="writing-export-options"><label>导出范围<AppSelect v-model="exportScope" :disabled="busy" :options="[{value:'chapter',label:'当前章节',disabled:!activeChapter},{value:'book',label:'整部作品'}]" label="导出范围" @change="changeExport"/></label><label>文件格式<AppSelect v-model="exportFormat" :disabled="busy" :options="[{value:'md',label:'Markdown 文档'},{value:'txt',label:'纯文本 TXT'}]" label="文件格式" @change="changeExport"/></label></div>
      <p v-if="dirty||profileDirty" class="writing-stale">当前有未保存编辑。此预览和导出使用已保存内容。</p>
      <details v-if="exportPreview&&exportPreview.unconfirmed.length>1" class="writing-stale export-unconfirmed">
        <summary>有 {{exportPreview.unconfirmed.length}} 章尚未确认或需复查</summary>
        <ul><li v-for="(title,index) in exportPreview.unconfirmed" :key="index">{{title}}</li></ul>
      </details>
      <p v-else-if="exportPreview?.unconfirmed.length" class="writing-stale">《{{exportPreview.unconfirmed[0]}}》尚未确认或需复查。</p>
      <pre class="writing-history-preview">{{exportPreview?.content}}</pre>
    </div>
    <template v-else-if="dialog==='reference'"><p>写入《{{project?.title}}》的独立阅读参考。你可选择使用摘录或分析，不会自动改变正式设定。</p><article v-for="reference in incoming" :key="reference.id" class="writing-fact-card"><label class="writing-check"><input v-model="incomingChoices" type="checkbox" :value="reference.id" :disabled="busy"/>{{reference.title}} · {{reference.kind==='analysis'?'分析结果':'摘录'}}</label><small>来源位置 {{reference.page||'未指定'}}<span v-if="reference.offset!=null"> · 选区 {{reference.offset}} 至 {{reference.end_offset}}</span></small>
      <p v-if="knownExcerpt(reference)">{{knownExcerpt(reference)?.enabled?'这段摘录已添加，不会重复保存。':'这段摘录曾停用，勾选保存可重新启用。'}}</p>
      <p v-else-if="legacyExcerpt(reference)" class="writing-stale">旧参考「{{legacyExcerpt(reference)?.title}}」在同一位置有相同原句，未记录选区。请核对后决定是否勾选另存。</p><blockquote>{{reference.quote}}</blockquote><pre class="writing-preserve">{{reference.text}}</pre></article></template>
    <template v-else><p>将向已配置的在线服务发送创作要求、作品设定、相关人物和启用的参考资料。{{queued?.kind==='preparation'?'':'还会发送必要前情和本章正文。'}}较长内容可能分段处理，产生多次调用和费用。</p><p>本次操作：{{queued?labels[queued.kind]:''}} · {{queued?.kind==='facts'?'人物身份':'人物卡'}} {{sentCards.length}} 人</p>
      <details v-if="sentCards.length" class="writing-context"><summary>查看引用人物</summary><p>{{sentCards.map(person=>person.name||'未命名人物').join('、')}}</p></details></template>
    <p v-if="pendingPreparation" role="status" class="writing-feedback">尚未收到完整结果。请核对原请求，确认后再继续编辑。</p>
    <p v-else-if="error" class="writing-feedback is-error" role="alert">{{error}}</p>
    <template v-if="dialog==='recovery'&&confirmingIgnore">
      <p role="alert" class="writing-stale">忽略后，这份副本将从待恢复列表中移除。已保存的版本和编辑器内容保持不变。</p>
      <footer>
        <button ref="keepEditing" :disabled="busy" @click="confirmIgnore(false)">继续核对</button>
        <button :disabled="busy" @click="keepSaved">确认忽略副本</button>
      </footer>
    </template>
    <footer v-else><button :disabled="busy" @click="closeDialog">{{pendingPreparation?'稍后核对':dialog==='recovery'?'暂不恢复':'取消'}}</button><button v-if="dialog==='recovery'" ref="ignoreButton" :disabled="busy" @click="confirmIgnore(true)">忽略此副本</button><button v-if="dialog==='project'||dialog==='chapter'" class="primary" :disabled="busy||!dialogTitle.trim()" @click="dialog==='project'?createProject():createChapter()">{{dialog==='project'?'创建作品':'创建章节'}}</button><button v-else-if="dialog==='apply-draft'" class="primary" :disabled="busy" @click="applyDraft">确认采用</button><button v-else-if="pendingPreparation" class="primary" :disabled="busy" @click="retryPending">核对并重试原请求</button><button v-else-if="dialog==='preparation'" class="primary" :disabled="busy||!hasPreparationChanges" @click="applyPreparation">{{replaceMissing?'确认采用并移除 '+preparationDiff.removed.length+' 项':'确认采用准备资料'}}</button><button v-else-if="dialog==='undo-preparation'" class="primary" :disabled="busy" @click="undoPreparation">确认撤回准备资料</button><button v-else-if="dialog==='candidate-edit'" class="primary" :disabled="busy||!candidateText.trim()" @click="saveCandidate">保存人工候选</button><button v-else-if="dialog==='history'" class="primary" :disabled="busy||!!pendingWrite||refreshAvailable||!selectedRevision||!!selectedRevision.error||dirty||profileDirty" @click="useHistory">放入编辑器</button><button v-else-if="dialog==='manual-review'" class="primary" :disabled="busy||!reviewAcknowledged" @click="markReviewed">记录人工审阅</button><button v-else-if="dialog==='confirm'" class="primary" :disabled="busy||!confirmAcknowledged" @click="confirmChapter">确认本章</button><button v-else-if="dialog==='recovery'" class="primary" :disabled="busy||dirty||profileDirty||!!pendingWrite||refreshAvailable" @click="restoreRecovery">放入编辑器核对</button><button v-else-if="dialog==='export'" class="primary" :disabled="busy||!exportPreview" @click="downloadExport">保存导出文件</button><button v-else-if="dialog==='reference'" class="primary" :disabled="busy||!incomingChoices.length" @click="addReferences">保存所选参考</button><button v-else class="primary" :disabled="busy" @click="consent">确认发送</button></footer>
    </template>
  </section></div></Teleport>
</section>
</template>
