import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('./api', () => ({
  fetchAnalysisOverview: vi.fn(),
  selectCurrentAnalysis: vi.fn(),
  fetchTags: vi.fn(),
  tagDocuments: vi.fn(),
  untagDocuments: vi.fn(),
}))
vi.mock('@/features/analysis', () => ({
  deleteAnalysis: vi.fn(),
  fetchDocumentAnalysisSummaries: vi.fn(),
}))

import { deleteAnalysis, fetchDocumentAnalysisSummaries } from '@/features/analysis'
import type { AnalysisStatus, AnalysisSummary, DocumentAnalysisOverview } from '@/shared/types'
import * as api from './api'
import { FOLLOW_INTERVAL, isRunning, useLibraryStore } from './store'

function summary(id: string, status: AnalysisStatus = 'COMPLETED'): AnalysisSummary {
  return {
    id,
    documentId: 'd1',
    documentFilename: 'a.pdf',
    status,
    errorMessage: null,
    progressCurrent: null,
    progressTotal: null,
    startedAt: null,
    completedAt: null,
    createdAt: '2026-12-01T10:00:00Z',
  }
}

function entry(
  documentId: string,
  latest: AnalysisSummary | null,
  currentAnalysisId: string | null = latest?.id ?? null,
): DocumentAnalysisOverview {
  return {
    documentId,
    currentAnalysisId,
    analysisCount: latest ? 1 : 0,
    latestAnalysis: latest,
    verifiedPageCount: 0,
  }
}

describe('useLibraryStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.useFakeTimers()
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => {
    useLibraryStore().stopFollowing()
    vi.useRealTimers()
  })

  it('tells a queued or running analysis from one that ended', () => {
    expect(isRunning(summary('a', 'PENDING'))).toBe(true)
    expect(isRunning(summary('a', 'RUNNING'))).toBe(true)
    expect(isRunning(summary('a', 'COMPLETED'))).toBe(false)
    expect(isRunning(summary('a', 'FAILED'))).toBe(false)
    expect(isRunning(null)).toBe(false)
  })

  it('reads the overview, one entry per document', async () => {
    vi.mocked(api.fetchAnalysisOverview).mockResolvedValue([
      entry('d1', summary('a1')),
      entry('d2', null),
    ])
    const store = useLibraryStore()

    await store.load()

    expect(store.overview.get('d1')?.currentAnalysisId).toBe('a1')
    expect(store.overview.get('d2')?.latestAnalysis).toBeNull()
    expect(store.failed).toBe(false)
  })

  it('keeps the overview it had when a read fails, and says so', async () => {
    vi.mocked(api.fetchAnalysisOverview).mockResolvedValueOnce([entry('d1', summary('a1'))])
    const store = useLibraryStore()
    await store.load()
    vi.mocked(api.fetchAnalysisOverview).mockRejectedValue(new Error('offline'))

    await store.load()

    expect(store.failed).toBe(true)
    expect(store.overview.has('d1')).toBe(true)
  })

  it('does not poll while no analysis runs', async () => {
    vi.mocked(api.fetchAnalysisOverview).mockResolvedValue([entry('d1', summary('a1'))])
    const store = useLibraryStore()
    await store.load()

    store.follow()
    await vi.advanceTimersByTimeAsync(FOLLOW_INTERVAL * 3)

    expect(api.fetchAnalysisOverview).toHaveBeenCalledTimes(1)
  })

  it('follows a running analysis to its end, then stops', async () => {
    vi.mocked(api.fetchAnalysisOverview)
      .mockResolvedValueOnce([entry('d1', summary('a1', 'RUNNING'), null)])
      .mockResolvedValueOnce([entry('d1', summary('a1', 'RUNNING'), null)])
      .mockResolvedValue([entry('d1', summary('a1', 'COMPLETED'))])
    const store = useLibraryStore()
    await store.load()

    store.follow()
    store.follow() // a second call starts no second timer
    await vi.advanceTimersByTimeAsync(FOLLOW_INTERVAL)
    expect(store.overview.get('d1')?.latestAnalysis?.status).toBe('RUNNING')
    await vi.advanceTimersByTimeAsync(FOLLOW_INTERVAL)
    expect(store.overview.get('d1')?.latestAnalysis?.status).toBe('COMPLETED')
    expect(store.overview.get('d1')?.currentAnalysisId).toBe('a1')

    await vi.advanceTimersByTimeAsync(FOLLOW_INTERVAL * 3)
    expect(api.fetchAnalysisOverview).toHaveBeenCalledTimes(3)
  })

  it('reads again the unfolded versions of a document whose run ended', async () => {
    vi.mocked(api.fetchAnalysisOverview)
      .mockResolvedValueOnce([entry('d1', summary('a1', 'RUNNING'), null)])
      .mockResolvedValue([entry('d1', summary('a1', 'COMPLETED'))])
    vi.mocked(fetchDocumentAnalysisSummaries)
      .mockResolvedValueOnce([summary('a1', 'RUNNING')])
      .mockResolvedValue([summary('a1', 'COMPLETED')])
    const store = useLibraryStore()
    await store.load()
    await store.loadVersions('d1')

    store.follow()
    await vi.advanceTimersByTimeAsync(FOLLOW_INTERVAL)

    expect(fetchDocumentAnalysisSummaries).toHaveBeenCalledTimes(2)
    expect(store.versions.get('d1')?.[0].status).toBe('COMPLETED')
  })

  it('reads the versions of a document on demand, and forgets them', async () => {
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([summary('a2'), summary('a1')])
    const store = useLibraryStore()

    await store.loadVersions('d1')
    expect(store.versions.get('d1')?.map((analysis) => analysis.id)).toEqual(['a2', 'a1'])

    store.forgetVersions('d1')
    expect(store.versions.has('d1')).toBe(false)
  })

  it('says which document could not show its versions, until they load', async () => {
    vi.mocked(fetchDocumentAnalysisSummaries).mockRejectedValueOnce(new Error('offline'))
    const store = useLibraryStore()

    await store.loadVersions('d1')
    expect(store.versionsFailed.has('d1')).toBe(true)

    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([summary('a1')])
    await store.loadVersions('d1')
    expect(store.versionsFailed.has('d1')).toBe(false)
  })

  it('makes an analysis current, then reads the overview again', async () => {
    vi.mocked(api.selectCurrentAnalysis).mockResolvedValue({
      documentId: 'd1',
      currentAnalysisId: 'a1',
    })
    vi.mocked(api.fetchAnalysisOverview).mockResolvedValue([entry('d1', summary('a2'), 'a1')])
    const store = useLibraryStore()

    await store.makeCurrent('d1', 'a1')

    expect(api.selectCurrentAnalysis).toHaveBeenCalledWith('d1', 'a1')
    expect(store.overview.get('d1')?.currentAnalysisId).toBe('a1')
  })

  it('lets a refused selection reach the caller, the overview untouched', async () => {
    vi.mocked(api.selectCurrentAnalysis).mockRejectedValue(new Error('409'))
    const store = useLibraryStore()

    await expect(store.makeCurrent('d1', 'a1')).rejects.toThrow('409')
    expect(api.fetchAnalysisOverview).not.toHaveBeenCalled()
  })

  it('deletes a version, then reads the overview and the versions again', async () => {
    vi.mocked(deleteAnalysis).mockResolvedValue(undefined)
    vi.mocked(api.fetchAnalysisOverview).mockResolvedValue([entry('d1', summary('a1'))])
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([summary('a1')])
    const store = useLibraryStore()

    await store.removeVersion('d1', 'a2')

    expect(deleteAnalysis).toHaveBeenCalledWith('a2')
    expect(store.versions.get('d1')?.map((analysis) => analysis.id)).toEqual(['a1'])
    expect(store.overview.get('d1')?.currentAnalysisId).toBe('a1')
  })

  it('tags documents, then reads the tags again', async () => {
    vi.mocked(api.tagDocuments).mockResolvedValue(null)
    vi.mocked(api.fetchTags).mockResolvedValue([{ key: 'contrats', label: 'Contrats', count: 2 }])
    const store = useLibraryStore()

    await store.tagDocuments(['d1', 'd2'], 'contrats')

    expect(api.tagDocuments).toHaveBeenCalledWith(['d1', 'd2'], 'contrats')
    expect(store.tags).toEqual([{ key: 'contrats', label: 'Contrats', count: 2 }])
  })

  it('untags documents, and a tag left on none is gone from the list', async () => {
    vi.mocked(api.fetchTags).mockResolvedValue([{ key: 'contrats', label: 'Contrats', count: 1 }])
    const store = useLibraryStore()
    await store.loadTags()
    vi.mocked(api.untagDocuments).mockResolvedValue(null)
    vi.mocked(api.fetchTags).mockResolvedValue([])

    await store.untagDocuments(['d1'], 'Contrats')

    expect(api.untagDocuments).toHaveBeenCalledWith(['d1'], 'Contrats')
    expect(store.tags).toEqual([])
  })

  it('lets a refused tag reach the caller, the tags untouched', async () => {
    vi.mocked(api.tagDocuments).mockRejectedValue(new Error('422'))
    const store = useLibraryStore()

    await expect(store.tagDocuments(['ghost'], 'Contrats')).rejects.toThrow('422')
    expect(api.fetchTags).not.toHaveBeenCalled()
  })

  it('keeps the tags it had when they cannot be read', async () => {
    vi.mocked(api.fetchTags).mockResolvedValueOnce([
      { key: 'contrats', label: 'Contrats', count: 1 },
    ])
    const store = useLibraryStore()
    await store.loadTags()
    vi.mocked(api.fetchTags).mockRejectedValue(new Error('network'))

    await store.loadTags()

    expect(store.tags).toEqual([{ key: 'contrats', label: 'Contrats', count: 1 }])
  })
})
