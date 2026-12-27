<template>
  <div
    v-if="!panel || !view"
    class="empty-board">
    <p>{{ emptyText }}</p>
    <p
      v-if="emptyReason"
      class="muted">
      {{ emptyReason }}
    </p>
    <p
      v-if="state.cutOff"
      class="failed"
      role="alert">
      {{ CUT_OFF }}
    </p>
  </div>
  <main
    v-else
    class="board"
    :class="{ stale: marked }">
    <p
      v-if="state.cutOff"
      class="failed"
      role="alert">
      {{ CUT_OFF }}
    </p>
    <header class="topline">
      <span class="date">doit panel · {{ dateText }}</span>
      <span
        class="read"
        :class="{ stale: marked }"
        :title="state.unanswered ?? panel.stale_reason?.detail">
        {{ readText }}
      </span>
    </header>
    <SuggestionLine
      :view="view"
      :picks="panel.picks" />
    <PursuitChipsLine
      :view="view"
      :picks="panel.picks" />
    <TaskRowsLine
      v-for="tasks in view.pursuits.tasks"
      :key="tasks.pursuit"
      :tasks="tasks"
      :picks="panel.picks" />
    <LaneLine
      v-for="lane in lanes"
      :key="lane.name"
      :lane="lane"
      :picks="panel.picks" />
    <HabitChipsLine
      :view="view"
      :picks="panel.picks"
      :picked="panel.picked" />
    <ChecklistLine
      v-for="habit in view.habits.checklists"
      :key="String(habit.id ?? habit.name)"
      :habit="habit"
      :picks="panel.picks"
      :picked="panel.picked" />
    <NudgeLine
      :answers="panel.nudge?.answers ?? []"
      :clock="panel.clock" />
    <footer class="foot">
      <span>
        A click marks it at once.
        <span
          v-if="view.problems.length"
          class="problems">
          {{ view.problems.join(' · ') }}
        </span>
      </span>
      <span>
        <kbd>Tab</kbd>
        move
        <kbd>Space</kbd>
        pick
        <kbd>Esc</kbd>
        close
      </span>
    </footer>
  </main>
  <div
    v-if="state.notice"
    class="notice"
    role="status">
    {{ state.notice }}
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, provide, ref } from 'vue'
import { ageText, clockText, dayOf } from './panel'
import { createPanelStore, panelStoreKey, ROLLOVER_POLL_MS } from './store'
import { closeWindow } from './watch'
import ChecklistLine from './components/ChecklistLine.vue'
import HabitChipsLine from './components/HabitChipsLine.vue'
import LaneLine from './components/LaneLine.vue'
import NudgeLine from './components/NudgeLine.vue'
import PursuitChipsLine from './components/PursuitChipsLine.vue'
import SuggestionLine from './components/SuggestionLine.vue'
import TaskRowsLine from './components/TaskRowsLine.vue'

const store = createPanelStore()
provide(panelStoreKey, store)
const state = store.state

const panel = computed(() => state.panel)
const view = computed(() => state.panel?.view ?? null)
// Lanes a pick completes come first, so the rows a click acts on sit above those it cannot.
const lanes = computed(() => {
  const all = view.value?.lanes ?? []
  const pickable = (lane: (typeof all)[number]) => lane.rows.some((row) => row.key !== null)
  return [...all.filter(pickable), ...all.filter((lane) => !pickable(lane))]
})

const CUT_OFF =
  'This window lost the desk nudge watch, which listens at a new address after each restart. Esc closes it, and the next panel open shows the panel afresh.'

// Before the first answer the watch is being asked. A panel with no view is one whose watch has not read it yet, and says why.
const emptyText = computed(() =>
  panel.value ? "the watch has not read today's rows yet" : (state.unanswered ?? 'asking the desk nudge watch'),
)
const emptyReason = computed(() => panel.value?.stale_reason?.detail ?? null)

const clock = ref(store.now())
const dateText = computed(() =>
  new Date(`${state.day}T12:00:00`).toLocaleDateString('en-US', { weekday: 'short', day: 'numeric', month: 'short' }),
)
// The rows are marked where the watch's latest read failed, where the watch
// stopped answering, or where they were read on an earlier day.
const marked = computed(() => {
  const shown = panel.value
  if (!shown) return false
  const readDay = shown.read_at ? dayOf(new Date(shown.read_at)) : null
  return shown.stale_since !== null || state.unanswered !== null || readDay !== state.day
})
const readText = computed(() => {
  const shown = panel.value
  if (!shown?.read_at) return 'not read yet'
  if (state.unanswered) return `the watch stopped answering · rows read ${ageText(shown.read_at, clock.value)}`
  if (shown.stale_since) return `stale since ${clockText(shown.stale_since)} · rows from ${clockText(shown.read_at)}`
  if (dayOf(new Date(shown.read_at)) !== state.day) return `rows from ${dayOf(new Date(shown.read_at))}`
  return `read ${ageText(shown.read_at, clock.value)}`
})

function onVisible() {
  if (document.visibilityState === 'visible') void store.load()
}

function onKey(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    closeWindow()
  }
}

let rollover: ReturnType<typeof setInterval> | undefined
let ticking: ReturnType<typeof setInterval> | undefined

onMounted(() => {
  document.addEventListener('visibilitychange', onVisible)
  window.addEventListener('keydown', onKey)
  // A window that never goes hidden fires no visibility change at midnight.
  rollover = setInterval(() => void store.syncDay(), ROLLOVER_POLL_MS)
  ticking = setInterval(() => (clock.value = store.now()), 30_000)
  void store.open()
})

onUnmounted(() => {
  document.removeEventListener('visibilitychange', onVisible)
  window.removeEventListener('keydown', onKey)
  clearInterval(rollover)
  clearInterval(ticking)
  store.stop()
})
</script>
