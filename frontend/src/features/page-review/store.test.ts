import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('./api', () => ({
  fetchPageReviews: vi.fn(),
  verifyPage: vi.fn(),
  unverifyPage: vi.fn(),
}))

import * as api from './api'
import { usePageReviewStore } from './store'

function state(analysisId: string, marks: Record<number, boolean> = {}, pageCount = 3) {
  const pages = Object.entries(marks).map(([page, modifiedSince]) => ({
    pageNumber: Number(page),
    verifiedAt: '2026-01-02T00:00:00Z',
    modifiedSince,
  }))
  return {
    analysisId,
    pageCount,
    verifiedCount: pages.filter((page) => !page.modifiedSince).length,
    pages,
  }
}

describe('usePageReviewStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  it('has nothing to show before an analysis is loaded', () => {
    const store = usePageReviewStore()

    expect(store.available).toBe(false)
    expect(store.complete).toBe(false)
    expect(store.verifiedCount).toBe(0)
  })

  it('reads the marks of an analysis: verified, or modified since', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue(state('a1', { 1: false, 3: true }))
    const store = usePageReviewStore()

    await store.load('a1')

    expect(store.available).toBe(true)
    expect(store.pageCount).toBe(3)
    expect(Object.fromEntries(store.statuses)).toEqual({ 1: 'verified', 3: 'modified' })
    // A page modified since does not count: it asks for another look.
    expect(store.verifiedCount).toBe(1)
    expect(store.complete).toBe(false)
  })

  it('is complete once every page is verified', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue(state('a1', { 1: false, 2: false }, 2))
    const store = usePageReviewStore()

    await store.load('a1')

    expect(store.complete).toBe(true)
  })

  it('is not available for an analysis without pages', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue(state('a1', {}, 0))
    const store = usePageReviewStore()

    await store.load('a1')

    expect(store.available).toBe(false)
    expect(store.complete).toBe(false)
  })

  it('verifies a page with no mark, and one modified since; unverifies a verified one', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue(state('a1', { 2: true, 3: false }))
    const store = usePageReviewStore()
    await store.load('a1')

    vi.mocked(api.verifyPage).mockResolvedValue(state('a1', { 1: false, 2: true, 3: false }))
    await store.toggle(1)
    expect(api.verifyPage).toHaveBeenLastCalledWith('a1', 1)

    vi.mocked(api.verifyPage).mockResolvedValue(state('a1', { 1: false, 2: false, 3: false }))
    await store.toggle(2)
    expect(api.verifyPage).toHaveBeenLastCalledWith('a1', 2)
    expect(store.complete).toBe(true)

    vi.mocked(api.unverifyPage).mockResolvedValue(state('a1', { 1: false, 2: false }))
    await store.toggle(3)
    expect(api.unverifyPage).toHaveBeenCalledWith('a1', 3)
    expect(store.statuses.has(3)).toBe(false)
  })

  it('marks a page busy while its mark is written, and ignores a second click', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue(state('a1'))
    const store = usePageReviewStore()
    await store.load('a1')
    let release: (value: ReturnType<typeof state>) => void = () => {}
    vi.mocked(api.verifyPage).mockReturnValue(
      new Promise((resolve) => {
        release = resolve
      }),
    )

    const first = store.toggle(1)
    await store.toggle(1)

    expect(store.busy.has(1)).toBe(true)
    expect(api.verifyPage).toHaveBeenCalledTimes(1)
    release(state('a1', { 1: false }))
    await first
    expect(store.busy.has(1)).toBe(false)
    expect(store.statuses.get(1)).toBe('verified')
  })

  it('keeps the marks it had when a write fails, and says so', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue(state('a1', { 1: false }))
    const store = usePageReviewStore()
    await store.load('a1')
    vi.mocked(api.unverifyPage).mockRejectedValue(new Error('offline'))

    await store.toggle(1)

    expect(store.failed).toBe(true)
    expect(store.statuses.get(1)).toBe('verified')
    expect(store.busy.size).toBe(0)
  })

  it('drops the marks of the analysis it leaves, and an answer that comes late', async () => {
    let release: (value: ReturnType<typeof state>) => void = () => {}
    vi.mocked(api.fetchPageReviews)
      .mockReturnValueOnce(
        new Promise((resolve) => {
          release = resolve
        }),
      )
      .mockResolvedValueOnce(state('a2', { 2: false }))
    const store = usePageReviewStore()

    const stale = store.load('a1')
    await store.load('a2')
    release(state('a1', { 1: false }))
    await stale

    expect(store.analysisId).toBe('a2')
    expect(Object.fromEntries(store.statuses)).toEqual({ 2: 'verified' })
  })

  it('has nothing to show when the marks cannot be read', async () => {
    vi.mocked(api.fetchPageReviews).mockRejectedValue(new Error('offline'))
    const store = usePageReviewStore()

    await store.load('a1')

    expect(store.failed).toBe(true)
    expect(store.available).toBe(false)
  })

  it('does nothing when asked to mark a page with no analysis loaded', async () => {
    const store = usePageReviewStore()

    await store.toggle(1)

    expect(api.verifyPage).not.toHaveBeenCalled()
  })

  it('stores optional verifier attribution per page and clears it on reset', async () => {
    vi.mocked(api.fetchPageReviews).mockResolvedValue({
      analysisId: 'a1',
      pageCount: 2,
      verifiedCount: 1,
      pages: [
        {
          pageNumber: 1,
          verifiedAt: '2026-01-02T00:00:00Z',
          modifiedSince: false,
          verifiedByUserId: 'usr_alice',
          verifiedByName: 'Alice Admin',
        },
        {
          pageNumber: 2,
          verifiedAt: '2026-01-02T00:00:00Z',
          modifiedSince: true,
        },
      ],
    })
    const store = usePageReviewStore()

    await store.load('a1')

    expect(store.verifiedBy.get(1)).toEqual({
      verifiedByUserId: 'usr_alice',
      verifiedByName: 'Alice Admin',
    })
    expect(store.verifiedBy.get(2)).toEqual({
      verifiedByUserId: null,
      verifiedByName: null,
    })

    store.reset()
    expect(store.verifiedBy.size).toBe(0)
  })
})
