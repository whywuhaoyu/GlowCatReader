<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {normalize} from '../book_shelf'
import {referencedCards,setPlanCharacters,type CharacterCard,type ChapterPlan} from '../writing'

const props=defineProps<{plan:ChapterPlan;cards:CharacterCard[]}>()
const selected=computed(()=>referencedCards(props.plan,props.cards).map(card=>card.id))
const query=ref('')
const matchingCards=computed(()=>{
  const term=normalize(query.value.normalize('NFKC'))
  return term?props.cards.filter(card=>
    normalize([card.name,card.aliases,card.role].join(' ').normalize('NFKC')).includes(term)
  ):props.cards
})
watch(()=>props.cards.length,n=>{if(n<=5)query.value=''})
function searchKey(event:KeyboardEvent){
  if(event.isComposing||event.keyCode===229)return
  if(event.key==='Escape'&&query.value){
    event.preventDefault();event.stopPropagation()
    query.value=''
  }
}
function toggle(id:string,checked:boolean){
  setPlanCharacters(props.plan,checked?[...selected.value,id]:selected.value.filter(person=>person!==id))
}
</script>

<template>
  <fieldset class="writing-character-checks writing-wide">
    <legend>出场人物与知情范围</legend>
    <div class="writing-inline-actions">
      <button type="button" :aria-pressed="!plan.exclude_characters&&!plan.character_ids.length" @click="setPlanCharacters(plan,[],true)">引用全部</button>
      <button type="button" :aria-pressed="!!plan.exclude_characters" @click="setPlanCharacters(plan,[])">不引用人物</button>
      <small role="status">{{plan.exclude_characters?'不引用人物卡':plan.character_ids.length?'指定人物':'沿用全部人物'}} · {{selected.length}} 人</small>
    </div>
    <input v-if="cards.length>5" type="search" v-model="query" aria-label="查找出场人物"
      placeholder="查找姓名、别名或角色" @keydown="searchKey">
    <p v-if="cards.length&&!matchingCards.length" role="status" class="writing-muted">没有匹配的人物。</p>
    <div class="writing-character-grid">
      <label v-for="card in matchingCards" :key="card.id" class="writing-character-option" :class="{selected:selected.includes(card.id)}">
        <input type="checkbox" :checked="selected.includes(card.id)" @change="toggle(card.id,($event.target as HTMLInputElement).checked)">
        <span>
          <strong>{{card.name||'未命名人物'}}</strong>
          <small v-if="card.aliases">别名 · {{card.aliases}}</small>
          <small class="character-knowledge">{{card.knowledge||'知情范围待填写'}}</small>
        </span>
      </label>
    </div>
    <p v-if="!cards.length" class="writing-muted">先在人物卡中填写出场人物。</p>
  </fieldset>
</template>
<style scoped>
.writing-character-checks>input[type=search]{width:100%;margin-top:10px}
.writing-character-checks>.writing-muted{margin-top:10px}
.character-knowledge{max-height:8.5em;overflow:auto;white-space:pre-wrap;overscroll-behavior:contain}
</style>
