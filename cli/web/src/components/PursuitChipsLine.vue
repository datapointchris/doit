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
        :class="[lookAt(chip, gone), { owed: chip.owed, open: open === chip.name, unread: chip.choices_error }]"
        :data-chip="chip.name"
        :title="hintOf(chip)"
        :aria-expanded="open === chip.name"
        @click="toggle(chip)">
        {{ chip.name }}
        <span class="chev">▾</span>
      </button>
      <PickButton
        v-else
        kind="chip"
        :class="{ owed: chip.owed, unread: chip.choices_error }"
        :data-chip="chip.name"
        :pick-key="chip.key"
        :pick="pickOf(picks, chip.key)"
        :done="gone"
        :hint="hintOf(chip)"
        @pick="chip.key && log(chip.name, chip.key, null)">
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
        @log="logOpened" />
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
const opens = (chip: PursuitChip) => chip.unit === 'minutes' || chip.choices.length > 0

// A chip whose choices could not be read says why on the line, before it is opened.
const hintOf = (chip: PursuitChip) => chip.choices_error ?? (chip.description || undefined)

function toggle(chip: PursuitChip) {
  open.value = open.value === chip.name ? null : chip.name
}

const lookAt = (chip: PursuitChip, gone: boolean) => lookOf(pickOf(props.picks, chip.key), gone).look

// The note goes with the log that sent it, so the field clears at the send, and a log that recorded nothing gives it
// back. A log that went through closes its own pursuit's entry, and leaves alone one opened since.
async function log(pursuit: string, key: string, minutes: number | null) {
  const sent = note.value
  note.value = ''
  const ended = await store.click(key, minutes, sent)
  if (ended === 'done' && open.value === pursuit) open.value = null
  if (ended === 'recorded nothing' && !note.value) note.value = sent
}

function logOpened(key: string, minutes: number | null) {
  if (opened.value) void log(opened.value.name, key, minutes)
}

// Enter logs what the open entry starts on: its usual amount, else 30, or done on a counted pursuit.
function logStart() {
  const chip = opened.value
  if (!chip?.key) return
  void log(chip.name, chip.key, chip.unit === 'minutes' ? startingAmount(chip.usual_minutes) : null)
}
</script>
