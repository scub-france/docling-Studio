// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { appLocale } from '@/shared/appConfig'
import { ROUTES } from '@/shared/routing/names'
import * as documentApi from '@/features/document/api'
import * as analysisApi from '@/features/analysis/api'
import { useFeatureFlagStore } from '@/features/feature-flags'
import DocWorkspacePage from './DocWorkspacePage.vue'

vi.mock('../features/document/ui/PagePreviewWithOverlay.vue', () => ({
  default: { name: 'PagePreviewWithOverlay', template: '<div class="stub-preview" />' },
}))

function buildRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: { template: '<div />' } },
      { path: '/docs/:id', name: ROUTES.DOC_WORKSPACE, component: DocWorkspacePage, props: true },
      { path: '/analyses/:id', name: ROUTES.ANALYSIS_DETAIL, component: { template: '<div />' } },
    ],
  })
}

describe('DocWorkspacePage', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
    vi.restoreAllMocks()
    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
    flagStore.unifiedDocsViewEnabled = true
    vi.spyOn(documentApi, 'fetchDocument').mockResolvedValue({
      id: 'doc-1',
      filename: 'paper.pdf',
      fileSize: 1024,
      createdAt: '2026-12-01T10:00:00Z',
    })
    vi.spyOn(documentApi, 'fetchDocumentPages').mockResolvedValue([
      { pageNo: 1, width: 612, height: 792 },
    ])
  })

  it('disables open-analysis when none exist', async () => {
    vi.spyOn(analysisApi, 'fetchDocumentAnalysisSummaries').mockResolvedValue([])

    const router = buildRouter()
    await router.push('/docs/doc-1')
    await router.isReady()

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'doc-1' },
      global: { plugins: [router] },
    })
    await flushPromises()

    const openBtn = wrapper.find('[data-e2e="workspace-open-analysis"]')
    expect((openBtn.element as HTMLButtonElement).disabled).toBe(true)
    expect(wrapper.find('[data-e2e="workspace-new-analysis"]').exists()).toBe(true)
  })

  it('opens the single analysis directly when exactly one exists', async () => {
    vi.spyOn(analysisApi, 'fetchDocumentAnalysisSummaries').mockResolvedValue([
      {
        id: 'an-only',
        documentId: 'doc-1',
        documentFilename: 'paper.pdf',
        status: 'COMPLETED',
        createdAt: '2026-12-01T10:00:00Z',
      },
    ])

    const router = buildRouter()
    await router.push('/docs/doc-1')
    await router.isReady()

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'doc-1' },
      global: { plugins: [router] },
    })
    await flushPromises()

    await wrapper.find('[data-e2e="workspace-open-analysis"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/analyses/an-only')
  })

  it('opens picker modal newest-first when multiple analyses exist', async () => {
    vi.spyOn(analysisApi, 'fetchDocumentAnalysisSummaries').mockResolvedValue([
      {
        id: 'an-old',
        documentId: 'doc-1',
        documentFilename: 'paper.pdf',
        status: 'COMPLETED',
        createdAt: '2026-12-01T10:00:00Z',
      },
      {
        id: 'an-new',
        documentId: 'doc-1',
        documentFilename: 'paper.pdf',
        status: 'COMPLETED',
        createdAt: '2026-12-02T12:00:00Z',
      },
    ])

    const router = buildRouter()
    await router.push('/docs/doc-1')
    await router.isReady()

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'doc-1' },
      global: { plugins: [router] },
    })
    await flushPromises()

    const openBtn = wrapper.find('[data-e2e="workspace-open-analysis"]')
    expect(openBtn.text()).toContain('2')
    await openBtn.trigger('click')
    expect(wrapper.find('[data-e2e="analysis-picker-modal"]').exists()).toBe(true)

    const options = wrapper.findAll('[data-e2e="analysis-picker-option"]')
    expect(options.map((el) => el.attributes('data-analysis-id'))).toEqual(['an-new', 'an-old'])

    await options[1].trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/analyses/an-old')
  })

  it('hides unified workspace analysis toolbar when unifiedDocsView is disabled', async () => {
    const flagStore = useFeatureFlagStore()
    flagStore.unifiedDocsViewEnabled = false
    vi.spyOn(analysisApi, 'fetchDocumentAnalysisSummaries').mockResolvedValue([])

    const router = buildRouter()
    await router.push('/docs/doc-1')
    await router.isReady()

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'doc-1' },
      global: { plugins: [router] },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="workspace-open-analysis"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="workspace-new-analysis"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="document-actions-trigger"]').exists()).toBe(true)
  })
})
