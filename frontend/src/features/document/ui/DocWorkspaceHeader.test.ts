// @vitest-environment jsdom
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { useAuthStore } from '@/features/auth'
import { appLocale } from '@/shared/appConfig'
import type { Document } from '@/shared/types'
import DocWorkspaceHeader from './DocWorkspaceHeader.vue'

function makeDoc(extra: Partial<Document> = {}): Document {
  return {
    id: 'doc-1',
    filename: 'contract.pdf',
    contentType: 'application/pdf',
    fileSize: 1000,
    pageCount: 3,
    createdAt: '2026-12-01T10:00:00Z',
    lifecycleState: 'Parsed',
    lifecycleStateAt: null,
    canManageAccess: true,
    ...extra,
  }
}

function mountHeader(doc: Document) {
  return mount(DocWorkspaceHeader, {
    props: { doc },
    global: { stubs: { RouterLink: RouterLinkStub, DocumentShareModal: true } },
  })
}

describe('DocWorkspaceHeader in single-user vs signed-in modes', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
  })

  it('single-user mode: no Share button and no visibility badge', async () => {
    expect(useAuthStore().isSingleUser).toBe(true)
    const wrapper = mountHeader(makeDoc({ visibility: 'private' }))
    await flushPromises()

    expect(wrapper.find('[data-e2e="workspace-share-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="visibility-badge-private"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="visibility-badge-org"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('contract.pdf')
  })

  it.each(['oidc', 'fake-oidc'] as const)(
    '%s mode: Share button and visibility badges are shown as before',
    async (mode) => {
      useAuthStore().mode = mode
      const priv = mountHeader(makeDoc({ visibility: 'private' }))
      await flushPromises()
      expect(priv.find('[data-e2e="workspace-share-btn"]').exists()).toBe(true)
      expect(priv.find('[data-e2e="visibility-badge-private"]').exists()).toBe(true)
      priv.unmount()

      const org = mountHeader(makeDoc({ visibility: 'org' }))
      await flushPromises()
      expect(org.find('[data-e2e="visibility-badge-org"]').exists()).toBe(true)
      org.unmount()
    },
  )
})
