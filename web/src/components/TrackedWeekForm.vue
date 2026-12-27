<template>
  <section
    class="tracked-week"
    aria-label="the tracked week"
    data-testid="tracked-week">
    <h2>the tracked week</h2>
    <NoticeLine
      v-if="refusal"
      kind="refusal">
      {{ refusal }}
    </NoticeLine>
    <p
      v-if="edit"
      class="tracked-week__hint"
      data-testid="tracked-week-loaded">
      {{ edit.loaded.edited_by ? `Set by ${edit.loaded.edited_by} at ${when(edit.loaded.valid_from ?? '')}.` : 'Never set.' }}
      The forecast's day: {{ edit.loaded.forecast_day_text }}.
    </p>
    <template v-if="edit">
      <label class="tracked-week__field">
        <span>hours</span>
        <input
          v-model="edit.form.hours"
          inputmode="decimal"
          class="tracked-week__input"
          data-testid="tracked-week-hours"
          autocomplete="off" />
      </label>
      <p class="tracked-week__hint">{{ HELP.hours }}</p>

      <fieldset class="tracked-week__rows">
        <legend>taken, with no goal</legend>
        <div
          v-for="(row, index) in edit.form.taken"
          :key="index"
          class="tracked-week__row">
          <input
            v-model="row.name"
            class="tracked-week__input"
            aria-label="what takes the hours"
            :data-testid="`tracked-week-taken-name-${index}`"
            autocomplete="off" />
          <input
            v-model="row.hours"
            inputmode="decimal"
            class="tracked-week__input tracked-week__input--short"
            aria-label="hours a week"
            :data-testid="`tracked-week-taken-hours-${index}`"
            autocomplete="off" />
          <span class="tracked-week__unit">h</span>
        </div>
        <ActionButton @click="edit.form.taken.push({ name: '', hours: '' })">+ a taken row</ActionButton>
      </fieldset>
      <p class="tracked-week__hint">{{ HELP.taken }}</p>

      <fieldset class="tracked-week__rows">
        <legend>habits inside a pursuit</legend>
        <p
          v-if="edit.loaded.habits_inside_missing_pursuit.length"
          class="tracked-week__hint">
          The register declares no pursuit for habit {{ edit.loaded.habits_inside_missing_pursuit.join(', ') }}, so each counts on its own.
        </p>
        <div
          v-for="(row, index) in edit.form.habits_inside"
          :key="index"
          class="tracked-week__row">
          <input
            v-model="row.habit"
            inputmode="numeric"
            class="tracked-week__input tracked-week__input--short"
            aria-label="the habit's id in life"
            autocomplete="off" />
          <span class="tracked-week__unit">inside</span>
          <input
            v-model="row.pursuit"
            class="tracked-week__input"
            aria-label="the pursuit whose logs hold its time"
            autocomplete="off" />
        </div>
        <ActionButton @click="edit.form.habits_inside.push({ habit: '', pursuit: '' })">+ a habit inside a pursuit</ActionButton>
      </fieldset>
      <p class="tracked-week__hint">{{ HELP.habits_inside }}</p>

      <label class="tracked-week__field">
        <span>budget_minutes</span>
        <input
          v-model="edit.form.budget_minutes"
          inputmode="numeric"
          class="tracked-week__input tracked-week__input--short"
          data-testid="tracked-week-budget"
          autocomplete="off" />
      </label>
      <p class="tracked-week__hint">{{ HELP.budget_minutes }}</p>

      <div class="tracked-week__actions">
        <ActionButton
          kind="primary"
          data-testid="tracked-week-save"
          :disabled="!anyUnsavedTrackedWeek"
          :busy="saving"
          @click="save">
          save
        </ActionButton>
        <NoticeLine
          v-if="notice"
          :kind="notice.kind">
          {{ notice.text }}
        </NoticeLine>
      </div>

      <div
        v-if="stored"
        class="tracked-week__stored"
        data-testid="tracked-week-stored">
        <h3>The stored tracked week, set by {{ stored.edited_by ?? 'nobody' }}</h3>
        <TextDiff
          :lines="storedDiff"
          label="the stored tracked week against your edit" />
        <div class="tracked-week__actions">
          <ActionButton @click="startFromStored">start from the stored week</ActionButton>
          <ActionButton @click="keepEditOnStored">keep my edit on the stored version</ActionButton>
        </div>
      </div>
    </template>
    <p
      v-else-if="!refusal"
      class="tracked-week__hint">
      Reading the tracked week…
    </p>
  </section>
</template>

<script setup lang="ts">
// The tracked week's form, replaced whole on a save that names the version it
// loaded. A stale save is refused, and the stored week shows beside the edit.
import { computed, ref } from 'vue'
import { Refused } from '../api/request'
import { readTrackedWeek, setTrackedWeek, type TrackedWeek } from '../api/week'
import { yamlOf } from '../records/forms'
import { anyUnsavedTrackedWeek, formOfWeek, trackedWeekEdit, valuesOf } from '../week/tracked-week-edit'
import ActionButton from './ActionButton.vue'
import { lineDiff } from './line-diff'
import NoticeLine from './NoticeLine.vue'
import TextDiff from './TextDiff.vue'
import { when } from './when'
import trackedWeekSchema from '../../../schemas/tracked-week.schema.json'

defineProps<{ refusal: string }>()
const emit = defineEmits<{ saved: [] }>()

type Notice = { kind: 'refusal' | 'saved' | 'note'; text: string }

const properties = (trackedWeekSchema as { properties: Record<string, { description?: string }> }).properties
const HELP = {
  hours: properties.hours?.description ?? '',
  taken: properties.taken?.description ?? '',
  habits_inside: properties.habits_inside?.description ?? '',
  budget_minutes: properties.budget_minutes?.description ?? '',
}

const edit = trackedWeekEdit
const saving = ref(false)
const notice = ref<Notice | null>(null)
const stored = ref<TrackedWeek | null>(null)

const storedDiff = computed(() => {
  if (!stored.value || !edit.value) return []
  const held = valuesOf(formOfWeek(stored.value))
  const built = valuesOf(edit.value.form)
  const heldText = 'values' in held ? yamlOf(held.values) : ''
  return lineDiff(heldText, 'values' in built ? yamlOf(built.values) : heldText)
})

async function save() {
  const editing = edit.value
  if (!editing || saving.value) return
  const built = valuesOf(editing.form)
  if ('refusal' in built) {
    notice.value = { kind: 'refusal', text: built.refusal }
    return
  }
  saving.value = true
  notice.value = null
  try {
    const written = await setTrackedWeek(built.values, editing.loaded.version)
    editing.loaded = written.tracked_week
    editing.form = formOfWeek(written.tracked_week)
    stored.value = null
    notice.value = written.changed
      ? { kind: 'saved', text: 'The tracked week is set.' }
      : { kind: 'note', text: 'The tracked week already held these values, so nothing was written.' }
    emit('saved')
  } catch (error) {
    notice.value = { kind: 'refusal', text: error instanceof Error ? error.message : String(error) }
    if (error instanceof Refused && error.status === 409) {
      try {
        stored.value = await readTrackedWeek()
      } catch {
        stored.value = null
      }
    }
  } finally {
    saving.value = false
  }
}

function startFromStored() {
  if (!edit.value || !stored.value) return
  edit.value = { loaded: stored.value, form: formOfWeek(stored.value) }
  stored.value = null
  notice.value = null
}

function keepEditOnStored() {
  if (!edit.value || !stored.value) return
  edit.value.loaded = stored.value
  stored.value = null
  notice.value = { kind: 'note', text: 'Your edit now names the stored version, so a save replaces the stored week with it.' }
}
</script>

<style scoped>
.tracked-week {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.tracked-week h2,
.tracked-week h3 {
  font-size: 1rem;
}

.tracked-week__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.tracked-week__field {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.tracked-week__rows {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  border: 0;
}

.tracked-week__rows legend {
  margin-bottom: var(--space-2);
  font-family: var(--font-mono);
  font-size: var(--size-small);
}

.tracked-week__row {
  display: flex;
  gap: var(--space-2);
  align-items: center;
}

.tracked-week__input {
  min-width: 0;
  flex: 1;
  font: inherit;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  padding: var(--space-1) var(--space-2);
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.tracked-week__input--short {
  flex: 0 0 5rem;
}

.tracked-week__unit {
  color: var(--ink-muted);
  font-size: var(--size-small);
}

.tracked-week__actions {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  flex-wrap: wrap;
}

.tracked-week__stored {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-3);
  border: 1px solid var(--refusal);
  border-radius: var(--radius);
}
</style>
