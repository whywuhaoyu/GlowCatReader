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
  constructor(message:string,public status:number|null,public responseComplete:boolean){super(message);this.name='ApiError'}
}
export async function api<T=any>(path:string, body?:unknown,signal?:AbortSignal):Promise<T>{
  let response:Response
  try{response=await fetch('/api'+path,body===undefined?{signal}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal})}
  catch(error){if(error instanceof Error&&error.name==='AbortError')throw error;throw new ApiError(error instanceof Error?error.message:'无法连接本机服务',null,false)}
  let data:any
  try{data=await response.json()}
  catch(error){if(error instanceof Error&&error.name==='AbortError')throw error;throw new ApiError('未收到完整结果，请核对当前资料状态。',response.status,false)}
  if(!response.ok)throw new ApiError(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||'操作失败'),response.status,true)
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
