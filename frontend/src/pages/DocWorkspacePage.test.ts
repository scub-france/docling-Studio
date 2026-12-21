// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import DocWorkspacePage from './DocWorkspacePage.vue'
import { fetchDocument, fetchDocumentPages } from '../features/document/api'
import { useCollaborationStore } from '../features/collaboration'
import { appLocale } from '../shared/appConfig'
import { ApiError } from '@/shared/api/http'

vi.mock('../features/document/api', () => ({
  fetchDocument: vi.fn(),
  fetchDocumentPages: vi.fn(),
  deleteDocument: vi.fn(),
}))

vi.mock('vue-router', () => ({
  RouterLink: {
    props: ['to'],
    template: '<a :data-to="JSON.stringify(to)"><slot /></a>',
  },
  useRouter: () => ({ push: vi.fn() }),
}))

describe('DocWorkspacePage not-found / no-access screen', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    appLocale.value = 'en'
    const collab = useCollaborationStore()
    collab.workspacesLoaded = true
    vi.mocked(fetchDocumentPages).mockRejectedValue(new ApiError(404, '404: Document not found'))
  })

  it('renders a non-disclosure not-found card with Back to documents button on 404', async () => {
    vi.mocked(fetchDocument).mockRejectedValueOnce(new ApiError(404, '404: Document not found'))

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'cross-org-doc-uuid' },
      global: {
        stubs: ['DocWorkspaceHeader', 'AnalysisProgressBar', 'PagePreviewWithOverlay'],
      },
    })
    await flushPromises()

    const card = wrapper.find('[data-e2e="resource-not-found"]')
    expect(card.exists()).toBe(true)
    expect(wrapper.get('[data-e2e="resource-not-found-title"]').text()).toBe(
      "Document not found or you don't have access",
    )
    const backBtn = wrapper.get('[data-e2e="back-to-documents-btn"]')
    expect(backBtn.text()).toContain('Back to documents')
    expect(backBtn.attributes('data-to')).toContain('docs-library')
    expect(wrapper.find('[data-e2e="document-viewer"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('renders the same non-disclosure card on 403 and translates in French', async () => {
    appLocale.value = 'fr'
    vi.mocked(fetchDocument).mockRejectedValueOnce(new ApiError(403, '403: Forbidden'))

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'private-doc-uuid' },
      global: {
        stubs: ['DocWorkspaceHeader', 'AnalysisProgressBar', 'PagePreviewWithOverlay'],
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="resource-not-found"]').exists()).toBe(true)
    expect(wrapper.get('[data-e2e="resource-not-found-title"]').text()).toBe(
      'Document introuvable ou accès refusé',
    )
    expect(wrapper.get('[data-e2e="back-to-documents-btn"]').text()).toContain(
      'Retour aux documents',
    )
    wrapper.unmount()
  })
})
