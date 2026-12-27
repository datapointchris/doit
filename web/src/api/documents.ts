import { Refused, request } from './request'

// The documents a person edits, in the order the tab shows them.
export const DOCUMENT_NAMES = ['review', 'sources', 'pursuits'] as const
export type DocumentName = (typeof DOCUMENT_NAMES)[number]

export function isDocumentName(name: string): name is DocumentName {
  return (DOCUMENT_NAMES as readonly string[]).includes(name)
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

// The document as it stands, or its annotated template where nothing is saved yet.
export async function loadDocument(name: DocumentName, holdsUnsaved = false): Promise<LoadedDocument> {
  try {
    return await request<LoadedDocument>(`${BASE}/${name}`, { holdsUnsaved })
  } catch (error) {
    if (!(error instanceof Refused) || error.status !== 404) throw error
  }
  return request<LoadedDocument>(`${BASE}/${name}/template`, { holdsUnsaved })
}

export function saveDocument(name: DocumentName, text: string, version: string): Promise<SavedDocument> {
  return request<SavedDocument>(`${BASE}/${name}`, { method: 'PUT', body: { text, version } })
}

export function documentVersions(name: DocumentName, holdsUnsaved = false): Promise<DocumentVersion[]> {
  return request<DocumentVersion[]>(`${BASE}/${name}/versions`, { holdsUnsaved })
}
