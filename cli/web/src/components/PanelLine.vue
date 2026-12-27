<template>
  <div
    class="line"
    :data-line="name">
    <div class="line-label">
      <slot name="label">{{ name }}</slot>
    </div>
    <div class="line-body">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{ name: string }>()
</script>
