<template>
  <section class="scenarios">
    <TabLinks
      :links="scenarioLinks"
      label="scenarios" />
    <NoticeLine
      v-if="listRefusal"
      kind="refusal">
      {{ listRefusal }}
    </NoticeLine>
    <NoticeLine
      v-if="notice"
      :kind="notice.kind">
      {{ notice.text }}
    </NoticeLine>

    <section
      v-if="comparing"
      class="scenarios__panel"
      aria-label="scenarios side by side">
      <ScenarioCompare
        :listed="list ? list.scenarios : null"
        :picked="picked"
        @pick="pick" />
    </section>

    <template v-else-if="name === null">
      <section
        v-if="list && list.scenarios.length"
        class="scenarios__panel"
        aria-label="every saved scenario">
        <table
          class="scenarios__list"
          data-testid="scenario-list">
          <thead>
            <tr>
              <th scope="col">scenario</th>
              <th scope="col">note</th>
              <th scope="col">goals</th>
              <th scope="col">week</th>
              <th scope="col">saved</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="scenario in list.scenarios"
              :key="scenario.name">
              <th scope="row">
                <RouterLink :to="`/scenarios/${encodeURIComponent(scenario.name)}`">{{ scenario.name }}</RouterLink>
              </th>
              <td>{{ scenario.note ?? '' }}</td>
              <td>{{ scenario.goals.join(', ') }}</td>
              <td>{{ scenario.week_hours === null ? '—' : `${scenario.week_hours}h` }}</td>
              <td class="scenarios__muted">{{ when(scenario.valid_from) }} by {{ scenario.edited_by }}</td>
            </tr>
          </tbody>
        </table>
      </section>
      <p
        v-else-if="list"
        class="scenarios__hint">
        No scenario is saved yet.
      </p>

      <section
        class="scenarios__panel"
        aria-label="a new scenario">
        <h2 class="scenarios__title">a new scenario</h2>
        <p class="scenarios__hint">It starts from the goals in force and the tracked week, written as one scenario.</p>
        <label class="scenarios__name">
          name
          <input
            v-model="newScenario.name"
            class="scenarios__input"
            data-testid="scenario-new-name"
            autocomplete="off"
            spellcheck="false" />
        </label>
        <textarea
          v-model="newScenario.text"
          class="scenarios__text"
          :rows="rowsFor(newScenario.text)"
          wrap="off"
          data-testid="scenario-text"
          aria-label="the new scenario, as YAML"
          spellcheck="false"
          autocomplete="off"
          @keydown="saveOnShortcut"></textarea>
        <div class="scenarios__actions">
          <ActionButton
            kind="primary"
            data-testid="scenario-save"
            :disabled="!newScenario.name.trim() || !newScenario.text.trim()"
            :busy="saving"
            @click="saveNew">
            save
          </ActionButton>
        </div>
      </section>
    </template>

    <div
      v-else
      class="scenarios__body">
      <div class="scenarios__main">
        <NoticeLine
          v-if="loadRefusal"
          kind="refusal">
          {{ loadRefusal }}
        </NoticeLine>

        <section
          v-if="draft"
          class="scenarios__panel"
          aria-label="the scenario's text">
          <header class="scenarios__header">
            <h2
              class="scenarios__heading"
              data-testid="scenario-heading">
              {{ name }}
            </h2>
            <span
              v-if="shown?.note"
              class="scenarios__muted">
              {{ shown.note }}
            </span>
          </header>
          <p
            class="scenarios__hint"
            data-testid="scenario-loaded">
            {{
              draft.loaded.version
                ? `Loaded the version saved by ${draft.loaded.edited_by} at ${when(draft.loaded.valid_from)}.`
                : `No saved version holds ${name} now, so a save adds it again.`
            }}
          </p>
          <textarea
            v-model="draft.text"
            class="scenarios__text"
            :rows="rowsFor(draft.text)"
            wrap="off"
            data-testid="scenario-text"
            :aria-label="`${name}, as YAML`"
            spellcheck="false"
            autocomplete="off"
            @keydown="saveOnShortcut"></textarea>
          <div class="scenarios__actions">
            <ActionButton
              kind="primary"
              data-testid="scenario-save"
              :disabled="!unsaved"
              :busy="saving"
              @click="save">
              save
            </ActionButton>
            <ActionButton
              v-if="!confirmingDelete && draft.loaded.version"
              data-testid="scenario-delete"
              :disabled="saving"
              @click="confirmingDelete = true">
              delete the scenario
            </ActionButton>
          </div>
          <div
            v-if="confirmingDelete"
            class="scenarios__confirm">
            <p>
              Deleting {{ name }} takes it off the list. Its saved versions stay in its history{{
                unsaved ? ', and your edit that is not saved is dropped' : ''
              }}.
            </p>
            <div class="scenarios__actions">
              <ActionButton
                data-testid="scenario-delete-yes"
                :busy="deleting"
                @click="remove">
                delete {{ name }}
              </ActionButton>
              <ActionButton
                :disabled="deleting"
                @click="confirmingDelete = false">
                keep it
              </ActionButton>
            </div>
          </div>

          <div
            v-if="stored"
            class="scenarios__confirm"
            data-testid="scenario-stored">
            <h3>The stored text, saved by {{ stored.edited_by }} at {{ when(stored.valid_from) }}</h3>
            <p>What a save of your edit would change in it:</p>
            <TextDiff
              :lines="lineDiff(stored.text, draft.text)"
              label="the stored text against your edit" />
            <div class="scenarios__actions">
              <ActionButton
                data-testid="scenario-take-stored"
                @click="startFromStored">
                start from the stored text
              </ActionButton>
              <ActionButton
                data-testid="scenario-keep-edit"
                @click="keepEditOnStored">
                keep my edit on the stored version
              </ActionButton>
            </div>
          </div>
        </section>
        <p
          v-else-if="!loadRefusal"
          class="scenarios__hint">
          Reading the scenario…
        </p>

        <template v-if="shown">
          <NoticeLine
            v-if="shown.read_failed"
            kind="refusal">
            {{ shown.read_failed }}
          </NoticeLine>
          <template v-else>
            <section
              class="scenarios__panel"
              aria-label="each goal read every way">
              <h2 class="scenarios__title">its goals</h2>
              <p class="scenarios__hint">{{ weekLine }}</p>
              <ScenarioGoals :goals="shown.goals" />
            </section>
            <section
              v-if="shown.months.length"
              class="scenarios__panel"
              aria-label="its five years by month">
              <h2 class="scenarios__title">five years by month</h2>
              <ScenarioMonths
                :months="shown.months"
                :goals="shown.goals" />
            </section>
            <section
              v-if="shown.adoption"
              class="scenarios__panel"
              aria-label="what adopting it writes">
              <h2 class="scenarios__title">adopting it</h2>
              <ScenarioAdoption
                :name="shown.name"
                :adoption="shown.adoption"
                :adopting="adopting === shown.name"
                :held="unsaved ? 'Your edit is not saved, and adopting puts the saved text in force. Save it first, or take it back.' : ''"
                @adopt="(planVersion) => shown && adopt(shown.name, shown.version, planVersion)" />
            </section>
          </template>
        </template>
      </div>

      <SavedVersions
        :key="name"
        :versions="versions"
        :refusal="versionsRefusal"
        title="saved versions" />
    </div>
  </section>
</template>

<script lang="ts">
type Notice = { kind: 'refusal' | 'saved' | 'note'; text: string }

// A notice a write leaves for the page it moves to, or for the tab's next open
// where the person left the tab before the write answered.
let noticeAfterMove: Notice | null = null
</script>

<script setup lang="ts">
// Each scenario's text in an editor beside its goals read every way, its five
// years by month and what adopting it writes; a new scenario from the goals in
// force; and any scenarios side by side. The service derives every figure and
// words the adoption and the compare. The page words the week line and each
// month's cell as `doit scenarios show` prints them.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Refused } from '../api/request'
import { adoptScenario, listScenarios, readScenario, saveScenario, deleteScenario, scenarioVersions } from '../api/scenarios'
import type { Scenario, ScenarioList } from '../api/scenarios'
import ActionButton from '../components/ActionButton.vue'
import { lineDiff } from '../components/line-diff'
import NoticeLine from '../components/NoticeLine.vue'
import type { SavedVersion } from '../components/saved-version'
import SavedVersions from '../components/SavedVersions.vue'
import ScenarioAdoption from '../components/ScenarioAdoption.vue'
import ScenarioCompare from '../components/ScenarioCompare.vue'
import ScenarioGoals from '../components/ScenarioGoals.vue'
import ScenarioMonths from '../components/ScenarioMonths.vue'
import TabLinks from '../components/TabLinks.vue'
import TextDiff from '../components/TextDiff.vue'
import { when } from '../components/when'
import { drafts, forgetNewScenario, isUnsaved, newScenario, type LoadedScenario } from '../scenarios/drafts'

const props = defineProps<{ name: string | null; comparing: boolean }>()
const route = useRoute()
const router = useRouter()

const list = ref<ScenarioList | null>(null)
const listRefusal = ref('')
const shown = ref<Scenario | null>(null)
const loadRefusal = ref('')
const notice = ref<Notice | null>(null)
const saving = ref(false)
const deleting = ref(false)
const confirmingDelete = ref(false)
// The text the service holds, read after a save it refused as stale.
const stored = ref<LoadedScenario | null>(null)
// Null until a read of the current scenario's versions answers.
const versions = ref<SavedVersion[] | null>(null)
const versionsRefusal = ref('')
// The scenario whose adoption the tab has posted and not heard back on.
const adopting = ref<string | null>(null)
// Whether the person has left the tab, so a write's outcome waits for its next open.
let left = false
onBeforeUnmount(() => {
  left = true
})

const draft = computed(() => (props.name === null ? undefined : drafts[props.name]))
const unsaved = computed(() => isUnsaved(props.name))

// The compare's scenarios, in the order picked, as the address's repeated `scenario` holds them.
const picked = computed(() => {
  const asked = route.query.scenario
  return (Array.isArray(asked) ? asked : [asked]).filter((name): name is string => typeof name === 'string' && name !== '')
})

const scenarioLinks = computed(() => [
  ...(list.value?.scenarios ?? []).map((scenario) => ({
    to: `/scenarios/${encodeURIComponent(scenario.name)}`,
    label: isUnsaved(scenario.name) ? `${scenario.name} •` : scenario.name,
    current: !props.comparing && scenario.name === props.name,
    testid: `scenario-link-${scenario.name}`,
  })),
  {
    to: '/scenarios',
    label: isUnsaved(null) ? '+ new scenario •' : '+ new scenario',
    current: !props.comparing && props.name === null,
    testid: 'scenario-add',
  },
  { to: '/compare-scenarios', label: 'compare', current: props.comparing, testid: 'scenario-compare' },
])

// The week as the scenario sets it, as `doit scenarios show` says it.
const weekLine = computed(() => {
  const scenario = shown.value
  if (!scenario) return ''
  const said = scenario.week_hours === null ? [] : [`${scenario.week_hours}h a week`]
  const taken = Object.entries(scenario.taken ?? {}).sort(([a], [b]) => a.localeCompare(b))
  said.push(...taken.map(([taker, hours]) => `${taker} takes ${hours}h`))
  return said.length ? `week: ${said.join(', ')}` : "the tracked week's hours and taken rows as they stand"
})

// A scenario is a few lines, so the editor shows them all and a line to type on.
function rowsFor(text: string): number {
  return Math.max(6, text.split('\n').length + 1)
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function isCurrent(name: string | null): boolean {
  return name === props.name && !props.comparing
}

function loadedOf(scenario: Scenario): LoadedScenario {
  return { text: scenario.text, version: scenario.version, edited_by: scenario.edited_by, valid_from: scenario.valid_from }
}

async function readList() {
  try {
    list.value = await listScenarios()
    listRefusal.value = ''
    // A new scenario starts from the goals in force, until the person types its text.
    if (newScenario.text === newScenario.from)
      Object.assign(newScenario, { text: list.value.from_goals_text, from: list.value.from_goals_text })
  } catch (error) {
    listRefusal.value = messageOf(error)
  }
}

async function readVersions(name: string) {
  try {
    const read = await scenarioVersions(name)
    if (!isCurrent(name)) return
    versions.value = (read ?? []).map((version) => ({
      number: version.number,
      text: version.text,
      edited_by: version.edited_by,
      valid_from: version.valid_from,
      label: version.deleted_at ? 'deleted' : undefined,
    }))
    versionsRefusal.value = ''
  } catch (error) {
    if (isCurrent(name)) versionsRefusal.value = messageOf(error)
  }
}

// Reads the scenario, and starts its edit again from it unless the edit holds input.
async function readTheScenario(name: string) {
  try {
    const read = await readScenario(name)
    if (!isCurrent(name)) return
    shown.value = read
    loadRefusal.value = ''
    if (read === null) {
      const editing = drafts[name]
      if (editing && isUnsaved(name)) {
        // Another writer deleted it under an edit that holds input, so the edit stays, and its save adds the scenario again.
        editing.loaded = { text: '', version: '', edited_by: '', valid_from: '' }
        notice.value = {
          kind: 'note',
          text: `${name} was deleted since your edit loaded it. Your edit is kept, and saving it adds ${name} again.`,
        }
        return
      }
      delete drafts[name]
      loadRefusal.value = `The service lists no scenario named ${name}. A deleted one keeps its saved versions, which show beside.`
      return
    }
    if (!isUnsaved(name)) drafts[name] = { loaded: loadedOf(read), text: read.text }
  } catch (error) {
    if (isCurrent(name)) loadRefusal.value = `${name} could not be read: ${messageOf(error)}`
  }
}

async function readAgain(name: string) {
  await Promise.all([readList(), readTheScenario(name), readVersions(name)])
}

async function open() {
  notice.value = noticeAfterMove
  noticeAfterMove = null
  loadRefusal.value = ''
  shown.value = null
  stored.value = null
  confirmingDelete.value = false
  versions.value = null
  versionsRefusal.value = ''
  if (props.name === null || props.comparing) {
    await readList()
    return
  }
  await readAgain(props.name)
}

watch(
  () => [props.name, props.comparing],
  () => open(),
  { immediate: true },
)

async function pick(names: string[]) {
  await router.replace({ path: '/compare-scenarios', query: names.length ? { scenario: names } : {} })
}

async function saveNew() {
  const name = newScenario.name.trim()
  if (!name || saving.value) return
  const text = newScenario.text
  saving.value = true
  notice.value = null
  try {
    const saved = await saveScenario(name, text, '')
    drafts[name] = { loaded: { text, ...saved.scenario }, text }
    noticeAfterMove = saved.changed
      ? { kind: 'saved', text: `${name} is saved.` }
      : { kind: 'note', text: `${name} already held this text, so nothing was written.` }
    forgetNewScenario()
    await router.push(`/scenarios/${encodeURIComponent(name)}`)
  } catch (error) {
    notice.value = { kind: 'refusal', text: messageOf(error) }
  } finally {
    saving.value = false
  }
}

async function save() {
  const name = props.name
  const editing = draft.value
  if (name === null || !editing || saving.value) return
  saving.value = true
  notice.value = null
  try {
    const text = editing.text
    const saved = await saveScenario(name, text, editing.loaded.version)
    editing.loaded = { text, ...saved.scenario }
    if (isCurrent(name)) stored.value = null
    notice.value = saved.changed
      ? { kind: 'saved', text: `${name} is saved.` }
      : { kind: 'note', text: `${name} already held this text, so nothing was written.` }
    if (isCurrent(name)) await readAgain(name)
  } catch (error) {
    notice.value = { kind: 'refusal', text: messageOf(error) }
    if (error instanceof Refused && error.status === 409) await showStored(name)
  } finally {
    saving.value = false
  }
}

async function showStored(name: string) {
  await readAgain(name)
  if (isCurrent(name) && shown.value) stored.value = loadedOf(shown.value)
}

function startFromStored() {
  const editing = draft.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  editing.text = stored.value.text
  stored.value = null
  notice.value = null
}

function keepEditOnStored() {
  const editing = draft.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  stored.value = null
  notice.value = { kind: 'note', text: 'Your edit now names the stored version, so a save replaces the stored text with it.' }
}

async function remove() {
  const name = props.name
  const editing = draft.value
  if (name === null || !editing || deleting.value) return
  deleting.value = true
  try {
    await deleteScenario(name, editing.loaded.version)
    delete drafts[name]
    noticeAfterMove = { kind: 'saved', text: `${name} is deleted. Its saved versions stay in its history.` }
    await router.push('/scenarios')
  } catch (error) {
    notice.value = { kind: 'refusal', text: messageOf(error) }
    if (error instanceof Refused && error.status === 409) {
      confirmingDelete.value = false
      await showStored(name)
    }
  } finally {
    deleting.value = false
  }
}

// Each notice an adoption leaves names its scenario, so it reads right on whatever page the person opened meanwhile.
function report(said: Notice) {
  if (left) noticeAfterMove = said
  else notice.value = said
}

async function adopt(name: string, version: string, planVersion: string) {
  if (adopting.value !== null) return
  adopting.value = name
  try {
    const adopted = await adoptScenario(name, version, planVersion)
    report(
      adopted.changed
        ? { kind: 'saved', text: `${name} is adopted: its goals and its week are in force.` }
        : { kind: 'note', text: `The goals and the tracked week already held ${name}, so nothing was written.` },
    )
    // An adoption moves the goals in force, so the plan of whichever scenario shows is read again.
    if (!left && props.name !== null && !props.comparing) await readAgain(props.name)
  } catch (error) {
    // A 409 says a goal, the week or the scenario moved since the plan was read, so the page reads the plan again.
    const stale = error instanceof Refused && error.status === 409
    report({
      kind: 'refusal',
      text: `Adopting ${name} was refused${stale ? ', so the page read its plan again' : ''}: ${messageOf(error)}`,
    })
    if (stale && !left && isCurrent(name)) await readAgain(name)
  } finally {
    adopting.value = null
  }
}

function saveOnShortcut(event: KeyboardEvent) {
  if (event.key === 's' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    if (props.name === null) void saveNew()
    else if (unsaved.value) void save()
  }
}
</script>

<style scoped>
.scenarios {
  display: grid;
  gap: var(--space-4);
}

.scenarios__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 22rem;
  gap: var(--space-5);
  align-items: start;
}

@media (max-width: 60rem) {
  .scenarios__body {
    grid-template-columns: minmax(0, 1fr);
  }
}

.scenarios__main {
  display: grid;
  gap: var(--space-4);
}

.scenarios__panel {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.scenarios__header {
  display: flex;
  gap: var(--space-4);
  align-items: baseline;
}

.scenarios__heading {
  font-family: var(--font-mono);
  font-size: 1.125rem;
}

.scenarios__title {
  font-size: 1rem;
}

.scenarios__hint,
.scenarios__muted {
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.scenarios__hint {
  margin: 0;
}

.scenarios__list {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.scenarios__list th,
.scenarios__list td {
  padding: var(--space-1) var(--space-3);
  text-align: left;
  font-weight: normal;
  border-bottom: 1px solid var(--rule);
}

.scenarios__list thead th {
  color: var(--ink-muted);
}

.scenarios__list th[scope='row'] a {
  font-family: var(--font-mono);
  color: var(--ink);
}

.scenarios__name {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  color: var(--ink-muted);
}

.scenarios__input {
  flex: 1;
  max-width: 24rem;
  font: inherit;
  padding: var(--space-2) var(--space-3);
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.scenarios__text {
  width: 100%;
  resize: vertical;
  padding: var(--space-4);
  font-family: var(--font-mono);
  font-size: var(--size-small);
  line-height: 1.6;
  color: var(--ink);
  background: var(--paper);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
  tab-size: 2;
}

.scenarios__actions {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  flex-wrap: wrap;
}

.scenarios__confirm {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--refusal);
  border-radius: var(--radius);
}

.scenarios__confirm p {
  margin: 0;
  font-size: var(--size-small);
}

.scenarios__confirm h3 {
  font-size: 1rem;
}
</style>
