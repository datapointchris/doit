import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { drafts, forgetDrafts } from '../documents/drafts'
import { loadDocument } from './documents'

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(null, { status: 401 })),
  )
  vi.stubGlobal('location', { pathname: '/documents/sources', search: '', hash: '', assign: vi.fn() })
  sessionStorage.clear()
})

afterEach(() => {
  vi.unstubAllGlobals()
  forgetDrafts()
})

// The session ends while review holds an unsaved edit, and the person opens sources.
it('fails a read of one document in place while another holds an unsaved edit', async () => {
  drafts.review = { loaded: { text: 'items: {}\n', version: 'v1' }, text: 'items:\n  stretch: {}\n' }
  await expect(loadDocument('sources')).rejects.toMatchObject({ name: 'Refused', status: 401 })
  expect(location.assign).not.toHaveBeenCalled()
})
