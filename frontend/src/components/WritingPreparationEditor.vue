<script setup lang="ts">
import {nextTick,ref} from 'vue'
import {Plus,X} from 'lucide-vue-next'
import {requestId} from '../workbench'
import {setPlanCharacters,type PreparationCandidate,type CharacterCard,type WritingChapter} from '../writing'
import WritingCharacters from './WritingCharacters.vue'
const data=defineModel<PreparationCandidate>({required:true})
const props=withDefaults(defineProps<{section?:'all'|'goal'|'setting'|'characters'|'outline';chapters?:WritingChapter[];allowNewPlans?:boolean;disabled?:boolean}>(),{section:'all',chapters:()=>[],allowNewPlans:false,disabled:false})
const cardFields:{key:keyof Omit<CharacterCard,'id'>;label:string;max:number}[]=[{key:'name',label:'姓名',max:200},{key:'aliases',label:'别名',max:500},{key:'role',label:'角色',max:1000},{key:'goal',label:'目标',max:2000},{key:'secret',label:'秘密',max:2000},{key:'knowledge',label:'知情范围',max:4000}]
const fields=ref<HTMLFieldSetElement|null>(null)
async function showNewEntry(kind:'character'|'plan',index:number){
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
  void showNewEntry('character',start)
}
function removeCharacter(id:string){data.value.character_cards=data.value.character_cards.filter(c=>c.id!==id);for(const plan of data.value.chapter_plans)if(plan.character_ids.includes(id))setPlanCharacters(plan,plan.character_ids.filter(value=>value!==id))}
function addPlan(){
  const next=props.chapters.find(c=>!data.value.chapter_plans.some(p=>p.chapter_id===c.id))
  if(!next&&!props.allowNewPlans)return
  data.value.chapter_plans.push({chapter_id:next?.id||requestId(),title:next?.title||'第 '+(data.value.chapter_plans.length+1)+' 章',events:'',character_ids:[],conflict:'',actions:'',hook:''})
  void showNewEntry('plan',data.value.chapter_plans.length-1)
}
const officialTitle=(id:string)=>props.chapters.find(chapter=>chapter.id===id)?.title
</script>
<template>
<fieldset ref="fields" class="writing-preparation-fields" :disabled="disabled">
  <label v-if="section==='all'||section==='goal'">一页故事方向<textarea v-model="data.goal" rows="7" maxlength="2000" placeholder="主角想得到什么？谁或什么挡住他？失败代价是什么？开篇留下什么问题？"/></label>
  <label v-if="section==='all'||section==='setting'">世界与设定<textarea v-model="data.setting" rows="9" maxlength="20000" placeholder="故事发生在哪里？有哪些必须遵守的规则？哪些信息仍未确定？"/></label>
  <template v-if="section==='all'||section==='characters'">
    <div class="writing-subheading"><h3 v-if="section==='all'">人物卡</h3><div class="writing-inline-actions"><button v-if="!data.character_cards.length" type="button" @click="addCharacter(3)">三位人物模板</button><button type="button" :disabled="data.character_cards.length>=100" @click="addCharacter()"><Plus/>新增人物</button></div></div>
    <p v-if="!data.character_cards.length" class="writing-muted">人物由你填写或采用建议后保存。未填写的模板不作为已定设定。</p>
    <details v-for="(card,index) in data.character_cards" :key="card.id" :data-character="index" class="writing-structured-item" :open="index===0"><summary>{{card.name||'待填写人物 '+(index+1)}}<span>{{card.role||'角色待填写'}}</span></summary><div class="writing-form-grid"><label v-for="field in cardFields" :key="field.key" :class="{'writing-wide':field.key==='secret'||field.key==='knowledge'}">{{field.label}}<input v-if="field.key==='name'||field.key==='aliases'" v-model="card[field.key]" :maxlength="field.max"/><textarea v-else v-model="card[field.key]" rows="3" :maxlength="field.max"/></label></div><button type="button" class="writing-text-button" @click="removeCharacter(card.id)"><X/>移除此人物卡</button></details>
  </template>
  <template v-if="section==='all'||section==='outline'">
    <div class="writing-subheading"><h3 v-if="section==='all'">逐章章纲</h3><button type="button" :disabled="!allowNewPlans&&chapters.every(c=>data.chapter_plans.some(p=>p.chapter_id===c.id))" @click="addPlan"><Plus/>添加章纲</button></div>
    <p class="writing-muted">章纲是计划，只有正文中已经发生且经你确认的内容才进入前情。</p>
    <details v-for="(plan,index) in data.chapter_plans" :key="plan.chapter_id" :data-plan="index" class="writing-structured-item" :open="index===0"><summary>{{officialTitle(plan.chapter_id)||plan.title||'待规划章节 '+(index+1)}}<span v-if="officialTitle(plan.chapter_id)&&plan.title&&plan.title!==officialTitle(plan.chapter_id)">计划标题 · {{plan.title}}</span></summary><div class="writing-form-grid">
      <p v-if="officialTitle(plan.chapter_id)" class="writing-wide writing-muted">正式章名「{{officialTitle(plan.chapter_id)}}」用于正文与导出。相同的计划标题会随章名更新。</p>
      <label class="writing-wide">{{officialTitle(plan.chapter_id)?'计划标题':'新章节名称'}}<input v-model="plan.title" maxlength="200"/></label><label class="writing-wide">本章事件<textarea v-model="plan.events" rows="3" maxlength="6000"/></label><WritingCharacters :plan="plan" :cards="data.character_cards"/><label>主要冲突<textarea v-model="plan.conflict" rows="3" maxlength="3000"/></label><label>人物行动<textarea v-model="plan.actions" rows="3" maxlength="4000"/></label><label class="writing-wide">结尾悬念<textarea v-model="plan.hook" rows="2" maxlength="2000"/></label></div><button type="button" class="writing-text-button" @click="data.chapter_plans.splice(index,1)"><X/>移除这条章纲，保留章节正文</button></details>
  </template>
</fieldset>
</template>
