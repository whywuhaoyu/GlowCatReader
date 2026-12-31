interface Release {version:string;date:string;lines:string[]}
declare const __RELEASES__:{version:string;rows:Release[]}
export const buildVersion=__RELEASES__.version
export const releaseHistory=__RELEASES__.rows
export const currentRelease=releaseHistory.find(item=>item.version===buildVersion)
