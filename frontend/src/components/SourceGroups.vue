<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import {iconMap} from '../group_icons'
import {ArrowDownToLine,ArrowUpFromLine,BookOpen,Compass,Copy,Ellipsis,Power,Heart,LibraryBig,PenLine,Pin,Plus,Stethoscope,Trash2} from 'lucide-vue-next'
import {groups,center,health,entryMap,newGroup,putGroup,deleteGroup,readGroup,setDefault,shareGroup,resolveScope,downloadJSON,type CenterPlace,type Entry,type Group,type DiscoverEntry} from '../source_center'
import {privacy,showRestricted,type Family} from '../privacy'
import {friendlyError} from '../online'
import ResultPager from './ResultPager.vue'

const props=defineProps<{query:string;busy:boolean;initial?:CenterPlace['groups']}>()
const emit=defineEmits<{top:[];pick:[];edit:[group:Group];test:[items:Entry[]];disable:[items:Entry[]];discover:[where:DiscoverEntry];show:[group:Group];message:[text:string]}>()
const discard=ref<HTMLDialogElement>(),sharing=ref<HTMLDialogElement>(),target=ref<Group>(),file=ref<HTMLInputElement>()
const page=ref(props.initial?.page??1),size=ref(props.initial?.size??12)
const kind=ref(props.initial?.kind??'all'),order=ref(props.initial?.order??'priority')
defineExpose({place:()=>({page:page.value,size:size.value,kind:kind.value,order:order.value})})
const panel=ref<HTMLDivElement>(),menuType=ref<'open'|'more'>('open'),active=ref('')
const listed=(g:Group)=>g.members.map(key=>entryMap.value.get(key)).filter((s):s is Entry=>!!s&&(s.rating!=='adult'||showRestricted.value&&privacy.value.allowGroups))
const matches=computed(()=>{
  const term=props.query.trim().toLocaleLowerCase()
  const items=groups.value.filter(g=>{
    if(term&&!(g.name+' '+g.description).toLocaleLowerCase().includes(term))return false
    if(kind.value==='all')return true
    if(kind.value==='favorite')return g.favorite
    if(kind.value==='missing')return g.members.some(k=>!entryMap.value.has(k))
    const members=listed(g)
    if(kind.value==='mixed')return members.some(s=>s.family==='novel')&&members.some(s=>s.family==='comic')
    return members.some(s=>s.family===kind.value)
  })
  if(order.value==='name')items.sort((a,b)=>a.name.localeCompare(b.name,'zh-CN',{numeric:true}))
  if(order.value==='count')items.sort((a,b)=>b.members.length-a.members.length)
  return items
})
function stats(group:Group){
  const available=listed(group),tests=available.filter(s=>s.test&&!s.platform)
  const enabled=available.filter(s=>s.enabled)
  const use=(family:Family)=>resolveScope(family,{mode:'groups',keys:[group.id]},'search')
  const novel=use('novel'),comic=use('comic')
  const testable=enabled.filter(s=>s.rating!=='adult'&&(!s.platform||s.builtin))
  return {group,available,enabled,testable,working:tests.filter(s=>health(s)==='可阅读'||health(s)==='可浏览').length,
    readable:tests.filter(s=>health(s)==='可阅读').length,checked:tests.length,missing:group.members.filter(k=>!entryMap.value.has(k)).length,
    novel:novel.sources.length,comic:comic.sources.length,sites:novel.official.length+comic.official.length}
}
const shown=computed(()=>matches.value.slice((page.value-1)*size.value,page.value*size.value).map(stats))
const chosen=computed(()=>shown.value.find(row=>row.group.id===active.value))
function toPage(n:number){
  page.value=n
  emit('top')
}
watch([kind,order,()=>props.query,size],()=>toPage(1))
watch(()=>matches.value.length,n=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(n/size.value)))},{immediate:true})
watch(chosen,row=>{if(!row)panel.value?.hidePopover()})
async function popup(event:MouseEvent,g:Group,type:'open'|'more'){
  const button=event.currentTarget as HTMLElement
  const menu=panel.value
  if(!menu)return
  if(menu.matches(':popover-open'))menu.hidePopover()
  active.value=g.id
  menuType.value=type
  await nextTick()
  if(!chosen.value||!button.isConnected)return
  const rect=button.getBoundingClientRect()
  menu.showPopover()
  const height=menu.offsetHeight
  menu.style.left=Math.max(8,Math.min(rect.right-menu.offsetWidth,innerWidth-menu.offsetWidth-8))+'px'
  menu.style.top=Math.max(8,Math.min(rect.bottom+5+height<=innerHeight?rect.bottom+5:rect.top-height-5,innerHeight-height-8))+'px'
  menu.querySelector<HTMLButtonElement>('button:enabled')?.focus({preventScroll:true})
}
function closePopup(event:MouseEvent){
  if((event.target as HTMLElement).closest('button'))panel.value?.hidePopover()
}
function act(action:()=>void){
  try{action()}catch(e){emit('message',friendlyError(e))}
}
function launch(group:Group,family:Family){emit('discover',{family,scope:{mode:'groups',keys:[group.id]}})}
function choose(g:Group,family:Family){
  act(()=>{
    const clear=center.value.defaults[family]===g.id
    setDefault(family,clear?'':g.id)
    emit('message',(family==='novel'?'小说':'漫画')+'默认搜索范围已改为'+(clear?'全部已启用来源。':'「'+g.name+'」。'))
  })
}
function remove(){
  if(!target.value)return
  act(()=>{deleteGroup(target.value!.id);discard.value?.close();emit('message','组合已移除，来源与个人资料保留。')})
}
function clone(group:Group){
  const copy=newGroup(group.members)
  emit('edit',{...group,id:copy.id,pin:false,favorite:false,name:group.name.slice(0,44)+' 副本'})
}
async function upload(){
  const input=file.value?.files?.[0]
  if(!input)return
  file.value!.value=''
  try{
    if(input.size>512*1024)throw Error('组合文件不能超过 512 KB。')
    emit('edit',readGroup(await input.text()))
  }catch(e){emit('message',e instanceof SyntaxError?'文件不是完整的 JSON 组合。':friendlyError(e))}
}
async function share(){
  if(!target.value)return
  const data=shareGroup(target.value)
  sharing.value?.close()
  try{
    const saved=await downloadJSON('光猫来源组合',data)
    emit('message',saved?'已导出 '+data.members.length+' 个公开成员编号。':'已取消导出。')
  }catch(e){emit('message',friendlyError(e))}
}
</script>

<template>
  <section class="source-groups">
    <div class="harbor-actions groups-tools">
      <span>{{matches.length}} 个组合<small v-if="groups.some(g=>g.pin)"> · {{groups.filter(g=>g.pin).length}} 个置顶</small></span>
      <select v-model="kind" aria-label="组合类型">
        <option value="all">全部类型</option><option value="novel">含小说</option><option value="comic">含漫画</option>
        <option value="mixed">混合组合</option><option value="favorite">常用组合</option><option value="missing">成员缺失</option>
      </select>
      <select v-model="order" aria-label="组合排序">
        <option value="priority">置顶优先</option><option value="name">按名称</option><option value="count">按成员数</option>
      </select>
      <input ref="file" hidden type="file" accept=".json,application/json" @change="upload">
      <button class="push-right" :disabled="busy" @click="file?.click()"><ArrowUpFromLine/>导入组合</button>
      <button class="primary" :disabled="busy" @click="emit('edit',newGroup())"><Plus/>新建组合</button>
    </div>
    <div class="harbor-empty" v-if="!matches.length">
      <LibraryBig/><h2>{{query||kind!=='all'?'没有匹配的组合':'把常去的来源放在一起'}}</h2>
      <p v-if="query||kind!=='all'">试试其他名称、说明或组合类型。</p>
      <template v-else>
        <p>小说和漫画可以放在同一组。重复的成员只查询一次，两边都能单独设为默认。</p>
        <button @click="emit('pick')"><Compass/>从来源中选择</button>
      </template>
    </div>
    <article v-for="{group:g,working,readable,checked,enabled,available,novel,comic,sites,missing} in shown" :key="g.id"
      :class="{preferred:center.defaults.novel===g.id||center.defaults.comic===g.id}">
      <button class="group-mark" :data-color="g.color" :aria-label="'编辑组合 '+g.name" title="编辑成员与顺序" :disabled="busy" @click="emit('edit',g)">
        <component :is="iconMap[g.icon]"/>
      </button>
      <div class="group-main">
        <header>
          <button class="title" :title="g.name+' · 查看组合来源'" @click="emit('show',g)">{{g.name}}</button>
          <button class="compact toggle" :aria-pressed="g.pin" title="置顶组合" aria-label="置顶组合" @click="act(()=>putGroup({...g,pin:!g.pin}))"><Pin/></button>
          <button class="compact toggle" :aria-pressed="g.favorite" title="常用组合" aria-label="常用组合" @click="act(()=>putGroup({...g,favorite:!g.favorite}))"><Heart/></button>
          <small v-if="center.defaults.novel===g.id">小说默认</small><small v-if="center.defaults.comic===g.id">漫画默认</small>
        </header>
        <p v-if="g.description" :title="g.description">{{g.description}}</p>
        <p :title="'按最近一次检测结果统计，能浏览目录和能获取正文或图页分开显示。'">
          {{g.members.length}} 个成员 · {{enabled.length}} 已启用 · {{checked?working+' 可访问 / '+readable+' 可读 / '+checked+' 已检测':'尚未检测'}}
          <strong v-if="missing"> · {{missing}} 个缺失</strong><span v-if="sites"> · {{sites}} 个官网</span>
        </p>
      </div>
      <div class="member-stamps" aria-hidden="true">
        <span v-for="m in available.slice(0,5)" :key="m.key" :title="m.name" :class="{quiet:!m.enabled}">{{Array.from(m.name.trim())[0]}}</span>
        <span v-if="available.length>5">+{{available.length-5}}</span>
      </div>
      <div class="group-shortcuts" title="可参与本次检索的来源数，不含官网">
        <button class="link" @click="launch(g,'novel')">小说 {{novel}}</button><i>·</i>
        <button class="link" @click="launch(g,'comic')">漫画 {{comic}}</button>
      </div>
      <div class="group-edit">
        <button :class="{primary:center.defaults.novel===g.id||center.defaults.comic===g.id}" aria-haspopup="true" @click="popup($event,g,'open')">进入发现</button>
        <button class="compact" title="更多操作" :aria-label="g.name+' 更多操作'" aria-haspopup="true" @click="popup($event,g,'more')"><Ellipsis/></button>
      </div>
    </article>
    <div ref="panel" class="group-menu" popover="auto" @click.capture="closePopup">
      <template v-if="chosen">
        <template v-if="menuType==='open'">
          <button @click="launch(chosen.group,'novel')"><BookOpen/>查小说 · {{chosen.novel}}</button>
          <button @click="launch(chosen.group,'comic')"><LibraryBig/>查漫画 · {{chosen.comic}}</button>
          <button @click="emit('show',chosen.group)"><Compass/>查看组合来源</button>
        </template>
        <template v-else>
          <button :disabled="busy" @click="emit('edit',chosen.group)"><PenLine/>编辑成员与顺序</button>
          <button :disabled="busy||privacy.localOnly||!chosen.testable.length" @click="emit('test',chosen.testable)"><Stethoscope/>检测组合</button>
          <button v-for="family in (['novel','comic'] as const)" :key="family" :aria-pressed="center.defaults[family]===chosen.group.id" @click="choose(chosen.group,family)">
            <component :is="family==='novel'?BookOpen:LibraryBig"/>{{center.defaults[family]===chosen.group.id?'取消':'设为'}}{{family==='novel'?'小说':'漫画'}}默认
          </button>
          <button :disabled="busy" @click="clone(chosen.group)"><Copy/>复制组合</button>
          <button @click="target=chosen.group;sharing?.showModal()"><ArrowDownToLine/>导出组合</button>
          <hr>
          <button :disabled="busy||!chosen.enabled.length" @click="emit('disable',chosen.enabled)"><Power/>全局停用已启用成员</button>
          <button class="danger" :disabled="busy" @click="target=chosen.group;discard?.showModal()"><Trash2/>删除组合</button>
        </template>
      </template>
    </div>
    <ResultPager v-if="matches.length>12" :total="matches.length" :page="page" :size="size" @size="size=$event" @page="toPage"/>
    <dialog class="ui" ref="discard" aria-label="删除来源组合">
      <section class="sheet"><header class="sheet-top"><h2>删除「{{target?.name}}」</h2></header>
        <div class="sheet-body"><p>只移除组合。原有来源、其他组合、追更、进度、笔记与下载仍在。</p>
          <p v-if="target&&Object.values(center.defaults).includes(target.id)">这是默认组合。删除后，对应类型将暂停检索，直到你选择其他来源或组合。</p>
        </div>
        <footer class="sheet-actions"><button autofocus @click="discard?.close()">保留组合</button><button @click="remove">仅删除组合</button></footer>
      </section>
    </dialog>
    <dialog class="ui" ref="sharing" aria-label="导出公开来源组合">
      <section v-if="target" class="sheet"><header class="sheet-top"><h2>导出「{{target.name}}」</h2></header>
        <div class="sheet-body">
          <p>包含名称、说明、样式和 {{shareGroup(target).members.length}} 个公开编号。请确认名称与说明里没有私人信息。</p>
          <p>不含自定义规则、受限来源、私人服务器地址、授权与使用记录。</p>
        </div>
        <footer class="sheet-actions"><button autofocus @click="sharing?.close()">取消</button><button :disabled="!shareGroup(target).members.length" @click="share">确认导出</button></footer>
      </section>
    </dialog>
  </section>
</template>
<style scoped>
.source-groups{padding:16px 0 24px}
.groups-tools{padding:0 0 14px;gap:10px}
.groups-tools>span{margin-right:10px;font-size:14px}
.groups-tools :is(select,button){font-size:13px;flex:none;width:auto}
.source-groups .groups-tools select{width:auto;min-width:104px;max-width:100%;padding-block:5px;background-color:transparent;border-color:transparent}
.groups-tools .push-right{margin-left:auto}
.groups-tools small,.source-groups p{color:var(--ui-muted);font-size:calc(12.5px * var(--font-scale));line-height:1.65;overflow-wrap:anywhere}
.source-groups p strong,.group-menu button.danger{color:var(--folio-rust)}
.source-groups .harbor-empty p{max-width:30em;margin-bottom:14px}
.source-groups article{display:grid;align-items:center;grid-template-columns:42px minmax(190px,1fr) auto 135px auto;gap:16px;margin-bottom:12px;padding:14px 16px 14px 18px;
 background:var(--ui-page);border:1px solid var(--ui-line);border-radius:5px}
.source-groups article:hover{background:color-mix(in srgb,var(--ui-muted) 4%,var(--ui-page))}
.source-groups article.preferred{background:color-mix(in srgb,var(--ui-accent) 4%,var(--ui-page));border-color:color-mix(in srgb,var(--ui-accent) 38%,var(--ui-line))}
.source-groups .group-mark{display:grid;place-items:center;background:color-mix(in srgb,var(--group-ink) 12%,var(--ui-page));color:var(--group-ink);border:0;width:42px;height:42px;border-radius:4px;padding:0}
.group-mark svg{width:23px;height:23px;stroke-width:1.65}
.group-main{min-width:0}
.group-main header,.group-shortcuts,.group-edit,.member-stamps{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.group-main header small{font-size:12px;line-height:1.55;border-radius:3px;padding:0 5px;background:var(--chosen);color:var(--ui-accent)}
.source-groups .group-main header button.title{background:none;border:0;min-height:23px;padding:0 3px 0 0;font:600 calc(17px * var(--font-scale))/1.5 var(--ink-serif);white-space:normal;text-align:left;overflow-wrap:anywhere}
.source-groups .group-main header .title:hover{color:var(--ui-accent);text-decoration:underline;text-underline-offset:4px}
.group-main p{margin:2px 0 0}
.group-main p[title]:not(:last-child){white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--ui-text)}
.source-groups header button.toggle{border:0;background:none;min-height:23px;width:23px;height:23px;color:var(--ui-muted);padding:3px}
.source-groups header button.toggle svg{width:14px;height:14px}
.source-groups header button.toggle:hover,.source-groups button[aria-pressed=true]{color:var(--ui-accent);background:var(--chosen)}
.source-groups button.toggle[aria-pressed=true] svg{fill:currentColor}
.member-stamps{justify-content:flex-end;flex-wrap:nowrap}
.member-stamps span{background:color-mix(in srgb,var(--ui-muted) 10%,var(--ui-page));min-width:23px;text-align:center;border:1px solid var(--ui-line);border-radius:2px;font:500 13px/22px var(--ink-serif);padding-inline:2px}
.member-stamps span.quiet{background:transparent;color:var(--ui-muted)}
.group-shortcuts{justify-content:center;gap:0}
.group-shortcuts i{color:var(--ui-muted)}
.group-shortcuts button.link{font-size:13px;padding:3px 5px;font-variant-numeric:tabular-nums;color:inherit}
.group-edit{justify-content:flex-end}
.group-edit button{font-size:13px;padding:6px 10px}
.group-edit button.compact{border:0;background:none;padding:6px}
.group-menu{position:fixed;inset:auto;margin:0;padding:5px;width:214px;max-width:calc(100vw - 16px);max-height:calc(100vh - 16px);overflow:auto;background:var(--ui-page);
 color:inherit;border:1px solid var(--ui-line);border-radius:6px;box-shadow:0 8px 28px #101a1926}
.group-menu button{display:flex;width:100%;border:0;background:none;justify-content:flex-start;font-size:14px;text-align:left;min-height:34px}
.group-menu button:enabled:hover{background:var(--chosen)}
.group-menu hr{margin:4px 6px;border:0;border-top:1px solid var(--ui-line)}
@container source-width (max-width:930px){
 .source-groups article{grid-template-columns:42px minmax(174px,1fr) 130px auto;gap:12px;padding:13px}
 .member-stamps{display:none}
}
@container source-width (max-width:705px){
 .source-groups article{grid-template-columns:42px minmax(0,1fr) auto;gap:8px 12px}
 .group-shortcuts{grid-row:2;grid-column:2;justify-content:start}
 .group-edit{grid-column:3;grid-row:1/3;max-width:118px}
 .groups-tools{flex-wrap:wrap}
 .groups-tools>span{flex-basis:100%}
}
@container source-width (max-width:500px){
 .source-groups article{grid-template-columns:auto minmax(0,1fr)}
 .group-edit{grid-column:1/-1;grid-row:3}
 .groups-tools .push-right{margin-left:0}
}
</style>
