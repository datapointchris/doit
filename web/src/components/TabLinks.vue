<template>
  <nav
    class="tab-links"
    :class="`tab-links--${size}`"
    :aria-label="label">
    <RouterLink
      v-for="link in links"
      :key="link.to"
      :to="link.to"
      class="tab-links__link"
      :class="{ 'tab-links__link--current': link.current }"
      :aria-current="link.current ? 'page' : undefined"
      :data-testid="link.testid">
      {{ link.label }}
    </RouterLink>
  </nav>
</template>

<script setup lang="ts">
// A row of links, one of them current: the shell's tabs, or the documents within a tab.
import type { TabLink } from './tab-link'

withDefaults(defineProps<{ links: TabLink[]; label: string; size?: 'shell' | 'inner' }>(), { size: 'inner' })
</script>

<style scoped>
.tab-links {
  display: flex;
  gap: var(--space-5);
  flex-wrap: wrap;
}

.tab-links__link {
  color: var(--ink-muted);
  text-decoration: none;
  padding-bottom: var(--space-1);
  border-bottom: 2px solid transparent;
}

.tab-links--shell .tab-links__link {
  font-family: var(--font-text);
  font-size: 1.0625rem;
}

.tab-links--inner .tab-links__link {
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.tab-links__link:hover {
  color: var(--ink);
}

.tab-links__link--current {
  color: var(--ink);
  border-bottom-color: var(--accent);
}
</style>
