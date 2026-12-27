<template>
  <pre
    class="text-diff"
    :aria-label="label"><span
      v-for="(line, index) in lines"
      :key="index"
      class="text-diff__line"
      :class="`text-diff__line--${line.kind}`"
      :data-kind="line.kind">{{ MARKS[line.kind] }} {{ line.text }}
</span></pre>
</template>

<script setup lang="ts">
import type { DiffLine } from '../documents/line-diff'

defineProps<{ lines: DiffLine[]; label: string }>()

const MARKS = { same: ' ', added: '+', removed: '-' } as const
</script>

<style scoped>
.text-diff {
  margin: 0;
  padding: var(--space-3) 0;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  line-height: 1.55;
  background: var(--paper-sunk);
  border-radius: var(--radius);
  overflow-x: auto;
}

.text-diff__line {
  display: block;
  padding: 0 var(--space-3);
}

.text-diff__line--added {
  background: var(--added-wash);
}

.text-diff__line--removed {
  background: var(--removed-wash);
}
</style>
