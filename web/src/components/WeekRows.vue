<template>
  <table
    class="week-rows"
    :aria-label="label">
    <thead>
      <tr>
        <th scope="col">{{ label }}</th>
        <th
          scope="col"
          class="week-rows__bar-head">
          <span
            class="week-rows__pace-label"
            :style="{ left: percent(evenPace) }">
            ▼ even pace
          </span>
        </th>
        <th scope="col"><span class="week-rows__hidden">done</span></th>
        <th scope="col"><span class="week-rows__hidden">left</span></th>
        <th
          v-for="day in days"
          :key="day"
          scope="col"
          class="week-rows__day">
          {{ dayLetter(day) }}
        </th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="row in rows"
        :key="`${row.kind}/${row.goal ?? row.name}`"
        :data-testid="`week-row-${row.name}`">
        <th
          scope="row"
          class="week-rows__name">
          <RouterLink
            v-if="row.goal"
            :to="`/goals/${encodeURIComponent(row.goal)}`">
            {{ row.name }}
          </RouterLink>
          <template v-else>{{ row.name }}</template>
          <span
            v-if="row.period_text"
            class="week-rows__period">
            {{ row.period_text }}
          </span>
        </th>
        <td
          v-if="row.failed"
          colspan="3"
          class="week-rows__failed">
          failed to read: {{ row.failed }}
        </td>
        <template v-else>
          <td class="week-rows__bar-cell">
            <div
              class="week-rows__bar"
              role="img"
              :aria-label="`${row.done_text}, even pace at ${percent(row.even_pace)}`">
              <div
                class="week-rows__fill"
                :style="{ width: percent(row.share_done ?? 0) }"></div>
              <div
                class="week-rows__pace"
                :style="{ left: percent(row.even_pace) }"></div>
            </div>
          </td>
          <td
            class="week-rows__done"
            data-testid="week-row-done">
            {{ row.done_text }}
            <template v-if="row.count_text">· {{ row.count_text }}</template>
            <span
              v-if="row.count_failed"
              class="week-rows__note">
              count failed to read: {{ row.count_failed }}
            </span>
          </td>
          <td class="week-rows__left">{{ row.left_text }}</td>
        </template>
        <td
          v-for="day in days"
          :key="day"
          class="week-rows__day"
          :data-day="day">
          {{ mark(row, day) }}
        </td>
      </tr>
    </tbody>
  </table>
  <ul
    v-if="unreadDays.length"
    class="week-rows__notes">
    <li
      v-for="row in unreadDays"
      :key="row.name">
      {{ row.name }}'s days failed to read: {{ row.days_failed }}
    </li>
  </ul>
</template>

<script setup lang="ts">
// Each row's bar of what its period has done, with even pace marked, then its
// figures and the strip of the Monday week's days. Every figure is the
// service's. A failed row shows why, and no figure.
import { computed } from 'vue'
import type { WeekRow } from '../api/week'

const props = defineProps<{ rows: WeekRow[]; days: string[]; today: string; evenPace: number; label: string }>()

const LETTERS = ['S', 'M', 'T', 'W', 'T', 'F', 'S']

const unreadDays = computed(() => props.rows.filter((row) => row.days_failed))

function percent(share: number): string {
  return `${Math.min(Math.max(share, 0), 1) * 100}%`
}

function dayLetter(day: string): string {
  return LETTERS[new Date(`${day}T12:00:00Z`).getUTCDay()] ?? ''
}

// A day that carried the row is ■, one that has passed without is ·, and one still to come or unread is blank.
function mark(row: WeekRow, day: string): string {
  if (row.days_done === null || day > props.today) return ''
  return row.days_done.includes(day) ? '■' : '·'
}
</script>

<style scoped>
/* Fixed widths, so the goals' table and the pursuits' put their bars and days in one column. */
.week-rows {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.week-rows thead th:nth-child(1) {
  width: 9rem;
}

.week-rows thead th:nth-child(3) {
  width: 9.5rem;
}

.week-rows thead th:nth-child(4) {
  width: 7rem;
}

.week-rows th,
.week-rows td {
  padding: var(--space-1) var(--space-2);
  text-align: left;
  vertical-align: middle;
  font-weight: normal;
}

.week-rows thead th {
  color: var(--ink-muted);
  font-family: var(--font-mono);
}

.week-rows__hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}

.week-rows__name {
  overflow: hidden;
  font-family: var(--font-mono);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.week-rows__name a {
  color: var(--ink);
}

.week-rows__period {
  display: block;
  color: var(--ink-muted);
  font-size: 0.75rem;
}

.week-rows__bar-head {
  position: relative;
}

.week-rows__pace-label {
  position: absolute;
  bottom: var(--space-1);
  transform: translateX(-0.35em);
  white-space: nowrap;
}

.week-rows__bar {
  position: relative;
  height: 0.9rem;
  background: var(--paper-sunk);
  border-radius: var(--radius);
}

.week-rows__fill {
  height: 100%;
  background: var(--accent);
  border-radius: var(--radius);
}

.week-rows__pace {
  position: absolute;
  top: -0.2rem;
  bottom: -0.2rem;
  width: 2px;
  background: var(--ink);
}

.week-rows__done,
.week-rows__left {
  font-family: var(--font-mono);
  white-space: nowrap;
}

.week-rows__done {
  text-align: right;
}

.week-rows__note {
  display: block;
  color: var(--refusal);
  font-family: var(--font-ui);
}

.week-rows__failed {
  color: var(--refusal);
}

.week-rows__day {
  width: 1.75rem;
  text-align: center;
  font-family: var(--font-mono);
}

.week-rows__notes {
  margin: var(--space-2) 0 0;
  padding-left: var(--space-4);
  color: var(--refusal);
  font-size: var(--size-small);
}
</style>
