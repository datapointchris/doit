import { anyUnsaved } from '../unsaved'
import { Refused, request } from './request'

// The three kinds of record the pursuits register holds, each named as its routes are.
export type RecordKind = 'pursuits' | 'piles' | 'cycles'

export const RECORD_KINDS: readonly RecordKind[] = ['pursuits', 'piles', 'cycles']

// One record's fields, which schemas/<kind>-records.schema.json describes.
export type Settings = Record<string, unknown>

// One record as its kind's read answers it.
export interface StoredRecord {
  name: string
  settings: Settings
  version: string
  edited_by: string | null
  valid_from: string
}

// A write's answer. A write of what is already held answers `changed: false`.
export interface WrittenRecord {
  record: StoredRecord
  changed: boolean
}

// One version of a record, as GET /api/v1/history/{table} answers it, oldest
// first. The history keeps `settings` as the JSON text the record held.
export interface RecordVersion {
  name: string
  settings: string
  edited_by: string | null
  valid_from: string
  valid_to: string | null
}

// The versioned table that keeps each kind's history.
const HISTORY_TABLE: Record<RecordKind, string> = { pursuits: 'pursuits', piles: 'piles', cycles: 'pursuit_cycles' }

const BASE = '/api/v1'

function read<T>(path: string): Promise<T> {
  return request<T>(path, { holdsUnsaved: anyUnsaved.value })
}

function recordPath(kind: RecordKind, name: string): string {
  return `${BASE}/${kind}/${encodeURIComponent(name)}`
}

export async function listRecords(kind: RecordKind): Promise<StoredRecord[]> {
  try {
    return (await read<{ records: StoredRecord[] }>(`${BASE}/${kind}`)).records
  } catch (error) {
    // The pursuits read answers 404 with no code while the register is empty.
    // The router's own 404 carries `unknown_route`, which stays a refusal.
    if (kind === 'pursuits' && error instanceof Refused && error.status === 404 && !error.code) return []
    throw error
  }
}

export function createRecord(kind: RecordKind, name: string, settings: Settings): Promise<WrittenRecord> {
  return request<WrittenRecord>(`${BASE}/${kind}`, { method: 'POST', body: { name, settings } })
}

export function setRecord(kind: RecordKind, name: string, settings: Settings, version: string): Promise<WrittenRecord> {
  return request<WrittenRecord>(recordPath(kind, name), { method: 'PUT', body: { settings, version } })
}

export function deleteRecord(kind: RecordKind, name: string, version: string): Promise<{ name: string; changed: boolean }> {
  return request(`${recordPath(kind, name)}?version=${encodeURIComponent(version)}`, { method: 'DELETE' })
}

export function recordVersions(kind: RecordKind, name: string): Promise<RecordVersion[]> {
  return read<RecordVersion[]>(`${BASE}/history/${HISTORY_TABLE[kind]}?key=${encodeURIComponent(name)}`)
}
