import {bindingFor,coverSeed,type CoverBook,type CoverChoice} from './cover_design'

const motifs=['beacon','plum','ridge','window','wave','woods','snow','moon','train','lotus','letter'] as const
const plates={
  beacon:['#f2ead7','#142f2d','#567970','#eab676'],
  wave:['#f8eed9','#793426','#c36646','#dfa56a'],
  ridge:['#efe9d9','#233d37','#728a78','#af523b'],
  moon:['#273b58','#faeacc','#7694ab','#0c1c31'],
  woods:['#f5ead4','#263730','#966248','#df996b'],
  letter:['#e9ecde','#234b41','#6e8e79','#b26140'],
  snow:['#c6d3d8','#263e55','#718da0','#bf5d40'],
  plum:['#f6d5a8','#462e27','#ad4431','#d6884b'],
  lotus:['#e5e8dc','#294c40','#83997d','#b75f54'],
  train:['#f2e7ce','#503230','#b87559','#cf5a3d'],
  window:['#cbcfbc','#253f3c','#865443','#bf6545']
}
const stock=[
  ['#205949','#fcf6e8','#d5e5cf','#efb38d'],['#f0ede4','#26362f','#798274','#a14833'],
  ['#974631','#fff6dd','#ebc19e','#ffe6c0'],['#303432','#f6efde','#bfd1bb','#ec9d7f'],
  ['#e7d1bd','#533528','#976044','#ac4c2f'],['#e2e8df','#203f38','#5c857b','#af4f34'],
  ['#263d50','#f5ecd9','#b4cfdb','#e1a26f'],['#f8f5ef','#30362d','#888d7a','#ad4932']
]
const beaconInks=[stock[6],stock[0],stock[3],stock[2],stock[5],stock[0],stock[4],stock[0]]

/** 原海岸版按同一算法出正封、书脊和封底的套色。 */
export function coastalPrint(book:CoverBook,choice:CoverChoice,design:ReturnType<typeof bindingFor>){
  const {title}=design
  const seed=coverSeed(title)
  const kind=(()=>{
    const t=title
    if(/灯塔|港/.test(t))return 'beacon'
    if(/列车|火车|车站|铁道/.test(t))return 'train'
    if(/夜|月|星辰/.test(t))return 'moon'
    if(/雪|霜|冰原/.test(t))return 'snow'
    if(/冬|梅/.test(t))return 'plum'
    if(/花|莲|荷塘/.test(t))return 'lotus'
    if(/山河|山水|峰|岭/.test(t))return 'ridge'
    if(/窗|小猫/.test(t))return 'window'
    if(/笺|书信|邮|信札|来信/.test(t))return 'letter'
    if(/江|水|潮|河|浪|海|帆|航/.test(t))return 'wave'
    if(/林|树|秋/.test(t))return 'woods'
    return motifs[seed%motifs.length]
  })()
  // 纸、墨、套色、点色。同名书保留同一幅画，按署名和来源确定印色。
  // 稀疏的线刻封面和字版穿插在插画之间。书架、首页与详情使用同一装帧，不影响原封面。
  const printSeed=coverSeed([book.author,book.source_name,book.format,book.format==='txt'||book.format==='epub'||book.format==='pdf'?book.sha256:'',choice.variant].filter(Boolean).join(' · '),seed)
  const jacket=(()=>{
    if(kind==='beacon'&&title.length<=9&&!choice.variant)return 'light'
    if(title.length>14)return ['framed','type','etched'][printSeed%3]
    return ['etched','type','framed','illustrated','illustrated'][printSeed%5]
  })()
  // 灯塔线稿采用深色布面，保留海岸书房的松绿色主调。不同版本和来源仍能分开辨认。
  const colors=(()=>{
    if(choice.tone)return design.palette
    if(jacket==='light')return beaconInks[(design.seed>>>15)%beaconInks.length]
    if(jacket!=='illustrated')return stock[(printSeed>>>9)%stock.length]
    const b=book
    const tone=coverSeed([b.author,b.source_name].filter(Boolean).join(' · '),seed)
    if(b.format==='txt'&&(tone>>>16)%4!==1)return plates[kind]
    if(b.format==='web'&&(tone>>>16)%2===0)return plates[kind]
    if(kind==='moon')return ['#28494c','#fff0cc','#8caa9e','#102b2d']
    if(kind==='wave'&&b.format==='epub')return plates.wave
    const variants={beacon:'ridge',wave:'letter',ridge:'beacon',train:'woods',woods:'train',
      snow:'letter',plum:'train',lotus:'plum',letter:'snow',window:'lotus'} as const
    return plates[variants[kind]]
  })()
  return {seed,kind,jacket,colors,printSeed}
}
