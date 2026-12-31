<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {coastalPrint} from '../coastal_print'
import {bindingFor,effectiveChoice,printedAuthor,usePicture,type CoverBook,type CoverChoice,type Series} from '../cover_design'
import {editionFor,editionArt} from '../edition_art'
import CoverPrint from './CoverPrint.vue'
import {coverMode} from '../privacy'
const props=defineProps<{book:CoverBook;preview?:CoverChoice;mix?:Series[]}>()
const visibility=computed(()=>coverMode(props.book,props.book.format==='漫画'?'comic':'novel'))
const choice=computed(()=>props.preview??effectiveChoice(props.book))
const design=computed(()=>bindingFor(props.book,choice.value,props.mix))
const printed=computed(()=>visibility.value==='show'&&choice.value.edition&&choice.value.edition>1
  ?editionArt(editionFor(props.book,choice.value)):'')
const broken=ref(false)
const hasPhoto=computed(()=>choice.value.photo&&choice.value.insteadOf===props.book.cover_sha256&&visibility.value==='show')
const picture=computed(()=>visibility.value!=='hide'&&(hasPhoto.value||usePicture(props.book,choice.value))?props.book.cover_url:null)
const photoStyle=computed(()=>({
  '--crop-x':(choice.value.focusX??50)+'%','--crop-y':(choice.value.focusY??50)+'%',
  '--light':(choice.value.exposure??100)+'%','--zoom':(choice.value.zoom??100)/100,
  '--tint':choice.value.ink||(choice.value.edition===7?'#fff3dc':'#f7f4ec'),
  '--mount':choice.value.paper||(choice.value.edition===7?'#142c41':'#212724')
}))
const landscape=ref(false)
watch(picture,()=>{broken.value=false;landscape.value=false})
function sizeComic(event:Event){
  const image=event.target
  landscape.value=props.book.format==='漫画'&&image instanceof HTMLImageElement&&image.naturalWidth>image.naturalHeight
}
// 题名决定图案，署名与来源参与选色。同名书更容易分辨，排序、换页不改变封面。
const title=computed(()=>design.value.title)
const paper=computed(()=>coastalPrint(props.book,choice.value,design.value))
const kind=computed(()=>paper.value.kind)
const jacket=computed(()=>paper.value.jacket)
const colors=computed(()=>paper.value.colors)
const chars=computed(()=>[...title.value])
const vertical=computed(()=>kind.value!=='woods'&&/^\p{Script=Han}{1,10}$/u.test(title.value))
const columns=computed(()=>chars.value.length>5?2:1)
const rows=computed(()=>Math.ceil(chars.value.length/columns.value))
const pitch=computed(()=>rows.value<4?27:23)
const firstColumn=computed(()=>kind.value==='moon'?(columns.value===2?59:38):(columns.value===2?145:139))
const sideCredit=computed(()=>['moon','wave','snow','letter'].includes(kind.value))
const author=computed(()=>printedAuthor(props.book))
</script>

<template>
  <span class="ink-book-cover" :class="{generated:!picture||broken,'cover-obscured':visibility==='blur'}" aria-hidden="true"
    :data-edition="visibility==='show'&&(!picture||broken||hasPhoto)?choice.edition||1:undefined"
    :data-material="visibility==='show'?choice.material:undefined" :data-series="visibility==='show'&&(!picture||broken)?design.series:undefined">
    <svg v-if="visibility==='hide'" class="cover-hidden" viewBox="0 0 172 248" preserveAspectRatio="xMidYMid slice">
      <rect x="9" width="1" height="248" fill="currentColor" opacity=".38"/>
      <rect x="12" width="1" height="248" fill="currentColor" opacity=".13"/>
      <g transform="translate(89 121)" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round">
        <path d="M-12 8V-7Q-6-8 0-4Q6-8 12-7V8Q6 7 0 10Q-6 7-12 8ZM0-4V10"/>
        <path d="M-8-7v-7l5 4q3-1 6 0l5-4v7" opacity=".82"/>
      </g>
    </svg>
    <span v-else-if="picture&&!broken&&hasPhoto" class="edition-photo" :class="'crop-'+((choice.print||0)%6)"
      :data-edition="choice.edition" :style="photoStyle">
      <span class="crop-window"><img loading="lazy" decoding="async" :src="picture" alt="" draggable="false" @error="broken=true"/></span>
      <b>{{title}}</b><small>{{author}}</small><strong v-if="choice.edition===7&&choice.volume">{{choice.volume}}</strong>
    </span>
    <template v-else-if="picture&&!broken">
      <span v-if="landscape&&visibility==='show'" class="comic-mat"><b>{{title}}</b><small>{{author}}</small></span>
      <img :key="picture" loading="lazy" decoding="async" :src="picture" alt="" draggable="false" @load="sizeComic" @error="broken=true">
    </template>
    <span class="edition-front" v-else-if="printed" :data-edition="choice.edition" v-html="printed"/>
    <CoverPrint v-else-if="design.series!=='coast'" :design="design" :author="author"/>
    <svg v-else viewBox="0 0 172 248" preserveAspectRatio="xMidYMid slice" class="diagram"
      :style="{'--paper':colors[0],'--ink':colors[1],'--wash':colors[2],'--spot':colors[3]}">
      <rect width="172" height="248" fill="var(--paper)"/>
      <g v-if="jacket!=='illustrated'" fill="var(--ink)">
        <rect v-if="jacket==='framed'" x="13" y="9" width="151" height="229" fill="none" stroke="currentColor" :style="{color:colors[1]}" opacity=".4"/>
        <path v-if="jacket==='type'" d="M20 22H155M20 216H155" stroke="var(--wash)" opacity=".75"/>
        <path v-else d="M141 19h7v12l-3.5-2.8L141 31Z" fill="var(--spot)"/>
        <g v-if="jacket==='light'" fill="none" stroke="var(--wash)" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round" opacity=".92">
          <path d="M60 141h58m-45 0 6-43h18l6 43M76 98h24v-4H76zM81 94V83h14v11M78 83l10-8 10 8Zm10-8v-4M86 141v-8a2 2 0 0 1 4 0v8M88 104v5m0 8v4"/>
          <path d="M59 88h13m34 0h14M66 82l7 2m32 0 7-2M52 146h26m6 0h37m-52 5h25" opacity=".64"/>
          <circle cx="88" cy="89" r="2" fill="var(--spot)" stroke="none"/>
        </g>
        <g v-if="jacket==='etched'" fill="none" stroke="var(--wash)" opacity=".86">
          <circle cx="113" cy="168" r="8" stroke="none" fill="var(--spot)"/>
          <path d="M20 188q18-8 34-4t34-3 31-2 36-3M20 195q14-7 32-5t39-3 32-2 32-3M20 203q19-9 38-6t37-3 26-2h34"/>
        </g>
        <foreignObject x="21" :y="jacket==='light'?151:jacket==='etched'?42:47" width="134" :height="jacket==='light'?61:110">
          <span class="ink-cover-block press-type" :class="{'aligned':jacket==='type'||jacket==='etched'}">
            <span class="ink-cover-title" :class="{'long-title':chars.length>14,'short-title':chars.length<=6}">{{title}}</span>
          </span>
        </foreignObject>
        <foreignObject x="21" :y="jacket==='light'?22:jacket==='type'?193:208" width="134" height="17">
          <span class="ink-cover-author" :class="{'aligned':jacket!=='framed'}">{{author}}</span>
        </foreignObject>
      </g>
      <g v-else>
      <!-- 灯塔。版心右上让出题签，长题横排时整幅挪到题名下。 -->
      <g v-if="kind==='beacon'" :transform="vertical?'translate(17 15)':'translate(17 94) scale(1 .7)'">
        <path fill="var(--ink)" d="M0 0H142V198H0Z"/>
        <path fill="var(--wash)" d="M0 54Q23 58 37 49T76 45Q41 49 31 63L66 55L94 58L122 44L142 46V126H0Z"/>
        <path fill="var(--paper)" opacity=".33" d="M0 88Q14 78 35 80L7 86L55 83L79 75L142 65V104L81 99L40 93L0 99ZM0 72L19 66L48 68L12 70ZM18 50L56 39L78 43L56 42Z"/>
        <path fill="var(--spot)" opacity=".64" d="M45 64L105 49V68L45 66Z"/>
        <path fill="var(--paper)" d="M32 104L37 71H46L52 105ZM16 101V91H33V102Z"/>
        <path fill="var(--ink)" d="M8 93L19 84L31 86L37 93ZM34 71V68H49V71L46 74H37ZM35 62L41 57V53H42V57L48 62V69H35ZM41 74L43 84L39 98L44 96V102H50L46 73ZM36 80H39V84H36ZM18 94H21V99H18ZM26 95H29V99H26Z"/>
        <path fill="var(--spot)" d="M37 63H40V67H37ZM41 63H46V67H41Z"/>
        <path fill="var(--ink)" d="M0 101L15 98L29 101L41 96L61 105L66 112L86 117L96 126L116 137L0 145ZM142 111L125 116L116 122L87 124L142 128Z"/>
        <path fill="var(--wash)" d="M0 109L19 102L41 105L64 116L36 109L49 118L15 107ZM8 116L36 116L74 131L39 124L23 119ZM68 116L78 121L101 129L83 128Z"/>
        <path fill="var(--paper)" d="M0 134Q18 120 42 132T96 137Q121 125 142 131V135Q127 128 109 137L97 142L101 138Q80 155 45 138Q26 125 16 133L25 132L18 137L20 133Z"/>
        <path fill="var(--wash)" d="M0 143Q17 128 48 144Q77 160 102 145Q129 130 142 140V149Q122 140 93 158Q75 169 42 150Q18 135 0 154ZM0 173Q21 148 47 158C82 173 81 192 142 155V164Q99 204 51 169Q23 154 0 191Z"/>
        <path fill="var(--paper)" d="M0 169Q23 138 47 154L44 151Q57 153 60 163L51 157L54 162L43 155Q28 152 23 160L30 152Q16 157 0 175ZM72 173Q93 178 113 160L106 162Q127 144 142 151V160L132 155L134 159Q123 155 112 164L118 158Q97 181 72 173Z"/>
        <path fill="none" stroke="var(--paper)" opacity=".67" stroke-width=".85" d="M0 140Q20 125 46 141T94 146M9 146Q24 134 56 153M88 157Q108 150 121 143T142 143M0 182Q22 151 42 164T79 185M27 164Q42 162 58 179T97 194M37 167Q42 175 52 185M0 192Q11 174 22 168M101 186Q119 180 142 165M113 187L141 173M123 190L142 181"/>
        <path v-if="vertical" fill="var(--paper)" :d="'M'+(columns===2?91:105)+' 0H142V'+(14+rows*pitch)+'H'+(columns===2?91:105)+'Z'"/>
      </g>
      <!-- 夜航。河道从远处转入近景，月光随水面逐渐展开。 -->
      <g v-else-if="kind==='moon'">
        <g :transform="vertical?undefined:'translate(43 75) scale(.69 .65)'" fill="var(--ink)">
          <path d="M115 34A15 15 0 1 1 101 56A13.7 13.7 0 0 0 115 34Z"/>
          <path d="M90 26l.8 3 3 .8-3 .7-.8 3-.7-3-3-.7 3-.8ZM146 71l.6 2.3 2.2.6-2.2.6-.6 2.3-.6-2.3-2.2-.6 2.2-.6Z"/>
          <path stroke="var(--ink)" stroke-linecap="round" stroke-width="1.45" d="M110 19h.1M153 34h.1M135 27h.1M99 72h.1M117 87h.1M128 70h.1M89 48h.1M155 92h.1"/>
        </g>
        <path fill="var(--wash)" opacity=".4" d="M0 124Q12 118 36 132L56 134L73 142L93 138L108 139L124 132L141 129L172 117V158H0Z"/>
        <path fill="var(--wash)" d="M87 147L117 148C66 153 96 161 132 175S123 214 57 248H0V221C27 206 131 196 99 180S35 157 87 147Z"/>
        <path fill="var(--spot)" d="M0 109L9 115L15 111L23 119L24 126L29 122L42 127L49 139L60 138L80 147L53 154L34 155L59 160L91 178L31 169L61 180L33 178L0 188ZM172 97L158 104L149 120L142 115L132 124L129 132L118 130L109 140L94 145H124L107 149L136 152L112 155L172 169ZM172 184Q157 211 121 220L134 218L92 237L112 233L59 248H172Z"/>
        <path fill="none" stroke="var(--spot)" stroke-width="1.5" d="M153 140L155 102M154 116L143 105M155 125L163 112M31 148L28 116M30 135L40 123M129 235L127 207M128 218L139 203"/>
        <path fill="var(--spot)" d="M139 111L144 102L142 100L150 95L151 90L160 94L163 100L168 108L155 110L146 108ZM16 124L19 118L17 113L26 107L36 110L34 114L42 119L39 126L31 124L28 128ZM116 210L118 205L125 201L133 204L136 200L149 199L154 206L145 211L136 209L130 214Z"/>
        <path fill="var(--ink)" opacity=".77" d="M106 138h3v3h-3ZM112 138h2v3h-2ZM46 141h3v2h-3ZM65 144h2v2h-2ZM89 150h12l-3 1h-8ZM71 158h15l-6 1ZM83 165h13l-4 1ZM91 170h10l-5 1ZM112 177h19l-15 1ZM109 181h11l-7 1ZM117 191h15l-12 1ZM95 204h24l-6 1H91ZM83 209h10l-8 1ZM55 220h26l-20 1ZM33 233h28l-20 1Z"/>
        <path fill="var(--spot)" d="M65 202Q82 204 93 199L87 205H72ZM78 201L80 194L84 196L85 201Z"/>
        <path stroke="var(--ink)" stroke-width="1" d="M80 195h3"/>
      </g>
      <!-- 风帆。帆线和波峰逆向，浪花以纸色留白。 -->
      <g v-else-if="kind==='wave'" :transform="vertical&&rows===5?'translate(0 15)':undefined">
        <path fill="var(--wash)" opacity=".44" d="M0 133L11 129L23 135L39 136L67 147H0ZM172 118L159 124L146 121L130 133L110 136L87 147H172Z"/>
        <path fill="var(--wash)" d="M0 136L23 139L35 146L49 148H0ZM172 131L151 134L142 141L126 140L100 148L130 146L126 150L172 146Z"/>
        <path stroke="var(--wash)" fill="none" stroke-width=".8" d="M14 107h20m3 0h7m-18 5h27M78 126h28m3 0h10M0 154h35m-11 4h18M89 155h59m4-2h20M108 159h24M12 164h24"/>
        <path fill="var(--paper)" stroke="var(--ink)" stroke-width="1.7" d="M62 99L38 159L64 151ZM67 109Q82 126 84 155L69 149Z"/>
        <path fill="var(--wash)" d="M61 115L61 149L43 155Q56 144 61 115ZM70 118L81 150L73 147ZM62 100L48 96L55 101L49 104L62 103Z"/>
        <path fill="none" stroke="var(--ink)" d="M62 94L67 169M39 158L29 167M66 103L98 158M71 150L90 162M53 165L60 159L75 157L81 163Z"/>
        <path fill="var(--ink)" d="M28 166Q62 171 98 156L85 171L51 178L36 175Z"/>
        <path fill="var(--paper)" d="M34 168Q63 172 90 162Q68 173 39 171Z"/>
        <path fill="var(--wash)" d="M0 176C17 161 32 178 50 176S71 165 97 171C134 182 136 156 172 157V180C145 177 132 199 94 184S44 196 0 182ZM0 203Q28 179 73 195T143 195L172 182V213Q143 208 111 223C79 237 63 191 0 225Z"/>
        <path fill="var(--ink)" d="M0 193C32 171 57 195 87 181L82 185C129 205 136 171 172 169V177C141 177 130 212 78 190Q61 183 23 193L35 188L0 199ZM0 226C40 204 54 208 85 225Q111 239 135 220L131 225Q155 212 172 218V238Q113 227 94 248H0Z"/>
        <path stroke="var(--paper)" stroke-width="1.1" fill="none" d="M0 180Q15 171 30 177M80 176Q116 189 138 172L130 181M106 186Q124 189 149 169M0 212Q37 183 81 212T156 197M48 203Q63 202 89 218M0 236Q34 210 71 224M9 239Q33 220 61 226M124 234Q149 221 172 225"/>
      </g>
      <!-- 山水。以远山和近岸夹出一条未落墨的江。 -->
      <g v-else-if="kind==='ridge'" :transform="vertical?(columns===2?'translate(18 28) scale(.84 .94)':'translate(18 28) scale(.94 .94)'):'translate(18 92) scale(1.28 .71)'">
        <path fill="var(--wash)" opacity=".35" d="M0 49L8 39L16 36L25 25L30 28L45 5L54 21L58 17L80 42L89 30L101 33L110 25V68L87 54L64 55L52 50L33 56L15 47Z"/>
        <path fill="var(--wash)" opacity=".75" d="M0 63L16 45L24 42L34 60L52 69L37 70L22 67L8 73L0 75ZM34 78L54 60L63 56L69 46L75 48L83 41L96 57L110 51V93L82 81L57 75Z"/>
        <path fill="var(--ink)" opacity=".8" d="M0 89L7 80L9 61L16 68L22 90L29 92L33 104L50 109L57 116L41 114L46 117L12 115L0 121ZM110 80L104 65L97 83L93 83L82 102L60 109L69 110L51 113L89 113L110 124Z"/>
        <path fill="var(--wash)" d="M0 126L24 122L51 128L78 128L55 131L39 131L28 137L47 143L27 149L0 146ZM110 131L96 128L72 135L88 136L71 140L56 150L65 152L52 161L110 167Z"/>
        <path fill="var(--ink)" d="M0 131L21 142L18 144L40 149L21 153L53 161L37 164L0 183ZM110 141L98 139L89 148L67 154L90 155L78 161L59 165L62 168L32 185L18 194H110ZM40 136L60 134L55 138H44ZM49 133L49 125L53 132Z"/>
        <path fill="none" stroke="var(--ink)" stroke-width=".85" d="M38 27L45 12L50 37M44 21L40 40M84 48L75 66M81 50L75 56M99 59L90 57L79 69M49 96H69M39 100H55M68 119H89M34 121H51M54 143H62M16 146L13 122M14 136L8 126M13 131L21 120M98 161L94 126M95 141L84 137M97 149L105 134"/>
        <path fill="var(--ink)" d="M1 128L9 124L16 128L9 130ZM9 120L16 116L25 119L23 122L14 123ZM77 136L83 132L93 133L96 137L84 139ZM85 127L89 123L97 122L105 127L95 130ZM97 135L110 129V136Z"/>
        <path fill="none" stroke="var(--paper)" opacity=".65" d="M6 175L27 164L19 171M6 165L18 161M73 187L104 161L92 177L107 167M58 190L85 172L71 184"/>
      </g>
      <g v-else-if="kind==='woods'" transform="translate(17 14)">
        <path fill="var(--spot)" opacity=".82" d="M0 0H142V142H0Z"/>
        <path fill="var(--wash)" opacity=".66" d="M0 67L22 57L52 68L70 63L88 67L122 51L142 57V98H0ZM0 44L32 39L63 44L22 43ZM48 27L69 23L94 27L81 28L72 26ZM74 48L121 38L142 41L116 42Z"/>
        <path fill="var(--ink)" opacity=".64" d="M0 72L17 69L37 81L64 88L76 86L96 79L108 81L126 70L142 74V112H0Z"/>
        <path fill="var(--wash)" d="M0 97L44 100L101 96L142 91V122H0Z"/>
        <g v-for="(tree,i) in ['translate(18 118) scale(.72)','translate(43 131) scale(-.87 .84)','translate(109 135)','translate(135 123) scale(-.53 .7)']" :key="i" :transform="tree" fill="var(--ink)">
          <path d="M-4 8Q4-27 0-68L2-102L5-75L4-47L8 12ZM2-66L-20-81L0-71L13-84L11-79ZM2-43L22-66L29-66L16-58ZM2-52L-13-66L-28-63L-13-63Z"/>
          <path d="M-16-94L-8-100L-9-104L3-110L9-104L15-103L21-95L10-96L7-92L-2-94L-9-91ZM-32-79L-26-84L-18-85L-13-90L-6-84L1-81L-12-79L-17-76ZM7-79L11-87L19-85L27-77L12-79ZM13-66L22-72L34-70L37-65L25-63L21-66ZM-30-62L-24-69L-8-70L-3-62L-19-64Z"/>
        </g>
        <path fill="var(--ink)" d="M0 106L32 115L44 125L58 126L65 131L94 124L108 115L122 114L142 102V142H0Z"/>
      </g>
      <g v-else-if="kind==='snow'" :transform="vertical&&rows===5?'translate(0 14)':undefined">
        <path fill="#fffaf0" d="M0 151L26 114L34 120L61 95L73 117L81 120L94 142L135 120L172 146V248H0Z"/>
        <path fill="var(--wash)" d="M0 151L26 114L15 141L30 130L10 154ZM18 154L61 95L49 124L56 121L29 157L40 134ZM61 95L77 138L68 131L82 149L98 145L124 130L94 142L81 120L73 117ZM135 120L112 148L117 133Z"/>
        <path fill="var(--ink)" d="M0 168L21 159L38 163L56 157L92 172L46 164L0 180ZM172 152L153 148L143 159L131 159L103 172L137 164L172 170Z"/>
        <path fill="var(--wash)" d="M0 213Q42 171 101 193Q72 186 0 232ZM172 191Q82 198 45 248H60Q91 210 172 203Z"/>
        <path fill="var(--ink)" d="M114 184L123 175H139L150 183L147 184V194H117V184ZM22 204L31 180L28 182L35 159L40 179L38 179L45 197ZM10 211L17 189L14 192L21 173L27 203Z"/>
        <path fill="var(--spot)" d="M121 185h6v6h-6ZM136 185h6v6h-6Z"/>
      </g>
      <g v-else-if="kind==='letter'" fill="none" stroke="var(--ink)" transform="translate(0 20) rotate(-9 84 156)">
        <path fill="var(--wash)" opacity=".22" stroke="none" d="M19 121H151V202H19Z"/>
        <path d="M19 121H151V202H19ZM19 121L85 171L151 121M19 202L71 160M151 202L99 160"/>
        <path stroke="var(--wash)" stroke-width="1.7" d="M23 125H147V198H23Z" stroke-dasharray="7 5"/>
        <path fill="var(--spot)" stroke="none" d="M75 167L81 159L89 160L96 167L95 175L88 181L79 179L74 174Z"/>
        <path stroke="var(--paper)" d="M79 174L90 165L86 173L79 174Z"/>
        <path stroke="var(--wash)" d="M20 99C39 88 45 105 61 94M21 104Q32 99 43 102T63 99M31 93Q39 94 49 92"/>
      </g>
      <g v-else :transform="vertical?undefined:'translate(-3 77) scale(1.06 .8)'">
        <g v-if="kind==='plum'">
          <path d="M13 206 39 146 40 114 29 61M37 152 88 80 100 29M39 135 61 112 80 47M62 115 93 103M36 103 20 90" fill="none" :stroke="colors[1]" stroke-width="2.2"/>
          <g v-for="(bud,n) in [[30,63],[40,90],[22,89],[74,59],[98,33],[90,81],[94,103],[80,45],[51,123],[63,113]]" :key="n" :transform="'translate('+bud+') rotate('+n*63+')'">
            <path d="M0-2C-6-12 6-12 3-3C11-9 14 3 4 2C12 9 0 13 0 4C-4 14-12 6-4 2C-15 3-10-10 0-2Z" :fill="n%3?'#fff6df':colors[2]" :stroke="colors[2]" stroke-width=".7"/>
            <circle r="2.2" :fill="colors[3]"/>
          </g>
          <path d="M8 196Q55 184 102 199T172 191V209H8Z" :fill="colors[2]"/>
          <path d="M8 195Q45 177 99 194Q135 204 172 184" fill="none" stroke="#fff" stroke-width="5"/>
        </g>
        <g v-else-if="kind==='window'">
          <path d="M24 59H99V167H24Z" :stroke="colors[1]" fill="none" stroke-width="3"/>
          <path d="M61 59V166M24 105H99" :stroke="colors[1]" stroke-width="2"/>
          <path d="M25 168L102 168 171 206H80Z" :fill="colors[1]"/>
          <path d="M64 130L61 114 46 124V142Q46 157 63 152L81 159V163H41Q27 130 64 130Z" :fill="colors[2]"/>
          <path d="M38 170L94 206M86 166L150 206M91 180L132 180" :stroke="colors[0]" stroke-width="4"/>
        </g>
        <g v-else-if="kind==='train'" :transform="vertical&&rows===5?'translate(0 36) scale(1 .84)':undefined">
          <path d="M31 71Q43 58 59 64T89 62M41 78Q55 69 68 73T96 70M80 50Q89 51 94 56Q96 49 105 46" :stroke="colors[2]" fill="none" stroke-width="1.5"/>
          <path d="M10 97 36 82 81 120 102 113 147 151H10Z" :fill="colors[2]" opacity=".6"/>
          <path d="M10 112 28 101 91 148H10ZM10 163 46 179 75 201 115 183 164 156V207H10Z" :fill="colors[2]"/>
          <path d="M10 147H164V156H10ZM17 143V125H92Q105 125 111 143Z" :fill="colors[1]"/>
          <path d="M23 132H93" :stroke="colors[0]" stroke-width="5" stroke-dasharray="7 4"/>
          <path d="M10 190V155H164V190H158V175a15 15 0 0 0-30 0V195H122V175a15 15 0 0 0-30 0V201H85V175a15 15 0 0 0-30 0V195H49V175a15 15 0 0 0-30 0V190Z" :fill="colors[1]"/>
          <path d="M10 183 51 196 85 207H10ZM164 175 124 194 104 207H164Z" :fill="colors[1]"/>
        </g>
        <g v-else-if="kind==='lotus'">
          <path d="M64 184Q68 142 56 100M95 181Q82 138 104 116" fill="none" :stroke="colors[1]" stroke-width="2.2"/>
          <path d="M58 112Q28 91 55 48Q82 82 58 112ZM100 123Q93 107 108 96Q114 117 100 123Z" :fill="colors[3]"/>
          <path d="M59 115Q24 111 25 68Q59 81 59 115ZM59 115Q59 83 88 66Q93 111 59 115Z" :fill="colors[2]" :stroke="colors[0]" stroke-width="2"/>
          <path d="M58 114Q39 91 11 93Q23 124 58 114Q83 124 100 90Q72 94 58 114Z" :fill="colors[1]"/>
          <path d="M45 158 16 166C-1 153 39 139 57 154Q90 177 26 170ZM107 146 82 141C95 127 142 136 149 143Q145 155 85 150Z" :fill="colors[2]"/>
          <path d="M103 181 55 176C73 162 158 161 162 181C167 199 63 202 44 184Z" :fill="colors[1]"/>
          <path d="M13 181h26m-14 8h14m75 11h36m-75 4h54" :stroke="colors[2]" stroke-width="2"/>
        </g>
      </g>
      <!-- 竖排按原文从右向左分栏。混排和长题保留完整文本，视觉上最多排三行。 -->
      <g v-if="vertical" fill="var(--ink)">
        <g class="ink-cover-title" text-anchor="middle" font-weight="700" :font-size="pitch-3">
          <text v-for="(c,j) in chars" :key="j" :x="firstColumn-Math.floor(j/rows)*24" :y="40+(j%rows)*pitch">{{c}}</text>
        </g>
        <foreignObject v-if="sideCredit" :x="kind==='moon'?firstColumn+17:firstColumn-32-(columns-1)*24" y="24" width="16" height="83">
          <span class="ink-cover-author upright">{{author}}</span>
        </foreignObject>
        <foreignObject v-else x="18" y="221" width="142" height="17">
          <span class="ink-cover-author">{{author}}</span>
        </foreignObject>
      </g>
      <foreignObject v-else x="18" :y="kind==='woods'?160:8" width="142" height="81">
        <span class="ink-cover-block">
          <span class="ink-cover-title" :class="{'long-title':chars.length>14,'short-title':chars.length<=6}">{{title}}</span>
          <span class="ink-cover-author">{{author}}</span>
        </span>
      </foreignObject>
      </g>
    </svg>
  </span>
</template>

<style scoped>
.ink-book-cover>.edition-front,.ink-book-cover>.edition-front :deep(svg.edition-drawing){display:block;width:100%;height:100%;overflow:hidden}
.ink-book-cover {
  width:100%;aspect-ratio:172/248;display:block;flex:none;position:relative;overflow:hidden;
  border-radius:2px 4px 4px 2px;background:var(--ui-surface);box-shadow:0 1px 2px #1109002b,1px 3px 6px -2px #180f0930,3px 9px 17px -8px #20140940
}
.ink-book-cover::after{
  content:'';position:absolute;inset:0;pointer-events:none;
  box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--ui-ink) 9%,transparent);border-radius:inherit
}
.ink-book-cover>:is(svg,img){position:absolute;inset:0;width:100%;height:100%}
/* 非标准封面保留书名与作者，空出的边缘沿用当前窗口的中性色。 */
.ink-book-cover>img{pointer-events:none;object-fit:contain;background:var(--ui-surface)}
.ink-book-cover.generated,.ink-book-cover:has(.edition-photo,.comic-mat){container-type:inline-size}
/* 横向跨页整图入框，题签与署名只使用画面外的书布。 */
.comic-mat{
  position:absolute;inset:0;display:flex;flex-direction:column;justify-content:space-between;align-items:center;
  color:#f5e9cc;background:var(--tex-linen) center/170px,color-mix(in srgb,var(--cloth,#59666a) 32%,#102127);
  background-blend-mode:soft-light;text-align:center;pointer-events:none
}
.comic-mat :is(b,small){
  display:block;width:86%;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;letter-spacing:.13em;
  font:600 10cqw/1.35 var(--ink-serif);position:relative;top:12.5%;transform:translateY(-50%)
}
.comic-mat small{top:auto;bottom:12%;transform:translateY(50%);font-size:5.2cqw;font-weight:400;color:#e2cc9e}
.ink-book-cover>.comic-mat+img{inset:19% 0;height:62%;background:transparent}
@container (max-width:65px){.comic-mat small{display:none}}
.ink-book-cover:has(.comic-mat)::after{background:linear-gradient(90deg,#0004,#fff2 3%,#0003 5%,transparent 7%);box-shadow:inset 0 0 0 1px #241f193b}
.edition-photo,.crop-window,.edition-photo :is(b,small,strong){position:absolute;display:block;overflow:hidden;inset:0}
.edition-photo{background:var(--mount);color:var(--tint);text-align:center;font-family:var(--ink-serif)}
.ink-book-cover .crop-window img{display:block;object-fit:cover;object-position:var(--crop-x) var(--crop-y);width:100%;height:100%;transform-origin:var(--crop-x) var(--crop-y);transform:scale(var(--zoom));filter:brightness(var(--light))}
.edition-photo :is(b,small,strong){text-overflow:ellipsis;white-space:nowrap;line-height:1.35;font-size:10cqw;inset:76% 0 0;padding:5% 6%;background:var(--mount);letter-spacing:.055em}
.edition-photo small{font-size:5cqw;inset:90% 6% auto;padding:0}
.edition-photo strong{font:800 14cqw/1.1 var(--font-ui);inset:4% auto auto 6%;background:#b63d24;color:white;padding:2% 4%}
.crop-1 .crop-window{top:35%}.crop-1 b{top:8%;bottom:auto}.crop-1 small{top:24%}
.crop-2 .crop-window{left:24%}.crop-2 b{inset:6% auto 6% 3%;padding:0;writing-mode:vertical-rl}.crop-2 small{inset:auto 0 0 auto;padding:3%}
.crop-3 .crop-window{inset:5% 6% 24%}.crop-3 .crop-window:after{content:"";position:absolute;inset:0;background:linear-gradient(90deg,transparent 0 35%,var(--mount) 35% 37%,transparent 37% 73%,var(--mount) 73% 75%,transparent 75%)}
.crop-4 .crop-window{inset:19% 14% 32%}.crop-4 b{font-size:8cqw;top:69%}.crop-4 small{top:83%}
.crop-5 b{background:linear-gradient(transparent,#000c);color:white;inset:60% 0 0;padding-top:24%;font-size:13cqw}
.crop-5 small{background:none;color:white}
.edition-photo[data-edition="7"] b{font-family:var(--font-ui);font-weight:850}
.edition-photo[data-edition="7"].crop-0 img{filter:grayscale(1) brightness(var(--light))}
.ink-book-cover>.cover-hidden{
  color:var(--ui-muted);
  background:
    repeating-linear-gradient(90deg,transparent 0 2px,#243a3309 2px 3px),
    repeating-linear-gradient(0deg,transparent 0 2px,#ffffff23 2px 3px),
    color-mix(in srgb,var(--ui-muted) 13%,var(--ui-surface))
}
.ink-book-cover.cover-obscured>:is(svg,img){filter:blur(16px);transform:scale(1.16)}
.ink-book-cover.generated::after{
  background:
    linear-gradient(90deg,#130f0c35,#130f0c08 1.1%,#fff3 2.5%,#fff0 3.3%,#1d170f0f 4.5%,#1d170f2b 5.2%,#fff2 5.9%,transparent 7.9%,transparent 98%,#130f0c12),
    linear-gradient(180deg,#fff2,transparent 1.1%,transparent 98%,#130f0c0e)
}
/* 仅在可辨认织纹的尺寸上叠印，缩略图保持干净。 */
@container (min-width:100px){
  .ink-book-cover[data-series]::before{
    content:'';position:absolute;inset:0;z-index:1;pointer-events:none;
    background:var(--binding-surface,var(--tex-linen) center/185px);
    opacity:var(--binding-strength,.29);mix-blend-mode:var(--binding-blend,soft-light)
  }
  .ink-book-cover.generated::after{
    z-index:2;box-shadow:inset 1px 1px 1px #fff2,inset 0 0 0 1px #180b0018,inset 1px -1px #0c06041f
  }
}
.ink-cover-block{
  height:100%;display:flex;flex-direction:column;justify-content:center;gap:6px;
  color:var(--ink);text-align:center
}
.ink-cover-title{font-family:Georgia,var(--ink-serif)}
.ink-cover-block .ink-cover-title{
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;
  font-weight:700;font-size:16px;line-height:19px;white-space:normal;text-wrap:balance;overflow-wrap:anywhere;line-break:strict
}
.ink-cover-title.short-title{font-size:21px;letter-spacing:.08em;line-height:26px}
.ink-cover-title.long-title{font-size:13.5px;line-height:17px}
.ink-cover-author{
  display:block;color:var(--ink);text-align:center;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;
  font:11px/16px Georgia,var(--ink-serif);letter-spacing:1px
}
.ink-cover-block.press-type .ink-cover-title{font-weight:600;-webkit-line-clamp:5}
.ink-cover-block.press-type .ink-cover-title.long-title{font-size:15px;line-height:21px}
.ink-cover-block.aligned,.ink-cover-author.aligned{text-align:left}
.ink-cover-author.upright{writing-mode:vertical-rl;height:100%;text-align:start}
@container (max-width:65px){
  .ink-cover-author{display:none}
}
</style>
