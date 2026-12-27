<template>
  <PanelLine :name="tasks.pursuit">
    <span
      v-if="tasks.choices_error"
      class="failed">
      {{ tasks.choices_error }}
    </span>
    <PickButton
      v-for="{ row: choice, gone } in rows"
      :key="choice.id ?? choice.title"
      kind="chip"
      :pick-key="choice.key"
      :pick="pickOf(picks, choice.key)"
      :done="gone"
      :hint="choice.by ? `${choice.title} · ${choice.by}` : choice.title"
      @pick="choice.key && store.click(choice.key, minutes)">
      {{ choice.title }}
    </PickButton>
    <span
      v-if="!rows.length && !tasks.choices_error"
      class="muted">
      nothing to complete
    </span>
  </PanelLine>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { pickOf, startingAmount, type ShownPick, type TaskRows } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'
import PickButton from './PickButton.vue'

const props = defineProps<{ tasks: TaskRows; picks: ShownPick[] }>()
const store = usePanelStore()

// A task done on this page keeps its place, drawn done, after the view drops it.
const rows = computed(() =>
  store.steady(
    `tasks:${props.tasks.pursuit}`,
    props.tasks.choices,
    (choice) => choice.id ?? choice.title,
    (choice) => [choice.key],
  ),
)
// A timed pursuit's task logs its usual amount, because a task row offers no amounts.
const minutes = computed(() => (props.tasks.unit === 'minutes' ? startingAmount(props.tasks.usual_minutes) : null))
</script>
