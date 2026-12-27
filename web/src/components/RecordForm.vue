<template>
  <div class="record-form">
    <template
      v-for="control in shown"
      :key="control.label">
      <span
        :id="labelId(control)"
        class="record-form__label">
        {{ control.label }}
      </span>

      <div class="record-form__control">
        <input
          v-if="control.kind === 'text' || control.kind === 'date'"
          v-model="form.text[control.key]"
          :type="control.kind === 'date' ? 'date' : 'text'"
          class="record-form__input"
          :aria-labelledby="labelId(control)"
          :data-testid="`field-${control.key}`"
          autocomplete="off" />
        <input
          v-else-if="control.kind === 'number'"
          v-model="form.text[control.key]"
          type="text"
          inputmode="decimal"
          class="record-form__input record-form__input--short"
          :aria-labelledby="labelId(control)"
          :data-testid="`field-${control.key}`"
          autocomplete="off" />
        <select
          v-else-if="control.kind === 'choice'"
          v-model="form.text[control.key]"
          class="record-form__input record-form__input--choice"
          :aria-labelledby="labelId(control)"
          :data-testid="`field-${control.key}`">
          <option value="">—</option>
          <option
            v-for="choice in choicesOf(control.key)"
            :key="choice"
            :value="choice">
            {{ choice }}
          </option>
        </select>
        <label
          v-else-if="control.kind === 'switch'"
          class="record-form__switch">
          <input
            v-model="form.switches[control.key]"
            type="checkbox"
            :aria-labelledby="labelId(control)"
            :data-testid="`field-${control.key}`" />
          {{ control.key }}
        </label>
        <textarea
          v-else-if="control.kind === 'longtext'"
          v-model="form.text[control.key]"
          class="record-form__input record-form__input--long"
          rows="3"
          :aria-labelledby="labelId(control)"
          :data-testid="`field-${control.key}`"></textarea>
        <textarea
          v-else-if="control.kind === 'yaml'"
          v-model="form.yaml[control.key]"
          class="record-form__input record-form__input--yaml"
          rows="4"
          spellcheck="false"
          :aria-label="`${control.label}, as YAML`"
          :data-testid="`field-${control.key}`"></textarea>
        <fieldset
          v-else-if="control.kind === 'pace'"
          class="record-form__pace"
          :aria-labelledby="labelId(control)">
          <label class="record-form__pace-choice">
            <input
              v-model="form.pace"
              type="radio"
              value="weekly_minutes"
              data-testid="pace-weekly_minutes" />
            minutes a week
            <input
              v-model="form.text.weekly_minutes"
              type="text"
              inputmode="numeric"
              class="record-form__input record-form__input--short"
              aria-label="minutes a week"
              data-testid="field-weekly_minutes"
              autocomplete="off"
              @focus="form.pace = 'weekly_minutes'" />
          </label>
          <label class="record-form__pace-choice">
            <input
              v-model="form.pace"
              type="radio"
              value="cadence"
              data-testid="pace-cadence" />
            every
            <input
              v-model="form.text.cadence"
              type="text"
              inputmode="numeric"
              class="record-form__input record-form__input--short"
              aria-label="days between occurrences"
              data-testid="field-cadence"
              autocomplete="off"
              @focus="form.pace = 'cadence'" />
            days
          </label>
          <label class="record-form__pace-choice">
            <input
              v-model="form.pace"
              type="radio"
              value="none"
              data-testid="pace-none" />
            neither
          </label>
        </fieldset>
        <details
          v-else-if="control.kind === 'fields'"
          class="record-form__fields"
          :open="fieldsOpen"
          @toggle="fieldsOpen = ($event.target as HTMLDetailsElement).open">
          <summary>{{ fieldsSummary }}</summary>
          <textarea
            v-model="form.yaml[FIELDS_BLOCK]"
            class="record-form__input record-form__input--yaml"
            rows="8"
            spellcheck="false"
            :aria-label="`${control.label}, as YAML`"
            data-testid="field-fields"></textarea>
          <dl class="record-form__field-help">
            <template
              v-for="[key, fieldHelp] in blockHelp"
              :key="key">
              <dt>{{ key }}</dt>
              <dd>{{ fieldHelp }}</dd>
            </template>
          </dl>
        </details>
      </div>

      <p class="record-form__help">{{ helpOf(control) }}</p>
    </template>
  </div>
</template>

<script setup lang="ts">
// A record's fields, each control beside the help its schema gives it. The
// form holds what is typed, and a save builds the settings from it.
// `aria-labelledby` keeps the spelling that ARIA gives the attribute.
import { computed, ref } from 'vue'
import { FIELD_HELP } from '../records/field-help'
import { CONTROLS, FIELDS_BLOCK, controlledKeys, type Control, type FormKind, type FormState } from '../records/forms'

const props = defineProps<{ kind: FormKind }>()
const form = defineModel<FormState>({ required: true })

const help = computed(() => FIELD_HELP[props.kind].fields)

// A kind's block of other fields shows where it holds any, or where the kind always offers it.
const shown = computed(() =>
  CONTROLS[props.kind].filter(
    (control) => control.kind !== 'fields' || control.alwaysShown || (form.value.yaml[FIELDS_BLOCK] ?? '').trim(),
  ),
)

const blockHelp = computed(() => {
  const held = controlledKeys(props.kind)
  return [...help.value].filter(([key]) => !held.has(key))
})

// The pursuit reads the sketch names, and every field the block holds besides.
const READS = ['resolve', 'evidence', 'view', 'on_log']

const fieldsSummary = computed(() => {
  const typed = (form.value.yaml[FIELDS_BLOCK] ?? '').match(/^[A-Za-z_][\w-]*(?=:)/gm) ?? []
  const named = typed.length ? typed : props.kind === 'pursuits' ? READS : []
  return named.length ? named.join(', ') : 'none'
})

// A pile's or cycle's block opens where it holds fields, since the form has no control for them.
const fieldsOpen = ref(props.kind !== 'pursuits' && Boolean((form.value.yaml[FIELDS_BLOCK] ?? '').trim()))

// The values a choice's schema names, and the one the form holds where the schema names it not.
function choicesOf(key: string): readonly string[] {
  const named = FIELD_HELP[props.kind].choices.get(key) ?? []
  const held = form.value.text[key] ?? ''
  return held && !named.includes(held) ? [...named, held] : named
}

function labelId(control: Control): string {
  return `record-${props.kind}-${control.label.replace(/\W+/g, '-')}`
}

function helpOf(control: Control): string {
  if (control.kind === 'pace') return [help.value.get('weekly_minutes'), help.value.get('cadence')].filter(Boolean).join(' ')
  if (control.kind === 'fields')
    return 'Every field the form has no control for, as one YAML mapping. Each one it takes is listed under it.'
  return help.value.get(control.key) ?? ''
}
</script>

<style scoped>
.record-form {
  display: grid;
  grid-template-columns: 7rem minmax(0, 1fr) minmax(0, 18rem);
  gap: var(--space-3) var(--space-4);
  align-items: start;
}

@media (max-width: 70rem) {
  .record-form {
    grid-template-columns: 7rem minmax(0, 1fr);
  }

  .record-form__help {
    grid-column: 2;
    padding-top: 0;
    margin-top: calc(-1 * var(--space-2));
  }
}

.record-form__label {
  padding-top: var(--space-2);
  font-family: var(--font-mono);
  font-size: var(--size-small);
  color: var(--ink-muted);
}

.record-form__control {
  min-width: 0;
}

.record-form__input {
  width: 100%;
  font: inherit;
  font-size: var(--size-small);
  padding: var(--space-2) var(--space-3);
  color: var(--ink);
  background: var(--paper-raised);
  border: 1px solid var(--rule);
  border-radius: var(--radius);
}

.record-form__input--short {
  width: 6rem;
}

.record-form__input--choice {
  width: auto;
  min-width: 14rem;
}

.record-form__input--long {
  resize: vertical;
  line-height: 1.5;
}

.record-form__input--yaml {
  resize: vertical;
  font-family: var(--font-mono);
  line-height: 1.55;
  tab-size: 2;
}

.record-form__switch {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  font-size: var(--size-small);
}

.record-form__pace {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-5);
  margin: 0;
  padding: 0;
  border: 0;
}

.record-form__pace-choice {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  font-size: var(--size-small);
}

.record-form__fields summary {
  cursor: pointer;
  font-family: var(--font-mono);
  font-size: var(--size-small);
  padding: var(--space-2) 0;
}

.record-form__fields[open] summary {
  margin-bottom: var(--space-2);
}

.record-form__field-help {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: var(--space-1) var(--space-3);
  margin: var(--space-3) 0 0;
  font-size: var(--size-small);
}

.record-form__field-help dt {
  font-family: var(--font-mono);
}

.record-form__field-help dd {
  margin: 0;
  color: var(--ink-muted);
}

.record-form__help {
  margin: 0;
  padding-top: var(--space-2);
  font-size: var(--size-small);
  color: var(--ink-muted);
  line-height: 1.45;
}
</style>
