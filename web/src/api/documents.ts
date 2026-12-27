import { anyUnsaved } from '../documents/drafts'
import { Refused, request } from './request'

// A document's name, as GET /api/v1/documents lists it. The service owns the set.
export type DocumentName = string

// One document a person can edit, as GET /api/v1/documents lists it. Both
// fields are null where nobody has saved the document yet.
export interface DocumentSummary {
  name: DocumentName
  edited_by: string | null
  valid_from: string | null
}

// A document as an edit loads it: its text and the version a save names.
// `edited_by` and `valid_from` are absent for a template, which nobody saved.
export interface LoadedDocument {
  text: string
  version: string
  edited_by?: string
  valid_from?: string
}

// One stored version, as GET /api/v1/documents/{name}/versions answers, oldest first.
export interface DocumentVersion {
  text: string
  edited_by: string
  valid_from: string
  valid_to: string | null
}

export interface SavedDocument {
  document: string
  changed: boolean
  version: string
}

const BASE = '/api/v1/documents'

// The tab's own order. A name the service lists and this omits follows these, in the service's order.
const SHOWN_FIRST: readonly DocumentName[] = ['review', 'sources', 'pursuits']

function shownOrder(name: DocumentName): number {
  const at = SHOWN_FIRST.indexOf(name)
  return at === -1 ? SHOWN_FIRST.length : at
}

// Every read asks whether the page holds an unsaved edit of any document,
// because a 401 on any read would otherwise send the browser away from it.
function read<T>(path: string): Promise<T> {
  return request<T>(path, { holdsUnsaved: anyUnsaved.value })
}

export async function listDocuments(): Promise<DocumentSummary[]> {
  const listed = await read<DocumentSummary[]>(BASE)
  return listed
    .map((summary, at) => ({ summary, at }))
    .sort((a, b) => shownOrder(a.summary.name) - shownOrder(b.summary.name) || a.at - b.at)
    .map(({ summary }) => summary)
}

// The document as it stands, or its annotated template where nothing is saved yet.
export async function loadDocument(name: DocumentName): Promise<LoadedDocument> {
  try {
    return await read<LoadedDocument>(`${BASE}/${name}`)
  } catch (error) {
    if (!(error instanceof Refused) || error.status !== 404) throw error
  }
  return read<LoadedDocument>(`${BASE}/${name}/template`)
}

export function saveDocument(name: DocumentName, text: string, version: string): Promise<SavedDocument> {
  return request<SavedDocument>(`${BASE}/${name}`, { method: 'PUT', body: { text, version } })
}

export function documentVersions(name: DocumentName): Promise<DocumentVersion[]> {
  return read<DocumentVersion[]>(`${BASE}/${name}/versions`)
}
