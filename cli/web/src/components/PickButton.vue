<template>
  <button
    type="button"
    :class="[kind, shown.look]"
    :disabled="!pickable"
    :data-key="pickKey"
    :title="shown.said ?? hint"
    @click="emit('pick')">
    <slot :look="shown.look" />
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { lookOf, type ShownPick } from '../panel'

const props = defineProps<{
  kind: 'chip' | 'chip amount' | 'chip go'
  pickKey: string | null
  pick: ShownPick | null
  done?: boolean
  /** What the button's title says while no pick has said anything. */
  hint?: string
}>()
const emit = defineEmits<{ pick: [] }>()

const shown = computed(() => lookOf(props.pick, props.done ?? false))
// A button with no key, or one done or committing, takes no click, and Tab passes it.
const pickable = computed(() => props.pickKey !== null && shown.value.look === 'idle')
</script>
