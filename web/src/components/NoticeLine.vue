<template>
  <p
    class="notice-line"
    :class="`notice-line--${kind}`"
    :role="kind === 'refusal' ? 'alert' : 'status'"
    :data-testid="`notice-${kind}`">
    <span class="notice-line__label">{{ LABELS[kind] }}</span>
    <span class="notice-line__text"><slot /></span>
  </p>
</template>

<script setup lang="ts">
// One line saying how an action ended: the service's refusal in its own words,
// a save that landed, or a note on what the page did.
defineProps<{ kind: 'refusal' | 'saved' | 'note' }>()

const LABELS = { refusal: 'refused', saved: 'saved', note: 'note' } as const
</script>

<style scoped>
.notice-line {
  display: flex;
  gap: var(--space-3);
  align-items: baseline;
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius);
  font-size: var(--size-small);
  white-space: pre-wrap;
}

.notice-line__label {
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  font-size: 0.6875rem;
}

.notice-line--refusal {
  background: var(--refusal-wash);
  color: var(--refusal);
}

.notice-line--saved {
  background: var(--saved-wash);
  color: var(--saved);
}

.notice-line--note {
  background: var(--accent-wash);
  color: var(--ink);
}
</style>
