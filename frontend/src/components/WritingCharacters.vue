<script setup lang="ts">
import {computed} from 'vue'
import {referencedCards,setPlanCharacters,type CharacterCard,type ChapterPlan} from '../writing'

const props=defineProps<{plan:ChapterPlan;cards:CharacterCard[]}>()
const selected=computed(()=>referencedCards(props.plan,props.cards).map(card=>card.id))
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
    <div class="writing-character-grid">
      <label v-for="card in cards" :key="card.id" class="writing-character-option" :class="{selected:selected.includes(card.id)}">
        <input type="checkbox" :checked="selected.includes(card.id)" @change="toggle(card.id,($event.target as HTMLInputElement).checked)">
        <span><strong>{{card.name||'未命名人物'}}</strong><small>{{card.knowledge||'知情范围待填写'}}</small></span>
      </label>
    </div>
    <p v-if="!cards.length" class="writing-muted">先在人物卡中填写出场人物。</p>
  </fieldset>
</template>
