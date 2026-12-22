// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'

const push = vi.fn()
vi.mock('vue-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('vue-router')>()),
  useRouter: () => ({ push, replace: vi.fn() }),
  useRoute: () => ({ query: {} }),
}))
vi.mock('../features/document/api', () => ({
  SAMPLE_THUMBNAIL_URL: '/thumb',
  fetchDocuments: vi.fn(),
  deleteDocument: vi.fn(),
  listTrash: vi.fn(),
  restoreDocument: vi.fn(),
  uploadDocument: vi.fn(),
  fetchSampleDocument: vi.fn(),
  openSampleDocument: vi.fn(),
  getExportUrl: vi.fn(),
  downloadExport: vi.fn(),
}))
vi.mock('../features/library/api', () => ({
  fetchAnalysisOverview: vi.fn(),
  selectCurrentAnalysis: vi.fn(),
}))
vi.mock('../features/analysis/api', () => ({
  createAnalysis: vi.fn(),
  deleteAnalysis: vi.fn(),
  fetchAnalysis: vi.fn(),
  fetchAnalysisSummaries: vi.fn(),
  fetchDocumentAnalysisSummaries: vi.fn(),
  importAnalysis: vi.fn(),
}))

import {
  createAnalysis,
  deleteAnalysis,
  fetchDocumentAnalysisSummaries,
} from '../features/analysis/api'
import {
  deleteDocument,
  fetchDocuments,
  fetchSampleDocument,
  listTrash,
  restoreDocument,
} from '../features/document/api'
import { useAuthStore } from '../features/auth'
import { useFeatureFlagStore } from '../features/feature-flags'
import { fetchAnalysisOverview, selectCurrentAnalysis } from '../features/library/api'
import { ROUTES } from '../shared/routing/names'
import type {
  AnalysisStatus,
  AnalysisSummary,
  Document,
  DocumentAnalysisOverview,
} from '../shared/types'
import DocsLibraryPage from './DocsLibraryPage.vue'

function doc(id: string, extra: Partial<Document> = {}): Document {
  return {
    id,
    filename: `${id}.pdf`,
    contentType: 'application/pdf',
    fileSize: 1000,
    pageCount: 10,
    createdAt: '2026-12-01T10:00:00Z',
    lifecycleState: 'Parsed',
    lifecycleStateAt: null,
    ...extra,
  }
}

function summary(id: string, documentId: string, status: AnalysisStatus = 'COMPLETED') {
  return {
    id,
    documentId,
    documentFilename: `${documentId}.pdf`,
    status,
    errorMessage: status === 'FAILED' ? 'boom' : null,
    progressCurrent: null,
    progressTotal: null,
    startedAt: null,
    completedAt: null,
    createdAt: '2026-12-01T10:00:00Z',
  } satisfies AnalysisSummary
}

function entry(
  documentId: string,
  extra: Partial<DocumentAnalysisOverview> = {},
): DocumentAnalysisOverview {
  return {
    documentId,
    currentAnalysisId: null,
    analysisCount: 0,
    latestAnalysis: null,
    verifiedPageCount: 0,
    ...extra,
  }
}

const hook = (name: string) => `[data-e2e="${name}"]`
const row = (wrapper: VueWrapper, id: string) =>
  wrapper.get(`${hook('doc-row')}[data-doc-id="${id}"]`)

let pinia: Pinia

async function mountLibrary(
  documents: Document[],
  overview: DocumentAnalysisOverview[],
): Promise<VueWrapper> {
  vi.mocked(fetchDocuments).mockResolvedValue(documents)
  vi.mocked(fetchAnalysisOverview).mockResolvedValue(overview)
  const wrapper = mount(DocsLibraryPage, {
    global: {
      plugins: [pinia],
      stubs: { RouterLink: RouterLinkStub, DownloadDropdown: true, AnalysisImportButton: true },
    },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

describe('DocsLibraryPage', () => {
  beforeEach(() => {
    pinia = createPinia()
    setActivePinia(pinia)
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined })
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    vi.useRealTimers()
    document.body.innerHTML = ''
  })

  it('opens a document on its current analysis, even when a later run failed', async () => {
    const wrapper = await mountLibrary(
      [doc('d1')],
      [
        entry('d1', {
          currentAnalysisId: 'done',
          analysisCount: 2,
          latestAnalysis: summary('failed', 'd1', 'FAILED'),
        }),
      ],
    )

    await row(wrapper, 'd1').trigger('click')

    expect(push).toHaveBeenCalledWith({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'done' } })
    // The name is a real link to the same place.
    const link = row(wrapper, 'd1').getComponent(RouterLinkStub)
    expect(link.props('to')).toEqual({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'done' } })
  })

  it('opens a document with no current analysis on the run in progress', async () => {
    const wrapper = await mountLibrary(
      [doc('d1')],
      [entry('d1', { analysisCount: 1, latestAnalysis: summary('running', 'd1', 'RUNNING') })],
    )

    await row(wrapper, 'd1').trigger('click')

    expect(push).toHaveBeenCalledWith({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'running' } })
    wrapper.unmount()
  })

  it('opens a document never analysed on its PDF, where an analysis starts', async () => {
    const wrapper = await mountLibrary([doc('d1')], [entry('d1')])

    await row(wrapper, 'd1').trigger('click')

    expect(push).toHaveBeenCalledWith({ name: ROUTES.DOC_WORKSPACE, params: { id: 'd1' } })
    expect(row(wrapper, 'd1').get(hook('doc-analysis-status')).attributes('data-status')).toBe(
      'NONE',
    )
  })

  it('says nothing of the analyses it could not read, rather than "not analysed"', async () => {
    vi.mocked(fetchDocuments).mockResolvedValue([doc('d1')])
    vi.mocked(fetchAnalysisOverview).mockRejectedValue(new Error('offline'))
    const wrapper = mount(DocsLibraryPage, {
      global: {
        plugins: [pinia],
        stubs: { RouterLink: RouterLinkStub, DownloadDropdown: true, AnalysisImportButton: true },
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(row(wrapper, 'd1').find(hook('doc-analysis-status')).exists()).toBe(false)
    expect(row(wrapper, 'd1').find(hook('doc-verified')).exists()).toBe(false)
    // The document itself still opens.
    await row(wrapper, 'd1').trigger('click')
    expect(push).toHaveBeenCalledWith({ name: ROUTES.DOC_WORKSPACE, params: { id: 'd1' } })
  })

  it('says on each row where its analysis and its verification stand', async () => {
    const wrapper = await mountLibrary(
      [doc('done'), doc('part'), doc('failed'), doc('sample', { isSample: true })],
      [
        entry('done', {
          currentAnalysisId: 'a1',
          analysisCount: 3,
          latestAnalysis: summary('a1', 'done'),
          verifiedPageCount: 10,
        }),
        entry('part', {
          currentAnalysisId: 'a2',
          analysisCount: 1,
          latestAnalysis: summary('a2', 'part'),
          verifiedPageCount: 4,
        }),
        entry('failed', { analysisCount: 1, latestAnalysis: summary('a3', 'failed', 'FAILED') }),
        entry('sample', {
          currentAnalysisId: 'a4',
          analysisCount: 1,
          latestAnalysis: summary('a4', 'sample'),
        }),
      ],
    )
    const status = (id: string) =>
      row(wrapper, id).get(hook('doc-analysis-status')).attributes('data-status')
    const verified = (id: string) => row(wrapper, id).find(hook('doc-verified'))

    expect(['done', 'part', 'failed'].map(status)).toEqual(['COMPLETED', 'COMPLETED', 'FAILED'])
    // The count shows once there is more than one analysis to choose from.
    expect(row(wrapper, 'done').get(hook('doc-analysis-count')).text()).toContain('3')
    expect(row(wrapper, 'part').find(hook('doc-analysis-count')).exists()).toBe(false)

    expect(verified('done').attributes('data-verified')).toBe('10')
    expect(verified('done').classes()).toContain('verified--complete')
    expect(verified('part').attributes('data-verified')).toBe('4')
    expect(verified('part').attributes('data-total')).toBe('10')
    expect(verified('part').classes()).not.toContain('verified--complete')
    // Nothing to verify without a current analysis.
    expect(verified('failed').exists()).toBe(false)

    expect(row(wrapper, 'sample').find(hook('doc-sample-chip')).exists()).toBe(true)
    expect(row(wrapper, 'done').find(hook('doc-sample-chip')).exists()).toBe(false)
  })

  it('unfolds the analyses of a document, and folds them back', async () => {
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([
      summary('new', 'd1'),
      summary('old', 'd1'),
    ])
    const wrapper = await mountLibrary(
      [doc('d1'), doc('d2')],
      [
        entry('d1', {
          currentAnalysisId: 'new',
          analysisCount: 2,
          latestAnalysis: summary('new', 'd1'),
        }),
        entry('d2'),
      ],
    )
    const toggle = row(wrapper, 'd1').get(hook('doc-versions-toggle'))
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find(hook('doc-versions')).exists()).toBe(false)

    await toggle.trigger('click')
    await flushPromises()

    // Unfolding does not open the document.
    expect(push).not.toHaveBeenCalled()
    expect(fetchDocumentAnalysisSummaries).toHaveBeenCalledWith('d1')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    const versions = wrapper.findAll(hook('doc-version'))
    expect(versions.map((version) => version.attributes('data-analysis-id'))).toEqual([
      'new',
      'old',
    ])
    expect(versions.map((version) => version.attributes('data-current'))).toEqual(['true', 'false'])

    await toggle.trigger('click')
    expect(wrapper.find(hook('doc-versions')).exists()).toBe(false)
  })

  it('makes an older analysis the current one from its version', async () => {
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([
      summary('new', 'd1'),
      summary('old', 'd1'),
    ])
    vi.mocked(selectCurrentAnalysis).mockResolvedValue({
      documentId: 'd1',
      currentAnalysisId: 'old',
    })
    const wrapper = await mountLibrary(
      [doc('d1')],
      [
        entry('d1', {
          currentAnalysisId: 'new',
          analysisCount: 2,
          latestAnalysis: summary('new', 'd1'),
        }),
      ],
    )
    await row(wrapper, 'd1').get(hook('doc-versions-toggle')).trigger('click')
    await flushPromises()
    vi.mocked(fetchAnalysisOverview).mockResolvedValue([
      entry('d1', {
        currentAnalysisId: 'old',
        analysisCount: 2,
        latestAnalysis: summary('new', 'd1'),
      }),
    ])

    await wrapper.get(hook('doc-version-make-current')).trigger('click')
    await flushPromises()

    expect(selectCurrentAnalysis).toHaveBeenCalledWith('d1', 'old')
    const current = wrapper
      .findAll(hook('doc-version'))
      .filter((version) => version.attributes('data-current') === 'true')
    expect(current.map((version) => version.attributes('data-analysis-id'))).toEqual(['old'])
    // The document now opens on it.
    await row(wrapper, 'd1').trigger('click')
    expect(push).toHaveBeenCalledWith({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'old' } })
  })

  it('deletes a version only once confirmed', async () => {
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([
      summary('new', 'd1'),
      summary('old', 'd1'),
    ])
    vi.mocked(deleteAnalysis).mockResolvedValue(undefined)
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true)
    vi.stubGlobal('confirm', confirm)
    const wrapper = await mountLibrary(
      [doc('d1')],
      [
        entry('d1', {
          currentAnalysisId: 'new',
          analysisCount: 2,
          latestAnalysis: summary('new', 'd1'),
        }),
      ],
    )
    await row(wrapper, 'd1').get(hook('doc-versions-toggle')).trigger('click')
    await flushPromises()
    const remove = () => wrapper.findAll(hook('doc-version-delete'))[1].trigger('click')

    await remove()
    expect(deleteAnalysis).not.toHaveBeenCalled()

    await remove()
    await flushPromises()
    expect(deleteAnalysis).toHaveBeenCalledWith('old')
  })

  it('starts the analyses of the selected documents and follows them on their rows', async () => {
    vi.useFakeTimers()
    vi.mocked(createAnalysis).mockImplementation(async (documentId: string) => ({
      ...summary(`run-${documentId}`, documentId, 'PENDING'),
      contentMarkdown: null,
      contentHtml: null,
      pagesJson: null,
      chunksJson: null,
      hasDocumentJson: false,
    }))
    const wrapper = await mountLibrary([doc('d1'), doc('d2')], [entry('d1'), entry('d2')])
    await row(wrapper, 'd1').get(hook('doc-select')).setValue(true)
    await row(wrapper, 'd2').get(hook('doc-select')).setValue(true)
    vi.mocked(fetchAnalysisOverview).mockResolvedValue([
      entry('d1', { analysisCount: 1, latestAnalysis: summary('run-d1', 'd1', 'RUNNING') }),
      entry('d2', { analysisCount: 1, latestAnalysis: summary('run-d2', 'd2', 'PENDING') }),
    ])

    await wrapper.get(hook('docs-analyze-selected')).trigger('click')
    await flushPromises()

    expect(vi.mocked(createAnalysis).mock.calls.map(([id]) => id)).toEqual(['d1', 'd2'])
    // It stays here: no other page lists the analyses.
    expect(push).not.toHaveBeenCalled()
    const status = (id: string) =>
      row(wrapper, id).get(hook('doc-analysis-status')).attributes('data-status')
    expect([status('d1'), status('d2')]).toEqual(['RUNNING', 'PENDING'])

    vi.mocked(fetchAnalysisOverview).mockResolvedValue([
      entry('d1', {
        currentAnalysisId: 'run-d1',
        analysisCount: 1,
        latestAnalysis: summary('run-d1', 'd1'),
      }),
      entry('d2', {
        currentAnalysisId: 'run-d2',
        analysisCount: 1,
        latestAnalysis: summary('run-d2', 'd2'),
      }),
    ])
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()

    expect([status('d1'), status('d2')]).toEqual(['COMPLETED', 'COMPLETED'])
    wrapper.unmount()
  })

  it('deletes the selected documents once confirmed, and keeps those that could not be', async () => {
    const confirm = vi.fn(() => false)
    const alert = vi.fn()
    vi.stubGlobal('confirm', confirm)
    vi.stubGlobal('alert', alert)
    vi.mocked(deleteDocument).mockImplementation(async (id: string) => {
      if (id === 'd2') throw new Error('refused')
    })
    const wrapper = await mountLibrary(
      [doc('d1'), doc('d2'), doc('d3')],
      [entry('d1', { analysisCount: 2 }), entry('d2', { analysisCount: 1 }), entry('d3')],
    )
    await row(wrapper, 'd1').get(hook('doc-select')).setValue(true)
    await row(wrapper, 'd2').get(hook('doc-select')).setValue(true)

    await wrapper.get(hook('docs-delete-selected')).trigger('click')
    await flushPromises()
    // One question for all, with what goes with them; nothing deleted on a no.
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(confirm.mock.calls[0]).toEqual([expect.stringContaining('2 document(s)')])
    expect(confirm.mock.calls[0]).toEqual([expect.stringContaining('3 ')])
    expect(deleteDocument).not.toHaveBeenCalled()

    confirm.mockReturnValue(true)
    await wrapper.get(hook('docs-delete-selected')).trigger('click')
    await flushPromises()

    expect(vi.mocked(deleteDocument).mock.calls.map(([id]) => id)).toEqual(['d1', 'd2'])
    const listed = wrapper.findAll(hook('doc-row')).map((r) => r.attributes('data-doc-id'))
    expect(listed).toEqual(['d2', 'd3'])
    // The one that stayed is still selected, and the reader is told.
    expect((row(wrapper, 'd2').get(hook('doc-select')).element as HTMLInputElement).checked).toBe(
      true,
    )
    expect(alert).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('offers the sample document beside the import while the library is empty', async () => {
    const flags = useFeatureFlagStore(pinia)
    flags.loaded = true
    flags.sampleDocumentEnabled = true
    vi.mocked(fetchSampleDocument).mockResolvedValue({
      filename: 's.pdf',
      title: 'Sample',
      pageCount: 23,
      tableCount: 14,
      pictureCount: 10,
      documentId: null,
    })

    const wrapper = await mountLibrary([], [])
    // The card shows once it knows what the sample is.
    await flushPromises()

    expect(wrapper.find(hook('docs-empty')).exists()).toBe(true)
    expect(wrapper.find(hook('sample-card')).exists()).toBe(true)
    expect(wrapper.find(hook('docs-empty-import')).exists()).toBe(true)
    expect(wrapper.find(hook('docs-table')).exists()).toBe(false)
  })

  it('hides mutating library controls for a read-only viewer principal', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([
      summary('new', 'd1'),
      summary('old', 'd1'),
    ])

    const wrapper = await mountLibrary(
      [doc('d1')],
      [
        entry('d1', {
          currentAnalysisId: 'new',
          analysisCount: 2,
          latestAnalysis: summary('new', 'd1'),
        }),
      ],
    )

    expect(wrapper.find(hook('docs-import')).exists()).toBe(false)
    expect(wrapper.find(hook('docs-select-all')).exists()).toBe(false)
    expect(wrapper.find(hook('doc-select')).exists()).toBe(false)
    expect(wrapper.find(hook('doc-analyze')).exists()).toBe(false)
    expect(wrapper.find(hook('doc-delete-row')).exists()).toBe(false)

    await row(wrapper, 'd1').get(hook('doc-versions-toggle')).trigger('click')
    await flushPromises()
    expect(wrapper.find(hook('doc-version-make-current')).exists()).toBe(false)
    expect(wrapper.find(hook('doc-version-delete')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('unlocks per-document edit controls for an org viewer when doc.canEdit is true', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([
      summary('new', 'd1'),
      summary('old', 'd1'),
    ])

    const wrapper = await mountLibrary(
      [
        doc('d1', {
          canEdit: true,
          canDelete: false,
          visibility: 'private',
          canManageAccess: false,
        }),
        doc('d2', { canEdit: false, canDelete: false }),
      ],
      [
        entry('d1', {
          currentAnalysisId: 'new',
          analysisCount: 2,
          latestAnalysis: summary('new', 'd1'),
        }),
        entry('d2'),
      ],
    )

    expect(row(wrapper, 'd1').find(hook('doc-analyze')).exists()).toBe(true)
    expect(row(wrapper, 'd1').find(hook('doc-select')).exists()).toBe(true)
    expect(row(wrapper, 'd1').find(hook('doc-delete-row')).exists()).toBe(false)
    expect(row(wrapper, 'd1').find(hook('visibility-badge-private')).exists()).toBe(true)
    expect(row(wrapper, 'd2').find(hook('doc-analyze')).exists()).toBe(false)
    expect(row(wrapper, 'd2').find(hook('doc-select')).exists()).toBe(false)

    await row(wrapper, 'd1').get(hook('doc-versions-toggle')).trigger('click')
    await flushPromises()
    expect(wrapper.find(hook('doc-version-make-current')).exists()).toBe(true)
    expect(wrapper.find(hook('doc-version-delete')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('hides delete controls for a non-owner org editor when doc.canDelete is false', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write', 'document:delete'],
    }
    vi.mocked(fetchDocumentAnalysisSummaries).mockResolvedValue([
      summary('new', 'd1'),
      summary('old', 'd1'),
    ])

    const wrapper = await mountLibrary(
      [doc('d1', { canEdit: true, canDelete: false, canManageAccess: true })],
      [
        entry('d1', {
          currentAnalysisId: 'new',
          analysisCount: 2,
          latestAnalysis: summary('new', 'd1'),
        }),
      ],
    )

    expect(wrapper.find(hook('upload-visibility-toggle')).exists()).toBe(true)
    expect(row(wrapper, 'd1').find(hook('doc-share-btn')).exists()).toBe(true)
    expect(row(wrapper, 'd1').find(hook('doc-analyze')).exists()).toBe(true)
    expect(row(wrapper, 'd1').find(hook('doc-delete-row')).exists()).toBe(false)

    await row(wrapper, 'd1').get(hook('doc-select')).setValue(true)
    expect(wrapper.find(hook('docs-analyze-selected')).exists()).toBe(true)
    expect(wrapper.find(hook('docs-delete-selected')).exists()).toBe(false)

    await row(wrapper, 'd1').get(hook('doc-versions-toggle')).trigger('click')
    await flushPromises()
    expect(wrapper.find(hook('doc-version-make-current')).exists()).toBe(true)
    expect(wrapper.find(hook('doc-version-delete')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('single-user mode: no Share button, no private badge, no upload visibility; Trash stays', async () => {
    expect(useAuthStore(pinia).isSingleUser).toBe(true)
    const wrapper = await mountLibrary(
      [doc('d1', { canManageAccess: true, visibility: 'private' })],
      [entry('d1')],
    )

    expect(wrapper.find(hook('doc-share-btn')).exists()).toBe(false)
    expect(wrapper.find(hook('visibility-badge-private')).exists()).toBe(false)
    expect(wrapper.find(hook('upload-visibility-toggle')).exists()).toBe(false)
    expect(wrapper.find(hook('view-tab-trash')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('oidc mode: Share button, private badge and upload visibility are offered', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_alice',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write', 'document:delete'],
    }
    const wrapper = await mountLibrary(
      [doc('d1', { canManageAccess: true, visibility: 'private' })],
      [entry('d1')],
    )

    expect(wrapper.find(hook('doc-share-btn')).exists()).toBe(true)
    expect(wrapper.find(hook('visibility-badge-private')).exists()).toBe(true)
    expect(wrapper.find(hook('upload-visibility-toggle')).exists()).toBe(true)
    expect(wrapper.find(hook('view-tab-trash')).exists()).toBe(true)
    wrapper.unmount()
  })

  it('toggles to Trash, restores a document, and permanently deletes with confirmation', async () => {
    const trashedDocs = [
      doc('t1', {
        filename: 'archived.pdf',
        deletedAt: '2026-12-10T09:00:00Z',
        deletedByUserId: 'usr_alice',
      }),
      doc('t2', {
        filename: 'obsolete.pdf',
        deletedAt: '2026-12-09T09:00:00Z',
        deletedByUserId: 'usr_alice',
      }),
    ]
    vi.mocked(listTrash).mockResolvedValue(trashedDocs)
    vi.mocked(restoreDocument).mockResolvedValue(
      doc('t1', { filename: 'archived.pdf', deletedAt: null, deletedByUserId: null }),
    )
    vi.mocked(deleteDocument).mockResolvedValue(null)
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true)
    vi.stubGlobal('confirm', confirm)

    const wrapper = await mountLibrary([doc('d1')], [entry('d1')])

    // Switch to Trash tab
    await wrapper.get(hook('view-tab-trash')).trigger('click')
    await flushPromises()

    expect(listTrash).toHaveBeenCalledTimes(1)
    expect(wrapper.find(hook('trash-table')).exists()).toBe(true)
    const trashRows = wrapper.findAll(hook('trash-row'))
    expect(trashRows.map((r) => r.attributes('data-doc-id'))).toEqual(['t1', 't2'])
    expect(trashRows[0].text()).toContain('archived.pdf')

    // Restore t1 -> removed from Trash, added back to Library
    await trashRows[0].get(hook('trash-restore-btn')).trigger('click')
    await flushPromises()

    expect(restoreDocument).toHaveBeenCalledWith('t1')
    expect(wrapper.findAll(hook('trash-row')).map((r) => r.attributes('data-doc-id'))).toEqual([
      't2',
    ])

    // Cancel permanent delete of t2 -> nothing called
    const t2Row = wrapper.get(`${hook('trash-row')}[data-doc-id="t2"]`)
    await t2Row.get(hook('trash-delete-permanent-btn')).trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(deleteDocument).not.toHaveBeenCalled()

    // Confirm permanent delete of t2 -> called with permanent: true, Trash becomes empty
    await t2Row.get(hook('trash-delete-permanent-btn')).trigger('click')
    await flushPromises()
    expect(deleteDocument).toHaveBeenCalledWith('t2', { permanent: true })
    expect(wrapper.find(hook('trash-empty')).exists()).toBe(true)

    // Toggle back to Library -> restored doc t1 is present alongside d1
    await wrapper.get(hook('view-tab-library')).trigger('click')
    await flushPromises()
    expect(wrapper.findAll(hook('doc-row')).map((r) => r.attributes('data-doc-id'))).toEqual([
      't1',
      'd1',
    ])
    wrapper.unmount()
  })

  it('hides the Trash toggle for read-only viewers without document:delete permission', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = await mountLibrary([doc('d1')], [entry('d1')])
    expect(wrapper.find(hook('library-view-toggle')).exists()).toBe(false)
    wrapper.unmount()
  })
})
