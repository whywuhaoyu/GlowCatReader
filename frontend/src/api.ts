/** 本机 JSON 接口和桌面原生调用入口。
 * @author why
 */
export interface DesktopWindow {
  minimize:()=>Promise<void>
  toggleMaximize:()=>Promise<void>
  isMaximized:()=>Promise<boolean>
  isFullscreen:()=>Promise<boolean>
  setFullscreen:(fullscreen:boolean)=>Promise<void>
  close:()=>Promise<void>
  startDragging:()=>Promise<void>
  onResized:(handler:()=>void)=>Promise<()=>void>
}
declare global {interface Window {
  queryLocalFonts?:()=>Promise<ReadonlyArray<{family:string}>>
  __TAURI__?:{
    core:{invoke:<T>(name:string,args?:Record<string,unknown>)=>Promise<T>}
    event:{listen:<T=unknown>(name:string,handler:(event:{payload:T})=>void)=>Promise<()=>void>}
    window:{getCurrentWindow:()=>DesktopWindow}
  }
}}
/** 保留请求结果边界，资料归档据此区分业务拒绝与结果未确认。 */
export class ApiError extends Error {
  constructor(message:string,public status:number|null,public responseComplete:boolean,public detail?:unknown){super(message);this.name='ApiError'}
}
export async function api<T=any>(path:string, body?:unknown,signal?:AbortSignal,onHeaders?:(headers:Headers)=>void):Promise<T>{
  let response:Response
  try{response=await fetch('/api'+path,body===undefined?{signal}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal})}
  catch(error){if(error instanceof Error&&error.name==='AbortError')throw error;throw new ApiError('未收到本机服务的响应。',null,false)}
  let data:any
  try{data=await response.json()}
  catch(error){if(error instanceof Error&&error.name==='AbortError')throw error;throw new ApiError('未收到完整结果，请核对当前资料状态。',response.status,false)}
  if(!response.ok){
    const detail=data?.detail
    // 校验详情可能回显整段选文或数千个标识，仅展示可操作的字段限制。
    const problem=Array.isArray(detail)?detail[0]:null
    const field=problem?.loc?.at(-1)
    const limit=problem?.ctx?.max_length
    const label=field==='quote'?'摘录':field==='body'?'正文':field==='book_ids'?'图书数量':'所填内容'
    const fallback=Number.isSafeInteger(limit)?label+'超过上限（'+limit+'），请缩短或分批操作。':
      response.status===422?'提交内容不符合要求，请检查填写内容或选择范围。':'操作未完成，请稍后重试。'
    const message=typeof detail==='string'?detail:typeof detail?.message==='string'?detail.message:fallback
    throw new ApiError(message,response.status,true,detail)
  }
  onHeaders?.(response.headers)
  return data
}
/** 从光猫主界面发起桌面操作，官网标签不注入这套调用入口。
 * @param command 桌面端注册的命令名
 * @param args 该命令的参数
 * @return 桌面端返回的执行结果
 * @author why
 * @date 2026/12/18
 */
export const native=async<T>(command:string,args?:Record<string,unknown>):Promise<T>=>{
  if(!window.__TAURI__)throw new Error('请在光猫阅读的桌面窗口中操作')
  return window.__TAURI__.core.invoke<T>(command,args)
}
export async function pickFile(kind:string){return native<string|null>('pick_file',{kind})}
