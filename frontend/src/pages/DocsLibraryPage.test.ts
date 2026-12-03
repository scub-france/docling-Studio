// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { appLocale } from '@/shared/appConfig'
import { ROUTES } from '@/shared/routing/names'
import { useDocumentStore } from '@/features/document'
import { useFeatureFlagStore } from '@/features/feature-flags'
import DocsLibraryPage from './DocsLibraryPage.vue'

function buildRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: DocsLibraryPage },
      { path: '/docs/new', name: ROUTES.DOCS_NEW, component: { template: '<div />' } },
      { path: '/docs/:id', name: ROUTES.DOC_WORKSPACE, component: { template: '<div />' } },
      { path: '/analyses', name: ROUTES.ANALYSIS_LIBRARY, component: { template: '<div />' } },
      { path: '/analyses/:id', name: ROUTES.ANALYSIS_DETAIL, component: { template: '<div />' } },
    ],
  })
}

describe('DocsLibraryPage', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
  })

  it('hides per-row analysis icons in unified mode and opens Document View on eye click', async () => {
    const docStore = useDocumentStore()
    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
    flagStore.unifiedDocsViewEnabled = true

    docStore.documents = [
      { id: 'doc-1', filename: 'one.pdf', fileSize: 100, createdAt: '2026-12-01T10:00:00Z' },
    ]
    vi.spyOn(docStore, 'load').mockResolvedValue()

    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(DocsLibraryPage, {
      global: { plugins: [router] },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="doc-start-analysis"]').exists()).toBe(false)

    await wrapper.find('[data-doc-id="doc-1"] [data-e2e="doc-open-viewer"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/docs/doc-1')
  })

  it('restores per-row analysis launch icons when unifiedDocsView is disabled', async () => {
    const docStore = useDocumentStore()
    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
    flagStore.unifiedDocsViewEnabled = false

    docStore.documents = [
      { id: 'doc-1', filename: 'one.pdf', fileSize: 100, createdAt: '2026-12-01T10:00:00Z' },
    ]
    vi.spyOn(docStore, 'load').mockResolvedValue()

    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(DocsLibraryPage, {
      global: { plugins: [router] },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="doc-start-analysis"]').exists()).toBe(true)
  })
})
