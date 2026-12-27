<template>
  <PanelLine
    :name="habit.name"
    class="checklist">
    <template #label>
      <PickButton
        kind="chip"
        :pick-key="habit.key"
        :pick="pickOf(picks, habit.key)"
        :done="habit.done || held(habit.key)"
        :hint="`complete ${habit.name} itself`"
        @pick="habit.key && store.click(habit.key)">
        {{ habit.name }}
      </PickButton>
    </template>
    <SetCircles
      v-for="item in habit.items"
      :key="item.id"
      :item="item"
      :picks="picks"
      @pick="store.click" />
  </PanelLine>
</template>

<script setup lang="ts">
import { pickOf, type ChecklistHabit, type Panel, type ShownPick } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'
import PickButton from './PickButton.vue'
import SetCircles from './SetCircles.vue'

const props = defineProps<{ habit: ChecklistHabit; picks: ShownPick[]; picked: Panel['picked'] }>()
const store = usePanelStore()

const held = (key: string | null) => key !== null && props.picked.some((pick) => pick.key === key)
</script>
