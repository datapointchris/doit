<template>
  <button
    :type="type"
    class="action-button"
    :class="`action-button--${kind}`"
    :disabled="disabled || busy"
    :aria-busy="busy || undefined">
    <slot />
  </button>
</template>

<script setup lang="ts">
// The page's one button. `primary` is the action a form exists for, such as a
// save, and `quiet` is every other choice beside it.
withDefaults(
  defineProps<{
    kind?: 'primary' | 'quiet'
    type?: 'button' | 'submit'
    disabled?: boolean
    busy?: boolean
  }>(),
  { kind: 'quiet', type: 'button', disabled: false, busy: false },
)
</script>

<style scoped>
.action-button {
  font: inherit;
  font-size: var(--size-small);
  font-weight: 600;
  letter-spacing: 0.02em;
  padding: var(--space-2) var(--space-4);
  border-radius: var(--radius);
  border: 1px solid var(--rule);
  background: var(--paper-raised);
  color: var(--ink);
  cursor: pointer;
}

.action-button--primary {
  background: var(--accent);
  border-color: var(--accent);
  color: var(--accent-ink);
}

.action-button:hover:not(:disabled) {
  border-color: var(--accent);
}

.action-button:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
