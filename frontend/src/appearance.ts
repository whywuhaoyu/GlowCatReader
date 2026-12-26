import {ref,watch} from 'vue'
import {syncPreference} from './preferences_sync'
const prefKey='inkdesk.appearance'
export const appearance=ref({size:1,density:'normal',motion:'system',navigation:'auto',texture:'print'})
export function hydrateAppearance(){
  let data
  try{data=JSON.parse(localStorage.getItem(prefKey)||'{}')}catch{}
  appearance.value={
    size:[.94,1,1.08,1.16].includes(data?.size)?data.size:1,
    density:data?.density==='compact'?'compact':'normal',
    navigation:data?.navigation==='icons'?'icons':'auto',
    texture:data?.texture==='flat'?'flat':'print',
    motion:data?.motion==='reduce'?'reduce':'system'
  }
}
watch(appearance,v=>{
  const root=document.documentElement
  root.style.setProperty('--font-scale',String(v.size))
  root.style.setProperty('--desk-size',(14*v.size)+'px')
  root.dataset.density=v.density
  root.dataset.motion=v.motion
  root.dataset.navigation=v.navigation
  root.dataset.texture=v.texture
},{deep:true,immediate:true})
export function changeAppearance(patch:Partial<typeof appearance.value>){
  const value={...appearance.value,...patch}
  localStorage.setItem(prefKey,JSON.stringify(value))
  appearance.value=value
  syncPreference(prefKey,value)
}
