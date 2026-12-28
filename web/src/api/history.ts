import { anyUnsaved } from '../unsaved'
import { request } from './request'

// One change, as schemas/change-history.schema.json describes it. Its kind is
// an open set, so a kind this page does not know still draws as its words.
export interface Change {
  at: string
  kind: string
  name: string | null
  change: string
  by: string | null
}

// The page that shows a named change, by the change's kind. A kind with no page here names its record as text.
export const PAGE_OF_KIND: Partial<Record<string, (name: string) => string>> = {
  goal: (name) => `/goals/${encodeURIComponent(name)}`,
  pursuit: (name) => `/pursuits/${encodeURIComponent(name)}`,
  scenario: (name) => `/scenarios/${encodeURIComponent(name)}`,
}

// Every change the service names, oldest first.
export async function readChangeHistory(): Promise<Change[]> {
  return (await request<{ changes: Change[] }>('/api/v1/history', { holdsUnsaved: anyUnsaved.value })).changes
}
