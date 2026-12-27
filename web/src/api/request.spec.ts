import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Refused, request } from './request'

// A 401 sends the browser to log in only where nothing unsaved rides on the
// request, because the navigation drops the body and the caller never settles.
describe('a request that meets a 401', () => {
  const assign = vi.fn()

  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(null, { status: 401 })),
    )
    vi.stubGlobal('location', { pathname: '/documents/review', search: '', hash: '', assign })
    sessionStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    assign.mockReset()
  })

  it('fails a write in place and stays on the page', async () => {
    const saving = request('/api/v1/documents/review', { method: 'PUT', body: { text: 'items: {}\n', version: '' } })
    await expect(saving).rejects.toThrow(Refused)
    await expect(saving).rejects.toThrow('this change was not saved')
    expect(assign).not.toHaveBeenCalled()
  })

  it('fails a read made beside an unsaved edit in place', async () => {
    await expect(request('/api/v1/documents/review/versions', { holdsUnsaved: true })).rejects.toThrow('Copy your edit')
    expect(assign).not.toHaveBeenCalled()
  })

  it('sends a read with nothing unsaved to log in, back to the page it was on', async () => {
    void request('/api/v1/documents/review')
    await vi.waitFor(() => expect(assign).toHaveBeenCalledWith('/api/auth/login?return_to=%2Fdocuments%2Freview'))
  })
})
