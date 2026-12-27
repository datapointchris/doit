<template>
  <section class="goals">
    <TabLinks
      :links="goalLinks"
      label="goals" />
    <NoticeLine
      v-if="listRefusal"
      kind="refusal">
      {{ listRefusal }}
    </NoticeLine>

    <div class="goals__body">
      <div class="goals__main">
        <NoticeLine
          v-if="loadRefusal"
          kind="refusal">
          {{ loadRefusal }}
        </NoticeLine>
        <section
          v-if="name === null && list && list.long_run.length"
          class="goals__panel"
          aria-label="each goal's long run">
          <h2 class="goals__title">each goal's long run</h2>
          <LongRunRow
            v-for="row in list.long_run"
            :key="row.goal"
            :row="row" />
        </section>

        <section
          v-if="name !== null && readings"
          class="goals__panel"
          aria-label="where the goal stands">
          <header class="goals__header">
            <h2
              class="goals__name"
              data-testid="goal-name-heading">
              {{ name }}
            </h2>
            <span class="goals__statement">{{ readings.goal.settings.statement }}</span>
          </header>
          <p class="goals__line">
            {{ readings.goal.measure_words }} · {{ readings.goal.asks_text }}
            <template v-if="readings.goal.current">
              · {{ readings.goal.current.span_text }} ·
              <span data-testid="goal-current">
                {{ readings.goal.current.error ? `failed to read: ${readings.goal.current.error}` : readings.goal.current.done_text }}
              </span>
            </template>
          </p>
          <p
            v-if="readings.goal.ended_at"
            class="goals__line">
            Ended at {{ when(readings.goal.ended_at) }}: {{ readings.goal.end_reason }}
          </p>
          <table
            v-if="readings.readings.length"
            class="goals__readings"
            data-testid="goal-readings">
            <thead>
              <tr>
                <th scope="col">reading</th>
                <th scope="col">a year</th>
                <th scope="col">a month</th>
                <th scope="col">a week</th>
                <th scope="col">target met in</th>
                <th scope="col"><span class="goals__hidden">in force</span></th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="reading in readings.readings"
                :key="reading.label"
                :class="{ 'goals__reading--in-force': reading.in_force }">
                <th scope="row">{{ reading.label }}</th>
                <td
                  v-for="(cell, index) in reading.cells"
                  :key="index">
                  {{ cell }}
                </td>
                <td>{{ reading.in_force ? '← in force' : '' }}</td>
              </tr>
            </tbody>
          </table>
          <p
            v-if="readings.rate_line"
            class="goals__line">
            {{ readings.rate_line }}
          </p>
          <NoticeLine
            v-for="error in readings.readings_errors"
            :key="error"
            kind="refusal">
            {{ error }}
          </NoticeLine>
          <LongRunRow
            v-if="longRun"
            :row="longRun" />
        </section>

        <div
          v-if="edit"
          class="goals__panel">
          <h2
            v-if="!edit.loaded"
            class="goals__title">
            set a goal
          </h2>
          <p
            v-else
            class="goals__hint"
            data-testid="goal-loaded">
            Loaded the version set by {{ edit.loaded.edited_by ?? 'nobody' }} at {{ when(edit.loaded.valid_from) }}.
          </p>
          <div
            v-if="!edit.loaded"
            class="goals__new-name">
            <label
              for="goal-new-name"
              class="goals__new-name-label">
              name
            </label>
            <input
              id="goal-new-name"
              v-model="edit.name"
              class="goals__input"
              data-testid="field-name"
              autocomplete="off" />
            <p class="goals__hint">{{ FIELD_HELP.goals.name }}</p>
          </div>

          <RecordForm
            v-model="edit.form"
            kind="goals" />

          <div class="goals__actions">
            <ActionButton
              kind="primary"
              data-testid="goal-save"
              :disabled="!unsaved"
              :busy="saving"
              @click="save">
              save
            </ActionButton>
            <ActionButton
              v-if="edit.loaded && !readings?.goal.ended_at && !confirmingEnd"
              data-testid="goal-end"
              :disabled="saving"
              @click="confirmingEnd = true">
              end the goal
            </ActionButton>
            <NoticeLine
              v-if="notice"
              :kind="notice.kind">
              {{ notice.text }}
            </NoticeLine>
          </div>

          <div
            v-if="confirmingEnd && edit.loaded"
            class="goals__confirm">
            <label class="goals__reason">
              why it ends
              <input
                v-model="endReason"
                class="goals__input"
                data-testid="goal-end-reason"
                autocomplete="off" />
            </label>
            <div class="goals__actions">
              <ActionButton
                data-testid="goal-end-yes"
                :busy="ending"
                :disabled="!endReason.trim()"
                @click="end">
                end {{ edit.name }}
              </ActionButton>
              <ActionButton @click="confirmingEnd = false">keep it</ActionButton>
            </div>
          </div>

          <div
            v-if="stored"
            class="goals__stored"
            data-testid="goal-stored">
            <h3>The stored goal, set by {{ stored.edited_by ?? 'nobody' }} at {{ when(stored.valid_from) }}</h3>
            <p>What a save of your edit would change in it:</p>
            <TextDiff
              :lines="storedDiff"
              label="the stored goal against your edit" />
            <div class="goals__actions">
              <ActionButton
                data-testid="goal-take-stored"
                @click="startFromStored">
                start from the stored goal
              </ActionButton>
              <ActionButton
                data-testid="goal-keep-edit"
                @click="keepEditOnStored">
                keep my edit on the stored version
              </ActionButton>
            </div>
          </div>
        </div>
        <p
          v-else-if="!loadRefusal"
          class="goals__hint">
          Reading the goal…
        </p>

        <section
          v-if="name !== null && readings && (readings.goal.waiting || readings.periods.length)"
          class="goals__panel"
          aria-label="the goal's closed periods">
          <h2 class="goals__title">periods</h2>
          <PeriodReview
            v-if="readings.goal.waiting && readings.goal.waiting.review === 'pending'"
            :period="readings.goal.waiting"
            :version="readings.goal.version"
            @answered="answered"
            @stale="staleAnswer" />
          <table
            class="goals__periods"
            data-testid="goal-periods">
            <thead>
              <tr>
                <th scope="col">period</th>
                <th scope="col">done</th>
                <th scope="col">review</th>
                <th scope="col">note</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="period in [...readings.periods].reverse()"
                :key="period.starts_on">
                <th scope="row">{{ period.span_text }}</th>
                <td>{{ period.error ? `failed to read: ${period.error}` : period.done_text }}</td>
                <td>{{ period.review.replace('_', ' ') }}</td>
                <td>{{ period.note ?? '' }}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>

      <SavedVersions
        v-if="name"
        :key="name"
        :versions="versions"
        :refusal="versionsRefusal"
        title="saved versions" />
    </div>
  </section>
</template>

<script setup lang="ts">
// Each goal's form beside its two-way readings, its long run and its periods.
// The service derives every amount, reading and date. The page draws them.
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { endGoal, goalVersions, listGoals, readGoal, setGoal } from '../api/goals'
import type { Goal, GoalList, GoalReadings, PeriodAnswerKind } from '../api/goals'
import type { StoredRecord } from '../api/records'
import { Refused } from '../api/request'
import ActionButton from '../components/ActionButton.vue'
import { lineDiff } from '../components/line-diff'
import LongRunRow from '../components/LongRunRow.vue'
import NoticeLine from '../components/NoticeLine.vue'
import PeriodReview from '../components/PeriodReview.vue'
import RecordForm from '../components/RecordForm.vue'
import type { SavedVersion } from '../components/saved-version'
import SavedVersions from '../components/SavedVersions.vue'
import TabLinks from '../components/TabLinks.vue'
import TextDiff from '../components/TextDiff.vue'
import { when } from '../components/when'
import { editKey, edits, isUnsavedEdit } from '../records/edits'
import { FIELD_HELP } from '../records/field-help'
import { editedSettings, emptyForm, formOf, inKeyOrderOf, settingsOf, yamlOf } from '../records/forms'

const props = defineProps<{ name: string | null }>()
const router = useRouter()

type Notice = { kind: 'refusal' | 'saved' | 'note'; text: string }

const list = ref<GoalList | null>(null)
const listRefusal = ref('')
const readings = ref<GoalReadings | null>(null)
const loadRefusal = ref('')
const notice = ref<Notice | null>(null)
// A notice a save leaves for the goal the page moves to.
let noticeAfterMove: Notice | null = null
const saving = ref(false)
const ending = ref(false)
const confirmingEnd = ref(false)
const endReason = ref('')
// The goal the service holds, read after a write it refused as stale.
const stored = ref<StoredRecord | null>(null)
// Null until a read of the current goal's versions answers.
const versions = ref<SavedVersion[] | null>(null)
const versionsRefusal = ref('')

const edit = computed(() => edits[editKey('goals', props.name)])
const unsaved = computed(() => isUnsavedEdit('goals', props.name))
const longRun = computed(() => list.value?.long_run.find((row) => row.goal === props.name) ?? null)

const goalLinks = computed(() => [
  ...(list.value?.goals ?? []).map((goal) => ({
    to: `/goals/${encodeURIComponent(goal.name)}`,
    label: `${goal.name}${goal.ended_at ? ' (ended)' : ''}${isUnsavedEdit('goals', goal.name) ? ' •' : ''}`,
    current: goal.name === props.name,
    testid: `goal-link-${goal.name}`,
  })),
  {
    to: '/goals',
    label: isUnsavedEdit('goals', null) ? '+ set a goal •' : '+ set a goal',
    current: props.name === null,
    testid: 'goal-add',
  },
])

const storedDiff = computed(() => {
  if (!stored.value || !edit.value) return []
  const edited = editedSettings('goals', stored.value.settings)
  const held = yamlOf(edited)
  const built = settingsOf('goals', edit.value.form)
  return lineDiff(held, 'settings' in built ? yamlOf(inKeyOrderOf(built.settings, edited)) : held)
})

// A goal as an edit loads it, in the shape a record's edit holds.
function storedOf(goal: Goal): StoredRecord {
  return { name: goal.name, settings: goal.settings, version: goal.version, edited_by: goal.set_by, valid_from: goal.valid_from }
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function isCurrent(name: string | null): boolean {
  return name === props.name
}

function report(name: string | null, ended: Notice) {
  notice.value = isCurrent(name) ? ended : { ...ended, text: `${name ?? 'The new goal'}: ${ended.text}` }
}

async function readList() {
  try {
    list.value = await listGoals()
    listRefusal.value = ''
  } catch (error) {
    listRefusal.value = messageOf(error)
  }
}

async function readVersions(name: string) {
  try {
    const read = await goalVersions(name)
    if (!isCurrent(name)) return
    versions.value = read.map((version) => ({
      text: yamlOf(version.ended_at ? { ...version.settings, ended: `${version.ended_at}: ${version.end_reason}` } : version.settings),
      edited_by: version.edited_by,
      valid_from: version.valid_from,
    }))
    versionsRefusal.value = ''
  } catch (error) {
    if (isCurrent(name)) versionsRefusal.value = messageOf(error)
  }
}

// Reads the goal both ways, and starts its edit again from it unless the edit holds input.
async function readTheGoal(name: string): Promise<GoalReadings | null> {
  try {
    const read = await readGoal(name)
    if (!isCurrent(name)) return null
    readings.value = read
    loadRefusal.value = ''
    const key = editKey('goals', name)
    if (read === null) {
      delete edits[key]
      loadRefusal.value = `The service holds no goal named ${name}.`
      return null
    }
    if (!isUnsavedEdit('goals', name))
      edits[key] = { kind: 'goals', loaded: storedOf(read.goal), name, form: formOf('goals', read.goal.settings) }
    return read
  } catch (error) {
    if (isCurrent(name)) loadRefusal.value = `${name} could not be read: ${messageOf(error)}`
    return null
  }
}

async function open(name: string | null) {
  notice.value = noticeAfterMove
  noticeAfterMove = null
  loadRefusal.value = ''
  readings.value = null
  stored.value = null
  confirmingEnd.value = false
  endReason.value = ''
  versions.value = null
  versionsRefusal.value = ''
  if (name === null) {
    edits[editKey('goals', null)] ??= { kind: 'goals', loaded: null, name: '', form: emptyForm('goals') }
    await readList()
    return
  }
  await Promise.all([readList(), readTheGoal(name), readVersions(name)])
}

watch(
  () => props.name,
  (name) => open(name),
  { immediate: true },
)

async function readAgain(name: string) {
  await Promise.all([readList(), readTheGoal(name), readVersions(name)])
}

async function save() {
  const editing = edit.value
  if (!editing || saving.value) return
  const built = settingsOf('goals', editing.form)
  if ('refusal' in built) {
    notice.value = { kind: 'refusal', text: built.refusal }
    return
  }
  const savedName = editing.loaded ? editing.name : null
  saving.value = true
  notice.value = null
  try {
    if (!editing.loaded) {
      const name = editing.name.trim()
      const written = await setGoal(name, built.settings, '')
      edits[editKey('goals', name)] = { kind: 'goals', loaded: storedOf(written.goal), name, form: formOf('goals', written.goal.settings) }
      noticeAfterMove = written.changed
        ? { kind: 'saved', text: `${name} is set: ${written.goal.asks_text}.` }
        : { kind: 'note', text: `${name} already held these settings, so nothing was written.` }
      await router.push(`/goals/${encodeURIComponent(name)}`)
      delete edits[editKey('goals', null)]
      return
    }
    const name = editing.name
    const written = await setGoal(name, inKeyOrderOf(built.settings, editing.loaded.settings), editing.loaded.version)
    editing.loaded = storedOf(written.goal)
    editing.form = formOf('goals', written.goal.settings)
    if (isCurrent(name)) stored.value = null
    report(
      name,
      written.changed
        ? { kind: 'saved', text: `${name} now asks ${written.goal.asks_text}.` }
        : { kind: 'note', text: `${name} already held these settings, so nothing was written.` },
    )
    if (isCurrent(name)) await readAgain(name)
  } catch (error) {
    report(savedName, { kind: 'refusal', text: messageOf(error) })
    if (error instanceof Refused && error.status === 409 && editing.loaded) await showStored(editing.name)
  } finally {
    saving.value = false
  }
}

async function end() {
  const editing = edit.value
  if (!editing?.loaded || ending.value) return
  const name = editing.name
  ending.value = true
  try {
    await endGoal(name, endReason.value.trim(), editing.loaded.version)
    delete edits[editKey('goals', name)]
    report(name, { kind: 'saved', text: `${name} is ended. Its periods and versions keep it.` })
    if (isCurrent(name)) {
      confirmingEnd.value = false
      await readAgain(name)
    }
  } catch (error) {
    report(name, { kind: 'refusal', text: messageOf(error) })
    if (error instanceof Refused && error.status === 409) await showStored(name)
  } finally {
    ending.value = false
  }
}

async function showStored(name: string) {
  try {
    const read = await readGoal(name)
    if (!isCurrent(name)) return
    stored.value = read ? storedOf(read.goal) : null
    if (!read) notice.value = { kind: 'refusal', text: `${name} is no longer held, so nothing holds it to set.` }
  } catch (error) {
    if (isCurrent(name)) notice.value = { kind: 'refusal', text: messageOf(error) }
  }
  await readVersions(name)
}

function startFromStored() {
  const editing = edit.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  editing.form = formOf('goals', stored.value.settings)
  stored.value = null
  notice.value = null
}

function keepEditOnStored() {
  const editing = edit.value
  if (!editing || !stored.value) return
  editing.loaded = stored.value
  stored.value = null
  notice.value = { kind: 'note', text: 'Your edit now names the stored version, so a save replaces the stored goal with it.' }
}

async function answered(answer: PeriodAnswerKind) {
  const name = props.name
  if (name === null) return
  notice.value = { kind: 'saved', text: `The period is answered ${answer}.` }
  await readAgain(name)
}

// Another writer moved the goal or answered the period, so the card's figures and version are read again.
async function staleAnswer() {
  const name = props.name
  if (name === null) return
  notice.value = null
  await readAgain(name)
  if (isCurrent(name) && !loadRefusal.value)
    notice.value = { kind: 'note', text: `${name} moved since the page read it, so the page read it again.` }
}
</script>

<style scoped>
.goals {
  display: grid;
  gap: var(--space-4);
}

.goals__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 22rem;
  gap: var(--space-5);
  align-items: start;
}

@media (max-width: 60rem) {
  .goals__body {
    grid-template-columns: minmax(0, 1fr);
  }
}

.goals__main {
  display: grid;
  gap: var(--space-4);
}

.goals__panel {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.goals__header {
  display: flex;
  gap: var(--space-4);
  align-items: baseline;
}

.goals__name {
  font-family: var(--font-mono);
  font-size: 1.125rem;
}

.goals__title {
  font-size: 1rem;
}

.goals__statement,
.goals__hint {
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.goals__hint,
.goals__line {
  margin: 0;
}

.goals__line {
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.goals__hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}

.goals__readings,
.goals__periods {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--size-small);
}

.goals__readings th,
.goals__readings td,
.goals__periods th,
.goals__periods td {
  padding: var(--space-1) var(--space-2);
  text-align: left;
  font-weight: normal;
  border-bottom: 1px solid var(--rule);
}

.goals__readings td {
  font-family: var(--font-mono);
  text-align: right;
}

.goals__readings thead th,
.goals__periods thead th {
  color: var(--ink-muted);
}

.goals__reading--in-force {
  font-weight: 600;
}

.goals__new-name {
  display: grid;
  grid-template-columns: 7rem minmax(0, 1fr) minmax(0, 18rem);
  gap: var(--space-4);
  align-items: baseline;
}

.goals__new-name-label,
.goals__reason {
  font-family: var(--font-mono);
  font-size: var(--size-small);
  color: var(--ink-muted);
}

.goals__reason {
  display: flex;
  gap: var(--space-3);
  align-items: center;
}

.goals__input {
  flex: 1;
  font: inherit;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  padding: var(--space-2) var(--space-3);
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.goals__actions {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  flex-wrap: wrap;
}

.goals__confirm,
.goals__stored {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--refusal);
  border-radius: var(--radius);
}

.goals__stored p {
  margin: 0;
  font-size: var(--size-small);
}

.goals__stored h3 {
  font-size: 1rem;
}
</style>
