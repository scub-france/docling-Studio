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

import { useAuthStore } from '../features/auth'
import { fetchDocuments, fetchSampleDocument, openSampleDocument } from '../features/document/api'
import { useFeatureFlagStore } from '../features/feature-flags'
import { fetchAnalysisOverview } from '../features/library/api'
import { ROUTES } from '../shared/routing/names'
import type { Document, DocumentAnalysisOverview } from '../shared/types'
import HomePage from './HomePage.vue'

const hook = (name: string) => `[data-e2e="${name}"]`

function doc(id: string, createdAt = '2026-12-01T10:00:00Z'): Document {
  return {
    id,
    filename: `${id}.pdf`,
    contentType: 'application/pdf',
    fileSize: 1000,
    pageCount: 10,
    createdAt,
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

  it('hides import and sample actions on empty home when lacking document:write', async () => {
    const authStore = useAuthStore(pinia)
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }
    const flags = useFeatureFlagStore(pinia)
    flags.loaded = true
    flags.sampleDocumentEnabled = true

    const wrapper = await mountHome([])

    expect(wrapper.find(hook('home-import')).exists()).toBe(false)
    expect(wrapper.find(hook('home-sample')).exists()).toBe(false)
  })

  it('lays the library out as stacks, newest first, and opens the selection where the library would', async () => {
    const wrapper = await mountHome(
      [doc('d1', '2026-12-05T10:00:00Z'), doc('d2', '2026-10-05T10:00:00Z')],
      [entry('d1', { currentAnalysisId: 'run-1', analysisCount: 2, verifiedPageCount: 4 })],
    )

    expect(wrapper.find(hook('home-sample')).exists()).toBe(false)
    const stacks = wrapper.findAll(hook('home-stack'))
    expect(stacks.map((stack) => stack.attributes('data-doc-id'))).toEqual(['d1', 'd2'])
    expect(stacks[0].attributes('aria-pressed')).toBe('true')

    const dock = wrapper.get(hook('home-dock'))
    expect(dock.text()).toContain('d1.pdf')
    expect(dock.text()).toContain('4 / 10')
    const open = () =>
      wrapper
        .findAllComponents(RouterLinkStub)
        .find((l) => l.attributes('data-e2e') === 'home-open')!
    expect(open().props('to')).toEqual({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'run-1' } })

    await stacks[1].trigger('click')
    expect(wrapper.get(hook('home-dock')).text()).toContain('d2.pdf')
    expect(open().props('to')).toEqual({ name: ROUTES.DOC_WORKSPACE, params: { id: 'd2' } })
  })

  it('fades the stacks the search does not match, and counts the others', async () => {
    const wrapper = await mountHome([doc('manual-a'), doc('report-b'), doc('manual-c')])

    await wrapper.get(hook('home-search')).setValue('manual')

    expect(wrapper.get(hook('home-matches')).text()).toContain('2')
    const dimmed = wrapper
      .findAll(hook('home-stack'))
      .filter((stack) => stack.classes('stack--dim'))
      .map((stack) => stack.attributes('data-doc-id'))
    expect(dimmed).toEqual(['report-b'])
  })

  it('views the selected document from its label, as the dock opens it', async () => {
    const wrapper = await mountHome(
      [doc('d1')],
      [entry('d1', { currentAnalysisId: 'run-1', analysisCount: 1 })],
    )

    const view = wrapper
      .findAllComponents(RouterLinkStub)
      .find((l) => l.attributes('data-e2e') === 'home-view')!
    expect(view.props('to')).toEqual({ name: ROUTES.ANALYSIS_DETAIL, params: { id: 'run-1' } })
  })

  it('zooms in and out freely, and a zoom level starts again from its camera', async () => {
    const wrapper = await mountHome([doc('d1')])
    const scale = () =>
      Number(/scale\(([\d.]+)\)/.exec(wrapper.get('.plane').attributes('style') ?? '')![1])
    const start = scale()

    await wrapper.get(hook('home-zoom-in')).trigger('click')
    expect(scale()).toBeGreaterThan(start)
    await wrapper.get(hook('home-zoom-out')).trigger('click')
    await wrapper.get(hook('home-zoom-out')).trigger('click')
    expect(scale()).toBeLessThan(start)

    await wrapper.get(hook('home-zoom-month')).trigger('click')
    await wrapper.get(hook('home-zoom-library')).trigger('click')
    expect(scale()).toBeCloseTo(start)
  })

  it('asks for no more than 40 thumbnails at once, however large the library', async () => {
    const many = Array.from({ length: 120 }, (_, i) =>
      doc(`d${i}`, `2026-${String((i % 3) + 10).padStart(2, '0')}-05T10:00:00Z`),
    )
    const wrapper = await mountHome(many)
    const thumbs = () => wrapper.findAll('img.face-thumb').length

    expect(wrapper.findAll(hook('home-stack'))).toHaveLength(120)
    expect(wrapper.findAll('img').length).toBeLessThanOrEqual(40)
    expect(thumbs()).toBe(1)

    await wrapper.get(hook('home-zoom-month')).trigger('click')
    expect(thumbs()).toBeGreaterThan(1)
    expect(thumbs()).toBeLessThanOrEqual(40)

    // Back to the whole library: the thumbnails shown stay, none is asked again.
    const shown = thumbs()
    await wrapper.get(hook('home-zoom-library')).trigger('click')
    expect(thumbs()).toBe(shown)
  })

  it('shows every thumbnail of a small library', async () => {
    const wrapper = await mountHome([doc('d1'), doc('d2'), doc('d3')])
    expect(wrapper.findAll('img.face-thumb')).toHaveLength(3)
  })

  it('zooms from the library to the month and the document', async () => {
    const wrapper = await mountHome([doc('d1')])

    await wrapper.get(hook('home-zoom-document')).trigger('click')

    expect(wrapper.get(hook('home-zoom-document')).attributes('aria-pressed')).toBe('true')
    expect(wrapper.get(hook('home-zoom-library')).attributes('aria-pressed')).toBe('false')
  })
})
