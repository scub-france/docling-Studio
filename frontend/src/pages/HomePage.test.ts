// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'

const push = vi.fn()
vi.mock('vue-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('vue-router')>()),
  useRouter: () => ({ push }),
}))
vi.mock('../features/document/api', () => ({
  fetchDocuments: vi.fn(),
  fetchSampleDocument: vi.fn(),
  openSampleDocument: vi.fn(),
  getPreviewUrl: (id: string) => `/preview/${id}`,
}))
vi.mock('../features/library/api', () => ({
  fetchAnalysisOverview: vi.fn(),
}))
vi.mock('../features/mcp-config/api', () => ({
  getMcpServer: vi.fn(),
}))

import { fetchDocuments, fetchSampleDocument, openSampleDocument } from '../features/document/api'
import { useFeatureFlagStore } from '../features/feature-flags'
import { fetchAnalysisOverview } from '../features/library/api'
import { getMcpServer } from '../features/mcp-config/api'
import { ROUTES } from '../shared/routing/names'
import type { Document, DocumentAnalysisOverview } from '../shared/types'
import HomePage from './HomePage.vue'

const hook = (name: string) => `[data-e2e="${name}"]`

function doc(id: string): Document {
  return {
    id,
    filename: `${id}.pdf`,
    contentType: 'application/pdf',
    fileSize: 1000,
    pageCount: 10,
    createdAt: '2026-12-01T10:00:00Z',
  } as Document
}

function entry(documentId: string, extra: Partial<DocumentAnalysisOverview> = {}) {
  return {
    documentId,
    analysisCount: 0,
    currentAnalysisId: null,
    latestAnalysis: null,
    verifiedPageCount: 0,
    ...extra,
  } as DocumentAnalysisOverview
}

let pinia: Pinia

async function mountHome(
  documents: Document[],
  overview: DocumentAnalysisOverview[] = [],
): Promise<VueWrapper> {
  vi.mocked(fetchDocuments).mockResolvedValue(documents)
  vi.mocked(fetchAnalysisOverview).mockResolvedValue(overview)
  const wrapper = mount(HomePage, {
    global: {
      plugins: [pinia],
      stubs: { RouterLink: RouterLinkStub, HomeScene: true, AnalysisStatusChip: true },
    },
  })
  await flushPromises()
  return wrapper
}

describe('HomePage', () => {
  beforeEach(() => {
    pinia = createPinia()
    setActivePinia(pinia)
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined })
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.mocked(getMcpServer).mockResolvedValue({
      enabled: true,
      path: '/mcp',
      allowedHosts: [],
      appsEnabled: false,
      citationCard: false,
      tools: [],
      prompts: [],
    })
    vi.mocked(fetchSampleDocument).mockResolvedValue({
      title: 'A paper',
      pageCount: 23,
      tableCount: 14,
      pictureCount: 5,
    } as never)
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
  })

  it('offers the sample beside the import while the library is empty, and opens it', async () => {
    const flags = useFeatureFlagStore(pinia)
    flags.loaded = true
    flags.sampleDocumentEnabled = true
    vi.mocked(openSampleDocument).mockResolvedValue({ documentId: 'd', analysisId: 'a1' } as never)
    const wrapper = await mountHome([])

    expect(wrapper.find(hook('home-resume')).exists()).toBe(false)
    expect(wrapper.get(hook('home-sample')).text()).toContain('23')
    await wrapper.get(hook('home-sample')).trigger('click')
    await flushPromises()

    expect(push).toHaveBeenCalledWith({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'a1' } })
  })

  it('lists the three latest documents, each leading where the library would', async () => {
    const wrapper = await mountHome(
      [doc('d1'), doc('d2'), doc('d3'), doc('d4')],
      [entry('d1', { currentAnalysisId: 'run-1', verifiedPageCount: 4 }), entry('d2')],
    )

    expect(wrapper.find(hook('home-sample')).exists()).toBe(false)
    const cards = wrapper.findAllComponents(RouterLinkStub).filter((link) => {
      return link.attributes('data-e2e') === 'home-resume-doc'
    })
    expect(cards.map((card) => card.attributes('data-doc-id'))).toEqual(['d1', 'd2', 'd3'])
    expect(cards[0].props('to')).toEqual({
      name: ROUTES.ANALYSIS_DETAIL,
      params: { id: 'run-1' },
    })
    expect(cards[1].props('to')).toEqual({ name: ROUTES.DOC_WORKSPACE, params: { id: 'd2' } })
    expect(cards[0].text()).toContain('4 / 10')
  })

  it('gives the address of the MCP server when it is on, and the way to Settings when not', async () => {
    const on = await mountHome([])
    expect(on.get(hook('home-mcp')).text()).toContain('/mcp')

    vi.mocked(getMcpServer).mockResolvedValue({ enabled: false } as never)
    const off = await mountHome([])
    expect(off.find(hook('home-mcp')).exists()).toBe(false)
  })
})
