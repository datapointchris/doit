import { computed } from 'vue'
import { anyUnsavedDocument, forgetDrafts } from './documents/drafts'
import { anyUnsavedRecord, forgetEdits } from './records/edits'
import { anyUnsavedScenario, forgetScenarioDrafts } from './scenarios/drafts'
import { anyUnsavedTrackedWeek, forgetTrackedWeekEdit } from './week/tracked-week-edit'

// Whether any tab holds input that nobody saved. Every read passes it on, and
// the shell asks before a logout or a reload drops it. A goal's edit is held
// with the records', so `anyUnsavedRecord` covers it.
export const anyUnsaved = computed(
  () => anyUnsavedDocument.value || anyUnsavedRecord.value || anyUnsavedTrackedWeek.value || anyUnsavedScenario.value,
)

export function forgetUnsaved(): void {
  forgetDrafts()
  forgetEdits()
  forgetTrackedWeekEdit()
  forgetScenarioDrafts()
}
