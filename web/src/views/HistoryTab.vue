<template>
  <section class="history">
    <NoticeLine
      v-if="refusal"
      kind="refusal">
      The history could not be read: {{ refusal }}
    </NoticeLine>
    <p
      v-else-if="changes === null"
      class="history__hint">
      Reading the history…
    </p>
    <p
      v-else-if="changes.length === 0"
      class="history__hint">
      Nothing has moved yet: no goal, pursuit, tracked week or scenario is set.
    </p>
    <table
      v-else
      class="history__table"
      data-testid="history">
      <thead>
        <tr>
          <th scope="col">when</th>
          <th scope="col">what</th>
          <th scope="col">change</th>
          <th scope="col">by</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="(change, index) in newestFirst"
          :key="index"
          data-testid="history-row"
          :data-kind="change.kind">
          <td class="history__when">{{ when(change.at) }}</td>
          <td class="history__what">
            {{ change.kind }}
            <RouterLink
              v-if="change.name && linkOf(change)"
              :to="linkOf(change) ?? ''">
              {{ change.name }}
            </RouterLink>
          </td>
          <td>{{ change.change }}</td>
          <td class="history__by">{{ change.by ?? '' }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
// How the goals, the pursuits, the tracked week and the scenarios moved, newest
// first, each named as a person knows it. The service words every change.
import { computed, onMounted, ref } from 'vue'
import { readChangeHistory, type Change } from '../api/history'
import NoticeLine from '../components/NoticeLine.vue'
import { when } from '../components/when'

// Null until the read answers, so a failed read never reads as nothing moved.
const changes = ref<Change[] | null>(null)
const refusal = ref('')

const newestFirst = computed(() => [...(changes.value ?? [])].reverse())

function linkOf(change: Change): string | null {
  if (!change.name) return null
  if (change.kind === 'goal') return `/goals/${encodeURIComponent(change.name)}`
  if (change.kind === 'pursuit') return `/pursuits/${encodeURIComponent(change.name)}`
  if (change.kind === 'scenario') return `/scenarios/${encodeURIComponent(change.name)}`
  return null
}

onMounted(async () => {
  try {
    changes.value = await readChangeHistory()
  } catch (error) {
    refusal.value = error instanceof Error ? error.message : String(error)
  }
})
</script>

<style scoped>
.history {
  padding: var(--space-4) var(--space-5);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.history__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.history__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.history__table th,
.history__table td {
  padding: var(--space-1) var(--space-3);
  text-align: left;
  vertical-align: top;
  font-weight: normal;
  border-bottom: 1px solid var(--rule);
}

.history__table thead th {
  color: var(--ink-muted);
}

.history__when,
.history__by {
  white-space: nowrap;
  color: var(--ink-muted);
}

.history__what {
  font-family: var(--font-mono);
  white-space: nowrap;
}

.history__what a {
  color: var(--ink);
}
</style>
