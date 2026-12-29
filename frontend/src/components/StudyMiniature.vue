<script setup lang="ts">
import {computed} from 'vue'
import {headland} from '../edition_art'
const props=defineProps<{room:number}>()
const lines=computed(()=>props.room===0?headland(350,40):'')
const ink=['#3d3c36','#ecdebb','#b29c72','#305050','#e6dcc3','#90614b','#163733','#d5c8af','#25384b','#bd9a65']
const rows=computed(()=>props.room===3?1:2)
const amount=computed(()=>[5,18,3,5,8,4,7][props.room])
</script>
<template>
  <span class="room-thumb" :class="'mini-'+room" aria-hidden="true">
    <span v-if="lines||room===3" class="thumb-scene" v-html="lines"/>
    <span v-if="room===5||room===6" class="mini-feature"/>
    <span class="mini-row" v-for="r in rows" :key="r">
      <i v-for="i in amount" :key="i" :style="{'--co':ink[(i*(r===1?7:3)+r+room)%ink.length],
        '--size':(69+(i*17+room+r*4)%25)+'%'}"/>
    </span>
  </span>
</template>
<style scoped>
.room-thumb{--grain:url('../grain-nut.jpg');aspect-ratio:1.52;position:relative;overflow:hidden;display:flex;flex-direction:column;width:100%;
 background:linear-gradient(140deg,#fffdf4,#d9cdb4);color:#284640;isolation:isolate;container-type:inline-size}
.room-thumb:after{content:"";position:absolute;inset:0;box-shadow:inset 0 0 0 1px #38291b16;pointer-events:none;background:linear-gradient(116deg,#fff9eb29,transparent 60%,#120d0b14)}
.thumb-scene{position:absolute;top:0;left:0;width:100%;height:23%}
.thumb-scene :deep(svg){display:block;width:100%;height:100%}
.mini-row{display:flex;align-items:end;justify-content:space-evenly;width:100%;height:50%;position:relative}
.mini-row i{width:6%;height:var(--size);background:linear-gradient(90deg,#0005,#fff2 14%,transparent 47%,#100d0788),var(--co);
 position:relative;box-shadow:1px 1px 3px #210e0766;transform-origin:center bottom}
.mini-row i:before{content:"";position:absolute;inset:10% 16% 11%;border-block:1px solid #f2d78a82}
.mini-row i:after{content:"";position:absolute;inset:24% 32% 47%;background:repeating-linear-gradient(#eee5c784 0 7%,transparent 8% 21%)}
.mini-4{background:linear-gradient(90deg,#120b0796,#140b0566,#0d0805b5),var(--grain) center/315px auto;padding:5.7% 7% 4%;
 border:3px solid #493424;box-shadow:inset 0 0 20px 5px #130d09d6}
.mini-1 .mini-row,.mini-4 .mini-row{justify-content:center;align-items:end;margin-bottom:5%;gap:.5%;width:100%}
.mini-1 .mini-row i:nth-child(5n),.mini-4 .mini-row i{width:4.2%}
.mini-1 .mini-row i:nth-child(7n){transform:rotate(9deg);margin-right:6%}
.mini-1 .mini-row i:nth-child(4n){width:3.6%}
.mini-2 .mini-row:after,.mini-4 .mini-row:after{content:"";width:116%;height:11%;position:absolute;top:100%;background:linear-gradient(#efdbc658,#26150833),var(--grain) center/316px auto;box-shadow:0 5px 7px #271a0e75}
.mini-0 .mini-row i{width:12%;height:84%;background:linear-gradient(90deg,#25190933 0 2%,transparent 6%),linear-gradient(160deg,#faf8ed 0 51%,var(--co) 52%,#efece1)}
.mini-0 .mini-row i:after{background:#42433e;width:6%;left:71%;top:8%;height:34%}
.mini-0{padding:16% 3% 5%;background:#f6f4eb;gap:7%}
.mini-0 .thumb-scene{left:1%;width:98%;top:4%;height:17%;background:#eaece3}
.mini-0 .mini-row i:nth-child(2n){background:linear-gradient(90deg,#ffffff2c,transparent 12%),var(--co)}
.mini-1{background:linear-gradient(107deg,#2111070a,#180c0c3b),url('../walnut-case.jpg') center/100% 100%}
.mini-1 .mini-row{position:absolute;inset-inline:5%;bottom:51%;width:auto;height:39%;margin:0;gap:.2%}
.mini-1 .mini-row+.mini-row{bottom:6.8%}
.mini-1 .mini-row i{width:4.9%;background:linear-gradient(90deg,#0d08077f,#f7eacd45 18%,#41200d22 55%,#0f090997),var(--co)}
.mini-1 .mini-row i:nth-child(7n){margin-right:4%;transform:rotate(8deg)}
.mini-1 .mini-row i:nth-child(4n){background-color:#714633}
.mini-1 .mini-row:nth-child(2) i:nth-child(6n+1){width:6%;background-color:#373837}
.mini-2{--grain:url('../grain-oak.jpg');gap:7.5%;padding:7% 12% 9% 11%;
 background:linear-gradient(116deg,#74543555,transparent 37% 42%,#fffffff2 43% 53%,transparent 54% 82%,#f9f7f398 83% 91%,#bca17f77 92%),#e9e4da}
.mini-2 .mini-row{justify-content:center;gap:5%}
.mini-2 .mini-row i{width:23%;height:91%;background:linear-gradient(90deg,#b09a6e93,transparent 6%),linear-gradient(0deg,#e2d8c7,transparent 9% 86%,#faf9f4),url('../tide-bay.jpg') 48% center/cover;box-shadow:2px 2px 4px #31281f52}
.mini-2 .mini-row i:nth-child(2){background-image:linear-gradient(90deg,#0002,transparent 8%),url('../coast-cat.jpg');background-size:cover}
.mini-2 .mini-row i:nth-child(3){background-position:78%;height:86%}
.mini-2 .mini-row:nth-child(2) i:nth-child(3){background-image:url('../tide-night.jpg')}
.mini-2 .mini-row:nth-child(2) i:first-child{filter:grayscale(.54)}
.mini-2 .mini-row i:after{background:#48382b78;top:9%;height:22%}
.mini-2 .mini-row:after{width:122%;height:8%;box-shadow:3px 5px 7px #392b1f69,inset 1px 1px #fff7}
.mini-3{background:radial-gradient(circle at 29% 48%,#51677f,#131e32 48%,#080f1c);padding:4% 4% 8%;align-items:end}
.mini-3 .thumb-scene{width:48%;left:5%;height:auto;aspect-ratio:1;top:11%;overflow:hidden;
 background:url('../tide-night.jpg') 71% center/cover;border-radius:50%;border:2.1cqw solid #304055;
 box-shadow:0 0 0 2px #0d1320,0 0 0 3px #546075,0 0 12px 3px #030811bd,inset 0 0 10px #000a}
.mini-3 .thumb-scene:after{content:"";position:absolute;bottom:43%;left:67%;width:5%;height:18%;background:#131e2d;box-shadow:0 -2px 6px #ffe0a8;border-top:2px solid #ffda95;transform:skewX(4deg)}
.mini-3 .mini-row{display:flex;align-self:end;margin-top:auto;position:relative;bottom:2%}
.mini-3 .mini-row:after{z-index:-1}
.mini-3 .mini-row{justify-content:end;width:48%;gap:2.2%;height:68%;background:none;padding-inline:5%}
.mini-3 .mini-row i,.mini-3 .mini-row i:nth-child(3){width:15%;height:var(--size);border:none;background:linear-gradient(90deg,#070a12,#34455f76 18%,#0d173484),var(--co);box-shadow:1px 4px 6px #000b}
.mini-3 .mini-row i:nth-child(1){transform:rotate(11deg);margin-right:8%}
.mini-3 .mini-row i:nth-child(2n){background-color:#192840}
.mini-3 .mini-row i:nth-child(3){background-color:#3d4758}
.mini-3 .mini-row:after{content:'';position:absolute;top:100%;right:-11%;height:34%;width:250%;background:linear-gradient(#0709144b,#090907bf),url('../grain-nut.jpg') center/cover;box-shadow:0 -2px 8px #000b}
.mini-4{--grain:url('../grain-elm.jpg');border:1.5cqw solid #896349;box-shadow:inset 0 0 15px #512e1491;
 background:repeating-linear-gradient(to right,#b18c67 0 1px,transparent 1px 9%),linear-gradient(#f3ebd8,#f8edda)}
.mini-4:before{content:'';position:absolute;inset:0 0 0 38%;width:2%;background:var(--grain) center/120px;box-shadow:2px 0 4px #24150670,31cqw 0 #956d47,32cqw 0 5px #2415065c}
.mini-4 .mini-row{gap:1%;justify-content:flex-start;margin-bottom:2%}
.mini-4 .mini-row i{width:8%;margin-inline-start:1%;background:linear-gradient(90deg,#120e0959,#faffff2b 15%,#11172026 80%,#221a1242),#1c344f}
.mini-4 .mini-row i:nth-child(4),.mini-4 .mini-row i:nth-child(7){margin-inline-start:12%;transform:rotate(-10deg)}
.mini-4 .mini-row i:nth-child(3n+2){background-color:#ddd5be}
.mini-4 .mini-row i:after{inset:8% 24% 42%;background:#ece3c5}
.mini-4 .mini-row:last-child i:nth-child(4){width:16%;transform:none;height:106%;margin-inline-start:17%;background:#386767}
.mini-4 .mini-row:last-child i:nth-child(5),.mini-4 .mini-row:last-child i:nth-child(6){display:none}
.mini-5{background:linear-gradient(132deg,#a9a8a4,#efeeea 36% 62%,#c1bfb6);display:block}
.mini-5 .mini-row{position:absolute;width:60%;left:3%;height:45%;top:14%;gap:2%}
.mini-5 .mini-row:last-child{left:70%;width:28%;height:40%;top:35%}
.mini-5 .mini-row:after,.mini-5 .mini-feature:after{content:'';position:absolute;inset:100% -2% -100%;background:linear-gradient(108deg,#b2aea7,#efebe4);border-top:1.5cqw solid #fff;box-shadow:0 -1px 3px #3335}
.mini-5 .mini-row i{width:23%;height:95%;background:url('../sea-wall.jpg') center/cover}
.mini-5 .mini-row i:nth-child(even){background:linear-gradient(140deg,#24242c 42%,var(--co) 43% 65%,#e9e4db 66%)}
.mini-5 .mini-row i:after{display:none}
.mini-5 .mini-row:last-child i{height:var(--size);background:linear-gradient(90deg,#0003,transparent 46%),#243040}
.mini-5 .mini-row:last-child i:first-child{background-color:#bd3423}
.mini-5 .mini-feature{position:absolute;z-index:1;top:21%;left:38%;width:23%;height:49%;background:linear-gradient(90deg,#11312d 4%,#365853 7%,#184340 11%);box-shadow:-2px 4px 7px #15131180}
.mini-5 .mini-feature:before{content:'';position:absolute;inset:10% 15% 58% 74%;background:repeating-linear-gradient(#dfd3b0 0 18%,transparent 19% 25%)}
.mini-5 .mini-feature:after{inset:100% -25% -88%;border-top-width:3cqw}
.mini-6{--grain:url('../grain-pine.jpg');background:linear-gradient(135deg,#844b2c30,#d49c5352 42%,#4d2c1866),url('../bookshop-pine.jpg') center/cover}
.mini-6 .mini-row{position:absolute;left:-3%;top:40%;height:44%;width:44%;transform:skewY(-22deg);padding-inline:1%;
 background:linear-gradient(90deg,#3217087d,#4b2a1955),var(--grain) center/cover;box-shadow:3px 7px 8px #2914009e}
.mini-6 .mini-row:last-child{left:42%;top:13%}
.mini-6 .mini-row i{width:13%;height:94%;background:linear-gradient(90deg,#150e0754,transparent 13% 72%,#150e074b),var(--co);border-top:4.5cqw solid #e9deba;transform:skewX(5deg)}
.mini-6 .mini-row:after{content:'';position:absolute;inset:72% -2% -4%;background:linear-gradient(#b4804347,#6d412849),var(--grain) center/cover;box-shadow:0 -1px #ffdcad}
.mini-6 .mini-feature{position:absolute;top:63%;left:60%;width:24%;height:27%;transform:rotate(-25deg) skew(12deg);background:#21524d;border-block:1px solid #9a845a;box-shadow:0 2px #e6ceac,1px 4px 7px #28160bc4}
.mini-6 .mini-feature:after{content:'';position:absolute;inset:18% 16% 43% 74%;background:#d8cea8}
</style>
