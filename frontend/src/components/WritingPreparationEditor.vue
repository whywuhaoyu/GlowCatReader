<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import AppSelect from './AppSelect.vue'
import {Plus,X} from 'lucide-vue-next'
import {requestId} from '../workbench'
import {setPlanCharacters,type PreparationCandidate,type CharacterCard,type WritingChapter} from '../writing'
import WritingCharacters from './WritingCharacters.vue'
const data=defineModel<PreparationCandidate>({required:true})
const props=withDefaults(defineProps<{section?:'all'|'goal'|'setting'|'characters'|'outline';chapters?:WritingChapter[];allowNewPlans?:boolean;disabled?:boolean}>(),{section:'all',chapters:()=>[],allowNewPlans:false,disabled:false})
const cardFields:{key:keyof Omit<CharacterCard,'id'>;label:string;max:number}[]=[{key:'name',label:'姓名',max:200},{key:'aliases',label:'别名',max:500},{key:'role',label:'角色',max:1000},{key:'goal',label:'目标',max:2000},{key:'secret',label:'秘密',max:2000},{key:'knowledge',label:'知情范围',max:4000}]
const fields=ref<HTMLFieldSetElement|null>(null)
async function showEntry(kind:'character'|'plan',index:number){
  await nextTick()
  const item=fields.value?.querySelector<HTMLDetailsElement>(`[data-${kind}="${index}"]`)
  if(!item)return
  item.open=true
  item.scrollIntoView({block:'start'})
  item.querySelector('input')?.focus({preventScroll:true})
}
function addCharacter(count=1){
  const cards=data.value.character_cards,start=cards.length
  for(let i=0;i<count;i++)cards.push({id:requestId(),name:'',aliases:'',role:'',goal:'',secret:'',knowledge:''})
  void showEntry('character',start)
}
function removeCharacter(id:string){
  data.value.character_cards=data.value.character_cards.filter(c=>c.id!==id)
  for(const plan of data.value.chapter_plans){
    if(plan.character_ids.includes(id))setPlanCharacters(plan,plan.character_ids.filter(value=>value!==id))
  }
}
function addPlan(){
  const next=props.chapters.find(c=>!data.value.chapter_plans.some(p=>p.chapter_id===c.id))
  if(!next&&!props.allowNewPlans)return
  data.value.chapter_plans.push({chapter_id:next?.id||requestId(),title:next?.title||'第 '+(data.value.chapter_plans.length+1)+' 章',events:'',character_ids:[],conflict:'',actions:'',hook:''})
  void showEntry('plan',data.value.chapter_plans.length-1)
}
const titles=computed(()=>new Map(props.chapters.map(chapter=>[chapter.id,chapter.title])))
const officialTitle=(id:string)=>titles.value.get(id)
const characterOptions=computed(()=>data.value.character_cards.map((card,index)=>({
  value:index,label:card.name||'待填写人物 '+(index+1),description:card.aliases
})))
const planOptions=computed(()=>data.value.chapter_plans.map((plan,index)=>({
  value:index,label:officialTitle(plan.chapter_id)||plan.title||'待规划章节 '+(index+1),
  description:officialTitle(plan.chapter_id)===plan.title?'':plan.title
})))
type RemovedEntry='character'|'plan'
const removal=ref<{kind:RemovedEntry;id:string}>()
let trigger:HTMLButtonElement|undefined
watch(()=>props.section,()=>{removal.value=undefined;trigger=undefined})
async function askRemoval(event:MouseEvent,kind:RemovedEntry,id:string){
  trigger=event.currentTarget as HTMLButtonElement
  removal.value={kind,id}
  await nextTick()
  trigger.closest('details')?.querySelector<HTMLButtonElement>('.writing-removal button')?.focus()
}
function cancelRemoval(){
  removal.value=undefined
  trigger?.focus({preventScroll:true})
  trigger=undefined
}
async function confirmRemoval(index:number){
  if(!removal.value)return
  const {kind,id}=removal.value
  if(kind==='character')removeCharacter(id)
  else if(data.value.chapter_plans[index]?.chapter_id===id)data.value.chapter_plans.splice(index,1)
  removal.value=undefined;trigger=undefined
  await nextTick()
  const rows=fields.value?.querySelectorAll<HTMLElement>('[data-'+kind+']>summary')
  const target=rows?.[index]||rows?.[index-1]||fields.value?.querySelector<HTMLButtonElement>('[data-add="'+kind+'"]')
  target?.focus()
}
</script>
<template>
<fieldset ref="fields" class="writing-preparation-fields" :disabled="disabled">
  <label v-if="section==='all'||section==='goal'">一页故事方向<textarea v-model="data.goal" rows="7" maxlength="2000" placeholder="主角想得到什么？谁或什么挡住他？失败代价是什么？开篇留下什么问题？"/></label>
  <label v-if="section==='all'||section==='setting'">世界与设定<textarea v-model="data.setting" rows="9" maxlength="20000" placeholder="故事发生在哪里？有哪些必须遵守的规则？哪些信息仍未确定？"/></label>
  <template v-if="section==='all'||section==='characters'">
    <div class="writing-subheading">
      <h3 v-if="section==='all'">人物卡</h3>
      <AppSelect v-if="data.character_cards.length>5" :model-value="null" :options="characterOptions" :disabled="disabled"
        label="定位人物卡" placeholder="定位人物卡" search-placeholder="查找姓名或别名" searchable
        @update:model-value="$event!==null&&showEntry('character',$event)"/>
      <div class="writing-inline-actions">
        <button v-if="!data.character_cards.length" type="button" @click="addCharacter(3)">三位人物模板</button>
        <button type="button" data-add="character" :disabled="data.character_cards.length>=100" @click="addCharacter()"><Plus/>新增人物</button>
      </div>
    </div>
    <p v-if="!data.character_cards.length" class="writing-muted">新建人物卡，记下人物的身份、目标和知情范围。</p>
    <details v-for="(card,index) in data.character_cards" :key="card.id" :data-character="index"
      class="writing-structured-item" :open="index===0">
      <summary>{{card.name||'待填写人物 '+(index+1)}}<span :title="card.role">{{card.role||'角色待填写'}}</span></summary>
      <div class="writing-form-grid">
        <label v-for="field in cardFields" :key="field.key" :class="{'writing-wide':field.key==='secret'||field.key==='knowledge'}">
          {{field.label}}
          <input v-if="field.key==='name'||field.key==='aliases'" v-model="card[field.key]" :maxlength="field.max"/>
          <textarea v-else v-model="card[field.key]" rows="3" :maxlength="field.max"/>
        </label>
      </div>
      <button type="button" class="writing-text-button" @click="askRemoval($event,'character',card.id)"><X/>移除此人物卡</button>
      <div v-if="removal?.kind==='character'&&removal.id===card.id" class="writing-removal" @keydown.esc.stop="cancelRemoval">
        <p>移除后，章纲将不再引用{{card.name?'「'+card.name+'」':'此人物'}}。保存资料后生效，正文不变。</p>
        <button type="button" @click="cancelRemoval">保留人物</button>
        <button type="button" @click="confirmRemoval(index)">确认移除人物</button>
      </div>
    </details>
  </template>
  <template v-if="section==='all'||section==='outline'">
    <div class="writing-subheading">
      <h3 v-if="section==='all'">逐章章纲</h3>
      <AppSelect v-if="data.chapter_plans.length>5" :model-value="null" :options="planOptions" :disabled="disabled"
        label="定位章纲" placeholder="定位章纲" search-placeholder="查找章名或计划标题" searchable
        @update:model-value="$event!==null&&showEntry('plan',$event)"/>
      <button type="button" data-add="plan"
        :disabled="!allowNewPlans&&chapters.every(c=>data.chapter_plans.some(p=>p.chapter_id===c.id))" @click="addPlan"><Plus/>添加章纲</button>
    </div>
    <p class="writing-muted">章纲是计划，只有正文中已经发生且经你确认的内容才进入前情。</p>
    <details v-for="(plan,index) in data.chapter_plans" :key="plan.chapter_id" :data-plan="index"
      class="writing-structured-item" :open="index===0">
      <summary>{{officialTitle(plan.chapter_id)||plan.title||'待规划章节 '+(index+1)}}
        <span v-if="officialTitle(plan.chapter_id)&&plan.title&&plan.title!==officialTitle(plan.chapter_id)">计划标题 · {{plan.title}}</span>
      </summary>
      <div class="writing-form-grid">
        <p v-if="officialTitle(plan.chapter_id)" class="writing-wide writing-muted">
          正式章名「{{officialTitle(plan.chapter_id)}}」用于正文与导出。相同的计划标题会随章名更新。
        </p>
        <label class="writing-wide">{{officialTitle(plan.chapter_id)?'计划标题':'新章节名称'}}<input v-model="plan.title" maxlength="200"/></label>
        <label class="writing-wide">本章事件<textarea v-model="plan.events" rows="3" maxlength="6000"/></label>
        <WritingCharacters :plan="plan" :cards="data.character_cards"/>
        <label>主要冲突<textarea v-model="plan.conflict" rows="3" maxlength="3000"/></label>
        <label>人物行动<textarea v-model="plan.actions" rows="3" maxlength="4000"/></label>
        <label class="writing-wide">结尾悬念<textarea v-model="plan.hook" rows="2" maxlength="2000"/></label>
      </div>
      <button type="button" class="writing-text-button" @click="askRemoval($event,'plan',plan.chapter_id)"><X/>移除这条章纲，保留章节正文</button>
      <div v-if="removal?.kind==='plan'&&removal.id===plan.chapter_id" class="writing-removal" @keydown.esc.stop="cancelRemoval">
        <p>移除后将不再使用这条章纲，已保存的章节正文会保留。</p>
        <button type="button" @click="cancelRemoval">保留章纲</button>
        <button type="button" @click="confirmRemoval(index)">确认移除章纲</button>
      </div>
    </details>
  </template>
</fieldset>
</template>
<style scoped>
.writing-structured-item>summary{font:600 17px/1.7 var(--ink-serif)}
.writing-structured-item>summary>span{
  display:inline-block;max-width:62%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;vertical-align:middle;
  font:400 13px/1.7 var(--font-ui)
}
.writing-subheading .app-select{max-width:100%;min-width:min(175px,100%)}
.writing-removal{padding:14px 0;border-top:1px solid var(--ui-line);overflow-wrap:anywhere}
.writing-removal p{margin-bottom:8px;color:var(--ui-muted)}
.writing-removal button+button{margin-left:9px;color:var(--danger)}
</style>
