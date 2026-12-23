// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount } from '@vue/test-utils'
import { useAuthStore } from '@/features/auth'
import DocumentActionsMenu from './DocumentActionsMenu.vue'

const hook = (name: string) => `[data-e2e="${name}"]`

describe('DocumentActionsMenu', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('hides the trigger when no mutating actions are permitted', () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = mount(DocumentActionsMenu, { props: { documentId: 'doc-1' } })

    expect(wrapper.find(hook('document-actions-trigger')).exists()).toBe(false)
  })

  it('shows only the menu items granted by principal permissions', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
    }

    const wrapper = mount(DocumentActionsMenu, { props: { documentId: 'doc-1' } })
    await wrapper.get(hook('document-actions-trigger')).trigger('click')

    expect(wrapper.find(hook('document-actions-new-analysis')).exists()).toBe(true)
    expect(wrapper.find(hook('document-actions-import-analysis')).exists()).toBe(true)
    expect(wrapper.find(hook('document-actions-delete')).exists()).toBe(false)
  })

  it('respects per-document canEdit and canDelete overrides', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read'],
    }

    const viewerWithEdit = mount(DocumentActionsMenu, {
      props: { documentId: 'doc-1', canEdit: true, canDelete: false },
    })
    await viewerWithEdit.get(hook('document-actions-trigger')).trigger('click')
    expect(viewerWithEdit.find(hook('document-actions-new-analysis')).exists()).toBe(true)
    expect(viewerWithEdit.find(hook('document-actions-delete')).exists()).toBe(false)

    authStore.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write', 'document:delete'],
    }
    const nonOwnerEditor = mount(DocumentActionsMenu, {
      props: { documentId: 'doc-1', canEdit: true, canDelete: false },
    })
    await nonOwnerEditor.get(hook('document-actions-trigger')).trigger('click')
    expect(nonOwnerEditor.find(hook('document-actions-new-analysis')).exists()).toBe(true)
    expect(nonOwnerEditor.find(hook('document-actions-delete')).exists()).toBe(false)
  })

  it('offers "Move to workspace…" only when asked to, and emits move', async () => {
    const without = mount(DocumentActionsMenu, { props: { documentId: 'doc-1' } })
    await without.get(hook('document-actions-trigger')).trigger('click')
    expect(without.find(hook('document-actions-move-workspace')).exists()).toBe(false)
    without.unmount()

    const wrapper = mount(DocumentActionsMenu, { props: { documentId: 'doc-1', canMove: true } })
    await wrapper.get(hook('document-actions-trigger')).trigger('click')
    await wrapper.get(hook('document-actions-move-workspace')).trigger('click')
    expect(wrapper.emitted('move')).toHaveLength(1)
    expect(wrapper.find(hook('document-actions-move-workspace')).exists()).toBe(false)
  })
})
