<template>
  <div
    class="scenario-adoption"
    data-testid="scenario-adoption">
    <p
      v-if="adoption.changes_nothing"
      class="scenario-adoption__hint">
      The goals and the tracked week already hold it, so adopting writes nothing.
    </p>
    <ul
      v-else
      class="scenario-adoption__lines">
      <li
        v-for="(line, at) in adoption.lines"
        :key="line"
        :class="`scenario-adoption__line--${adoption.line_kinds?.[at] ?? 'unmarked'}`"
        data-testid="adoption-line">
        {{ line }}
      </li>
    </ul>
    <NoticeLine
      v-if="adoption.refused"
      kind="refusal">
      Adopting it is refused, so nothing would be written: {{ adoption.refused }}
    </NoticeLine>
    <p
      v-else-if="held"
      class="scenario-adoption__hint">
      {{ held }}
    </p>

    <div
      v-if="!confirming"
      class="scenario-adoption__actions">
      <ActionButton
        data-testid="scenario-adopt"
        :disabled="!!adoption.refused || adoption.changes_nothing || !!held"
        @click="confirming = true">
        adopt {{ name }}
      </ActionButton>
    </div>
    <div
      v-else
      class="scenario-adoption__confirm"
      data-testid="scenario-adopt-confirm">
      <p>Adopting {{ name }} writes every line above in one write, or nothing. A goal it ends stays ended.</p>
      <div class="scenario-adoption__actions">
        <ActionButton
          kind="primary"
          data-testid="scenario-adopt-yes"
          :busy="adopting"
          @click="emit('adopt', adoption.plan_version)">
          adopt {{ name }}
        </ActionButton>
        <ActionButton
          :disabled="adopting"
          @click="confirming = false">
          keep things as they are
        </ActionButton>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
// What adopting a scenario writes, as `doit scenarios adopt` prompts with it,
// marked by what the service says each line does, and the ask before the
// adoption. Once the person says yes it emits the plan's version, and the tab
// posts the adoption, so its outcome reaches the tab whatever the person opens next.
import { ref, watch } from 'vue'
import type { Adoption } from '../api/scenarios'
import ActionButton from './ActionButton.vue'
import NoticeLine from './NoticeLine.vue'

const props = defineProps<{
  name: string
  adoption: Adoption
  // Whether the tab's post of this adoption has yet to answer.
  adopting: boolean
  // Why the person may not adopt now, such as an edit not saved. Empty where they may.
  held?: string
}>()
const emit = defineEmits<{ adopt: [planVersion: string] }>()

const confirming = ref(false)

// A plan read again asks again before it is written.
watch(
  () => props.adoption.plan_version,
  () => {
    confirming.value = false
  },
)
</script>

<style scoped>
.scenario-adoption {
  display: grid;
  gap: var(--space-3);
}

.scenario-adoption__lines {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: var(--space-1);
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.scenario-adoption__line--adds {
  color: var(--saved);
}

.scenario-adoption__line--ends {
  color: var(--refusal);
}

.scenario-adoption__line--keeps {
  color: var(--ink-muted);
}

.scenario-adoption__hint,
.scenario-adoption__confirm p {
  margin: 0;
  font-size: var(--size-small);
}

.scenario-adoption__hint {
  color: var(--ink-muted);
}

.scenario-adoption__actions {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  flex-wrap: wrap;
}

.scenario-adoption__confirm {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--refusal);
  border-radius: var(--radius);
}
</style>
