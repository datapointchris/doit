import { parse, stringify } from 'yaml'
import type { RecordKind, Settings } from '../api/records'

// What a form edits: a record of the pursuits register, or a goal.
export type FormKind = RecordKind | 'goals'

// One control of a record's form. A `fields` block holds every field that no
// other control names, typed as one YAML mapping, so a save keeps a field the
// form has no control for. A `choice` offers the values its schema names.
export type Control =
  | { kind: 'text' | 'longtext' | 'number' | 'date' | 'switch' | 'choice'; key: string; label: string }
  | { kind: 'pace'; label: string }
  | { kind: 'yaml'; key: string; label: string }
  | { kind: 'fields'; label: string; alwaysShown: boolean }

// A pursuit's pace: minutes a week, one occurrence every so many days, or
// neither, which tracks it without asking.
export type PaceMode = 'weekly_minutes' | 'cadence' | 'none'

// What the form holds, as typed. Every value stays text until a save builds the settings from it.
export interface FormState {
  text: Record<string, string>
  switches: Record<string, boolean>
  pace: PaceMode
  // Each `yaml` control's text by its key, and the `fields` block's under FIELDS_BLOCK.
  yaml: Record<string, string>
}

export const FIELDS_BLOCK = '*'

const CADENCE_DAYS = /^(\d+)d$/

export const CONTROLS: Record<FormKind, readonly Control[]> = {
  pursuits: [
    { kind: 'text', key: 'description', label: 'description' },
    { kind: 'pace', label: 'pace' },
    { kind: 'number', key: 'delay_cost', label: 'delay cost' },
    { kind: 'date', key: 'until', label: 'until' },
    { kind: 'switch', key: 'paused', label: 'paused' },
    { kind: 'longtext', key: 'reason', label: 'reason' },
    { kind: 'longtext', key: 'notes', label: 'notes' },
    { kind: 'fields', label: 'reads', alwaysShown: true },
  ],
  piles: [
    { kind: 'text', key: 'description', label: 'description' },
    { kind: 'text', key: 'adapter', label: 'adapter' },
    { kind: 'number', key: 'limit', label: 'limit' },
    { kind: 'number', key: 'delay_cost', label: 'delay cost' },
    { kind: 'text', key: 'command', label: 'command' },
    { kind: 'longtext', key: 'notes', label: 'notes' },
    { kind: 'fields', label: 'other fields', alwaysShown: false },
  ],
  cycles: [
    { kind: 'date', key: 'until', label: 'until' },
    { kind: 'yaml', key: 'cadence', label: 'cadence' },
    { kind: 'longtext', key: 'notes', label: 'notes' },
    { kind: 'fields', label: 'other fields', alwaysShown: false },
  ],
  goals: [
    { kind: 'text', key: 'statement', label: 'statement' },
    { kind: 'choice', key: 'measure', label: 'measure' },
    { kind: 'text', key: 'measure_of', label: 'measure of' },
    { kind: 'text', key: 'pursuit', label: 'pursuit' },
    { kind: 'text', key: 'period', label: 'period' },
    { kind: 'number', key: 'amount', label: 'amount' },
    { kind: 'number', key: 'target', label: 'target' },
    { kind: 'date', key: 'starts_on', label: 'starts on' },
    { kind: 'date', key: 'ends_on', label: 'ends on' },
    { kind: 'number', key: 'floor', label: 'floor' },
    { kind: 'number', key: 'minutes_per_unit', label: 'minutes a unit' },
    { kind: 'choice', key: 'rate_basis', label: 'rate basis' },
    { kind: 'fields', label: 'other fields', alwaysShown: false },
  ],
}

// The settings the service fills itself, which a form neither shows nor sends.
// A goal's unit follows from its measure, so a stale one would refuse the save.
const SERVICE_FILLED: Record<FormKind, readonly string[]> = { pursuits: [], piles: [], cycles: [], goals: ['unit'] }

// The settings a form edits: every one but those the service fills itself.
export function editedSettings(kind: FormKind, settings: Settings): Settings {
  return Object.fromEntries(Object.entries(settings).filter(([key]) => !SERVICE_FILLED[kind].includes(key)))
}

// The settings fields a control holds, which the `fields` block leaves out.
export function controlledKeys(kind: FormKind): Set<string> {
  const keys = new Set<string>(SERVICE_FILLED[kind])
  for (const control of CONTROLS[kind]) {
    if (control.kind === 'pace') {
      keys.add('cadence')
      keys.add('weekly_minutes')
    } else if (control.kind !== 'fields') keys.add(control.key)
  }
  return keys
}

export function yamlOf(value: unknown): string {
  return stringify(value, { lineWidth: 0 })
}

function textOf(value: unknown): string {
  if (value === undefined || value === null) return ''
  return typeof value === 'string' ? value : String(value)
}

export function formOf(kind: FormKind, settings: Settings): FormState {
  const form: FormState = { text: {}, switches: {}, pace: 'none', yaml: {} }
  for (const control of CONTROLS[kind]) {
    if (control.kind === 'switch') form.switches[control.key] = settings[control.key] === true
    else if (control.kind === 'yaml') form.yaml[control.key] = settings[control.key] === undefined ? '' : yamlOf(settings[control.key])
    else if (control.kind === 'pace') {
      const cadence = textOf(settings.cadence)
      form.text.cadence = CADENCE_DAYS.exec(cadence)?.[1] ?? cadence
      form.text.weekly_minutes = textOf(settings.weekly_minutes)
      if (settings.weekly_minutes !== undefined) form.pace = 'weekly_minutes'
      else if (settings.cadence !== undefined) form.pace = 'cadence'
    } else if (control.kind === 'fields') {
      const held = controlledKeys(kind)
      const rest = Object.fromEntries(Object.entries(settings).filter(([key]) => !held.has(key)))
      form.yaml[FIELDS_BLOCK] = Object.keys(rest).length ? yamlOf(rest) : ''
    } else form.text[control.key] = textOf(settings[control.key])
  }
  return form
}

export function emptyForm(kind: FormKind): FormState {
  return formOf(kind, {})
}

// Whether two forms hold the same input, so an edit that matches what it loaded is not unsaved.
export function sameForm(a: FormState, b: FormState): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

// A number as typed: the number where it reads as one, or the text as typed, which the service then refuses in its own words.
function numberOf(typed: string): number | string {
  const value = Number(typed)
  return typed.trim() !== '' && Number.isFinite(value) ? value : typed
}

// The fields of `settings` in the order `order` holds them, then the rest as
// built, so a line diff against `order` shows only the fields that changed.
export function inKeyOrderOf(settings: Settings, order: Settings): Settings {
  const first = Object.keys(order).filter((key) => key in settings)
  const rest = Object.keys(settings).filter((key) => !(key in order))
  return Object.fromEntries([...first, ...rest].map((key) => [key, settings[key]]))
}

export type Built = { settings: Settings } | { refusal: string }

function parsedYaml(label: string, text: string): { value: unknown } | { refusal: string } {
  try {
    return { value: parse(text) }
  } catch (error) {
    return { refusal: `${label} is not YAML: ${error instanceof Error ? error.message : String(error)}` }
  }
}

// The settings a save sends, built from what the form holds. The page refuses
// a block that is not YAML, a fields block that is not a mapping, and a fields
// block naming a field that a control holds. The service checks every value.
export function settingsOf(kind: FormKind, form: FormState): Built {
  const settings: Settings = {}
  for (const control of CONTROLS[kind]) {
    if (control.kind === 'switch') {
      if (form.switches[control.key]) settings[control.key] = true
    } else if (control.kind === 'pace') {
      if (form.pace === 'cadence') settings.cadence = `${(form.text.cadence ?? '').trim()}d`
      if (form.pace === 'weekly_minutes') settings.weekly_minutes = numberOf(form.text.weekly_minutes ?? '')
    } else if (control.kind === 'yaml') {
      const typed = form.yaml[control.key] ?? ''
      if (!typed.trim()) continue
      const parsed = parsedYaml(control.label, typed)
      if ('refusal' in parsed) return parsed
      if (parsed.value !== null && parsed.value !== undefined) settings[control.key] = parsed.value
    } else if (control.kind === 'fields') {
      const typed = form.yaml[FIELDS_BLOCK] ?? ''
      if (!typed.trim()) continue
      const parsed = parsedYaml(control.label, typed)
      if ('refusal' in parsed) return parsed
      if (parsed.value === null || parsed.value === undefined) continue
      if (typeof parsed.value !== 'object' || Array.isArray(parsed.value)) {
        return { refusal: `${control.label} holds fields by name, so it is a mapping, such as resolve: {app: life, path: /tasks}.` }
      }
      const held = controlledKeys(kind)
      for (const [key, value] of Object.entries(parsed.value)) {
        if (held.has(key)) return { refusal: `${key} has a field of its own in the form, so ${control.label} leaves it out.` }
        settings[key] = value
      }
    } else {
      const typed = form.text[control.key] ?? ''
      if (!typed.trim()) continue
      settings[control.key] = control.kind === 'number' ? numberOf(typed) : typed
    }
  }
  return { settings }
}
