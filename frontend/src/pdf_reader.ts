/** 阅读器只加载本机随包资源，不从文档地址推导脚本或外部依赖。 */
import type * as PdfModule from 'pdfjs-dist'

export type PdfDocument=Awaited<ReturnType<typeof PdfModule.getDocument>['promise']>
export interface ReaderPosition {page:number;zoom:number;scroll:number;pdf_x?:number;pdf_y?:number;updated_at?:string}
export interface PdfAnchor {occurrence:number;before:string;after:string}
export interface PdfLocation {offset:number;pdf_anchor:PdfAnchor}
export interface ReaderSelection extends PdfLocation {page:number;quote:string}

const maps=import.meta.glob<string>('../node_modules/pdfjs-dist/cmaps/*.bcmap',{query:'?url',import:'default'})
const fonts=import.meta.glob<string>('../node_modules/pdfjs-dist/standard_fonts/*.{pfb,ttf}',{query:'?url',import:'default'})
const wasm=import.meta.glob<string>('../node_modules/pdfjs-dist/wasm/*.wasm',{query:'?url',import:'default'})
const binaryResources:Record<string,Record<string,()=>Promise<string>>>=Object.fromEntries(
  Object.entries({cMapUrl:maps,standardFontDataUrl:fonts,wasmUrl:wasm}).map(([kind,entries])=>[
    kind,Object.fromEntries(Object.entries(entries).map(([path,load])=>[path.split('/').at(-1)!,load]))
  ])
)

export class LocalPdfResources {
  async fetch({kind,filename}:{kind:string;filename:string}){
    const load=binaryResources[kind]?.[filename]
    if(!load)throw new Error('阅读器缺少此文档需要的本地资源。')
    const response=await fetch(await load())
    if(!response.ok)throw new Error('阅读器本地资源未能载入。')
    return new Uint8Array(await response.arrayBuffer())
  }
}
let loading:Promise<typeof PdfModule>|null=null
export function loadPdf(){
  // 构建时 worker 地址与引擎在同一分块。两者都延迟到第一次打开 PDF。
  return loading??=Promise.all([import('pdfjs-dist'),import('pdfjs-dist/build/pdf.worker.min.mjs?url')]).then(([module,worker])=>{
    module.GlobalWorkerOptions.workerSrc=worker.default
    return module
  }).catch(error=>{loading=null;throw error})
}

/** 摘录保留大小写，查找忽略大小写。两者都折叠排版空白及常见印刷连字。 */
export function pdfText(value:string,foldCase=false){
  const compact=value.replace(/\s/g,'').replace(/[\ufb00-\ufb06]/g,ch=>ch.normalize('NFKC'))
  return foldCase?compact.toLowerCase():compact
}

export function quoteOffsets(text:string,term:string,search=false){
  const offsets:number[]=[]
  if(term)for(let from=0;;){
    const index=text.indexOf(term,from)
    if(index<0)break
    offsets.push(index)
    // 查找沿用非重叠计数，摘录也要能选中相互重叠的同句。
    from=index+(search?term.length:1)
  }
  return offsets
}

export function quoteLocation(text:string,length:number,offset:number,occurrence:number):PdfLocation{
  // 避免上下文在代理对中间截断，偏移与 DOM Range 一样按 UTF-16 计。
  const before=text.slice(Math.max(0,offset-24),offset).replace(/^[\udc00-\udfff]/,'')
  const after=text.slice(offset+length,offset+length+24).replace(/[\ud800-\udbff]$/,'')
  return {offset,pdf_anchor:{occurrence,before,after}}
}

export function selectedLocation(container:HTMLElement,range:Range,quote:string):PdfLocation|undefined{
  const prefix=document.createRange()
  prefix.selectNodeContents(container)
  prefix.setEnd(range.startContainer,range.startOffset)
  const text=pdfText(container.textContent||''),term=pdfText(quote),offset=pdfText(prefix.toString()).length
  if(!term||!text.startsWith(term,offset))return
  const occurrence=quoteOffsets(text,term).indexOf(offset)
  if(occurrence>=0)return quoteLocation(text,term.length,offset,occurrence)
}

export function matchQuote(text:string,term:string,offsets:number[],saved?:{offset:number;pdf_anchor?:PdfAnchor}){
  if(offsets.length===1)return 0
  const anchor=saved?.pdf_anchor
  if(anchor&&saved&&(anchor.before||anchor.after)&&offsets[anchor.occurrence]===saved.offset){
    const current=quoteLocation(text,term.length,saved.offset,anchor.occurrence).pdf_anchor
    if(current.before===anchor.before&&current.after===anchor.after)return anchor.occurrence
  }
  return -1
}

/** 只对已确认的命中建立 DOM 范围。一个印刷连字展开成多个字符时仍包含原字形。 */
export function quoteRange(container:HTMLElement,index:number,length:number,foldCase:boolean):Range|null{
  const walker=document.createTreeWalker(container,NodeFilter.SHOW_TEXT)
  const range=document.createRange()
  let at=0,node:Node|null
  while((node=walker.nextNode())){
    const value=node.textContent||''
    let offset=0
    for(const ch of value){
      const next=at+pdfText(ch,foldCase).length
      if(at<=index&&index<next)range.setStart(node,offset)
      offset+=ch.length
      if(next>=index+length){
        range.setEnd(node,offset)
        return range
      }
      at=next
    }
  }
  return null
}
