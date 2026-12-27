<template>
  <PanelLine name="log">
    <span
      v-if="part.status === 'unavailable'"
      class="failed">
      {{ part.reason ?? 'pursuits could not be read' }}
    </span>
    <template
      v-for="{ row: chip, gone } in chips"
      :key="chip.name">
      <button
        v-if="opens(chip)"
        type="button"
        class="chip"
        :class="[lookAt(chip, gone), { owed: chip.owed, open: open === chip.name }]"
        :data-chip="chip.name"
        :title="chip.description || undefined"
        :aria-expanded="open === chip.name"
        @click="toggle(chip)">
        {{ chip.name }}
        <span class="chev">▾</span>
      </button>
      <PickButton
        v-else
        kind="chip"
        :class="{ owed: chip.owed }"
        :pick-key="chip.key"
        :pick="pickOf(picks, chip.key)"
        :done="gone"
        :hint="chip.description || undefined"
        @pick="chip.key && log(chip.key, null)">
        {{ chip.name }}
      </PickButton>
    </template>
    <input
      v-model="note"
      class="log-note"
      type="text"
      placeholder="what was it?"
      aria-label="what the next log was"
      @keydown.enter="logStart" />
    <div
      v-if="opened"
      class="chip-entry"
      :data-entry="opened.name">
      <span class="pursuit-name">{{ opened.name }}</span>
      <PursuitLog
        :unit="opened.unit"
        :usual-minutes="opened.usual_minutes"
        :log-key="opened.key"
        :choices="opened.choices"
        :choices-error="opened.choices_error"
        :picks="picks"
        @log="log" />
    </div>
  </PanelLine>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { lookOf, pickOf, startingAmount, type PursuitChip, type ShownPick, type View } from '../panel'
import { usePanelStore } from '../store'
import PanelLine from './PanelLine.vue'
import PickButton from './PickButton.vue'
import PursuitLog from './PursuitLog.vue'

const props = defineProps<{ view: View; picks: ShownPick[] }>()
const store = usePanelStore()

const part = computed(() => props.view.pursuits)
// Owed ones first, as the view orders them, and a chip whose log went through keeps its place.
const chips = computed(() =>
  store.steady(
    'pursuits',
    part.value.chips,
    (chip) => chip.name,
    (chip) => [chip.key],
  ),
)

/** The chip whose entry is open under the line, by its pursuit's name. */
const open = ref<string | null>(null)
const opened = computed(() => chips.value.find(({ row }) => row.name === open.value)?.row ?? null)
/** What the next log from this line was, as typed at its end. */
const note = ref('')

// A counted chip with nothing behind it logs on its click. A timed one asks how long, and a choice sits behind a ▾.
const opens = (chip: PursuitChip) => chip.unit === 'minutes' || chip.choices.length > 0 || chip.choices_error !== null

function toggle(chip: PursuitChip) {
  open.value = open.value === chip.name ? null : chip.name
}

const lookAt = (chip: PursuitChip, gone: boolean) => lookOf(pickOf(props.picks, chip.key), gone).look

// A log that went through clears the note and closes the entry, and one that did not keeps both for another try.
async function log(key: string, minutes: number | null) {
  if (await store.click(key, minutes, note.value)) {
    note.value = ''
    open.value = null
  }
}

// Enter logs what the open entry starts on: its usual amount, else 30, or done on a counted pursuit.
function logStart() {
  const chip = opened.value
  if (!chip?.key) return
  void log(chip.key, chip.unit === 'minutes' ? startingAmount(chip.usual_minutes) : null)
}
</script>
