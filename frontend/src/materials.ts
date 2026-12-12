/** 独立资料保存队列。响应只确认其发送的正文，不清除随后输入。
 * @author why
 */
import {reactive} from 'vue'
import MarkdownIt from 'markdown-it'
import {api,native} from './api'
import type {MaterialNote,NoteFormat,VideoProgress} from './material_types'

const markdown=new MarkdownIt({html:false,linkify:false,typographer:false})
export const safeWebLink=(value:string)=>{
  try{const url=new URL(value);return ['http:','https:'].includes(url.protocol)&&!url.username&&!url.password}catch{return false}
}
markdown.validateLink=(value:string)=>value.startsWith('#')||safeWebLink(value)
// 不从笔记加载远端图片或本机任意路径；图片标记保留其替代文字。
markdown.renderer.rules.image=(tokens,index)=>markdown.utils.escapeHtml(tokens[index].content||'图片')
export const renderMaterialMarkdown=(body:string)=>markdown.render(body)
export async function openMaterialLink(event:MouseEvent){
  const anchor=(event.target as Element|null)?.closest('a')
  if(!anchor)return
  event.preventDefault();const value=anchor.getAttribute('href')||''
  if(safeWebLink(value))await native('open_web_link',{url:value})
}

export function createMaterialsSaver(){
  const note=reactive({id:'',generation:'',body:'',savedBody:'',revision:0,format:'markdown' as NoteFormat,status:'saved',error:''})
  const video=reactive({id:'',generation:'',position:0,duration:0,savedPosition:0,savedDuration:0,ready:false,status:'saved',error:''})
  let noteTimer:ReturnType<typeof setTimeout>|undefined,videoTimer:ReturnType<typeof setTimeout>|undefined
  let notePending:Promise<void>|null=null,videoPending:Promise<void>|null=null
  const message=(e:unknown)=>e instanceof Error?e.message:String(e)
  const noteDirty=()=>!!note.id&&note.body!==note.savedBody
  const videoDirty=()=>!!video.id&&video.ready&&(video.position!==video.savedPosition||video.duration!==video.savedDuration)
  function cancelTimers(){clearTimeout(noteTimer);clearTimeout(videoTimer);noteTimer=undefined;videoTimer=undefined}
  function loadNote(id:string,generation:string,value:MaterialNote){
    Object.assign(note,{id,generation,...value,savedBody:value.body,status:'saved',error:''})
  }
  function loadVideo(id:string,generation:string,value:VideoProgress){
    Object.assign(video,{id,generation,...value,savedPosition:value.position,savedDuration:value.duration,ready:false,status:'saved',error:''})
  }
  function editNote(body:string){
    note.body=body;note.status=noteDirty()?'pending':'saved';clearTimeout(noteTimer)
    if(noteDirty())noteTimer=setTimeout(()=>{noteTimer=undefined;void saveNote().catch(()=>{})},1000)
  }
  function sampleVideo(element:HTMLVideoElement|null){
    if(!element||!video.ready)return
    video.position=Math.max(0,Number.isFinite(element.currentTime)?element.currentTime:0)
    video.duration=Math.max(0,Number.isFinite(element.duration)?element.duration:0)
    if(videoDirty())video.status='pending'
  }
  function tickVideo(element:HTMLVideoElement|null){
    sampleVideo(element)
    if(!element?.paused&&!videoTimer&&videoDirty())videoTimer=setTimeout(()=>{videoTimer=undefined;void saveVideo().catch(()=>{})},5000)
  }
  function saveNote():Promise<void>{
    clearTimeout(noteTimer);noteTimer=undefined
    if(notePending)return notePending
    if(!noteDirty()){note.status='saved';return Promise.resolve()}
    notePending=(async()=>{
      while(noteDirty()){
        const {id,generation,body,revision}=note;note.status='saving';note.error=''
        try{
          const result=await api<MaterialNote>(`/materials/${encodeURIComponent(id)}/note`,{generation,body,expected_revision:revision})
          if(note.id===id&&note.generation===generation){note.revision=result.revision;note.savedBody=body;note.status=noteDirty()?'pending':'saved'}
        }catch(e){note.status='error';note.error=message(e);throw e}
      }
    })().finally(()=>{notePending=null})
    return notePending
  }
  function saveVideo():Promise<void>{
    clearTimeout(videoTimer);videoTimer=undefined
    if(videoPending)return videoPending
    if(!videoDirty())return Promise.resolve()
    videoPending=(async()=>{
      while(videoDirty()){
        const {id,generation,position,duration}=video;video.status='saving';video.error=''
        try{
          await api<VideoProgress>(`/materials/${encodeURIComponent(id)}/progress`,{generation,position,duration})
          if(video.id===id&&video.generation===generation){video.savedPosition=position;video.savedDuration=duration;video.status=videoDirty()?'pending':'saved'}
        }catch(e){video.status='error';video.error=message(e);throw e}
      }
    })().finally(()=>{videoPending=null})
    return videoPending
  }
  async function flush(element:HTMLVideoElement|null){
    // pause 的同步事件可能加入相同队列，saveVideo 会复用正在处理的请求。
    if(element&&!element.paused)element.pause()
    sampleVideo(element);cancelTimers();await saveNote();await saveVideo()
  }
  function clear(){cancelTimers();note.id='';video.id='';video.ready=false}
  return {note,video,loadNote,loadVideo,editNote,sampleVideo,tickVideo,saveNote,saveVideo,flush,clear,cancelTimers,noteDirty,videoDirty}
}
