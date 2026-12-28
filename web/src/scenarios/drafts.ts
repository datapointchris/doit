import { computed, reactive } from 'vue'

// What a scenario's edit was loaded from: its text, and the version a save names.
export interface LoadedScenario {
  text: string
  version: string
  edited_by: string
  valid_from: string
}

// Each saved scenario's edit, and the new scenario's name and text. They live
// here rather than in the tab, so moving between tabs keeps an unsaved edit,
// and the shell can ask before a logout or a reload drops one.
export interface ScenarioDraft {
  loaded: LoadedScenario
  text: string
}

export const drafts = reactive<Record<string, ScenarioDraft | undefined>>({})

// `from` is the text the new scenario started from, the goals in force as one scenario.
export const newScenario = reactive({ name: '', text: '', from: '' })

export function isUnsaved(name: string | null): boolean {
  if (name === null) return newScenario.name.trim() !== '' || newScenario.text !== newScenario.from
  const draft = drafts[name]
  return draft !== undefined && draft.text !== draft.loaded.text
}

export const anyUnsavedScenario = computed(() => isUnsaved(null) || Object.keys(drafts).some(isUnsaved))

export function forgetNewScenario(): void {
  Object.assign(newScenario, { name: '', text: '', from: '' })
}

export function forgetScenarioDrafts(): void {
  for (const name of Object.keys(drafts)) delete drafts[name]
  forgetNewScenario()
}
