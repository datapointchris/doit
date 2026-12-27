import { computed, reactive } from 'vue'
import type { DocumentName, LoadedDocument } from '../api/documents'

// Each document's edit: the version it loaded and the text in the editor.
// They live here rather than in the tab, so moving between documents keeps an
// unsaved edit, and the shell can ask before a logout or a reload drops one.
export interface Draft {
  loaded: LoadedDocument
  text: string
}

export const drafts = reactive<Partial<Record<DocumentName, Draft>>>({})

export function isUnsaved(name: DocumentName): boolean {
  const draft = drafts[name]
  return draft !== undefined && draft.text !== draft.loaded.text
}

export const anyUnsaved = computed(() => (Object.keys(drafts) as DocumentName[]).some(isUnsaved))

export function forgetDrafts(): void {
  for (const name of Object.keys(drafts) as DocumentName[]) delete drafts[name]
}
