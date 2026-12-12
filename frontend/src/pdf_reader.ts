/** 阅读器只加载本机随包资源，不从文档地址推导脚本或外部依赖。 */
import type * as PdfModule from 'pdfjs-dist'
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

export type PdfDocument=Awaited<ReturnType<typeof PdfModule.getDocument>['promise']>
export interface ReaderPosition {page:number;zoom:number;scroll:number;updated_at?:string}
export interface ReaderSelection {page:number;quote:string}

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
  return loading??=import('pdfjs-dist').then(module=>{
    module.GlobalWorkerOptions.workerSrc=pdfWorkerUrl
    return module
  }).catch(error=>{loading=null;throw error})
}

/**
 * 在当前页文字层查找完整原句，忽略排版空白，不把部分相似内容标为引用。
 * @param container 当前页的 PDF.js 文字层容器。
 * @param quote 要核对的完整来源摘录。
 * @return 完整匹配的 DOM 范围；无可靠匹配时返回 null。
 * @author why
 * @date 2026/10/26
 */
export function quoteRange(container:HTMLElement,quote:string,occurrence?:number):Range|null{
  const walker=document.createTreeWalker(container,NodeFilter.SHOW_TEXT)
  const positions:{node:Text;offset:number}[]=[]
  let text='',node:Node|null
  while((node=walker.nextNode())){
    const value=node.textContent||''
    for(let i=0;i<value.length;i++)if(!/\s/.test(value[i])){
      const part=occurrence===undefined?value[i]:value[i].toLowerCase()
      text+=part
      for(let j=0;j<part.length;j++)positions.push({node:node as Text,offset:i})
    }
  }
  const needle=quote.replace(/\s/g,'');if(!needle)return null
  const term=occurrence===undefined?needle:needle.toLowerCase()
  let index=-term.length
  for(let i=0;i<=(occurrence??0);i++){
    index=text.indexOf(term,index+term.length)
    if(index<0)return null
  }
  const start=positions[index],end=positions[index+term.length-1]
  if(!start||!end)return null
  const range=document.createRange();range.setStart(start.node,start.offset);range.setEnd(end.node,end.offset+1)
  return range
}
