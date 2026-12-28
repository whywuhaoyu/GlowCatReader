import type {PdfAnchor} from './pdf_reader'
/** 统一书籍用途和阅读操作契约，保持旧书默认值与正文定位兼容。
 * @author why
 */
export interface Passage {before:string;after:string}
/** 阅读器保存与恢复进度的数据约定。网络目录重排时由服务端将章节标识映射为当前序号。
 * @param chapter 当前目录中的章节序号，从零开始
 * @param offset 按 UTF-16 计数的章内位置
 * @param anchor 用于复核网络正文位置的前后文，旧版和本地图书可省略
 * @return BookPosition 包含章节位置、页码、缩放、滚动位置与更新时间
 * @author why
 * @date 2026/12/18
 */
export interface BookPosition {revision?:number;chapter:number;offset:number;page:number;zoom:number;scroll:number;pdf_x?:number;pdf_y?:number;updated_at:string;anchor?:Passage}
export interface Book {
  id:string;title:string;author:string;format:'txt'|'epub'|'pdf'|'web';category_id:string|null;category?:string
  status:'want'|'reading'|'read';sha256:string;created_at:string;updated_at:string
  chapter_count:number;progress:number;state:BookPosition;duration_seconds:number
  rating?:import('./privacy').Rating;source_id?:string;source_name?:string;downloaded?:number;fresh?:number;finished?:boolean|null;follow?:boolean;source_enabled?:boolean;allow_download?:boolean
  note_count?:number;current_title?:string;current_missing?:boolean;description?:string;latest?:string;source_note?:string
  cover_url:string|null;cover_sha256:string|null;cover_previous?:boolean
  removed:boolean;removed_at:string|null
  group_ids:string[];last_opened_at:string;assistant_mode:'study'|'fiction'|null;assistant_preferences:string
}
export interface BookGroup {id:string;name:string;created_at:string;updated_at:string;count:number}
export interface BookChapter {index:number;title:string;fragment?:string;depth?:number;error?:string;id?:string;downloaded?:boolean;missing?:boolean;damaged?:boolean;fresh?:boolean}
export interface ImageAnchor {index:number;y:number;scroll:number}
export interface BookMark {image_anchor?:ImageAnchor;id:string;chapter:number;offset:number;title:string;created_at:string;quote?:string}
export interface BookAnnotation {chapter_id?:string;pdf_anchor?:PdfAnchor;id:string;chapter:number;offset:number;quote:string;body:string;created_at:string}
export type BookNote = BookAnnotation & {book_id:string}
export type ReadingTarget = {mode?:'review'|'reread';page:number;offset?:number;mark?:BookAnnotation|BookMark;chapterId?:string}
export interface BookDetail extends Book {catalog_id?:string;navigation?:BookChapter[];chapters:BookChapter[];bookmarks:BookMark[];annotations:BookAnnotation[]}
export interface ChapterContent {index:number;title:string;html:string;original_html?:string;original_css?:string;text:string}
export interface BookFont {id:string;name:string;format:string;url:string}
export interface BookSelection {pdf_anchor?:PdfAnchor;quote:string;offset:number;chapter:number}
export interface ReaderSettings {
  mode:'scroll'|'page';font:string;fontSize:number;lineHeight:number;width:number;theme:import('./reader_themes').ReaderTheme
  fontWeight:400|500|600|700;verticalMargin:'compact'|'standard'|'wide'
  paperColor:string;inkColor:string;brightness:number;paperShadow:boolean
  letterSpacing:number;paragraphSpacing:number;indent:boolean;align:'default'|'left'|'justify';margin:'compact'|'standard'|'wide';style:'original'|'custom'
  chapterBoundary:'stop'|'next';arrowStep:'lines'|'half'|'page';arrowLines:number
  // 单独保存滚动阅读的鼠标偏好，旧书里的键盘和分页设置仍按原值生效。
  scrollChapterBoundary:'stop'|'next'
}
export const defaultReaderSettings:ReaderSettings={mode:'scroll',font:'default',fontSize:24,fontWeight:500,verticalMargin:'standard',lineHeight:1.8,width:880,theme:'paper',paperColor:'',inkColor:'',brightness:100,paperShadow:false,letterSpacing:0,paragraphSpacing:.2,indent:true,align:'default',margin:'standard',style:'original',chapterBoundary:'stop',scrollChapterBoundary:'next',arrowStep:'lines',arrowLines:3}
