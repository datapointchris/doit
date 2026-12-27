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

// One version of a record, as GET /api/v1/{kind}/{name}/versions answers it, oldest first.
export interface RecordVersion {
  name: string
  settings: Settings
  edited_by: string | null
  valid_from: string
  valid_to: string | null
}

const BASE = '/api/v1'

function read<T>(path: string): Promise<T> {
  return request<T>(path, { holdsUnsaved: anyUnsaved.value })
}

function recordPath(kind: RecordKind, name: string): string {
  return `${BASE}/${kind}/${encodeURIComponent(name)}`
}

// Where a goal covers a pursuit: the goal, and what a whole period of it asks of the pursuit.
export interface Covered {
  goal: string
  asks: string
}

// A kind's records, and for the pursuits each one a goal covers, by name.
export interface RecordList {
  records: StoredRecord[]
  covered: Record<string, Covered>
}

export async function listRecords(kind: RecordKind): Promise<RecordList> {
  try {
    const read = await request<{ records: StoredRecord[]; state?: { covered?: Record<string, Covered> } }>(`${BASE}/${kind}`, {
      holdsUnsaved: anyUnsaved.value,
    })
    return { records: read.records, covered: read.state?.covered ?? {} }
  } catch (error) {
    // The pursuits read answers 404 with no code while the register is empty.
    // The router's own 404 carries `unknown_route`, which stays a refusal.
    if (kind === 'pursuits' && error instanceof Refused && error.status === 404 && !error.code) return { records: [], covered: {} }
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
  return read<RecordVersion[]>(`${recordPath(kind, name)}/versions`)
}
