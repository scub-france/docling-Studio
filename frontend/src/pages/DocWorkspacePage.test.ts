// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import DocWorkspacePage from './DocWorkspacePage.vue'
import { fetchDocument, fetchDocumentPages } from '../features/document/api'
import { useCollaborationStore } from '../features/collaboration'
import { useAuthStore } from '../features/auth'
import { appLocale } from '../shared/appConfig'
import { ApiError } from '@/shared/api/http'
import { createAccessRequest, fetchDocumentAccessStatus } from '../features/access-requests/api'

vi.mock('../features/document/api', () => ({
  fetchDocument: vi.fn(),
  fetchDocumentPages: vi.fn(),
  deleteDocument: vi.fn(),
}))

vi.mock('../features/access-requests/api', () => ({
  fetchDocumentAccessStatus: vi.fn(),
  createAccessRequest: vi.fn(),
  fetchMyAccessRequests: vi.fn(),
  fetchAccessRequestInbox: vi.fn(),
  approveAccessRequest: vi.fn(),
  denyAccessRequest: vi.fn(),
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
    vi.mocked(fetchDocumentAccessStatus).mockRejectedValue(
      new ApiError(404, '404: Document not found'),
    )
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

  it('single-user mode: no Request access panel and no access-status call on a missing document', async () => {
    expect(useAuthStore().isSingleUser).toBe(true)
    vi.mocked(fetchDocument).mockRejectedValueOnce(new ApiError(404, '404: Document not found'))

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'missing-doc' },
      global: {
        stubs: ['DocWorkspaceHeader', 'AnalysisProgressBar', 'PagePreviewWithOverlay'],
      },
    })
    await flushPromises()

    expect(fetchDocumentAccessStatus).not.toHaveBeenCalled()
    expect(wrapper.find('[data-e2e="request-access"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="resource-not-found-title"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('keeps the plain not-found card (no request button) for a cross-org or unknown id', async () => {
    // Request access only exists with real users; single-user mode hides it.
    useAuthStore().mode = 'oidc'
    vi.mocked(fetchDocument).mockRejectedValueOnce(new ApiError(404, '404: Document not found'))

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'cross-org-doc-uuid' },
      global: {
        stubs: ['DocWorkspaceHeader', 'AnalysisProgressBar', 'PagePreviewWithOverlay'],
      },
    })
    await flushPromises()

    expect(fetchDocumentAccessStatus).toHaveBeenCalledWith('cross-org-doc-uuid')
    expect(wrapper.find('[data-e2e="request-access-btn"]').exists()).toBe(false)
    expect(wrapper.get('[data-e2e="resource-not-found-title"]').text()).toBe(
      "Document not found or you don't have access",
    )
    wrapper.unmount()
  })

  it('offers Request access with an optional message for an in-org document without access', async () => {
    // Request access only exists with real users; single-user mode hides it.
    useAuthStore().mode = 'oidc'
    vi.mocked(fetchDocument).mockRejectedValueOnce(new ApiError(404, '404: Document not found'))
    vi.mocked(fetchDocumentAccessStatus).mockResolvedValueOnce({
      documentId: 'private-doc-uuid',
      access: 'none',
      canRequest: true,
      request: null,
    })
    vi.mocked(createAccessRequest).mockResolvedValueOnce({
      id: 'req-1',
      documentId: 'private-doc-uuid',
      documentFilename: null,
      requesterUserId: 'usr_bob',
      requesterEmail: null,
      requesterDisplayName: null,
      message: 'For the audit',
      status: 'pending',
      grantedRole: null,
      grantedExpiresAt: null,
      decidedAt: null,
      createdAt: '2026-12-21T10:00:00Z',
    })

    const wrapper = mount(DocWorkspacePage, {
      props: { id: 'private-doc-uuid' },
      global: {
        stubs: ['DocWorkspaceHeader', 'AnalysisProgressBar', 'PagePreviewWithOverlay'],
      },
    })
    await flushPromises()

    expect(wrapper.get('[data-e2e="resource-not-found-title"]').text()).toBe(
      "You don't have access to this document",
    )
    await wrapper.get('[data-e2e="request-access-message"]').setValue('For the audit')
    await wrapper.get('[data-e2e="request-access-btn"]').trigger('click')
    await flushPromises()

    expect(createAccessRequest).toHaveBeenCalledWith('private-doc-uuid', 'For the audit')
    expect(wrapper.find('[data-e2e="request-access-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="request-access-pending"]').exists()).toBe(true)
    wrapper.unmount()
  })
})
