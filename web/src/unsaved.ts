import { computed } from 'vue'
import { anyUnsavedDocument, forgetDrafts } from './documents/drafts'
import { anyUnsavedRecord, forgetEdits } from './records/edits'

// Whether any tab holds input that nobody saved. Every read passes it on, and
// the shell asks before a logout or a reload drops it.
export const anyUnsaved = computed(() => anyUnsavedDocument.value || anyUnsavedRecord.value)

export function forgetUnsaved(): void {
  forgetDrafts()
  forgetEdits()
}
