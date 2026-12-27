<template>
  <PanelLine
    v-if="offered"
    name="nudge">
    <span
      v-if="offered.label"
      class="nudge-label">
      {{ offered.label }}
    </span>
    <button
      v-for="answer in offered.answers"
      :key="answer.key"
      type="button"
      class="chip answer"
      :title="offered.title"
      :data-key="answer.key"
      @click="store.answer(answer.key, answer.label)">
      {{ answer.label }}
    </button>
  </PanelLine>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { minutesText, type Clock, type NudgeAnswer } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'

const props = defineProps<{ answers: NudgeAnswer[]; clock: Clock }>()
const store = usePanelStore()

// The ready nudge's answers, else the newest answer to change, else the too late that calls the nudge now.
const offered = computed(() => {
  if (props.answers.length) return { label: '', answers: props.answers, title: undefined }
  const { answered, early, interval_minutes, counted_minutes } = props.clock
  if (answered) return { label: `answered ${answered.label} · change to`, answers: answered.changes, title: undefined }
  if (early)
    return {
      label: `in ${minutesText(Math.max(interval_minutes - counted_minutes, 0))}`,
      answers: [early],
      title: 'Ready before it fired: calls the nudge now and answers it too late',
    }
  return null
})
</script>
