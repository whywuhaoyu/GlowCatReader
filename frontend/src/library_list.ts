import {onScopeDispose,ref} from 'vue'

/** 每个书库列表独立更新。只允许最后一次读取发布结果，不给写操作加超时或自动重试。 */
export function useLibraryList<T>(name:string,read:(signal:AbortSignal)=>Promise<T>,publish:(value:T)=>void){
  const state=ref<'loading'|'ready'|'failed'>('loading')
  const message=ref('')
  let active:AbortController|undefined
  function cancel(){
    active?.abort()
    active=undefined
  }
  async function reload(){
    cancel()
    const current=new AbortController()
    active=current
    state.value='loading'
    message.value=''
    const timer=setTimeout(()=>current.abort(),15000)
    try{
      const value=await read(current.signal)
      if(active!==current)return false
      if(current.signal.aborted)throw Error()
      publish(value)
      state.value='ready'
      return true
    }catch{
      if(active===current){
        state.value='failed'
        message.value=name+'列表'+(current.signal.aborted?'读取超时':'暂时无法读取')
      }
      return false
    }finally{
      clearTimeout(timer)
      if(active===current)active=undefined
    }
  }
  onScopeDispose(cancel)
  return {name,state,message,reload,cancel}
}
