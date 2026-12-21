import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAccessRequestStore } from './store'
import type { AccessRequest } from './types'

vi.mock('./api', () => ({
  fetchDocumentAccessStatus: vi.fn(),
  createAccessRequest: vi.fn(),
  fetchMyAccessRequests: vi.fn(),
  fetchAccessRequestInbox: vi.fn(),
  approveAccessRequest: vi.fn(),
  denyAccessRequest: vi.fn(),
}))

import * as api from './api'

function makeRequest(overrides: Partial<AccessRequest> = {}): AccessRequest {
  return {
    id: 'req-1',
    documentId: 'doc-1',
    documentFilename: 'secret-plan.pdf',
    requesterUserId: 'usr_bob',
    requesterEmail: 'bob@alpha.example',
    requesterDisplayName: 'Bob Viewer',
    message: 'please',
    status: 'pending',
    grantedRole: null,
    grantedExpiresAt: null,
    decidedAt: null,
    createdAt: '2026-12-21T10:00:00Z',
    ...overrides,
  }
}

describe('access request store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('refreshes inbox and own requests and exposes the pending count', async () => {
    vi.mocked(api.fetchAccessRequestInbox).mockResolvedValue([
      makeRequest(),
      makeRequest({ id: 'req-2' }),
    ])
    vi.mocked(api.fetchMyAccessRequests).mockResolvedValue([makeRequest({ id: 'mine-1' })])
    const store = useAccessRequestStore()
    await store.refresh()
    expect(store.pendingCount).toBe(2)
    expect(store.mine.map((r) => r.id)).toEqual(['mine-1'])
  })

  it('degrades to empty lists when the endpoints fail', async () => {
    vi.mocked(api.fetchAccessRequestInbox).mockRejectedValue(new Error('500'))
    vi.mocked(api.fetchMyAccessRequests).mockRejectedValue(new Error('500'))
    const store = useAccessRequestStore()
    await store.refresh()
    expect(store.inbox).toEqual([])
    expect(store.mine).toEqual([])
  })

  it('approve sends the chosen role and removes the request from the inbox', async () => {
    vi.mocked(api.approveAccessRequest).mockResolvedValue(
      makeRequest({ status: 'approved', grantedRole: 'editor' }),
    )
    const store = useAccessRequestStore()
    store.inbox = [makeRequest(), makeRequest({ id: 'req-2' })]
    const updated = await store.approve('req-1', 'editor')
    expect(api.approveAccessRequest).toHaveBeenCalledWith('req-1', 'editor', undefined)
    expect(updated?.status).toBe('approved')
    expect(store.inbox.map((r) => r.id)).toEqual(['req-2'])
  })

  it('approve passes an expiry through to the API', async () => {
    vi.mocked(api.approveAccessRequest).mockResolvedValue(
      makeRequest({ status: 'approved', grantedExpiresAt: '2027-01-31T22:59:59.999Z' }),
    )
    const store = useAccessRequestStore()
    store.inbox = [makeRequest()]
    await store.approve('req-1', 'viewer', '2027-01-31T22:59:59.999Z')
    expect(api.approveAccessRequest).toHaveBeenCalledWith(
      'req-1',
      'viewer',
      '2027-01-31T22:59:59.999Z',
    )
  })

  it('deny removes the request; a failed decision keeps it and records the error', async () => {
    vi.mocked(api.denyAccessRequest).mockResolvedValueOnce(makeRequest({ status: 'denied' }))
    vi.mocked(api.approveAccessRequest).mockRejectedValueOnce(new Error('404: not found'))
    const store = useAccessRequestStore()
    store.inbox = [makeRequest(), makeRequest({ id: 'req-2' })]
    await store.deny('req-1')
    expect(store.inbox.map((r) => r.id)).toEqual(['req-2'])
    expect(await store.approve('req-2', 'viewer')).toBeNull()
    expect(store.inbox.map((r) => r.id)).toEqual(['req-2'])
    expect(store.error).toContain('404')
    expect(store.deciding).toEqual({})
  })
})
