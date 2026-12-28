<template>
  <table
    class="scenario-months"
    data-testid="scenario-months">
    <thead>
      <tr>
        <th scope="col"><span class="scenario-months__hidden">year</span></th>
        <th
          v-for="label in MONTH_LABELS"
          :key="label"
          scope="col">
          {{ label }}
        </th>
      </tr>
    </thead>
    <tbody
      v-for="block in blocks"
      :key="block.title">
      <tr>
        <th
          colspan="13"
          scope="rowgroup"
          class="scenario-months__block">
          {{ block.title }}
        </th>
      </tr>
      <tr
        v-for="year in years"
        :key="year">
        <th scope="row">{{ year }}</th>
        <td
          v-for="(cell, index) in block.cellsOf(year)"
          :key="index"
          :class="{ 'scenario-months__cell--met': cell?.met, 'scenario-months__cell--unread': cell?.text === 'unread' }"
          :data-month="cell?.month"
          :data-met="cell?.met ? 'true' : undefined">
          {{ cell?.text ?? '' }}
        </td>
      </tr>
    </tbody>
  </table>
</template>

<script setup lang="ts">
// A scenario's five years, as `doit scenarios show` prints them by month: the
// week's hours each month, and what each goal has done by each month's end. A
// month whose target is met is marked. Each row is a year, each column a month.
import { computed } from 'vue'
import type { Month, ScenarioGoal } from '../api/scenarios'

const props = defineProps<{ months: Month[]; goals: ScenarioGoal[] }>()

const MONTH_LABELS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const

interface Cell {
  month: string
  text: string
  met: boolean
}

const years = computed(() => [...new Set(props.months.map((month) => month.month.slice(0, 4)))])

const byMonth = computed(() => new Map(props.months.map((month) => [month.month, month])))

function inYear(year: string, cellOf: (month: Month) => Cell | null): (Cell | null)[] {
  return MONTH_LABELS.map((_, index) => {
    const month = byMonth.value.get(`${year}-${String(index + 1).padStart(2, '0')}`)
    return month ? cellOf(month) : null
  })
}

// Done as the CLI prints it: one decimal, or whole hours for a goal counted in minutes.
function doneText(done: number, unit: string): string {
  return unit === 'minutes' ? `${(done / 60).toFixed(0)}h` : done.toFixed(1)
}

const blocks = computed(() => [
  {
    title: 'hours a week',
    cellsOf: (year: string) => inYear(year, (month) => ({ month: month.month, text: month.hours_a_week.toFixed(1), met: false })),
  },
  ...props.goals
    .filter((reading) => !reading.failed)
    .map((reading) => ({
      title: `${reading.goal} done`,
      cellsOf: (year: string) =>
        inYear(year, (month) => {
          const goal = month.goals.find((found) => found.goal === reading.goal)
          if (!goal) return null
          if (goal.done_by_end === null) return { month: month.month, text: 'unread', met: false }
          return { month: month.month, text: doneText(goal.done_by_end, reading.unit), met: goal.target_met === true }
        }),
    })),
])
</script>

<style scoped>
.scenario-months {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.scenario-months th,
.scenario-months td {
  padding: var(--space-1) var(--space-2);
  text-align: right;
  font-weight: normal;
  border-bottom: 1px solid var(--rule);
}

.scenario-months td {
  font-family: var(--font-mono);
}

.scenario-months thead th {
  color: var(--ink-muted);
}

.scenario-months th[scope='row'] {
  font-family: var(--font-mono);
  color: var(--ink-muted);
  text-align: left;
}

.scenario-months th.scenario-months__block {
  padding-top: var(--space-3);
  font-family: var(--font-mono);
  text-align: left;
}

.scenario-months__cell--met {
  background: var(--saved-wash);
  color: var(--saved);
}

.scenario-months__cell--unread {
  color: var(--refusal);
}

.scenario-months__hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
