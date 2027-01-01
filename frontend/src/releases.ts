interface Release {version:string;date:string;sections:{title:string;lines:string[]}[]}
declare const __RELEASES__:{version:string;rows:Release[]}
export const buildVersion=__RELEASES__.version
export const releaseHistory=__RELEASES__.rows.map(row=>{
  const text=row.sections.flatMap(section=>section.lines).join(' ')
  const guide=text.includes('藏书卡')?'私人藏书可从书架或漫画架的「更多操作」进入，选择「藏书卡与套书」。':''
  return {...row,guide}
})
export const currentRelease=releaseHistory.find(item=>item.version===buildVersion)

// 设置目录和更新记录共用同一套检索。支持「0.2.7 装帧」和「装帧 v0.2.7」。
export function findReleases(input:string){
  const text=input.trim().toLowerCase()
  const match=text.match(/(^|\s|\p{Script=Han})v?(\d+\.\d+\.\d+)(?=\s|$|\p{Script=Han})/u)
  const version=match?.[2]
  const term=match?text.replace(match[0],match[1]).trim():text
  const includes=(value:string)=>value.toLowerCase().includes(term)
  const rows=releaseHistory.filter(row=>
    (!version||version===row.version)&&
    (includes('v'+row.version)||includes(row.date)||includes(row.guide)||
      row.sections.some(section=>includes(section.title)||section.lines.some(includes))))
  return {version,term,rows}
}
