/** 统一书籍用途和阅读操作契约，保持旧书默认值与正文定位兼容。
 * @author why
 */
export interface BookPosition {chapter:number;offset:number;page:number;zoom:number;scroll:number;updated_at:string}
export interface Book {
  id:string;title:string;author:string;format:'txt'|'epub'|'pdf';category_id:string|null
  status:'want'|'reading'|'read';sha256:string;created_at:string;updated_at:string
  chapter_count:number;progress:number;state:BookPosition;duration_seconds:number
  cover_url:string|null;cover_sha256:string|null
  removed:boolean;removed_at:string|null
  group_ids:string[];last_opened_at:string;assistant_mode:'study'|'fiction'|null;assistant_preferences:string
}
export interface BookGroup {id:string;name:string;created_at:string;updated_at:string;count:number}
export interface BookChapter {index:number;title:string}
export interface BookMark {id:string;chapter:number;offset:number;title:string;created_at:string}
export interface BookAnnotation {id:string;chapter:number;offset:number;quote:string;body:string;created_at:string}
export interface BookDetail extends Book {chapters:BookChapter[];bookmarks:BookMark[];annotations:BookAnnotation[]}
export interface ChapterContent {index:number;title:string;html:string;original_html?:string;original_css?:string;text:string}
export interface BookFont {id:string;name:string;format:string;url:string}
export interface BookSelection {quote:string;offset:number;chapter:number}
export interface ReaderSettings {
  mode:'scroll'|'page';font:string;fontSize:number;lineHeight:number;width:number;theme:import('./reader_themes').ReaderTheme
  paperColor:string;inkColor:string;brightness:number;paperShadow:boolean
  letterSpacing:number;paragraphSpacing:number;indent:boolean;align:'default'|'left'|'justify';margin:'compact'|'standard'|'wide';style:'original'|'custom'
  chapterBoundary:'stop'|'next';arrowStep:'lines'|'half'|'page';arrowLines:number
  // 单独保存滚动阅读的鼠标偏好，旧书里的键盘和分页设置仍按原值生效。
  scrollChapterBoundary:'stop'|'next'
}
export const defaultReaderSettings:ReaderSettings={mode:'scroll',font:'default',fontSize:19,lineHeight:1.9,width:800,theme:'follow',paperColor:'',inkColor:'',brightness:100,paperShadow:false,letterSpacing:0,paragraphSpacing:.85,indent:true,align:'default',margin:'standard',style:'original',chapterBoundary:'stop',scrollChapterBoundary:'next',arrowStep:'lines',arrowLines:3}
