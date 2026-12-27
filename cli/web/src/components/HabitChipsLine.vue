<template>
  <PanelLine name="habits">
    <span
      v-if="part.status === 'unavailable'"
      class="failed">
      {{ part.reason ?? 'habits could not be read' }}
    </span>
    <PickButton
      v-for="{ row: habit } in chips"
      :key="String(habit.id ?? habit.name)"
      kind="chip"
      :pick-key="habit.key"
      :pick="pickOf(picks, habit.key)"
      :done="habit.done || held(habit.key)"
      @pick="habit.key && store.click(habit.key)">
      {{ habit.name }}
    </PickButton>
  </PanelLine>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { pickOf, type Panel, type ShownPick, type View } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'
import PickButton from './PickButton.vue'

const props = defineProps<{ view: View; picks: ShownPick[]; picked: Panel['picked'] }>()
const store = usePanelStore()

const part = computed(() => props.view.habits)
// Life lists habits in id order, so a habit done keeps its place.
const chips = computed(() =>
  store.steady(
    'habits',
    part.value.chips,
    (habit) => String(habit.id ?? habit.name),
    (habit) => [habit.key],
  ),
)
const held = (key: string | null) => key !== null && props.picked.some((pick) => pick.key === key)
</script>
