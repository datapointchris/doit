<template>
  <section
    class="logged-out"
    data-testid="logged-out">
    <h1>You are logged out of doit.</h1>
    <p>This browser holds no session now. The identity provider keeps its own, so logging in again may not ask for anything.</p>
    <a :href="loginHref('/documents/review')">Log in again</a>
  </section>
</template>

<script setup lang="ts">
import { loginHref } from '../api/request'
</script>

<style scoped>
.logged-out {
  max-width: 34rem;
  margin: var(--space-6) auto;
  display: grid;
  gap: var(--space-3);
}

.logged-out p {
  color: var(--ink-muted);
  margin: 0;
}
</style>
