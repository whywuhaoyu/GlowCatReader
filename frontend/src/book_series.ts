/** 共享题名和卷序。仅识别有卷、册或分册标记的题名，保留《1984》等数字书名。 */
const volume=/\s*(?:[·.—-]\s*)?(?:第\s*([零〇一二三四五六七八九十百千\d]+)\s*[卷册部集]|[卷册]\s*([零〇一二三四五六七八九十百千\d]+)|[（(【\[]\s*([上中下零〇一二三四五六七八九十百千\d]+)\s*[册卷]?\s*[）)】\]]|([上中下])[册卷]|(?:Vol(?:ume)?\.?|Book|Part)\s*(\d+))\s*$/iu
function sequence(value:string){
  if(/^\d+$/.test(value))return Number(value)
  const order=['上','中','下'].indexOf(value)
  if(order>=0)return order+1
  const powers:Record<string,number>={十:10,百:100,千:1000}
  let total=0,digit=0
  for(const c of value){
    if(powers[c]){
      total+=(digit||1)*powers[c]
      digit=0
    }else digit=digit*10+Math.max(0,'零一二三四五六七八九'.indexOf(c))
  }
  return total+digit
}
export function bookSeries(title:string){
  const text=title.trim().normalize('NFKC').replace(/^《(.+)》$/u,'$1')
  const marker=text.match(volume)
  if(!marker?.index)return {name:text,number:0,numbered:false}
  const name=text.slice(0,marker.index).trim().replace(/^《(.+)》$/u,'$1')
  return {name,number:sequence(marker.slice(1).find(Boolean)!),numbered:true}
}
