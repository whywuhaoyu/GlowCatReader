import {api} from './api'

/** 打开跨资料引文前，按当前托管内容核对保存时的版本。 */
export async function verifyMaterialSource(id:string,version:string):Promise<void>{
  const current=await api<{verified:boolean;reason:string}>('/workbench/materials/'+encodeURIComponent(id)+'/source-integrity?version='+encodeURIComponent(version||''))
  if(!current.verified)throw new Error('来源资料已变化或不可用，请核对保存时的引用快照。')
}

/** 回到原书前核对快照版本和托管文件内容。 */
export async function verifyBookSource(id:string,version:string|null|undefined):Promise<void>{
  const result=await api<{verified:boolean;reason:string}>('/workbench/books/'+encodeURIComponent(id)+'/source-integrity?version='+encodeURIComponent(version||''))
  if(!result.verified){
    const message=result.reason==='file_missing'?'来源书籍文件不存在。':result.reason==='missing_version'?'旧记录没有保存书籍版本，无法确认原文位置。':result.reason==='file_changed'?'来源书籍文件已变化，无法准确定位原文。':'书籍版本与来源快照不一致，无法准确定位原文。'
    throw new Error(message+'请查看保存的原文快照。')
  }
}
