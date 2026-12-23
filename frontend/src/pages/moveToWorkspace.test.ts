// @vitest-environment jsdom
// "Move to workspace" on the document page and in the library bulk bar:
// offered in single-user mode once a workspace exists, never in signed-in modes.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'

vi.mock('vue-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('vue-router')>()),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useRoute: () => ({ query: {} }),
}))
vi.mock('../features/document/api', () => ({
  SAMPLE_THUMBNAIL_URL: '/thumb',
  fetchDocument: vi.fn(),
  fetchDocumentPages: vi.fn(),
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
vi.mock('../features/collaboration/api', () => ({
  fetchWorkspaces: vi.fn(),
  updateDocumentAccess: vi.fn(),
}))

import { fetchDocument, fetchDocumentPages, fetchDocuments } from '../features/document/api'
import { fetchAnalysisOverview } from '../features/library/api'
import { fetchWorkspaces, updateDocumentAccess } from '../features/collaboration/api'
import { useAuthStore } from '../features/auth'
import type { Workspace } from '../features/collaboration'
import { appLocale } from '../shared/appConfig'
import type { Document } from '../shared/types'
import DocWorkspacePage from './DocWorkspacePage.vue'
import DocsLibraryPage from './DocsLibraryPage.vue'

const hook = (name: string) => `[data-e2e="${name}"]`

function doc(id: string, extra: Partial<Document> = {}): Document {
  return {
    id,
    filename: `${id}.pdf`,
    contentType: 'application/pdf',
    fileSize: 1000,
    pageCount: 1,
    createdAt: '2026-12-01T10:00:00Z',
    lifecycleState: 'Uploaded',
    lifecycleStateAt: null,
    workspaceId: null,
    canEdit: true,
    canDelete: true,
    canManageAccess: true,
    ...extra,
  }
}

const finance: Workspace = {
  id: 'ws-fin',
  name: 'Finance',
  slug: 'finance',
  description: null,
  visibility: 'org',
  createdByUserId: 'system',
  createdAt: '2026-12-01T10:00:00Z',
  documentCount: 0,
  memberRole: 'admin',
  canWrite: true,
  canManage: true,
}

function signIn(): void {
  const auth = useAuthStore()
  auth.mode = 'oidc'
  auth.principal = {
    userId: 'usr_alice',
    orgId: 'org-alpha',
    roles: ['admin'],
    permissions: ['document:read', 'document:write', 'document:delete'],
  }
}

let pinia: Pinia

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  appLocale.value = 'en'
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined })
  vi.mocked(fetchWorkspaces).mockResolvedValue([finance])
  vi.mocked(fetchDocumentPages).mockResolvedValue([])
  vi.mocked(fetchAnalysisOverview).mockResolvedValue([])
})
afterEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

async function mountDocPage() {
  const wrapper = mount(DocWorkspacePage, {
    props: { id: 'd1' },
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: RouterLinkStub,
        AnalysisProgressBar: true,
        PagePreviewWithOverlay: true,
      },
    },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

describe('document actions menu: Move to workspace', () => {
  it('single-user mode: offered, and files the document into the picked workspace', async () => {
    vi.mocked(fetchDocument).mockResolvedValue(doc('d1'))
    vi.mocked(updateDocumentAccess).mockResolvedValue(doc('d1', { workspaceId: 'ws-fin' }))
    const wrapper = await mountDocPage()

    await wrapper.get(hook('document-actions-trigger')).trigger('click')
    await wrapper.get(hook('document-actions-move-workspace')).trigger('click')
    await flushPromises()

    const select = document.body.querySelector(hook('move-workspace-select')) as HTMLSelectElement
    select.value = 'ws-fin'
    select.dispatchEvent(new Event('change'))
    await flushPromises()
    ;(document.body.querySelector(hook('move-workspace-submit')) as HTMLElement).click()
    await flushPromises()

    expect(updateDocumentAccess).toHaveBeenCalledWith('d1', { workspaceId: 'ws-fin' })
    expect(document.body.querySelector(hook('move-workspace-modal'))).toBeNull()
    expect(wrapper.find(hook('workspace-badge')).text()).toBe('Finance')
    wrapper.unmount()
  })

  it('single-user mode: not offered while no workspace exists', async () => {
    vi.mocked(fetchWorkspaces).mockResolvedValue([])
    vi.mocked(fetchDocument).mockResolvedValue(doc('d1'))
    const wrapper = await mountDocPage()

    await wrapper.get(hook('document-actions-trigger')).trigger('click')
    expect(wrapper.find(hook('document-actions-new-analysis')).exists()).toBe(true)
    expect(wrapper.find(hook('document-actions-move-workspace')).exists()).toBe(false)
    wrapper.unmount()
  })

  it.each(['oidc', 'fake-oidc'] as const)(
    '%s mode: not offered (Share keeps the workspace field)',
    async (mode) => {
      signIn()
      useAuthStore().mode = mode
      vi.mocked(fetchDocument).mockResolvedValue(doc('d1'))
      const wrapper = await mountDocPage()

      await wrapper.get(hook('document-actions-trigger')).trigger('click')
      expect(wrapper.find(hook('document-actions-move-workspace')).exists()).toBe(false)
      expect(wrapper.find(hook('workspace-share-btn')).exists()).toBe(true)
      wrapper.unmount()
    },
  )
})

describe('library bulk bar: Move', () => {
  async function mountLibrary(documents: Document[]) {
    vi.mocked(fetchDocuments).mockResolvedValue(documents)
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

  it('single-user mode: moves the selected documents and clears the selection', async () => {
    vi.mocked(updateDocumentAccess).mockImplementation(async (id) =>
      doc(id, { workspaceId: 'ws-fin' }),
    )
    const wrapper = await mountLibrary([doc('d1'), doc('d2')])

    await wrapper.get(hook('docs-select-all')).trigger('change')
    await wrapper.get(hook('docs-move-selected')).trigger('click')
    await flushPromises()
    const select = document.body.querySelector(hook('move-workspace-select')) as HTMLSelectElement
    select.value = 'ws-fin'
    select.dispatchEvent(new Event('change'))
    await flushPromises()
    ;(document.body.querySelector(hook('move-workspace-submit')) as HTMLElement).click()
    await flushPromises()

    expect(updateDocumentAccess).toHaveBeenCalledWith('d1', { workspaceId: 'ws-fin' })
    expect(updateDocumentAccess).toHaveBeenCalledWith('d2', { workspaceId: 'ws-fin' })
    expect(wrapper.find(hook('docs-bulk-bar')).exists()).toBe(false)
    wrapper.unmount()
  })

  it('single-user mode: no Move while no workspace exists; sample documents are left out', async () => {
    vi.mocked(fetchWorkspaces).mockResolvedValue([])
    const none = await mountLibrary([doc('d1')])
    await none.get(hook('docs-select-all')).trigger('change')
    expect(none.find(hook('docs-bulk-bar')).exists()).toBe(true)
    expect(none.find(hook('docs-move-selected')).exists()).toBe(false)
    none.unmount()

    vi.mocked(fetchWorkspaces).mockResolvedValue([finance])
    const sample = await mountLibrary([doc('s1', { isSample: true })])
    await sample.get(hook('docs-select-all')).trigger('change')
    expect(sample.find(hook('docs-move-selected')).exists()).toBe(false)
    sample.unmount()
  })

  it.each(['oidc', 'fake-oidc'] as const)('%s mode: the bulk bar has no Move', async (mode) => {
    signIn()
    useAuthStore().mode = mode
    const wrapper = await mountLibrary([doc('d1'), doc('d2')])

    await wrapper.get(hook('docs-select-all')).trigger('change')
    expect(wrapper.find(hook('docs-bulk-bar')).exists()).toBe(true)
    expect(wrapper.find(hook('docs-delete-selected')).exists()).toBe(true)
    expect(wrapper.find(hook('docs-move-selected')).exists()).toBe(false)
    wrapper.unmount()
  })
})
