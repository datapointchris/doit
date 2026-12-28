import { anyUnsaved } from '../unsaved'
import { request } from './request'

// One change, as schemas/change-history.schema.json describes it.
export interface Change {
  at: string
  kind: 'goal' | 'pursuit' | 'tracked week' | 'scenario'
  name: string | null
  change: string
  by: string | null
}

// Every change to the goals, the pursuits, the tracked week and the scenarios, oldest first.
export async function readChangeHistory(): Promise<Change[]> {
  return (await request<{ changes: Change[] }>('/api/v1/history', { holdsUnsaved: anyUnsaved.value })).changes
}
