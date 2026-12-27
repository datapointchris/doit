<template>
  <details
    class="fit-panel"
    data-testid="fit">
    <summary data-testid="fit-line">fit: {{ fit.summary_text }} ›</summary>
    <p
      v-if="fit.no_hours_text"
      class="fit-panel__note">
      {{ fit.no_hours_text }}
    </p>
    <table class="fit-panel__table">
      <tbody
        v-for="group in fit.groups"
        :key="group.group">
        <tr class="fit-panel__group">
          <th
            scope="rowgroup"
            colspan="2">
            {{ group.title }}
          </th>
          <td class="fit-panel__hours">{{ group.hours_text }}</td>
          <td class="fit-panel__basis">{{ group.running_text }}</td>
        </tr>
        <tr v-if="group.failed">
          <td
            colspan="4"
            class="fit-panel__failed">
            {{ group.failed }}
          </td>
        </tr>
        <tr v-if="group.note">
          <td
            colspan="4"
            class="fit-panel__note">
            {{ group.note }}
          </td>
        </tr>
        <tr
          v-for="row in rowsOf(group.group)"
          :key="`${row.kind}/${row.name}`"
          :data-testid="`fit-row-${row.name}`">
          <td class="fit-panel__kind">{{ row.kind }}</td>
          <th scope="row">{{ row.name }}</th>
          <td class="fit-panel__hours">{{ row.failed ? 'failed' : row.hours_text }}</td>
          <td
            class="fit-panel__basis"
            :class="{ 'fit-panel__failed': row.failed }">
            {{ row.failed ?? row.unpriced ?? row.basis }}
          </td>
        </tr>
      </tbody>
    </table>
  </details>
</template>

<script setup lang="ts">
// The fit's one line, which opens every group and row it priced. A failed row
// shows why, never a figure.
import type { Fit, FitGroup } from '../api/week'

const props = defineProps<{ fit: Fit }>()

function rowsOf(group: FitGroup['group']) {
  return props.fit.rows.filter((row) => row.group === group)
}
</script>

<style scoped>
.fit-panel summary {
  cursor: pointer;
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.fit-panel__table {
  width: 100%;
  margin-top: var(--space-3);
  border-collapse: collapse;
  font-size: var(--size-small);
}

.fit-panel__table th,
.fit-panel__table td {
  padding: var(--space-1) var(--space-2);
  text-align: left;
  font-weight: normal;
}

.fit-panel__group th,
.fit-panel__group td {
  padding-top: var(--space-3);
  border-bottom: 1px solid var(--rule);
  font-weight: 600;
}

.fit-panel__kind,
.fit-panel__basis,
.fit-panel__note {
  color: var(--ink-muted);
}

.fit-panel__hours {
  font-family: var(--font-mono);
  text-align: right;
  white-space: nowrap;
}

.fit-panel__failed {
  color: var(--refusal);
}
</style>
