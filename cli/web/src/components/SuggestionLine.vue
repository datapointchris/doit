<template>
  <PanelLine
    name="up next"
    class="up-next">
    <template v-if="suggestion">
      <span
        class="pursuit-name"
        :title="suggestion.label || suggestion.description || undefined">
        {{ suggestion.pursuit }}
      </span>
      <template v-if="pile">
        <span
          v-if="suggestion.command"
          class="pile-command">
          run
          <code>{{ suggestion.command }}</code>
          to work it down
        </span>
        <span
          v-for="line in pileFailures"
          :key="line"
          class="failed">
          {{ line }}
        </span>
      </template>
      <template v-else>
        <PursuitLog
          :unit="suggestion.unit"
          :usual-minutes="suggestion.usual_minutes"
          :log-key="suggestion.key"
          :choices="suggestion.choices"
          :choices-error="suggestion.choices_error"
          :picks="picks"
          @log="log" />
        <input
          v-model="note"
          class="log-note"
          type="text"
          placeholder="what was it?"
          :aria-label="`what the ${suggestion.pursuit} log was`"
          @keydown.enter="logStart" />
      </template>
    </template>
    <span
      v-else
      class="nothing-offered">
      nothing offered
      <template v-if="view.suggestion_reason">— {{ view.suggestion_reason }}</template>
    </span>
  </PanelLine>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { startingAmount, type ShownPick, type View } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'
import PursuitLog from './PursuitLog.vue'

const props = defineProps<{ view: View; picks: ShownPick[] }>()
const store = usePanelStore()

const suggestion = computed(() => props.view.suggestion)
// A pile's depth is read live, so its line shows the command that works it down rather than any amount.
const pile = computed(() => suggestion.value?.completes?.kind === 'pile')
// The lines of a pile's label past its command or description, which say why its newest read failed.
const pileFailures = computed(() => {
  const current = suggestion.value
  if (!current || !pile.value) return []
  const shown = new Set([current.command, current.description].filter(Boolean))
  return current.label.split('\n').filter((line) => line.trim() && !shown.has(line))
})
/** What the log was, as typed beside the amounts. */
const note = ref('')

// A new suggestion starts with no note.
watch(
  () => suggestion.value?.pursuit,
  () => (note.value = ''),
)

// The note goes with the log that sent it, so the field clears at the send. A log that recorded nothing gives it back.
async function log(key: string, minutes: number | null) {
  const sent = note.value
  note.value = ''
  if ((await store.click(key, minutes, sent)) === 'recorded nothing' && !note.value) note.value = sent
}

// Enter logs what the line starts on: its usual amount, else 30, or done on a counted pursuit.
function logStart() {
  const current = suggestion.value
  if (!current?.key) return
  void log(current.key, current.unit === 'minutes' ? startingAmount(current.usual_minutes) : null)
}
</script>
