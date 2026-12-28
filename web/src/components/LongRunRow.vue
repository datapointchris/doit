<template>
  <div
    class="long-run"
    :data-testid="`long-run-${row.goal}`">
    <RouterLink
      class="long-run__goal"
      :to="`/goals/${encodeURIComponent(row.goal)}`">
      {{ row.goal }}
    </RouterLink>
    <p
      v-if="row.error"
      class="long-run__failed">
      failed to read: {{ row.error }}
    </p>
    <template v-else>
      <div
        v-if="row.weeks"
        class="long-run__weeks"
        role="img"
        :aria-label="`${row.text}, one mark for each week that holds any`">
        <span
          v-for="(count, index) in row.weeks"
          :key="index"
          :class="{ 'long-run__week--done': count > 0 }">
          {{ count > 0 ? '█' : '·' }}
        </span>
      </div>
      <div
        v-else
        class="long-run__bar"
        role="img"
        :aria-label="row.text ?? ''">
        <div
          class="long-run__fill"
          :style="{ width: share }"></div>
      </div>
      <p class="long-run__text">{{ row.text }}</p>
      <p
        v-if="years.length"
        class="long-run__years">
        {{ row.done_words ? `${row.done_words} by year` : 'by year' }}
        <span
          v-for="year in years"
          :key="year.year"
          class="long-run__year">
          {{ year.year }}
          <span
            class="long-run__year-bar"
            :style="{ height: `${(year.done / most) * 0.9 + 0.1}em` }"></span>
          {{ year.done }}
        </span>
      </p>
      <p
        v-if="row.pace_text"
        class="long-run__pace">
        {{ row.pace_text }}
      </p>
    </template>
  </div>
</template>

<script setup lang="ts">
// One goal's long run: how far it stands toward its far end, each year's
// count, and when its pace gets there, in the service's words. A rate has no
// total, so it shows its weeks. A failed row says why, and shows no figure.
import { computed } from 'vue'
import type { LongRun } from '../api/goals'

const props = defineProps<{ row: LongRun }>()

const share = computed(() => {
  const { done, total } = props.row
  if (done === null || !total) return '0%'
  return `${Math.min(done / total, 1) * 100}%`
})

// The year line shows where two or more years hold a count, as `doit goals list` prints it.
const years = computed(() => (props.row.by_year.filter((year) => year.done > 0).length >= 2 ? props.row.by_year : []))
const most = computed(() => Math.max(1, ...props.row.by_year.map((year) => year.done)))
</script>

<style scoped>
.long-run {
  display: grid;
  grid-template-columns: 10rem minmax(0, 1fr);
  gap: var(--space-1) var(--space-4);
  align-items: center;
  font-size: var(--size-small);
}

.long-run p {
  grid-column: 2;
  margin: 0;
}

.long-run__goal {
  font-family: var(--font-mono);
  color: var(--ink);
}

.long-run__bar {
  height: 0.9rem;
  background: var(--paper-sunk);
  border-radius: var(--radius);
}

.long-run__fill {
  height: 100%;
  background: var(--accent);
  border-radius: var(--radius);
}

.long-run__weeks {
  display: flex;
  gap: 0.15rem;
  font-family: var(--font-mono);
  color: var(--ink-muted);
}

.long-run__week--done {
  color: var(--accent);
}

.long-run__text {
  font-family: var(--font-mono);
}

.long-run__years,
.long-run__pace {
  color: var(--ink-muted);
}

.long-run__year {
  display: inline-flex;
  gap: var(--space-1);
  align-items: flex-end;
  margin-left: var(--space-3);
  font-family: var(--font-mono);
}

.long-run__year-bar {
  display: inline-block;
  width: 0.5em;
  background: var(--accent);
}

.long-run__failed {
  color: var(--refusal);
}
</style>
