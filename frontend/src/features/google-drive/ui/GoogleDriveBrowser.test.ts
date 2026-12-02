// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { ref } from 'vue'
import { appLocale } from '@/shared/appConfig'
import { ROUTES } from '@/shared/routing/names'
import { connectFakeDrive, fetchDriveConnection, fetchDriveNodes, openDriveAnalysis } from '../api'
import GoogleDriveBrowser from './GoogleDriveBrowser.vue'

vi.mock('../api', () => ({
  fetchDriveConnection: vi.fn(),
  connectFakeDrive: vi.fn(),
  createDriveAuthorizeUrl: vi.fn(),
  exchangeDriveOAuthCode: vi.fn(),
  disconnectDrive: vi.fn(),
  fetchDriveNodes: vi.fn(),
  openDriveAnalysis: vi.fn(),
  getDrivePdfContentUrl: (id: string) => `/api/drive/files/${id}/content`,
}))

const mockPdfUrls: Array<string | undefined> = []

vi.mock('@/features/document', () => ({
  PdfPageCanvas: {
    name: 'PdfPageCanvas',
    props: ['document', 'pageNumber', 'fillFrame'],
    template: '<canvas class="stub-canvas" :data-page="pageNumber" />',
  },
  usePdfUrlDocument: (urlRef: { value: string | undefined }) => {
    mockPdfUrls.push(urlRef.value)
    return {
      document: ref({ numPages: 2 }),
      failed: ref(false),
    }
  },
}))

function buildRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/drive', name: ROUTES.GOOGLE_DRIVE, component: { template: '<div />' } },
      { path: '/docs/:id', name: ROUTES.DOC_WORKSPACE, component: { template: '<div />' } },
      { path: '/analyses/:id', name: ROUTES.ANALYSIS_DETAIL, component: { template: '<div />' } },
    ],
  })
}

describe('GoogleDriveBrowser', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
    mockPdfUrls.length = 0
    vi.clearAllMocks()
  })

  it('connects fake Drive, lists folders/PDFs, streams selected PDF, and opens analysis', async () => {
    vi.mocked(fetchDriveConnection).mockResolvedValueOnce({
      connected: false,
      mode: 'fake',
      accountEmail: null,
      accountName: null,
      scopes: [],
      updatedAt: null,
    })
    vi.mocked(connectFakeDrive).mockResolvedValueOnce({
      connected: true,
      mode: 'fake',
      accountEmail: 'alice@alpha.example',
      accountName: 'Alice Admin',
      scopes: [],
      updatedAt: '2026-12-02T12:00:00Z',
    })
    vi.mocked(fetchDriveNodes).mockResolvedValueOnce({
      folderId: 'root',
      folders: [
        { id: 'fld_research', name: 'Research Papers', parentId: 'root', modifiedTime: null },
      ],
      pdfs: [
        {
          id: 'file_overview',
          name: 'studio-overview.pdf',
          parentId: 'root',
          sizeBytes: 4096,
          modifiedTime: null,
          md5Checksum: null,
          hasDoclingSister: true,
          sisterFile: {
            id: 'file_overview_json',
            name: 'studio-overview.docling.json',
            sizeBytes: 1024,
            modifiedTime: null,
            md5Checksum: 'abc12345',
          },
          openedDocumentId: null,
          openedAnalysisId: null,
        },
        {
          id: 'file_raw',
          name: 'raw-scan.pdf',
          parentId: 'root',
          sizeBytes: 2048,
          modifiedTime: null,
          md5Checksum: null,
          hasDoclingSister: false,
          sisterFile: null,
          openedDocumentId: null,
          openedAnalysisId: null,
        },
      ],
      nextPageToken: null,
    })
    vi.mocked(openDriveAnalysis).mockResolvedValueOnce({
      documentId: 'doc-drive-1',
      analysisId: 'ana-drive-1',
      filename: 'studio-overview.pdf',
      pageCount: 2,
      reused: false,
    })

    const router = buildRouter()
    await router.push('/drive')
    await router.isReady()

    const { useGoogleDriveStore } = await import('../store')
    const store = useGoogleDriveStore()
    await store.init()

    const wrapper = mount(GoogleDriveBrowser, {
      global: { plugins: [router] },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="drive-connect-card"]').exists()).toBe(true)
    await wrapper.find('[data-e2e="drive-connect-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-e2e="drive-folder-fld_research"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="drive-sister-badge-file_overview"]').text()).toBe(
      'studio-overview.docling.json',
    )
    expect(wrapper.find('[data-e2e="drive-no-sister-file_raw"]').text()).toBe('PDF only')
    expect(wrapper.find('[data-e2e="drive-page-counter"]').text()).toBe('1 / 2')

    await wrapper.find('[data-e2e="drive-page-next"]').trigger('click')
    expect(wrapper.find('[data-e2e="drive-page-counter"]').text()).toBe('2 / 2')

    // Filtering by unpaired leaves only raw-scan.pdf
    await wrapper.find('[data-e2e="drive-filter-unpaired"]').trigger('click')
    expect(wrapper.find('[data-e2e="drive-pdf-file_overview"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="drive-pdf-file_raw"]').exists()).toBe(true)

    await wrapper.find('[data-e2e="drive-filter-all"]').trigger('click')
    await wrapper.find('[data-e2e="drive-open-analysis-file_overview"]').trigger('click')
    await flushPromises()

    expect(openDriveAnalysis).toHaveBeenCalledWith('file_overview', 'file_overview_json')
    expect(router.currentRoute.value.name).toBe(ROUTES.ANALYSIS_DETAIL)
    expect(router.currentRoute.value.params.id).toBe('ana-drive-1')
  })
})
