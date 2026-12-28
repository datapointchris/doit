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
        v-for="line in adoption.lines"
        :key="line"
        :class="`scenario-adoption__line--${kindOf(line)}`"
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
          @click="adopt">
          adopt {{ name }}
        </ActionButton>
        <ActionButton
          :disabled="adopting"
          @click="confirming = false">
          keep things as they are
        </ActionButton>
      </div>
    </div>
    <NoticeLine
      v-if="refusal"
      kind="refusal">
      {{ refusal }}
    </NoticeLine>
  </div>
</template>

<script setup lang="ts">
// What adopting a scenario writes, as `doit scenarios adopt` prompts with it,
// and the adoption once the person says yes. It names the scenario's version
// and the plan's, so the service writes what was shown or refuses with 409,
// which asks the tab to read the scenario and its plan again.
import { ref, watch } from 'vue'
import { Refused } from '../api/request'
import { adoptScenario, type Adoption } from '../api/scenarios'
import ActionButton from './ActionButton.vue'
import NoticeLine from './NoticeLine.vue'

const props = defineProps<{
  name: string
  version: string
  adoption: Adoption
  // Why the person may not adopt now, such as an edit not saved. Empty where they may.
  held?: string
}>()
const emit = defineEmits<{ adopted: [changed: boolean]; stale: [refusal: string] }>()

const confirming = ref(false)
const adopting = ref(false)
const refusal = ref('')

// A plan read again asks again before it is written.
watch(
  () => props.adoption.plan_version,
  () => {
    confirming.value = false
  },
)

// Each line opens on what it does to a goal, or names the tracked week.
const VERBS = ['adds', 'changes', 'ends', 'keeps'] as const

function kindOf(line: string): string {
  return VERBS.find((verb) => line.startsWith(`${verb} `)) ?? 'week'
}

async function adopt() {
  adopting.value = true
  refusal.value = ''
  try {
    const adopted = await adoptScenario(props.name, props.version, props.adoption.plan_version)
    confirming.value = false
    emit('adopted', adopted.changed)
  } catch (error) {
    refusal.value = error instanceof Error ? error.message : String(error)
    if (error instanceof Refused && error.status === 409) emit('stale', refusal.value)
  } finally {
    adopting.value = false
  }
}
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
