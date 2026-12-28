<template>
  <p
    v-if="goals.length === 0"
    class="scenario-goals__hint">
    No goal: adopting it ends none and sets none.
  </p>
  <table
    v-else
    class="scenario-goals"
    data-testid="scenario-goals">
    <thead>
      <tr>
        <th scope="col">goal</th>
        <th scope="col">asks</th>
        <th scope="col">a year</th>
        <th scope="col">a month</th>
        <th scope="col">a week</th>
        <th scope="col">a day</th>
        <th scope="col">met in</th>
        <th scope="col">h a week</th>
        <th scope="col"><span class="scenario-goals__hidden">basis</span></th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="reading in goals"
        :key="reading.goal"
        :data-goal="reading.goal">
        <th
          scope="row"
          :title="reading.statement">
          {{ reading.goal }}
        </th>
        <td
          v-if="reading.failed"
          colspan="8"
          class="scenario-goals__failed">
          {{ reading.failed }}
        </td>
        <template v-else>
          <td class="scenario-goals__asks">{{ reading.asks_text ?? '' }}</td>
          <td
            v-for="(cell, index) in reading.cells ?? []"
            :key="index">
            {{ cell }}
          </td>
          <td data-testid="scenario-goal-met-in">{{ reading.finish_text }}</td>
          <td>{{ reading.hours_a_week === null ? '—' : reading.hours_a_week.toFixed(1) }}</td>
          <td class="scenario-goals__basis">{{ reading.hours_basis ?? '' }}</td>
        </template>
      </tr>
    </tbody>
  </table>
  <p
    v-for="reading in goals.filter((found) => !found.failed && found.toward_failed)"
    :key="`toward-${reading.goal}`"
    class="scenario-goals__failed">
    {{ reading.goal }}: what is done toward its target failed to read, so no month says what is done: {{ reading.toward_failed }}
  </p>
</template>

<script setup lang="ts">
// Each goal of a scenario read every way, as `doit scenarios show` prints them.
// The service words every cell.
import type { ScenarioGoal } from '../api/scenarios'

defineProps<{ goals: ScenarioGoal[] }>()
</script>

<style scoped>
.scenario-goals {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.scenario-goals th,
.scenario-goals td {
  padding: var(--space-1) var(--space-2);
  text-align: right;
  font-weight: normal;
  border-bottom: 1px solid var(--rule);
  white-space: nowrap;
}

.scenario-goals td {
  font-family: var(--font-mono);
}

.scenario-goals thead th {
  color: var(--ink-muted);
}

.scenario-goals th[scope='row'],
.scenario-goals thead th:first-child,
.scenario-goals thead th:nth-child(2),
.scenario-goals .scenario-goals__asks,
.scenario-goals .scenario-goals__basis,
.scenario-goals .scenario-goals__failed {
  text-align: left;
}

.scenario-goals th[scope='row'] {
  font-family: var(--font-mono);
}

.scenario-goals__basis,
.scenario-goals__hint {
  color: var(--ink-muted);
}

.scenario-goals__hint,
p.scenario-goals__failed {
  margin: 0;
  font-size: var(--size-small);
}

.scenario-goals__failed {
  color: var(--refusal);
  white-space: normal;
}

.scenario-goals__hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
