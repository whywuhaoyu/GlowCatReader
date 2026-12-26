/** 用封面版心约束排版。优先保留英文单词、数字和成对标点，长题在可用范围内均衡分行。 */
export type TypeBox = {
  x:number;y:number;w:number;h:number;size:number;left?: boolean;vertical?:boolean;sans?:boolean
}
const graphemes=new Intl.Segmenter('zh',{granularity:'grapheme'})
function width(c:string){
  if(/^[\s.,:;!'’|liI]$/.test(c))return .34
  if(/^[mwMW@%&]$/.test(c))return .99
  if(/^[A-Z]$/.test(c))return .79
  if(/^[\u0020-\u007e]$/.test(c))return .62
  return 1
}
type Piece={text:string;units:number}
function pieces(text:string){
  const tokens:Piece[]=[]
  for(const {segment:c} of graphemes.segment(text)){
    const last=tokens.at(-1)
    if(last&&(/[（《「〈【“‘(]$/u.test(last.text)||/^[，。、？！：；》〉」】）”’\s.,!?:;)]$/u.test(c)||
      (/^[a-z\d]$/i.test(c)&&/[a-z\d]$/i.test(last.text)&&last.units<5.4))){
      last.text+=c
      last.units+=width(c)
    }else tokens.push({text:c,units:width(c)})
  }
  return tokens
}
function wrap(tokens:Piece[],limit:number){
  const lines:Piece[]=[]
  for(const token of tokens){
    const line=lines.at(-1)
    if(!line||line.units+token.units>limit)lines.push({...token})
    else{line.text+=token.text;line.units+=token.units}
  }
  return lines
}
export function canSetVertical(title:string){
  return /^[\p{Script=Han}]{1,10}$/u.test(title)
}
export function setType(title:string,box:TypeBox,minimum=13){
  const {x,y,w,h}=box
  if(box.vertical&&canSetVertical(title)){
    const letters=[...title]
    const cols=letters.length>6?2:1
    const rows=Math.ceil(letters.length/cols)
    const size=Math.min(box.size,h/(rows*1.18),w/(cols*1.12))
    const lines=letters.map((text,i)=>({
      text,x:x+w/2+((cols-1)/2-Math.floor(i/rows))*size*1.12,
      y:y+h/2+(i%rows-(rows-1)/2)*size*1.18+size*.35,length:size
    }))
    return {size,lines}
  }
  const tokens=pieces(title)
  const units=tokens.reduce((sum,t)=>sum+t.units,0)
  for(let size=box.size;;size--){
    const lineHeight=size*1.24,capacity=w/size
    const maxLines=Math.max(1,Math.floor(h/lineHeight))
    let lines=wrap(tokens,capacity)
    if(size>minimum&&lines.length>maxLines)continue
    if(lines.length>maxLines){
      // 极长书名或多人署名使用明确的省略号，绝不让文字伸入另一个版区。
      lines.length=maxLines
      const last=lines[maxLines-1]
      const final=[...graphemes.segment(last.text)].map(c=>c.segment)
      while(final.length&&last.units+1>capacity)last.units-=width(final.pop()!)
      last.text=final.join('').trimEnd()+'…'
      last.units+=1
    }else if(lines.length>1){
      const balanced=wrap(tokens,Math.min(capacity,units/lines.length+.98))
      if(balanced.length===lines.length)lines=balanced
    }
    const tracking=units<=5 ? .105 : units<=10 ? .045 : 0
    return {size,lines:lines.map((line,i)=>({
      text:line.text,x:box.left?x:x+w/2,
      y:y+h/2+(i-(lines.length-1)/2)*lineHeight+size*.35,
      length:Math.min(w,(line.units+Math.max(0,line.units-1)*tracking)*size)
    }))}
  }
}
