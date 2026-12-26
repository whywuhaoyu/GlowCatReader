<script setup lang="ts">
import {computed} from 'vue'
import {bindingFor,type Series} from '../cover_design'
import {canSetVertical,setType,type TypeBox} from '../cover_type'

const props=defineProps<{design:ReturnType<typeof bindingFor>;author:string}>()
const series=computed(()=>props.design.series)
const variant=computed(()=>(props.design.seed>>>9)%3)
const upright=computed(()=>canSetVertical(props.design.title))
const shortQuay=computed(()=>series.value==='quay'&&upright.value&&props.design.title.length<=6)
const inkColumn=computed(()=>upright.value&&props.design.title.length<=6&&variant.value!==2)
const initial=computed(()=>props.design.title.match(/[\p{L}\p{N}]/u)?.[0]||'＊')
const labelWidth=computed(()=>upright.value?([...props.design.title].length<=6?45:71):123)
const inks=computed(()=>{
  const [paper,ink,wash,spot]=props.design.palette
  if(series.value==='woodcut'&&props.design.tone==='stone'){
    return {'--stock':'#f8f5e9','--type':'#124457','--block':'#509097','--detail':'#be5c3d'}
  }
  if(series.value==='reeds'&&props.design.tone==='stone'){
    return {'--stock':'#f3e6cf','--type':'#4b3926','--block':'#948269','--detail':'#9f5032'}
  }
  if(series.value==='horizon'&&props.design.tone==='soot'){
    return {'--stock':'#202321','--type':'#efeee4','--block':'#9fb7ad','--detail':'#bc8c5d'}
  }
  if(shortQuay.value&&props.design.tone==='stone'){
    return {'--stock':'#f5f2e7','--type':'#202f30','--block':'#ac9e83','--detail':'#a64430'}
  }
  if(series.value==='quay'&&props.design.tone==='mint'){
    return {'--stock':'#1f413b','--type':'#f5ead0','--block':'#8a9f92','--detail':'#bc5d3a'}
  }
  if(series.value==='tide'&&props.design.tone==='stone'){
    return {'--stock':'#f7f5ec','--type':'#1a344b','--block':'#788d9e','--detail':'#b76243'}
  }
  if(series.value==='nautical'&&props.design.tone==='stone'){
    return {'--stock':'#efe8d7','--type':'#2b434f','--block':'#927d55','--detail':'#a04f32'}
  }
  return {'--stock':paper,'--type':ink,'--block':wash,'--detail':spot}
})

// 版心与署名各有独立留白。坐标以 172 × 248 的纸面计算，不跟随书架的像素尺寸变化。
type Layout={title:TypeBox;credit:number;reverse?:boolean}
function box(x:number,y:number,w:number,h:number,size:number,credit:number,left=false,sans=false):Layout{
  return {title:{x,y,w,h,size,left,sans},credit}
}
const frames:Partial<Record<Series,Layout>>={
  gilt:box(24,67,128,97,29,171),
  petal:box(22,78,132,84,27,166),
  transit:box(19,14,137,88,24,108,true),
  skyline:box(19,130,137,82,25,216,true),
  jazz:box(18,13,139,87,28,101,true,true),
  orbit:box(17,134,141,81,25,218),
  trails:box(24,28,126,87,25,119,true),
  noir:box(16,126,144,82,26,213),
  prism:box(24,67,127,99,31,173,true,true),
  manuscript:box(28,36,123,98,26,139,true),
  panels:box(18,74,137,82,26,158,true,true),
  burst:box(25,81,125,82,27,164,false,true),
  wash:box(18,16,136,85,27,105),
  atrium:box(21,9,134,81,24,91),
  clock:box(19,135,137,81,25,217),
  folio:box(29,128,131,82,26,218,true,true),
  citadel:box(18,10,139,82,26,95),
  tide:box(21,17,134,74,27,93),
  nautical:box(24,130,118,76,26,209),
  quay:box(20,119,133,83,27,210,true),
  woodcut:box(21,153,135,73,27,20),
  reeds:box(20,14,137,77,27,92),
  horizon:box(18,20,139,84,29,106),
  tram:box(18,17,138,79,27,98,true),
  whale:box(17,128,138,78,27,209),
  speech:box(22,23,128,78,26,103,false,true),
  reel:box(21,76,130,68,24,148,true,true),
}
const layout=computed<Layout>(()=>{
  if(shortQuay.value&&props.design.tone==='stone')return box(20,12,64,83,props.design.title.length>4?20:23,101,true)
  if(shortQuay.value)return box(20,26,83,47,22,209,true)
  if(series.value==='stitched'){
    const width=labelWidth.value
    return {title:{x:147-width,y:34,w:width-14,h:129,size:26,vertical:true},credit:193,reverse:true}
  }
  if(series.value==='wash'&&inkColumn.value){
    return {title:{x:95,y:14,w:55,h:120,size:26,vertical:true},credit:139}
  }
  if(series.value==='bamboo'){
    if(upright.value&&!horizontalBamboo.value)return {title:{x:94,y:19,w:63,h:142,size:28,vertical:true},credit:189}
    return box(19,15,137,96,26,116,true)
  }
  return frames[series.value]!
})
const horizontalBamboo=computed(()=>!upright.value||variant.value===2)
const title=computed(()=>setType(props.design.title,layout.value.title))
const credit=computed(()=>{
  const {x,w,left}=layout.value.title
  if(shortQuay.value&&props.design.tone==='stone'){
    return setType(props.author,{x:20,y:layout.value.credit,w:68,h:15,size:12,left:true},11)
  }
  if(series.value==='quay'){
    const width=Math.min(132,Math.max(37,props.author.length*13))
    return setType(props.author,{x:153-width,y:layout.value.credit,w:width,h:16,size:12},11)
  }
  const narrow=series.value==='wash'&&inkColumn.value||series.value==='bamboo'&&!horizontalBamboo.value
  const width=series.value==='stitched'?105:['burst','petal','nautical'].includes(series.value)?92:128
  return setType(props.author,{x:narrow?80:left?x:88-width/2,y:layout.value.credit,
    w:narrow?77:left?w:width,h:16,size:12,left},11)
})
const panels=computed(()=>series.value==='panels')
const studio=computed(()=>series.value==='manuscript')
</script>

<template>
  <svg class="diagram binding-art" viewBox="0 0 172 248" preserveAspectRatio="xMidYMid slice" :style="inks">
    <rect width="172" height="248" fill="var(--stock)"/>
    <!-- 右订鱼尾题签。短题直排，长题改为宽签横排。 -->
    <g v-if="series==='stitched'">
      <path v-for="i in 11" :key="i" :d="'M'+(i*13-6)+' 0v248'" stroke="var(--type)" stroke-width="5" opacity=".031"/>
      <path d="M162 0v248M153 0v248" stroke="var(--type)" opacity=".26"/>
      <path d="M160 0V248" stroke="var(--type)" stroke-width="1.25"/>
      <g v-for="y in [20,45,96,152,203,228]" :key="y" :transform="'translate(160 '+y+')'">
        <circle r="2.5" fill="var(--stock)" stroke="var(--type)" stroke-width=".75"/>
        <path d="M0 0h13m-13 2h13" stroke="var(--type)" stroke-width="1.1"/>
      </g>
      <path d="M160 20l12-10m-12 218 12 10" stroke="var(--type)" stroke-width="1.2"/>
      <rect :x="140-labelWidth" y="22" :width="labelWidth" height="157" fill="var(--type)"/>
      <rect :x="143-labelWidth" y="25" :width="labelWidth-6" height="151" fill="none" stroke="var(--stock)" stroke-width=".8"/>
      <path v-if="upright" fill="none" stroke="var(--type)" stroke-width=".8" opacity=".36"
        d="M6 189q16-19 38-7t26 4m-68 10q16-19 38-7t26 4M7 203q14-17 34-8m-36 19q8-19 23-16m-21-46q17 10 24-5t26-14m-45 12q10 6 15-3t17-12"/>
      <g transform="translate(25 215) rotate(-4)">
        <path d="M0 0h19v19H0Z" fill="#ad4935"/>
        <path d="M3 15V4h4v5H3m5 1v5m3 0V4m4 0v4h-4m5 7v-4h-4" fill="none" stroke="#ffecd3" stroke-width="1.25"/>
      </g>
    </g>
    <!-- 压金布面的拱券、对开卷草和翼形花饰。 -->
    <g v-else-if="series==='gilt'" stroke="var(--detail)" fill="none">
      <path d="M15 11h147v226H15zM18 14h141v220H18z" stroke-width=".9"/>
      <path d="M20 31q14-1 15-15m107 0q1 14 15 15m0 186q-14 1-15 15M20 217q14 1 15 15M13 38v172m151-172v172" stroke-width=".65"/>
      <g v-for="mirror in ['translate(88 44)','translate(88 44) scale(-1 1)']" :key="mirror" :transform="mirror">
        <path d="M0 14C6 7 8 2 4-9c14-9 28-7 40-1C34-7 28 2 24 10Q8 5 0 14Z" stroke-width=".8"/>
        <path d="M2 10Q10-4 37-10Q23-3 20 5Q10 5 2 10Z" fill="var(--detail)" stroke="none"/>
        <path d="M10-5q11-7 19-6M13-16q16-6 30 1m-34 28q12-4 21 0m-16 2h31" stroke-width=".6"/>
        <path d="M3 158q6 9 24 6c15-2 19 1 23 5-9 5-19 1-22-5M5 161c15 26 34 8 43 17m-36-11c1 7 4 10 10 10" stroke-width=".85"/>
        <path d="M16 168q8 5 15 2-4 5-15-2" fill="var(--detail)"/>
      </g>
      <path :d="variant===1?'M88 23l5 13-5 11-5-11Z':'M88 22l2 9 6 4-6 2-2 10-2-10-6-2 6-4Z'" fill="var(--detail)"/>
      <path d="M88 195l3 5-3 6-3-6zM31 166h114" stroke-width=".65"/>
      <circle cx="88" cy="215" r="2" fill="var(--detail)"/>
    </g>
    <!-- 双版植物图谱。墨线、罩染的叶脉与纸白花瓣相互套印。 -->
    <g v-else-if="series==='petal'">
      <g v-for="loop in ['translate(0 0)','translate(175 252) rotate(180)']" :key="loop" :transform="loop">
        <path d="M-6 108Q14 27 84 39T187 12M26 55Q12 38 22 18M103 40Q135 36 141 2M55 41Q68 50 62 74" fill="none" stroke="var(--type)" stroke-width="1.2"/>
        <g v-for="leaf in [[11,69,-34],[25,50,-85],[35,48,21],[51,42,-8],[64,39,-50],[122,36,119],[140,22,59],[145,27,145],[15,34,28],[129,31,-40],[61,53,103]]" :key="leaf.join()"
          :transform="'translate('+leaf[0]+' '+leaf[1]+') rotate('+leaf[2]+')'">
          <path d="M0 0Q-14-13 2-29Q15-11 0 0" :fill="leaf[0]%2?'var(--block)':'var(--type)'"/>
          <path d="M0-1l2-24m-1 9 4-5m-4 9-4-6m3 11 5-6" fill="none" stroke="var(--stock)" opacity=".7" stroke-width=".7"/>
        </g>
        <g :transform="'translate('+(variant===1?94:85)+' 39) rotate('+(variant*20-16)+')'">
          <g v-for="petal in 7" :key="petal" :transform="'rotate('+petal*360/7+')'">
            <path d="M0 0Q-13-12-11-20Q-6-30 2-24Q15-24 9-13Q7-6 0 0Z" fill="var(--detail)" stroke="var(--stock)" stroke-width=".9"/>
            <path d="M0-1l-4-17M1-3l3-12" fill="none" stroke="var(--stock)" stroke-width=".7" opacity=".8"/>
          </g>
          <circle r="7.2" fill="var(--stock)"/><circle r="4.3" fill="var(--type)"/>
          <circle r="11" fill="none" stroke="var(--type)" stroke-dasharray="1.1 5" stroke-width="2.7"/>
        </g>
        <path d="M0 135Q4 60 42 50M172 108Q166 66 151 61" stroke="var(--type)" fill="none" stroke-width="1"/>
        <circle cx="148" cy="60" r="5.5" fill="var(--detail)"/>
      </g>
    </g>
    <!-- 夕照道口。远山、电车、标杆和自行车散在下半部。 -->
    <g v-else-if="series==='transit'">
      <path d="M17 9h32M17 126h138" stroke="var(--type)" stroke-width=".7" opacity=".55"/>
      <circle :cx="85+variant*21" cy="172" r="24" fill="var(--detail)"/>
      <path d="M0 176l29-13 17 5 31-10 33 19 46-18 16 5v56H0Z" fill="var(--block)" opacity=".64"/>
      <path d="M0 177l21-7 33 20 41-8 10-6 19 7 25-11 23 7v69H0Z" fill="var(--block)"/>
      <path d="M0 184q78-6 172 4v25L0 206Z" fill="var(--stock)"/>
      <path d="M0 187q61-4 172 5m-172 8 172 7" stroke="var(--detail)" stroke-width="3" fill="none"/>
      <path d="M0 193q56-4 172 5" stroke="var(--type)" stroke-width="8" stroke-dasharray="9 3" fill="none"/>
      <path d="M0 209l172 7v32H0Z" fill="var(--type)"/>
      <path d="M2 219l170-1M0 231l172-7M0 244l172-13M0 236l172-9" stroke="var(--stock)" opacity=".7"/>
      <path d="M28 151v85M138 142v72M23 148h13m94-2h16m-17 6h17M28 150Q61 169 138 146m-110 8q50 20 110-2m0-6 34-12M0 136l28 14" fill="none" stroke="var(--type)" stroke-width="1.1"/>
      <path d="M49 223v-60m-8-8 16 12m-16 0 16-12" stroke="var(--type)" stroke-width="3.5"/>
      <path d="M49 207v-35" stroke="var(--stock)" stroke-width="3.7" stroke-dasharray="5 5"/>
      <path d="M39 174h20" stroke="var(--type)" stroke-width="8" stroke-linecap="round"/>
      <circle cx="41" cy="174" r="2.7" fill="var(--detail)"/>
      <g transform="translate(85 230)" stroke="var(--stock)" fill="none">
        <circle r="6"/><circle cx="18" r="6"/>
        <path d="M0 0l5-8 4 8h-9m9 0 6-8H5L3-11h4m11 11-5-13h4"/>
      </g>
    </g>
    <!-- 高楼从两侧向岸边收束，河道的铅灰留白化成题名纸面。 -->
    <g v-else-if="series==='skyline'">
      <path d="M0 0h172v117H0Z" fill="var(--block)" opacity=".3"/>
      <circle :cx="64+variant*17" cy="55" r="32" fill="var(--detail)"/>
      <path d="M0 28l14-6v46h2V36l24-6v59h5V68h11v22h8V57h12l4 34h16V66h11v12h6V42l15 6v31h3V22l25 8v39h16v44H0Z" fill="var(--block)"/>
      <path d="M0 112l4-67 25-8v40l18-3v21h11V84h9v14h18V72l4-18 4 18v24h12V84l23 4V64l20-6v35h4V29l20-10v96l-74-8Z" fill="var(--type)"/>
      <path v-for="level in [48,54,60,66,72]" :key="level" :d="'M9 '+level+'l17-4m129-6 16-5'" stroke="var(--stock)" stroke-width="2.7" stroke-dasharray="2 3" opacity=".72"/>
      <path d="M86 95v-8m4 8v-8m43-15v18m4-20v20m4-22v22M0 105l72 1m-4 4 51-1m-95 3 38-4 21 3-45 2M2 122q41-11 70-8l94-1" fill="none" stroke="var(--stock)" stroke-width="2"/>
      <path d="M8 113h35l16 4h-30zm100-1 44 2 20 7v-5l-31-6zm4 6 35 3-24-1z" fill="var(--block)"/>
      <path d="M17 124h17M128 239h28" stroke="var(--detail)" stroke-width="2"/>
    </g>
    <!-- 斜切的演出海报。黑胶纹与留声机唱臂保留大块留白。 -->
    <g v-else-if="series==='jazz'">
      <path d="M146 0h26v23Z" fill="var(--detail)" opacity=".65"/>
      <path d="M0 229l172-120v139H0Z" fill="var(--block)"/>
      <g :transform="'translate('+(variant===1?87:69)+' 208)'">
        <circle r="76" fill="var(--type)"/>
        <circle v-for="r in [31,36,39,42,47,58,61,63,67,71]" :key="r" :r="r" fill="none" stroke="var(--stock)" stroke-width=".7" opacity=".52"/>
        <path d="M0 0l-60-46a76 76 0 0 1 30-23Z" fill="var(--stock)" opacity=".22"/>
        <circle r="24" fill="var(--detail)"/>
        <circle r="19.5" fill="none" stroke="var(--type)" stroke-width=".7"/>
        <circle r="3" fill="var(--stock)"/>
        <path d="M-9 9h18m-13 3h8" stroke="var(--type)" stroke-width="1"/>
      </g>
      <path d="M150 126l-9 62-25 20" fill="none" stroke="var(--detail)" stroke-width="4"/>
      <path d="M149 128l-9 58-24 20" fill="none" stroke="var(--stock)" stroke-width="1"/>
      <circle cx="150" cy="124" r="9" fill="var(--type)" stroke="var(--detail)" stroke-width="3"/>
      <path d="M110 205l11-8 6 7-11 10z" fill="var(--detail)"/>
    </g>
    <!-- 星图在轨道的交点上套印行星、影面和刻度。 -->
    <g v-else-if="series==='orbit'">
      <g fill="none" stroke="var(--block)" stroke-width=".8">
        <circle cx="88" cy="66" r="52"/>
        <circle cx="88" cy="66" r="56" stroke-dasharray=".85 3" stroke-width="3"/>
        <ellipse cx="88" cy="66" rx="26" ry="52" transform="rotate(19 88 66)"/>
        <ellipse cx="88" cy="66" rx="52" ry="20" transform="rotate(19 88 66)"/>
        <path d="M88 5v122M27 66h122M36 119l98-106"/>
      </g>
      <g :transform="'rotate('+(variant*15-36)+' 88 66)'">
        <circle cx="88" cy="66" r="30" fill="var(--detail)"/>
        <path d="M64 84a30 30 0 0 0 33-47q16 34-33 47Z" fill="var(--stock)" opacity=".65"/>
        <g fill="none" stroke="var(--type)">
          <path d="M119 55c60 5 31 25-41 23S6 59 57 55" stroke-width="1.35"/>
          <path d="M119 58c50 5 22 20-41 17S15 61 57 58" opacity=".7"/>
        </g>
        <circle cx="138" cy="73" r="5" fill="var(--type)"/>
        <circle cx="55" cy="24" r="4" fill="var(--detail)"/>
      </g>
      <path d="M26 28l1.5 5 5 1.5-5 1.5-1.5 5-1.5-5-5-1.5 5-1.5ZM148 88l1.5 5 5 1.5-5 1.5-1.5 5-1.5-5-5-1.5 5-1.5Z" fill="var(--type)"/>
      <path d="M141 19h.1m6 8h.1m8 2h.1M40 92h.1m-15 8h.1m-6-10h.1m-4-12h.1M51 29h.1m75 76h.1M48 118h.1" stroke="var(--type)" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M17 130h21m96 0h21" stroke="var(--block)"/>
    </g>
    <!-- 等高线、测绘网和一条徒步轨迹。 -->
    <g v-else-if="series==='trails'">
      <g fill="none" stroke="var(--block)" stroke-width=".7">
        <path v-for="i in 12" :key="i" :transform="'translate(0 '+(i*6)+' )'"
          d="M-4 88Q17 85 41 109T76 118C125 100 132 155 174 121M-4 176Q27 159 43 164C83 177 77 129 122 168T180 159M45 238Q49 202 89 220T175 195"/>
      </g>
      <path d="M0 0h156v142H0z" fill="var(--stock)"/>
      <path d="M12 14h145v127H12ZM5 19h153M19 9v134m-1 1v104M163 0v248M13 233h159" opacity=".65" stroke="var(--type)" fill="none" stroke-width=".8"/>
      <path d="M27 213l11-7 18-24 26 24 17 12-25-9-11-10-7 2-8-5-6 8Z" fill="var(--block)"/>
      <path d="M8 226l35-27 9 8 11-8 19 17 7-2 17 12-29-5-27-9-15-1Z" fill="var(--type)"/>
      <path d="M26 225c14-18-8-46 13-59s28 9 44 3 12-20 28-17 11 14 26 8 25-34 31-50" fill="none" stroke="var(--detail)" stroke-dasharray="4 3" stroke-width="1.8"/>
      <circle cx="26" cy="225" r="3.7" fill="var(--detail)"/>
      <g :transform="'translate(132 203) rotate('+(variant*18-30)+')'" stroke="var(--type)" fill="var(--stock)">
        <circle r="22"/><circle r="19" stroke-width="2" stroke-dasharray=".7 3"/>
        <path d="M0-26V26M-15 0h30"/>
        <path d="M-5 0l5-25L5 0 0 21Z"/><path d="M-5 0l5-25L5 0Z" fill="var(--detail)"/>
      </g>
      <path d="M22 239h57" stroke="var(--type)" stroke-dasharray="10 4" stroke-width="3"/>
    </g>
    <!-- 疏竹与剑穗。横题时竹枝向下收，空出完整的上半页。 -->
    <g v-else-if="series==='bamboo'">
      <g :transform="horizontalBamboo?'translate(-6 139) scale(1.15 .72)':'scale(.9 1)'">
        <circle :cx="46+variant*6" cy="89" r="29" fill="var(--detail)" opacity=".9"/>
        <path d="M21 0q19 92-4 235M52 0Q39 80 15 138T-4 242" stroke="var(--block)" stroke-width="5" stroke-dasharray="34 1.5 48 1.5" fill="none" opacity=".6"/>
        <path d="M-8 195Q37 173 46 104M30 155Q20 128 4 125M42 119Q66 96 81 58M51 112l34-9M38 135l22 5M1 88q44-36 47-57" fill="none" stroke="var(--type)" stroke-width="1.4"/>
        <path fill="var(--type)" d="M43 123q-15-20-4-49 0 17 4 49m31-48q-8-26 11-45-9 22-11 45m-8 16q-2-25-9-32 16 6 9 32m3-6q9-16 27-17-14 5-27 17M58 105q22-26 35-19-24 6-35 19m14 1q23 0 28 17-15-6-28-17m0 0q-6 17 2 29 3-16-2-29m-12 34q19-8 32-1-17 6-32 1m-5 0q13 5 13 27-13-14-13-27m-30 7q-17-6-18-18 15 6 18 18M37 54q-22-15-7-43-6 27 7 43m0-1q17-20 33-13-12 11-33 13M10 84Q1 64 8 44q9 15 2 40m8-8q23-12 32 1-18 3-32-1"/>
      </g>
      <path d="M0 205l19-3 26 12 12-3 40 10 17-4 35 4 23-7v34H0Z" fill="var(--block)" opacity=".6"/>
      <path d="M0 216l19 5 24-2 15 9 29-2 53 11 32-7v18H0Z" fill="var(--type)"/>
      <g transform="translate(42 176) rotate(22)">
        <path d="M-3 0h6L0 63Z" stroke="var(--type)" fill="var(--stock)"/>
        <path d="M0 0v-28m-11 27h22" stroke="var(--type)" stroke-width="4"/>
        <path d="M0-17q19 0 16 19t8 16m-7-18c-4 8 4 21 11 22" fill="none" stroke="var(--detail)" stroke-width="2"/>
      </g>
    </g>
    <!-- 斜光下的人影，阶梯用负形切进大色面。 -->
    <g v-else-if="series==='noir'">
      <path d="M0 0h172v95l-58 23H0Z" fill="var(--type)"/>
      <path d="M0 0h98L75 83 0 117Z" fill="var(--block)"/>
      <path d="M70 0h69l-39 82-28 2Z" fill="var(--detail)"/>
      <path d="M66 0h10l-3 85H62ZM0 0h24l17 86L0 108Zm172 0h-29L96 85l76-23Z" fill="var(--stock)"/>
      <path d="M0 124L73 82l34-1-8 42Z" fill="var(--detail)"/>
      <path d="M120 80 54 124h118V74Zm-77 44h52v-9h8v-6h8v-6h9v-5h6v-5h6v-4h4v-5h6v-5L89 84Z" fill="var(--stock)"/>
      <path d="M101 85Q65 94 37 123l21-2 49-37Z" fill="var(--stock)"/>
      <g :transform="'translate('+(91+variant*3)+' 81)'" fill="var(--stock)">
        <path d="M-3 0l-1-15-5-1 4-14 3-2v-5h-5l3-2 2-5h7l2 5 4 2H5v6l4 3 3 16-4 1-2-9L5-1H2L0-13 0-1Z"/>
      </g>
      <path d="M22 124h132M24 231h127" stroke="var(--detail)" stroke-width="1.1"/>
    </g>
    <!-- 拼接双色几何印版，开放式左齐标题与细色脊。 -->
    <g v-else-if="series==='prism'">
      <path d="M0 0h15v248H0ZM15 0h72v62H15Z" fill="var(--type)"/>
      <path d="M15 62 87 0v62Zm0 128h76v58H15Z" fill="var(--detail)"/>
      <path d="M88 0h84v61H88Z" fill="var(--block)"/>
      <circle :cx="124+variant*5" cy="30" r="23" fill="var(--stock)"/>
      <path d="M15 248l76-58v58Zm76-58h81v58H91Z" fill="var(--type)"/>
      <path d="M91 248a58 58 0 0 1 58-58v58Z" fill="var(--block)"/>
      <path d="M25 168h95" stroke="var(--type)" stroke-width="1.5"/>
    </g>
    <!-- 毛边稿纸、装订孔、钢笔和一行尚未干透的墨。 -->
    <g v-else-if="series==='manuscript'">
      <path d="M16 0v248M19 0v248M5 26h167M19 157h154" stroke="var(--detail)" stroke-width=".9" opacity=".7"/>
      <path d="M15 4v221" stroke="var(--block)" stroke-width="7" stroke-dasharray="3 16"/>
      <path d="M24 14h32m4 0h9m64 0h17" stroke="var(--block)" stroke-width="2"/>
      <path d="M19 176h153M19 195h153M19 214h153M19 233h153" stroke="var(--block)" stroke-width=".75" opacity=".69"/>
      <path d="M26 172q30-19 21-11l-12 8 25-4c-2 15 23-7 18 2s35-12 26 0M29 188c31-13 5 8 20-2s14-2 23 0M25 209q20-11 52-3m-50 19q39-16 46-3" stroke="var(--type)" stroke-width="1.3" fill="none" stroke-linecap="round"/>
      <g :transform="'translate(76 223) rotate('+(variant*4+53)+') scale(.88)'">
        <path d="M-10-22h20v-93q-10-8-20 0Z" fill="var(--type)"/>
        <path d="M-10-98h20m-20 70h20" stroke="var(--detail)" stroke-width="3"/>
        <path d="M-7-24H7L0 0Z" stroke="var(--type)" fill="var(--detail)"/>
        <path d="M0 0v-15" stroke="var(--type)" stroke-width=".9"/><circle cy="-14" r="2" fill="var(--type)"/>
      </g>
      <path d="M149 249h23v-23Z" fill="var(--block)"/>
    </g>
    <!-- 分镜里的城市、眼神特写与远处的灯，黑白稿只用两块墨版。 -->
    <g v-else-if="panels">
      <path d="M0 0h62L49 69H0ZM66 0h106v58L54 69Z" fill="var(--type)"/>
      <path d="M9 66 29 9l19 49-16-22ZM0 14l20 32L0 28ZM44 0l-7 18 17 9ZM6 45l9 5-15 5Z" fill="var(--stock)"/>
      <path d="M64 44q53-58 108-28-58-13-108 28ZM70 53q47-55 94-20l-14 1q-23 28-80 19Z" fill="var(--stock)"/>
      <path d="M65 49q33-24 63-24t44 13l-2 6q-28-41-105 5Zm13 3q24 9 59-4-31 19-59 4Z" fill="var(--type)"/>
      <circle :cx="103+variant*8" cy="37" r="14" fill="var(--type)"/>
      <circle :cx="99+variant*8" cy="32" r="4.5" fill="var(--stock)"/>
      <path d="M0 189l172-11v70H0Z" fill="var(--type)"/>
      <path d="M2 232l20-26 12 3 30-13 17 10 16-6 12 7 20-17 36 21-21-7-28 17-33-2-24-16-10 9-16 8-10-9Z" fill="var(--stock)"/>
      <g fill="var(--stock)">
        <path d="M35 248v-25h9v-7h9v32Zm22 0v-26h14v26zm28 0v-15h5v-10h19v24zm29 0v-38h15v38zm22 0v-23h14v23Z"/>
        <path d="M0 242l29-16L0 228Zm172-29-17 19 17-7ZM8 199l38-8-13 7Z"/>
      </g>
      <path d="M39 233h14m8 5h9m25-6h12m10-11h10m-10 9h10m11 4h11" stroke="var(--type)" stroke-width="4" stroke-dasharray="3 2"/>
    </g>
    <!-- 对角冲击线、网点和折角气泡。 -->
    <g v-else-if="series==='burst'">
      <rect width="172" height="248" fill="var(--block)"/>
      <path d="M0 6l76 68L58 0h17l22 64 25-64h47l-41 69 44-22v90l-62 33 62 72v6h-48l-32-56-24 56H30l25-52L0 208v-60l39-44L0 69Z" fill="var(--detail)"/>
      <path d="M0 27 61 81 2 56Zm172 0-49 68 49-27ZM6 245l73-85-32 74Zm138 3-43-79 63 79ZM0 96l22 23-22 41Z" fill="var(--type)"/>
      <path v-for="n in 13" :key="n" :d="'M4 '+(n*8-5)+'h153m-147 '+139+'h166'" stroke="var(--type)" stroke-width="3" stroke-linecap="round" stroke-dasharray=".1 8" opacity=".55"/>
      <g :transform="'rotate('+(variant*3-3)+' 86 125)'">
        <path d="M18 58l28 7 12-21 22 17 35-9 4 16 42-8-6 40 19 24-16 17 5 38-40 9-13 34-20-34-50 5-1-14-28 5 3-29-13-15 13-32-9-24 15-2Z" fill="var(--stock)" stroke="var(--type)" stroke-width="3"/>
        <path d="M34 69l13 2 5-6m70 10 26-7-4 19m7 70 4 17-22 5M21 162l-3 15 14-4" stroke="var(--block)" stroke-width="3" fill="none"/>
      </g>
    </g>
    <!-- 电车贴着海岸驶入坡道。架空线、车道和屋檐汇到同一消失点。 -->
    <g v-else-if="series==='tram'">
      <g transform="translate(0 119)">
        <circle :cx="131-variant*15" cy="33" r="24" fill="var(--detail)"/>
        <path d="M0 60 16 42l16-2 4-6 14 11 22 10 27-3 7-8 20 3 9-8 37 20v53H0Z" fill="var(--block)" opacity=".5"/>
        <path d="M0 60h172v26H0Z" fill="var(--block)"/>
        <path d="M2 63h109m6 0h22M20 68h95m10 0h44m-45 5h30" fill="none" stroke="var(--stock)" opacity=".85"/>
        <path d="M0 0 20 15v18h12V28l12 6 2 17h11l3 10 21 6L0 107ZM172 31l-13 5v27h-9l-4-8-11 3v9h-12l-3 4h-17l69 29Z" fill="var(--type)"/>
        <path d="M0 93 97 69l75 20v40H0Z" fill="var(--block)"/>
        <path d="M28 129 96 69h4l49 60M0 99l97-30 75 28" stroke="var(--type)" stroke-width="2" fill="none"/>
        <path d="M17 129 96 69l58 60M0 107l97-38 75 34" stroke="var(--stock)" fill="none"/>
        <path d="M0 120 97 69l75 52" fill="none" stroke="var(--type)" stroke-width="4"/>
        <path d="M20 0v98m-9-81h30m-7-6v13M147 38v49m-14-38h23M108 56v17m-5-15h12M56 37v49m-7-43h17" stroke="var(--type)" stroke-width="2.1"/>
        <path d="M0 4Q53 36 97 66Q130 37 172 6M4 7Q33 43 98 68Q131 52 172 28M0 26Q43 45 97 65L172 42M56 42Q68 42 95 25" fill="none" stroke="var(--type)" stroke-width=".95"/>
        <g :transform="'translate('+(variant*5)+' 0)'">
          <path d="m70 50-9-9h19l-9 9 13 8H61Z" fill="none" stroke="var(--type)" stroke-width="1.8"/>
          <path d="M45 59q0-7 8-7h26q6 0 8 4l13 10v24L87 103H45Z" fill="var(--type)"/>
          <path d="M48 58h36v39H48Zm40 2 10 8v21L88 96Z" fill="var(--stock)"/>
          <path d="M48 81h36v14H48Zm40 0 10-3v10l-10 6Z" fill="var(--detail)"/>
          <path d="M51 64h14v13H51Zm17 0h13v13H68Zm21 1 4 3v9h-4Zm6 5 2 1v5h-2ZM56 59h20v3H56Z" fill="var(--type)"/>
          <path d="M53 75 62 66m-3 10 4-4m8 1 6-7m-4 10 6-6" stroke="var(--stock)" opacity=".74"/>
          <path d="M49 98v7m29-7v7M60 95h13M43 90h44" stroke="var(--type)" stroke-width="2"/>
          <circle v-for="cx in [54,78]" :key="cx" :cx="cx" cy="86" r="2.8" fill="var(--stock)" stroke="var(--type)" />
        </g>
        <path d="M118 13q6-3 11 2l7-6m5 9 5 1 4-5M0 120h15m120 2h37" stroke="var(--type)" fill="none" stroke-width="1.3"/>
      </g>
      <path d="M18 11h38m3 0h9" stroke="var(--detail)" stroke-width="2.6"/>
    </g>
    <!-- 圆月、弧形气泡和飞鲸。留出宽阔的下半页，长题仍有独立的版心。 -->
    <g v-else-if="series==='whale'">
      <circle :cx="58+variant*17" cy="67" r="47" fill="var(--block)" opacity=".42"/>
      <circle :cx="58+variant*17" cy="67" r="40" fill="var(--detail)"/>
      <path d="M4 101Q47 97 78 42T168 8M12 124q94-19 148-81" stroke="var(--type)" stroke-width=".7" fill="none" opacity=".6" stroke-dasharray="7 4 1 3"/>
      <g :transform="variant===1?'translate(172 0) scale(-1 1)':undefined">
        <path d="M20 77Q36 41 93 51l9-10 10 13q16 7 26 0-3-19 19-23-7 12-4 18 8-4 17-1-7 12-25 12-23 33-75 41-21 4-42-5-18-8-8-19Z" fill="var(--type)"/>
        <path d="M18 84q20 8 70-10T140 59Q84 111 36 98 22 95 18 84Z" fill="var(--stock)"/>
        <path d="M23 89q15 7 46-3m-42 7q18 7 51-6m-42 10q23 4 51-10" stroke="var(--type)" stroke-width="1.2" fill="none"/>
        <path d="M63 72q12 26 41 37L86 74ZM38 62q13-8 34-8-19 1-36 13Z" fill="var(--type)"/>
        <path d="M32 70q14-15 55-15M75 84q6 11 20 19" fill="none" stroke="var(--stock)" stroke-width="1.2"/>
        <circle cx="50" cy="76" r="2.5" fill="var(--stock)"/><circle cx="51" cy="76" r="1.2" fill="var(--type)"/>
        <g fill="none" stroke="var(--type)">
          <circle v-for="i in 7" :key="i" :cx="31-15*Math.sin(i/3)" :cy="62-i*6" :r="1+(i%4)*.8"/>
        </g>
      </g>
      <path v-for="(p,i) in [[41,14],[111,18],[137,98],[28,115],[9,54],[128,37],[87,26],[154,78],[59,116]]" :key="i" :transform="'translate('+p.join(' ')+') scale('+(i%2 ? .55 : .95)+')'" d="m0-6 1 5 5 1-5 1-1 6-1-6-5-1 5-1Z" fill="var(--type)"/>
      <path d="M52 232h23m23 0h22" stroke="var(--block)"/><path d="M81 232q5-3 6-7 0 4 6 7-6 1-6 6-1-4-6-6Z" fill="var(--detail)"/>
    </g>
    <!-- 对话框越出网点，猫的轮廓从页脚探出来。 -->
    <g v-else-if="series==='speech'">
      <path d="M0 0h172v248H0Z" fill="var(--block)"/>
      <path v-for="n in 25" :key="n" :d="'M'+(n%2?3:8)+' '+(n*10-6)+'h172'" stroke="var(--type)" stroke-width="3" stroke-linecap="round" stroke-dasharray=".1 10" opacity=".45"/>
      <path d="M11 24Q10 9 34 9h105q22 0 22 21v82q0 20-24 20h-31l11 31-38-31H32q-21 0-21-23Z" fill="var(--type)" transform="translate(4 5)"/>
      <path d="M11 24Q10 9 34 9h105q22 0 22 21v82q0 20-24 20h-31l11 31-38-31H32q-21 0-21-23Z" stroke="var(--type)" stroke-width="3" fill="var(--stock)"/>
      <path d="M19 35v-7q0-12 16-12" fill="none" stroke="var(--detail)" stroke-width="3" stroke-linecap="round"/>
      <g :transform="'translate('+(variant*8-15)+' 0)'">
        <path d="M33 248q-2-31 15-50l-1-48 38 29q12-3 30-1l34-28-1 52q11 15 13 46Z" fill="var(--type)" stroke="var(--stock)" stroke-width="2.5"/>
        <path d="m56 169 18 13-16 10Zm85 0-17 14 16 9Z" fill="var(--detail)"/>
        <g v-for="cx in [77,119]" :key="cx">
          <circle :cx="cx" cy="211" r="13.5" fill="var(--stock)"/><ellipse :cx="cx+variant*4-4" cy="208" rx="5" ry="8" fill="var(--type)"/>
          <circle :cx="cx+variant*4-3" cy="205" r="2" fill="var(--stock)"/>
        </g>
        <path d="M92 223h12l-6 5Z" fill="var(--detail)"/>
        <path d="M98 228q-5 9-12 4m12-4q5 9 12 4m-44-6-40-8m105 8 34-8m-99 13-41 7m106-7 37 6" stroke="var(--stock)" stroke-width="1.7" fill="none" stroke-linecap="round"/>
      </g>
      <g fill="var(--detail)" stroke="var(--type)" stroke-width="1.5"><path d="M16 157 9 143l17 1-3 17zm3 21-10-7 12-7 4 8z"/></g>
    </g>
    <!-- 电影胶卷的两个镜头。星轨、山路和骑行剪影采用三层套色。 -->
    <g v-else-if="series==='reel'">
      <path d="M0 0h172v248H0Z" fill="var(--type)"/>
      <g fill="var(--stock)">
        <rect v-for="k in 17" :key="k" x="4" :y="k*14-8" width="6" height="8" rx=".8"/>
        <rect v-for="k in 17" :key="'r'+k" x="162" :y="k*14-8" width="6" height="8" rx=".8"/>
        <path d="M14 3h144v65H14Zm0 69h144v99H14Zm0 103h144v67H14Z"/>
      </g>
      <circle :cx="97+variant*10" cy="32" r="20" fill="var(--detail)"/>
      <path d="M14 63V35l31-20 41 27 10-6 18 13 44-22v39H14Z" fill="var(--block)"/>
      <path d="M14 63 49 40l33 11 22-3 23 11 31-12v21H14Z" fill="var(--type)"/>
      <path d="M27 22 49 8m-2 11 11-7m10 2 8-4M20 55l29-14 33 11" stroke="var(--type)" fill="none"/>
      <path d="M14 207q47-31 88-18t56 14v39H14Z" fill="var(--block)" opacity=".7"/>
      <path d="M14 228q54-17 144-13v27H14Z" fill="var(--type)"/>
      <path d="M17 238q43-15 139-16" fill="none" stroke="var(--stock)" stroke-width="1.4" stroke-dasharray="9 4"/>
      <g :transform="'translate('+(variant*15-18)+' 0) rotate(-6 82 211)'">
        <g fill="none" stroke="var(--type)" stroke-width="2.1">
          <circle cx="64" cy="208" r="10"/><circle cx="102" cy="208" r="10"/>
          <path d="m64 208 12-13 7 13 12-14H76l-3-5m29 19-9-18h6m-35 18h19"/>
        </g>
        <circle cx="88" cy="182" r="4.2" fill="var(--type)"/>
        <path d="M85 186 74 192l-5 13m6-12 9 3-3 10m2-18 14 3" fill="none" stroke="var(--type)" stroke-linecap="round" stroke-width="3.8"/>
        <path d="M83 183q-1-7 8-6l5 5z" fill="var(--detail)"/>
      </g>
    </g>
    <!-- 松烟山水。短题靠右留出雾峰，横题将日轮沉到山口。 -->
    <g v-else-if="series==='wash'">
      <circle :cx="36+variant*12" :cy="inkColumn?86:157" :r="inkColumn?25:17" fill="var(--detail)" opacity=".86"/>
      <path v-if="inkColumn" d="M0 85l7 4 13-5 11 10 14-4 16 26 9-3 14 18 8 24H0Z" fill="var(--block)" opacity=".27"/>
      <path d="M0 149l9-5 13 4 6 5 15-18 6 1 19 23 5-3 8 5 16 7 8-11 5 3 6-3 15 7 9-7 21-9 12-11v95H0Z" fill="var(--block)" opacity=".37"/>
      <path d="M0 160l27 11 6-3 10 7 8-5 24 13 11-3 16 3 18-8 6 1 14-9 4 3 25-16 10 3v72H0Z" fill="var(--block)" opacity=".85"/>
      <path d="M0 180c36-6 62 17 115 2l-19 6 23-3 53-1v56H0Zm4-19 74 8-55-2Zm139 9 24 2-34 3-15-3Z" fill="var(--stock)" opacity=".79"/>
      <path d="M0 187q16 2 25 11l15 1-7 1 29 5H0Zm172-6-33 12-11-1-18 8-7-1-13 9h82Z" fill="var(--block)" opacity=".6"/>
      <path d="M46 215h77m-98-3h53m57 0h19m-87 8h37m4 0h14m-71 4h15m31 0h61" stroke="var(--block)" stroke-width=".9" opacity=".8"/>
      <!-- 右岸村舍的瓦面、门洞与水中倒影保持细线，在缩略图中仍是完整剪影。 -->
      <g v-if="design.tone==='jade'||variant===1" transform="translate(110 183)">
        <path d="M-11 19 4 13l7 1 18-9 16 3 11-1 10 10-25 4-20-1-17 3Z" fill="var(--type)" opacity=".74"/>
        <path d="M10 9 15 4l10 1 5 5v7H10Zm20-6 5-4 9 3 3 5v6H30Z" fill="var(--stock)"/>
        <path d="M7 9l7-6 13 1 5 6-12-1-5-5-4 6Zm20-5 7-6 12 1 5 6-10-1-6-5-4 6ZM14 12h3v5h-3Zm7-1h5v2h-5Zm13-5h3v6h-3Zm8 0h2v2h-2Z" fill="var(--type)"/>
        <path d="M-1 23h16m8-1 14-1M9 26h22m9-3h12" stroke="var(--type)" stroke-width=".75" fill="none" opacity=".46"/>
      </g>
      <path d="M0 219l12 1 7-3 16 10 14 1 6 4 17 1 8 8 40 7H0Zm172-19-23 6-9 7-17 3 49-2Z" fill="var(--type)"/>
      <g transform="translate(20 228)" fill="var(--type)">
        <path d="M-5 0Q5-14-3-27q-8-14 6-24l11-8-9 11q-8 8-4 17Q11-19 0 0Z"/>
        <path d="M-1-28l-24-22 26 18 18-9-17 12M1-20l14-2 16-16-15 19ZM-2-46l-16-9 19 6Z"/>
        <path d="M-23-52l4-5 18 6-10 1 8 2-18 2Zm11 13 7-3 7 3-10 1 3 3-21-4Zm9-18 15-6 15 1 13 4-18 1 6 2L4-54Zm4 17 15-6 23 4-17 1 6 3Zm15 10 10-6 21 4-10 2 4 2Z"/>
      </g>
      <g :transform="inkColumn?'translate(56 37)':'translate(100 138)'" fill="none" stroke="var(--type)" stroke-linecap="round">
        <path d="M-6 2q5-4 8 2 1-7 8-8M9 12q3-2 5 2 1-5 5-6" stroke-width="1.15"/>
      </g>
      <path d="M142 219h13v18h-13Z" fill="var(--detail)"/>
      <path d="M145 227v-5h6v4h-3m-3 5h6v3h-6m7-6h-4" stroke="var(--stock)" stroke-width=".9" fill="none"/>
    </g>
    <!-- 半圆窗、书堆、台灯与回头的猫。 -->
    <g v-else-if="series==='atrium'">
      <path d="M21 218v-43a67 66 0 0 1 134 0v43Z" fill="var(--block)"/>
      <path d="M27 218v-43a61 60 0 0 1 122 0v43Z" fill="var(--stock)"/>
      <circle :cx="58+variant*21" cy="158" r="22" fill="var(--detail)"/>
      <path d="M28 190l11-8 10 3 31-12 15 7 12-3 9 3 15-10 18 5v43H28Z" fill="var(--block)" opacity=".7"/>
      <path d="M31 182h115M86 113v105M43 134l43 48 47-47" fill="none" stroke="var(--block)" stroke-width="3"/>
      <path d="M0 218h172v30H0Z" fill="var(--type)"/>
      <path d="M7 226h158M14 238h66m-55-5h26m63-1h48" stroke="var(--stock)" opacity=".35"/>
      <g fill="var(--type)">
        <path d="M20 210h45v8H20Zm9-10h41v9H29Zm-2-10 36 2v7l-36-2Z"/>
        <path d="M34 166h18l7 17H27Zm8 15h2v9h-2Z"/>
        <path d="M102 219q-6-11 2-27l6-7q-6-8-4-21l8 7q5-2 10 0l6-7q4 16-5 23 12 15 7 32Z"/>
        <path d="M125 215c24-9 15-30 27-27 11 3-9 15-8 30h-19Z"/>
      </g>
      <path d="M26 214h18m-9-10h25m50-25 4 1m7 0 4-1M116 186l3 2m-12 13c-2 15 7 14 6 19m10-20q5 10-1 20" stroke="var(--stock)" stroke-width="1.4" fill="none"/>
    </g>
    <!-- 蒸汽年代的双层齿轮、表盘和游丝。 -->
    <g v-else-if="series==='clock'">
      <path d="M0 0h172v123H0Z" fill="var(--type)"/>
      <path d="M14 11h147v102H14Zm8 8h131v86H22Z" stroke="var(--stock)" opacity=".5" fill="none"/>
      <g v-for="wheel in [[55,64,1],[132,37,.56],[121,94,.43]]" :key="wheel.join()"
        :transform="'translate('+wheel[0]+' '+wheel[1]+') scale('+wheel[2]+') rotate('+(variant*11)+')'" stroke="var(--detail)" fill="var(--type)">
        <circle r="44" stroke-width="11" stroke-dasharray="7 8.36"/>
        <circle r="39" stroke-width="4"/><circle r="34" stroke-width="1.4"/>
        <circle r="30" stroke="var(--stock)" stroke-width="4.2" stroke-dasharray="1.1 4.136"/>
        <path d="M0-23V23M-23 0h46M-15-15l30 30M15-15l-30 30" stroke-width="4"/>
        <circle r="13" stroke-width="3"/><circle r="6" fill="var(--detail)" stroke="var(--stock)"/>
      </g>
      <path d="M12 129h149M22 233h128" fill="none" stroke="var(--detail)" stroke-width="1.3"/>
      <path d="M163 4v115M13 4v115" fill="none" stroke="var(--stock)" stroke-width="1.5" stroke-dasharray="1 7"/>
      <circle cx="103" cy="66" r="6" fill="var(--stock)"/><circle cx="103" cy="66" r="3" fill="var(--block)"/>
    </g>
    <!-- 大号铅字。首字与竖向色条叠印，书名完整放在下半页。 -->
    <g v-else-if="series==='folio'">
      <path d="M0 0h20v248H0ZM146 0h26v120h-26Z" fill="var(--detail)"/>
      <path d="M8 0v248M11 0v248" stroke="var(--stock)" stroke-width="1.1" opacity=".7"/>
      <path d="M20 120h152" stroke="var(--type)" stroke-width="2"/>
      <text x="83" y="101" font-size="105" font-weight="900" text-anchor="middle" font-family="Georgia, var(--ink-serif)" textLength="99" lengthAdjust="spacingAndGlyphs" fill="var(--type)">{{initial}}</text>
      <path d="M157 15v91" stroke="var(--stock)" stroke-width="4" stroke-dasharray="1.2 5"/>
      <path d="M28 214h112" stroke="var(--block)" stroke-width=".9"/>
      <circle cx="156" cy="215" r="6" fill="var(--detail)"/>
    </g>
    <!-- 雾海中的城堡与索桥。近处的尖塔、背光的山脊和远处的飞鸟构成景深。 -->
    <g v-else-if="series==='citadel'">
      <circle :cx="101+variant*12" cy="176" r="44" fill="var(--detail)"/>
      <path d="M0 154l20 16 16-15 15 24 9-8 22 15 22-15 9 4 12-14 10 8 26-17 11 4v77H0Z" fill="var(--block)" opacity=".54"/>
      <path d="M-4 184q27 11 53 13l54 1q48-11 69-30v80H0Z" fill="var(--block)"/>
      <path d="M0 205h18l35 10 44 4h75v29H0Z" fill="var(--stock)" opacity=".45"/>
      <path d="M20 200h28l14 7 10 11 9 2 6 15 29 13H0v-38Zm77 36 11-19 24-8 8-13 16 4 16-15v63H97Z" fill="var(--type)"/>
      <path d="M83 208v-30h-3l9-26 9 26h-3v13h8v-31h-3l12-37 11 37h-4v28h8v-16h-3l9-23 10 23h-3v28l-33 12Z" fill="var(--type)"/>
      <path d="M111 124v-11l13 4-11 3M88 153v-10l10 3-9 3" stroke="var(--type)" fill="var(--type)"/>
      <path d="M89 183v5m21-23v6m4-6v6m-5 7v5m6-5v5m18-1v6m-24 19v-9q3-10 6 0v9" stroke="var(--stock)" stroke-width="2.2"/>
      <path d="M18 191q34 29 88 7m-84 2q32 25 80 5M26 187v16m13-1v6m13-2v6m14-5v7m15-10v7" stroke="var(--type)" fill="none" stroke-width="1.4"/>
      <path d="M24 136q6-5 11 1 2-8 12-9m-31 20q5-2 9 2 1-7 6-8m16-2q3-2 6 1 2-5 7-6" stroke="var(--type)" fill="none" stroke-linecap="round" stroke-width="1.6"/>
    </g>
    <!-- 海浪套印。让三层浪脊错位，保留卷浪里的负形和木刻留白。 -->
    <g v-else-if="series==='tide'">
      <path d="M27 24h16m94 0h15" fill="none" stroke="var(--block)" opacity=".38"/>
      <g :transform="variant===2?'translate(172 0) scale(-1 1)':variant===1?'translate(-14 6) scale(1.15 1)':undefined">
        <path d="M-8 168Q16 141 47 153T108 165T178 157V252H-8Z" fill="var(--block)" opacity=".46"/>
        <path d="M-5 167Q18 165 36 150C61 130 69 122 84 128Q95 132 95 142C83 132 76 144 85 151Q96 160 119 151T180 143V255H-5Z" fill="var(--block)"/>
        <path d="M-4 173Q15 176 43 149C59 133 69 123 87 129C96 131 100 138 99 146Q90 137 82 143T84 153C110 172 128 137 181 149V253H-4Z" fill="var(--type)"/>
        <path d="M5 172C26 169 41 151 52 139S78 118 89 125Q108 132 103 149Q99 141 95 142Q96 138 92 136Q89 135 88 139Q82 139 79 144C81 140 78 135 74 138Q72 133 66 136Q65 132 60 135Q53 138 48 146C29 168 17 172 5 172Z" fill="var(--stock)"/>
        <path d="M-4 168Q20 164 40 145C60 126 75 113 93 127M13 166C33 158 39 146 54 134Q74 116 89 124M51 136Q58 130 63 131Q67 129 74 131Q80 127 86 133Q90 128 96 134" stroke="var(--block)" stroke-width="1.2" fill="none" stroke-linecap="round"/>
        <path d="M53 135Q67 122 84 126M60 132Q65 129 69 129M79 128Q86 127 93 133M100 139Q100 135 93 128M92 146q-8-4-8 4M86 151q9 10 27 7" fill="none" stroke="var(--type)" stroke-width="1.1" stroke-linecap="round"/>
        <path d="M46 133l1-1m7-3 1-1m9-5h1m14-4h2m8 2h1m10 9h1m5 9v1m-10 9v1m-5 0h1m12 5h1m4-4h1" stroke="var(--block)" stroke-width="1.7" stroke-linecap="round"/>
        <path d="M9 175Q26 171 49 147Q59 136 67 137Q62 157 84 167Q102 175 133 160T180 154L178 171Q155 158 135 168C96 191 54 173 61 144Q39 172 9 175Z" fill="var(--block)"/>
        <path d="M-5 179C28 187 46 156 57 148Q51 170 83 182Q106 190 140 171T180 171V180Q158 167 132 185T83 189Q55 181 49 160Q27 191-5 188Z" fill="var(--stock)"/>
        <path d="M11 179Q30 178 51 155M69 139C66 162 93 179 122 162Q151 147 175 153M72 142C71 164 96 172 119 163M76 148Q85 166 103 165M34 173Q44 166 54 153M53 162Q65 181 84 183Q104 189 125 178M126 178q30-18 52-8" fill="none" stroke="var(--stock)" stroke-width=".85" opacity=".86"/>
        <path d="M-9 204Q28 155 70 188T145 187Q164 172 182 177V252H-9Z" fill="var(--block)"/>
        <path d="M-9 210Q27 169 66 197C103 226 128 211 146 197Q160 185 181 186V252H-9Z" fill="var(--type)"/>
        <path d="M-5 202Q27 168 66 193C109 222 123 210 155 189M-7 216Q21 187 58 203T106 217Q128 220 151 202T180 195M-5 222Q27 191 61 214Q105 241 146 217Q169 202 181 207" fill="none" stroke="var(--stock)" stroke-width="1.7"/>
        <path d="M-8 229Q29 196 66 224T140 231Q161 215 182 219V252H-8Z" fill="var(--block)"/>
        <path d="M-11 243Q28 210 65 235T133 243Q157 229 182 227V254H-11Z" fill="var(--type)"/>
        <path d="M-4 231Q19 212 42 219T96 242M-4 236Q23 216 47 225M2 247Q23 226 56 239M113 245C142 243 155 220 180 225M0 197Q25 175 50 184M84 209Q117 227 145 202" fill="none" stroke="var(--stock)" stroke-width="1" opacity=".75"/>
      </g>
      <path d="M20 232h8v7h-8Z" fill="var(--detail)"/>
    </g>
    <!-- 海图与风向玫瑰。等深线、方位线和航迹给书名留下独立题签区。 -->
    <g v-else-if="series==='nautical'">
      <path d="M7 0v248M160 0v248M0 12h172M0 236h172" fill="none" stroke="var(--type)" opacity=".35" stroke-width=".7"/>
      <path d="M12 17h145v215H12Z" fill="none" stroke="var(--block)" stroke-width="1" stroke-dasharray=".6 3.3"/>
      <path d="M8 32H160M8 76H160M8 120H160M43 12v116M87 12v116M131 12v116M8 19l151 112M8 128 158 24M111 12 61 130M63 12l48 118" fill="none" stroke="var(--block)" stroke-width=".55" opacity=".63"/>
      <g stroke="var(--block)" stroke-linecap="round" stroke-linejoin="round" fill="none">
        <path d="M0 0h66L53 9l-1 6-7-1-7 13-7-2 2 9-7 9-6-5-2 7 5 9-2 9-9 2-3 19-9 5Zm172 26-8 2-7 20 2 5-7 3-9 2 7 5-4 4 4 6-4 7-3 12-6 10-15 3 3 7 4-2 6 10 11-2 6 3-5 15 3 9 8 2 6 15 8 4Zm0 161-12 5-2 10 3 8-9 2-13 16-11 2-10 7-14-1-16 12h84Z" fill="var(--block)" fill-opacity=".42"/>
        <path d="M69 0 58 10l-3 10-9 1-5 9-4 1-1 9-6 7 1 4-4 15-10 5-5 18-13 10M164 17l-5 9-7 22-11 7-2 7 5 3-5 15-3 12-13 9-6 3 3 10 7 3 6 7 12-1-2 14 5 15 9 3 5 13 8 2M82 248l17-15 18-1 11-7 9-1 12-15 5-1-1-7 5-14 16-7" stroke-width=".7"/>
        <path d="M47 11 36 18l-1 5m-6 2-11 7 6 5M10 56l7-4-5-9M20 99l5-3 7 2-7 5Zm132-20-5 13 8 0-1 10m-26 9 9-5 3 5m3 112 6-6 9-2m-13-12-4-4 3-3 4 1-1 6Zm8-16-5 1-3-6 6-2Z" stroke-width=".9"/>
      </g>
      <g transform="translate(87 75)" stroke="var(--type)">
        <circle r="42" fill="var(--stock)" fill-opacity=".8" stroke-width=".75"/>
        <circle r="38" fill="none" stroke-width="3" stroke-dasharray=".75 3.23"/>
        <circle r="34" fill="none" stroke="var(--block)" stroke-width=".75"/>
        <g :transform="'rotate('+((variant-1)*11)+')'">
          <path d="M0-41 7-7 40 0 7 7 0 41-7 7-40 0-7-7Z" fill="var(--stock)" stroke-width=".9"/>
          <path d="M0 0V-41L7-7 40 0 7 0V7L0 41V0H-40L-7 7 0 0-7-7Z" fill="var(--type)" stroke="none"/>
          <path d="M0-30 5-5 30 0 5 5 0 30-5 5-30 0-5-5Z" transform="rotate(45)" fill="var(--block)" stroke-width=".65"/>
          <path d="M0 0V-30L5-5 30 0H0V30L-5 5-30 0Z" transform="rotate(45)" fill="var(--stock)" stroke="none"/>
          <circle r="7.5" fill="var(--stock)" stroke-width="1.15"/>
          <circle r="4.5" fill="var(--detail)" stroke="none"/>
        </g>
      </g>
      <path d="M27 92C58 147 122 107 134 55" stroke="var(--detail)" stroke-width="1" stroke-dasharray="2 2" fill="none"/>
      <path d="M25 92h4m103-37h4" stroke="var(--detail)" stroke-width="4" stroke-linecap="round"/>
      <path d="M111 50q4-3 7-1t6-4" fill="none" stroke="var(--block)" stroke-width=".7"/>
    </g>
    <!-- 海岸木刻。阳刻白线沿滩涂和浪头疏密变化，小舟与远礁留在天际。 -->
    <g v-else-if="series==='woodcut'">
      <path d="M23 52h130v92H23Z" fill="var(--block)" opacity=".19"/>
      <path d="M23 66c15-5 21-4 31-2l6-1 16 5 32 1 10-4 10-1 13-4 12-1v18H23Z" fill="var(--block)" opacity=".62"/>
      <path d="M23 74l7-1 11-3 10 1 8 3 7-1 5 2 20-1 8 1 17-3 7 1 9-5 17-1 4-2v79H23Z" fill="var(--type)"/>
      <path d="M23 78h25l6 2 9-2 25 1 17-2 17 1 8-2 23 1v67H23Z" fill="var(--block)"/>
      <path d="M23 79h12m3-1h16m4 1h27m-53 3h22m8-1h18m12-1h15m5 0h25m1-1h12M27 85h12m4 0h21m9 1h16m-39 3h12m6 1h6m9-1h27m5-5h30"
        stroke="var(--stock)" stroke-width=".85" opacity=".75"/>
      <g :transform="'translate('+(84+variant*12)+' 71)'" fill="var(--type)">
        <path d="M-13 0h19l5-1-3 3-17 1Z M-6-1l2-3h5v3Zm7-3V-14l5 10Z"/>
        <path d="M0-15V2m-6-3v-7m1 1h2m3-5-6 6" fill="none" stroke="var(--type)" stroke-width=".74"/>
      </g>
      <path d="M31 60q5-3 8 1 1-5 7-5m6 2q3-2 4 0 2-3 5-3" stroke="var(--type)" fill="none" stroke-width=".85"/>
      <path d="M23 95q13-2 22-1c19 1 24 9 42 5s24-12 39-11c9 0 14 3 27 2v54H23Z" fill="var(--type)"/>
      <path d="M23 99c19-7 37 0 49 2s27-4 37-8q12-7 29-3l15 3v4q-12 1-21-2c-16-6-17 2-34 6-17 5-32 7-47-1-9-3-16-3-28 3Z" fill="var(--stock)"/>
      <path d="M23 107Q36 100 52 105T80 110L105 105Q90 115 62 114T23 124Zm0 27 8-5q13-8 36-10t40-14q19-13 46-4v43H23Z" fill="var(--block)"/>
      <path d="M23 125L34 118 47 117l8-2 23-1 21-5 8-8q12-5 19-3l8 1 19-1v6l-14-1-6 2-12-2-8 3-8 7-18 6-24 1-8 3-15 1-17 9Z" fill="var(--stock)"/>
      <g fill="none" stroke="var(--stock)" stroke-linecap="round" stroke-width=".9">
        <path d="M23 104q21-7 36 1t40 1l14-6m-64 8q16 4 29 3m-53-2 7-3 10 1m-13 5 16-3 15 4m-21 0 8-1m46-8 19-8 12-1 7 2 22-1"/>
        <path d="M24 135q13-10 33-10l24-3 21-5 11-9 9-2 13 1m-99 24q6-6 25-4l29-5m-37 9 22-4 18-2 17-9m-25 13 19-7 10-11 8-1 12 1 18-5m-53 21 19-13 9-1 17 1"/>
        <path d="M24 92l16-3 12 1m19 6 7 1 17-3m8-3 15-5 30 2m-63 12 8-1m-31 8 7 3 10 1m21 2 4 1 5-5 7-4"/>
      </g>
      <path d="M23 142l12-6 16-2 17-3 22-1 15-9 9-1 12-4 14-1 13-4v33H23Z" fill="var(--type)" opacity=".69"/>
      <path d="M23 144l13-4 22-2 16-4h11l15-4 8-6 8-2-11 8-10 2-2 3-31 7-4 2Zm49 0 27-7 21-11 13-3 20-9v30Z" fill="var(--stock)"/>
      <path d="M99 143l12-4 5-6 20-7 17-10v28Z" fill="var(--block)" opacity=".57"/>
      <path d="M106 143q22-12 30-12l17-7v20Z" fill="var(--type)"/>
      <path d="M120 143l13-7 19-7m-23 14 6-4 11-3m-9 7 16-5" stroke="var(--stock)" stroke-width="1"/>
      <path d="M23 52h130v92H23Z" stroke="var(--type)" fill="none" stroke-width=".55" opacity=".65"/>
      <path d="M83 234h10" stroke="var(--detail)" stroke-width="1.6"/>
    </g>
    <!-- 植物铜版。每支芦穗由茎、叶、籽实和细线组合。 -->
    <g v-else-if="series==='reeds'">
      <path d="M48 228h82m-61 3h39" stroke="var(--block)" stroke-width=".65"/>
      <g fill="none" stroke="var(--block)" stroke-linecap="round">
        <path d="M46 213C36 193 47 168 27 143Q47 155 49 192M87 215Q86 169 111 128 89 161 91 199M118 214Q131 201 146 164 128 184 118 203"/>
        <path d="M46 211Q53 189 76 172T112 146Q84 163 66 175 54 190 46 211ZM132 215q-19-26-53-36 46 9 56 36M92 214q1-27 23-45-22 15-28 41" stroke-width=".65"/>
        <path d="M49 211Q40 177 33 166m55 45q5-36 9-44m30 46q19-39 16-48m-71 48q-18-46-38-60m26 61q-2-10-18-15m64 15q8-30 35-40m-41 42q6-15 20-20" stroke-width="1.1"/>
      </g>
      <g v-for="stem in [[56,214,-26,.85],[67,215,-7,1.07],[83,214,11,.86],[94,215,23,1.06],[105,214,37,.65],[114,214,-14,.72]]"
        :key="stem[0]" :transform="'translate('+stem[0]+' '+stem[1]+') rotate('+(stem[2]+variant*2-2)+') scale('+stem[3]+')'">
        <path d="M0 0Q-1-31 1-43T-9-82M1-38Q-12-42-21-62M0-27Q14-39 14-55M0-13Q-9-27-18-28" stroke="var(--type)" stroke-width=".85" fill="none"/>
        <path d="M-1-34Q-11-53-22-62-17-49-1-34M0-24Q16-37 15-56 9-37 0-24M0-12Q-8-26-19-29-11-19 0-12" fill="var(--block)"/>
        <path d="M-3-46Q-5-63-13-70m15 22q11-10 6-19M-1-55Q-13-61-17-73m18 17q7-3 6-11M-2-60Q-12-67-12-78m10 13q4-8 0-14M-6-72l-5-11m5 10 1-12" stroke="var(--type)" stroke-width=".75" fill="none"/>
        <path d="M-3-49l-8-12 5 4-8-12 11 12-4-13 6 12-5-19 8 17v8l6-15Q9-55-3-49Z" fill="var(--block)" opacity=".63"/>
        <path d="M-7-78l3 6M0-63l-4-8m-1 5-6-10m6 16-9-11m12 16-3-6m8 6 4-6m-7 7-2-8m4 4 2-7" stroke="var(--type)" stroke-width="1.4" stroke-dasharray="1.45 1.65" fill="none"/>
      </g>
      <path d="M36 216h100m-84 3h63m-77-9 11 2m-7-6 13 5 13-3 13 4 12-3 19 4 12-2m12-4-15 8M44 219l14-9m11 6 11-11" stroke="var(--type)" stroke-width=".75" opacity=".76" fill="none"/>
      <path d="M84 229h7v2h-7Z" fill="var(--detail)"/>
    </g>
    <!-- 现代字排。用折线与细致的套色海平线分版，不加入装饰性外文或虚构出版信息。 -->
    <g v-else-if="series==='horizon'">
      <g fill="none" stroke-width=".94">
        <path d="M0 193 58 179 86 166H172M0 196 88 169l84 .5" stroke="var(--block)"/>
        <path d="M0 191l64-13 49 7 59-1" stroke="var(--type)" opacity=".58"/>
        <path :d="variant===1?'M88 169l47 16 37 2':'M87 166l28 19 57 3'" stroke="var(--detail)"/>
        <path d="M95 173h69m-54 4h46m-31 3h42M21 202h37m13 11h34" stroke="var(--block)" opacity=".44" stroke-width=".65"/>
      </g>
      <circle :cx="variant===2?137:43" :cy="variant===2?148:177" r="3.5" fill="var(--detail)"/>
      <path d="M80 228h16m-12 3h8" stroke="var(--block)" stroke-width=".8"/>
    </g>
    <g v-else-if="shortQuay&&design.tone==='stone'">
      <path d="M131 0h41v248h-13V65h-28ZM89 61l42-23v61H89ZM20 135l42 15v47l-42 12ZM99 183h61v29H99Z" fill="var(--detail)"/>
      <path d="M89 60h42v5H89ZM31 208l129-47v2L31 210ZM67 119h32v2H67Z" fill="var(--type)"/>
      <path d="M105 99v82M67 142v-22h22V93m42-81v81m-95 58-15-5 23 10 1 45M150 198v27" stroke="var(--type)" stroke-width=".9" fill="none"/>
      <path d="M130 24l42 16M131 69l41 18M20 137l42 15m39 32h55M162 90v101" stroke="var(--stock)" stroke-width="1.4"/>
      <path d="M12 135v89M16 218l142-50" stroke="var(--block)" fill="none" stroke-width=".85"/>
      <path d="M21 232h31m6 0h17" stroke="var(--type)" stroke-width="1.3"/>
    </g>
    <!-- 布面构成。短题嵌入上方色块的缺口，长题沿下半页的宽版心排布。 -->
    <g v-else-if="series==='quay'">
      <path d="M86 0h86v112H86V77h27V23H86Z" fill="var(--detail)"/>
      <path d="M85 0h1v22h-1v56h1v35h86" fill="none" stroke="var(--type)" stroke-width=".7" opacity=".56"/>
      <path :d="shortQuay?'M121 12v184M58 94h114':'M121 12v92M58 94h114'" fill="none" stroke="var(--type)" stroke-width="1.8"/>
      <path v-if="variant===1" d="M128 12v31M128 56v6M144 94v9" stroke="var(--type)" fill="none" stroke-width=".9"/>
      <path v-if="variant===2" d="m86 78 25 16-25 16Z" fill="var(--type)" opacity=".8"/>
      <path d="M13 0v248" stroke="var(--type)" stroke-width=".65" opacity=".14"/>
      <path d="M20 232h56m-56 3h18" fill="none" stroke="var(--type)" opacity=".68" stroke-width=".7"/>
    </g>
    <g :font-family="layout.title.sans?'var(--font-ui)':'Georgia, var(--ink-serif)'"
      :font-weight="layout.title.sans?800:700" :transform="studio?'rotate(-2 86 89)':undefined">
      <text class="ink-cover-title" :font-size="title.size" :text-anchor="layout.title.left?'start':'middle'"
        :fill="layout.reverse?'var(--stock)':'var(--type)'"><tspan v-for="(line,i) in title.lines" :key="i"
          :x="line.x" :y="line.y" :textLength="line.length" lengthAdjust="spacingAndGlyphs">{{line.text}}</tspan></text>
    </g>
    <text v-if="author" class="ink-cover-author" font-family="Georgia, var(--ink-serif)"
      :font-size="credit.size" :text-anchor="layout.title.left&&(series!=='quay'||shortQuay&&design.tone==='stone')?'start':'middle'" fill="var(--type)"><tspan
        v-for="(line,i) in credit.lines" :key="i" :x="line.x" :y="line.y" :textLength="line.length"
        lengthAdjust="spacingAndGlyphs">{{line.text}}</tspan></text>
  </svg>
</template>

<style scoped>
.binding-art{white-space:pre;pointer-events:none}
.binding-art text{font-kerning:normal;text-rendering:geometricPrecision}
@container (max-width:65px){
  .ink-cover-author{display:none}
}
</style>
