import { computed, ref } from 'vue'
import type { TrackedWeek, TrackedWeekValues } from '../api/week'

// The tracked week's form, as typed. Each value stays text until a save builds the week from it.
export interface TrackedWeekForm {
  hours: string
  budget_minutes: string
  taken: { name: string; hours: string }[]
  habits_inside: { habit: string; pursuit: string }[]
}

// The tracked week's edit: what it loaded and what its form holds. It lives
// here rather than in the tab, so leaving the week tab keeps an unsaved edit.
export interface TrackedWeekEdit {
  loaded: TrackedWeek
  form: TrackedWeekForm
}

export const trackedWeekEdit = ref<TrackedWeekEdit | null>(null)

function textOf(value: number | null): string {
  return value === null ? '' : String(value)
}

export function formOfWeek(week: TrackedWeek): TrackedWeekForm {
  return {
    hours: textOf(week.hours),
    budget_minutes: textOf(week.budget_minutes),
    taken: Object.entries(week.taken).map(([name, hours]) => ({ name, hours: String(hours) })),
    habits_inside: Object.entries(week.habits_inside).map(([habit, pursuit]) => ({ habit, pursuit })),
  }
}

export function sameWeekForm(a: TrackedWeekForm, b: TrackedWeekForm): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

export const anyUnsavedTrackedWeek = computed(() => {
  const edit = trackedWeekEdit.value
  return edit !== null && !sameWeekForm(edit.form, formOfWeek(edit.loaded))
})

export function forgetTrackedWeekEdit(): void {
  trackedWeekEdit.value = null
}

export type BuiltWeek = { values: TrackedWeekValues } | { refusal: string }

function numberOrNull(label: string, typed: string): { value: number | null } | { refusal: string } {
  if (!typed.trim()) return { value: null }
  const value = Number(typed)
  return Number.isFinite(value) ? { value } : { refusal: `${label} is a number, and ${typed} reads as none.` }
}

// The week a save sends, built from the form. A row with no name and no figure
// is left out. The page refuses text that reads as no number, and the service
// checks every value.
export function valuesOf(form: TrackedWeekForm): BuiltWeek {
  const hours = numberOrNull('hours', form.hours)
  if ('refusal' in hours) return hours
  const budget = numberOrNull('budget_minutes', form.budget_minutes)
  if ('refusal' in budget) return budget
  const taken: Record<string, number> = {}
  for (const row of form.taken) {
    if (!row.name.trim() && !row.hours.trim()) continue
    const rowHours = numberOrNull(`taken ${row.name}`, row.hours)
    if ('refusal' in rowHours) return rowHours
    if (!row.name.trim() || rowHours.value === null) return { refusal: 'Each taken row names what takes the hours and how many a week.' }
    taken[row.name.trim()] = rowHours.value
  }
  const inside: Record<string, string> = {}
  for (const row of form.habits_inside) {
    if (!row.habit.trim() && !row.pursuit.trim()) continue
    if (!row.habit.trim() || !row.pursuit.trim())
      return { refusal: 'Each habit inside a pursuit names the habit by its id and the pursuit.' }
    inside[row.habit.trim()] = row.pursuit.trim()
  }
  return { values: { hours: hours.value, taken, habits_inside: inside, budget_minutes: budget.value } }
}
