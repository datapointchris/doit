import { computed, reactive } from 'vue'
import type { StoredRecord } from '../api/records'
import { emptyForm, formOf, sameForm, type FormKind, type FormState } from './forms'

// Each record's edit, and each goal's: what it loaded and what its form holds.
// They live here rather than in the tab, so moving between records keeps an
// unsaved edit, and the shell can ask before a logout or a reload drops one.
export interface RecordEdit {
  kind: FormKind
  // Null for a record that a save would create.
  loaded: StoredRecord | null
  // The name a create names. A loaded record keeps its own.
  name: string
  form: FormState
}

export const edits = reactive<Record<string, RecordEdit | undefined>>({})

// A new record's edit is keyed by its kind alone.
export function editKey(kind: FormKind, name: string | null): string {
  return `${kind}/${name ?? ''}`
}

function unsaved(edit: RecordEdit | undefined): boolean {
  if (!edit) return false
  if (!edit.loaded) return edit.name.trim() !== '' || !sameForm(edit.form, emptyForm(edit.kind))
  return !sameForm(edit.form, formOf(edit.kind, edit.loaded.settings))
}

export function isUnsavedEdit(kind: FormKind, name: string | null): boolean {
  return unsaved(edits[editKey(kind, name)])
}

export const anyUnsavedRecord = computed(() => Object.values(edits).some(unsaved))

export function forgetEdits(): void {
  for (const key of Object.keys(edits)) delete edits[key]
}
