<template>
  <section class="week">
    <div class="week__body">
      <div class="week__main">
        <header class="week__header">
          <h2
            v-if="week"
            class="week__heading"
            data-testid="week-heading">
            {{ heading }}
          </h2>
          <FitPanel
            v-if="fit"
            :fit="fit" />
          <NoticeLine
            v-if="fitRefusal"
            kind="refusal">
            The fit could not be read: {{ fitRefusal }}
          </NoticeLine>
        </header>

        <NoticeLine
          v-if="weekRefusal"
          kind="refusal">
          The week could not be read: {{ weekRefusal }}
        </NoticeLine>
        <p
          v-if="!week && !weekRefusal"
          class="week__hint">
          Reading the week…
        </p>
        <template v-if="week">
          <WeekRows
            v-if="week.goals.length"
            :rows="week.goals"
            :days="week.days"
            :today="week.today"
            :even-pace="week.even_pace"
            label="goals" />
          <p
            v-if="week.no_goals_text"
            class="week__hint">
            {{ week.no_goals_text }}
            <RouterLink to="/goals">Set one on the goals tab.</RouterLink>
          </p>
          <WeekRows
            v-if="week.pursuits.length"
            :rows="week.pursuits"
            :days="week.days"
            :today="week.today"
            :even-pace="week.even_pace"
            label="pursuits no goal covers" />
        </template>

        <NoticeLine
          v-if="notice"
          :kind="notice.kind">
          {{ notice.text }}
        </NoticeLine>
        <NoticeLine
          v-if="periodsRefusal"
          kind="refusal">
          The closed periods could not be read: {{ periodsRefusal }}
        </NoticeLine>
        <details
          v-if="waiting.length"
          class="week__waiting"
          data-testid="week-waiting">
          <summary data-testid="week-waiting-line">
            {{ waiting.length }} {{ waiting.length === 1 ? 'period' : 'periods' }} closed · review ›
          </summary>
          <div class="week__reviews">
            <PeriodReview
              v-for="period in waiting"
              :key="`${period.goal}/${period.starts_on}`"
              :period="period"
              :version="period.goal_version"
              @answered="(answer) => answered(period, answer)"
              @stale="() => stale(period)" />
          </div>
        </details>
      </div>

      <TrackedWeekForm
        :refusal="trackedRefusal"
        @saved="readPriced" />
    </div>
  </section>
</template>

<script setup lang="ts">
// The week at a glance: each goal's period against even pace with the days
// that carried it, the fit's line opening the fit, the closed periods that
// wait for review, and the tracked week's form. Every figure is a route's.
// A read that fails keeps what the last one answered, with the failure beside it.
import { computed, onMounted, ref } from 'vue'
import { waitingPeriods, type PeriodAnswerKind, type WaitingPeriod } from '../api/goals'
import { readFit, readTrackedWeek, readWeek, type Fit, type Week } from '../api/week'
import FitPanel from '../components/FitPanel.vue'
import NoticeLine from '../components/NoticeLine.vue'
import PeriodReview from '../components/PeriodReview.vue'
import TrackedWeekForm from '../components/TrackedWeekForm.vue'
import WeekRows from '../components/WeekRows.vue'
import { anyUnsavedTrackedWeek, formOfWeek, trackedWeekEdit } from '../week/tracked-week-edit'

type Notice = { kind: 'refusal' | 'saved' | 'note'; text: string }

const week = ref<Week | null>(null)
const weekRefusal = ref('')
const fit = ref<Fit | null>(null)
const fitRefusal = ref('')
const waiting = ref<WaitingPeriod[]>([])
const periodsRefusal = ref('')
const trackedRefusal = ref('')
const notice = ref<Notice | null>(null)

const heading = computed(() => {
  if (!week.value) return ''
  const said = week.value.week_text
  return `${said.charAt(0).toUpperCase()}${said.slice(1)} · ${week.value.read_text}`
})

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

async function readTheWeek() {
  try {
    week.value = await readWeek()
    weekRefusal.value = ''
  } catch (error) {
    weekRefusal.value = messageOf(error)
  }
}

async function readTheFit() {
  try {
    fit.value = await readFit()
    fitRefusal.value = ''
  } catch (error) {
    fitRefusal.value = messageOf(error)
  }
}

async function readThePeriods() {
  try {
    waiting.value = (await waitingPeriods()).periods
    periodsRefusal.value = ''
  } catch (error) {
    periodsRefusal.value = messageOf(error)
  }
}

// An edit holding input stays as typed, and a stale save of it is refused.
async function readTheTrackedWeek() {
  try {
    const held = await readTrackedWeek()
    trackedRefusal.value = ''
    if (!anyUnsavedTrackedWeek.value) trackedWeekEdit.value = { loaded: held, form: formOfWeek(held) }
  } catch (error) {
    trackedRefusal.value = messageOf(error)
  }
}

// What a set of the tracked week or a period's answer moves.
async function readPriced() {
  await Promise.all([readTheWeek(), readTheFit(), readThePeriods()])
}

async function answered(period: WaitingPeriod, answer: PeriodAnswerKind) {
  notice.value = { kind: 'saved', text: `${period.goal}: the ${period.span_text} is answered ${answer}.` }
  await readPriced()
}

// Another writer moved the goal or answered the period, so the card's figures and version are read again.
async function stale(period: WaitingPeriod) {
  notice.value = null
  await readPriced()
  if (!periodsRefusal.value)
    notice.value = { kind: 'note', text: `${period.goal} moved since the page read it, so the page read it again.` }
}

onMounted(() => Promise.all([readPriced(), readTheTrackedWeek()]))
</script>

<style scoped>
.week__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 22rem;
  gap: var(--space-5);
  align-items: start;
}

@media (max-width: 60rem) {
  .week__body {
    grid-template-columns: minmax(0, 1fr);
  }
}

.week__main {
  display: grid;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.week__header {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-5);
  align-items: baseline;
  justify-content: space-between;
}

.week__heading {
  font-size: 1.0625rem;
}

.week__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.week__waiting summary {
  cursor: pointer;
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.week__reviews {
  display: grid;
  gap: var(--space-3);
  margin-top: var(--space-3);
}
</style>
