<template>
  <aside
    class="saved-versions"
    :aria-label="title">
    <h2>{{ title }}</h2>
    <NoticeLine
      v-if="refusal"
      kind="refusal">
      The versions could not be read: {{ refusal }}
    </NoticeLine>
    <p
      v-else-if="versions === null"
      class="saved-versions__hint">
      Reading the versions…
    </p>
    <p
      v-else-if="versions.length === 0"
      class="saved-versions__hint">
      Nothing is saved yet.
    </p>
    <ol
      v-else
      class="saved-versions__list">
      <li
        v-for="row in newestFirst"
        :key="row.number"
        class="saved-versions__version"
        data-testid="saved-version"
        :data-version="row.number">
        <span class="saved-versions__number">v{{ row.number }}</span>
        <span class="saved-versions__when">{{ when(row.version.valid_from) }}</span>
        <span class="saved-versions__by">
          {{ row.version.label ? `${row.version.label} ` : '' }}by {{ row.version.edited_by ?? 'nobody' }}
        </span>
        <label class="saved-versions__compare">
          <input
            type="checkbox"
            data-testid="version-compare"
            :checked="compared.includes(row.number)"
            @change="toggleCompared(row.number)" />
          compare
        </label>
      </li>
    </ol>
    <p
      v-if="versions && versions.length > 1 && compared.length < 2"
      class="saved-versions__hint">
      Pick two versions to see what changed between them.
    </p>
    <template v-if="comparison">
      <h3>v{{ comparison.from }} → v{{ comparison.to }}</h3>
      <TextDiff
        :lines="comparison.lines"
        :label="`v${comparison.from} against v${comparison.to}`"
        data-testid="version-diff" />
    </template>
  </aside>
</template>

<script setup lang="ts">
// The saved versions of one thing, oldest first in `versions`, shown newest
// first with any two of them diffed. Key it by the thing it shows, so the
// two picked stay picked across a read again of the same thing.
import { computed, ref } from 'vue'
import { lineDiff } from './line-diff'
import NoticeLine from './NoticeLine.vue'
import type { SavedVersion } from './saved-version'
import TextDiff from './TextDiff.vue'
import { when } from './when'

const props = withDefaults(
  defineProps<{
    // Null until a read answers, so a failed read never reads as nothing saved.
    versions: SavedVersion[] | null
    refusal?: string
    title?: string
  }>(),
  { refusal: '', title: 'versions' },
)

const compared = ref<number[]>([])

const numbered = computed(() => (props.versions ?? []).map((version, index) => ({ version, number: version.number ?? index + 1 })))
const newestFirst = computed(() => [...numbered.value].reverse())

const comparison = computed(() => {
  const [from, to] = [...compared.value].sort((a, b) => a - b)
  const before = numbered.value.find((row) => row.number === from)?.version
  const after = numbered.value.find((row) => row.number === to)?.version
  if (from === undefined || to === undefined || !before || !after) return null
  return { from, to, lines: lineDiff(before.text, after.text) }
})

function toggleCompared(number: number) {
  if (compared.value.includes(number)) {
    compared.value = compared.value.filter((picked) => picked !== number)
    return
  }
  compared.value = [...compared.value, number].slice(-2)
}
</script>

<style scoped>
.saved-versions {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.saved-versions h2,
.saved-versions h3 {
  font-size: 1rem;
}

.saved-versions__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.saved-versions__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--space-1);
  max-height: 22rem;
  overflow-y: auto;
}

.saved-versions__version {
  display: grid;
  grid-template-columns: 3rem 1fr auto;
  column-gap: var(--space-2);
  font-size: var(--size-small);
  padding: var(--space-1) 0;
  border-bottom: 1px solid var(--rule);
}

.saved-versions__number {
  font-family: var(--font-mono);
  font-weight: 700;
}

.saved-versions__by {
  grid-column: 2;
  color: var(--ink-muted);
}

.saved-versions__compare {
  grid-column: 3;
  grid-row: 1 / span 2;
  align-self: center;
  display: flex;
  gap: var(--space-1);
  align-items: center;
  color: var(--ink-muted);
}
</style>
