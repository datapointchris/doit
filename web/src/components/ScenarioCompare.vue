<template>
  <div class="scenario-compare">
    <fieldset class="scenario-compare__picker">
      <legend>set side by side, in the order picked</legend>
      <p
        v-if="listed === null"
        class="scenario-compare__hint">
        The saved scenarios are not read yet.
      </p>
      <p
        v-else-if="listed.length === 0"
        class="scenario-compare__hint">
        No scenario is saved yet, so none can be set side by side.
      </p>
      <label
        v-for="scenario in listed ?? []"
        :key="scenario.name"
        class="scenario-compare__pick">
        <input
          type="checkbox"
          :data-testid="`compare-pick-${scenario.name}`"
          :checked="picked.includes(scenario.name)"
          @change="toggle(scenario.name)" />
        {{ scenario.name }}
        <span
          v-if="asked.includes(scenario.name)"
          class="scenario-compare__order">
          {{ asked.indexOf(scenario.name) + 1 }}
        </span>
      </label>
      <label
        v-for="name in notSaved"
        :key="`not-saved/${name}`"
        class="scenario-compare__pick">
        <input
          type="checkbox"
          :data-testid="`compare-pick-${name}`"
          checked
          @change="toggle(name)" />
        {{ name }}
        <span class="scenario-compare__gone">not saved, so left out</span>
      </label>
    </fieldset>

    <NoticeLine
      v-if="refusal"
      kind="refusal">
      The scenarios could not be set side by side: {{ refusal }}
    </NoticeLine>
    <p
      v-else-if="asked.length === 0"
      class="scenario-compare__hint">
      Pick a scenario or more to set them side by side.
    </p>
    <p
      v-else-if="compared === null"
      class="scenario-compare__hint">
      Reading the scenarios…
    </p>

    <template v-if="compared && !refusal">
      <div class="scenario-compare__scroll">
        <table
          class="scenario-compare__table"
          data-testid="scenario-compare-table">
          <thead>
            <tr>
              <th scope="col"><span class="scenario-compare__hidden">what</span></th>
              <th scope="col"><span class="scenario-compare__hidden">reading</span></th>
              <th
                v-for="scenario in compared.scenarios"
                :key="scenario.name"
                scope="col"
                :data-testid="`compare-column-${scenario.name}`">
                <RouterLink :to="`/scenarios/${encodeURIComponent(scenario.name)}`">{{ scenario.name }}</RouterLink>
                <span
                  v-if="scenario.note"
                  class="scenario-compare__note">
                  {{ scenario.note }}
                </span>
              </th>
              <th scope="col"><span class="scenario-compare__hidden">note</span></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(row, index) in compared.rows"
              :key="`${row.group}/${row.label}`"
              :class="{ 'scenario-compare__row--first': startsGroup(index) }"
              data-testid="compare-row"
              :data-group="row.group"
              :data-label="row.label">
              <th
                scope="row"
                class="scenario-compare__group">
                {{ startsGroup(index) ? row.group : '' }}
              </th>
              <th
                scope="row"
                class="scenario-compare__label">
                {{ row.label }}
              </th>
              <td
                v-for="(cell, at) in row.cells"
                :key="at"
                data-testid="compare-cell">
                {{ cell }}
              </td>
              <td class="scenario-compare__note">{{ row.note ?? '' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul class="scenario-compare__fits">
        <li
          v-for="scenario in compared.scenarios"
          :key="scenario.name">
          <span class="scenario-compare__fit-name">{{ scenario.name }}</span>
          : {{ scenario.fit.summary_text }}
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup lang="ts">
// Any saved scenarios side by side, one column each in the order picked, as
// `doit scenarios compare` prints them. The service words every row and cell.
// A pick the address holds that no saved scenario is named stays ticked and
// marked, so the person sees it and can clear it, and the compare leaves it out.
import { computed, ref, watch } from 'vue'
import { compareScenarios, type Compared, type ScenarioSummary } from '../api/scenarios'
import NoticeLine from './NoticeLine.vue'

// `listed` is null until the list of saved scenarios answers, so a list not read never reads as none saved.
const props = defineProps<{ listed: ScenarioSummary[] | null; picked: string[] }>()
const emit = defineEmits<{ pick: [names: string[]] }>()

const notSaved = computed(() => {
  const listed = props.listed
  return listed === null ? [] : props.picked.filter((name) => !listed.some((scenario) => scenario.name === name))
})
// The picks the compare asks for, in the order picked.
const asked = computed(() => props.picked.filter((name) => !notSaved.value.includes(name)))

const compared = ref<Compared | null>(null)
const refusal = ref('')
// Each pick starts a read, and only the latest one's answer is drawn.
let latest = 0

function toggle(name: string) {
  emit('pick', props.picked.includes(name) ? props.picked.filter((found) => found !== name) : [...props.picked, name])
}

function startsGroup(index: number): boolean {
  const rows = compared.value?.rows ?? []
  return index === 0 || rows[index - 1]?.group !== rows[index]?.group
}

watch(
  () => asked.value.join('\n'),
  async () => {
    const reading = ++latest
    const names = [...asked.value]
    refusal.value = ''
    compared.value = null
    if (names.length === 0) return
    try {
      const read = await compareScenarios(names)
      if (reading === latest) compared.value = read
    } catch (error) {
      if (reading === latest) refusal.value = error instanceof Error ? error.message : String(error)
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.scenario-compare {
  display: grid;
  gap: var(--space-4);
}

.scenario-compare__picker {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-5);
  margin: 0;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.scenario-compare__picker legend {
  padding: 0 var(--space-2);
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.scenario-compare__pick {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.scenario-compare__gone {
  color: var(--refusal);
}

.scenario-compare__order {
  min-width: 1.25rem;
  padding: 0 var(--space-1);
  text-align: center;
  color: var(--accent-ink);
  background: var(--accent);
  border-radius: var(--radius);
}

.scenario-compare__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.scenario-compare__scroll {
  overflow-x: auto;
}

.scenario-compare__table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.scenario-compare__table th,
.scenario-compare__table td {
  padding: var(--space-1) var(--space-3);
  font-weight: normal;
  text-align: right;
  vertical-align: top;
  white-space: nowrap;
}

.scenario-compare__table td {
  font-family: var(--font-mono);
}

.scenario-compare__table thead th {
  border-bottom: 1px solid var(--rule);
}

.scenario-compare__table thead th a {
  display: block;
  font-family: var(--font-mono);
  color: var(--ink);
}

.scenario-compare__row--first th,
.scenario-compare__row--first td {
  border-top: 1px solid var(--rule);
}

.scenario-compare__table .scenario-compare__group,
.scenario-compare__table .scenario-compare__label,
.scenario-compare__table td.scenario-compare__note {
  text-align: left;
}

.scenario-compare__group {
  font-family: var(--font-mono);
  color: var(--accent);
}

.scenario-compare__note {
  display: block;
  color: var(--ink-muted);
  white-space: normal;
}

td.scenario-compare__note {
  display: table-cell;
  font-family: var(--font-text);
}

.scenario-compare__fits {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: var(--space-1);
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.scenario-compare__fit-name {
  font-family: var(--font-mono);
  color: var(--ink);
}

.scenario-compare__hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
</style>
