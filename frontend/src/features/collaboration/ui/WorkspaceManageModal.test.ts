// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { useAuthStore } from '@/features/auth'
import { useCollaborationStore } from '../store'
import type { OrgMember, Workspace, WorkspaceMember } from '../types'
import WorkspaceManageModal from './WorkspaceManageModal.vue'

vi.mock('../api', () => ({
  fetchWorkspaces: vi.fn(),
  createWorkspace: vi.fn(),
  updateWorkspace: vi.fn(),
  deleteWorkspace: vi.fn(),
  fetchWorkspaceMembers: vi.fn(),
  addWorkspaceMember: vi.fn(),
  removeWorkspaceMember: vi.fn(),
  fetchDocumentShares: vi.fn(),
  upsertDocumentShare: vi.fn(),
  revokeDocumentShare: vi.fn(),
  updateDocumentAccess: vi.fn(),
  transferDocumentOwner: vi.fn(),
  transferWorkspaceOwner: vi.fn(),
  searchOrgMembers: vi.fn(),
  fetchGroups: vi.fn().mockResolvedValue([]),
}))

import * as api from '../api'

const wsFixture: Workspace = {
  id: 'ws-1',
  name: 'Finance',
  slug: 'finance',
  description: 'Quarterly filings',
  visibility: 'org',
  createdByUserId: 'usr_alice',
  createdAt: '2026-12-01T10:00:00Z',
  documentCount: 4,
  memberRole: 'admin',
  canWrite: true,
  canManage: true,
}

const existingMember: WorkspaceMember = {
  id: 'wm-1',
  workspaceId: 'ws-1',
  userId: 'usr_bob',
  email: 'bob@acme.test',
  displayName: 'Bob Editor',
  role: 'editor',
  addedByUserId: 'usr_alice',
  createdAt: '2026-12-01T10:00:00Z',
}

const orgMembersFixture: OrgMember[] = [
  {
    userId: 'usr_claire',
    email: 'claire@acme.test',
    displayName: 'Claire Analyst',
    roles: ['viewer'],
    lastSeenAt: '2026-12-01T10:00:00Z',
  },
]

const q = (selector: string) => document.body.querySelector(selector) as HTMLElement | null

describe('WorkspaceManageModal', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(api.fetchWorkspaceMembers).mockResolvedValue([existingMember])
    vi.mocked(api.searchOrgMembers).mockResolvedValue(orgMembersFixture)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('creates a restricted workspace and emits created + close', async () => {
    // Visibility and members only exist with real users; single-user mode hides them.
    useAuthStore().mode = 'oidc'
    const created: Workspace = {
      ...wsFixture,
      id: 'ws-new',
      name: 'Legal',
      description: 'Contracts',
      visibility: 'restricted',
    }
    vi.mocked(api.createWorkspace).mockResolvedValue(created)

    const wrapper = mount(WorkspaceManageModal, {
      props: { workspace: null },
      attachTo: document.body,
    })
    await flushPromises()

    expect(q('[data-e2e="workspace-members-section"]')).toBeNull()

    const nameInput = q('[data-e2e="workspace-name-input"]') as HTMLInputElement
    nameInput.value = 'Legal'
    nameInput.dispatchEvent(new Event('input'))

    const descInput = q('[data-e2e="workspace-description-input"]') as HTMLTextAreaElement
    descInput.value = 'Contracts'
    descInput.dispatchEvent(new Event('input'))

    q('[data-e2e="workspace-visibility-restricted"]')?.click()
    await flushPromises()

    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()

    expect(api.createWorkspace).toHaveBeenCalledWith({
      name: 'Legal',
      description: 'Contracts',
      visibility: 'restricted',
    })
    expect(wrapper.emitted('created')?.[0][0]).toEqual(created)
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('single-user mode: keeps the workspace as a folder (name, delete) without visibility, members or ownership', async () => {
    expect(useAuthStore().isSingleUser).toBe(true)
    const wrapper = mount(WorkspaceManageModal, {
      props: { workspace: { ...wsFixture, canManage: true } },
      attachTo: document.body,
    })
    await flushPromises()

    expect(q('[data-e2e="workspace-name-input"]')).not.toBeNull()
    expect(q('[data-e2e="workspace-save-btn"]')).not.toBeNull()
    expect(q('[data-e2e="workspace-visibility-toggle"]')).toBeNull()
    expect(q('[data-e2e="workspace-members-section"]')).toBeNull()
    expect(q('[data-e2e="workspace-ownership-section"]')).toBeNull()
    expect(api.fetchWorkspaceMembers).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('oidc mode: shows visibility and members when editing a workspace', async () => {
    useAuthStore().mode = 'oidc'
    const wrapper = mount(WorkspaceManageModal, {
      props: { workspace: wsFixture },
      attachTo: document.body,
    })
    await flushPromises()

    expect(q('[data-e2e="workspace-visibility-toggle"]')).not.toBeNull()
    expect(q('[data-e2e="workspace-members-section"]')).not.toBeNull()
    expect(api.fetchWorkspaceMembers).toHaveBeenCalledWith(wsFixture.id)
    wrapper.unmount()
  })

  it('edits workspace metadata, manages members, and deletes after confirmation', async () => {
    // Visibility and members only exist with real users; single-user mode hides them.
    useAuthStore().mode = 'oidc'
    const store = useCollaborationStore()
    store.workspaces = [wsFixture]

    const updated = { ...wsFixture, name: 'Finance EU', visibility: 'restricted' as const }
    vi.mocked(api.updateWorkspace).mockResolvedValue(updated)
    vi.mocked(api.addWorkspaceMember).mockResolvedValueOnce({
      id: 'wm-2',
      workspaceId: 'ws-1',
      userId: 'usr_claire',
      email: 'claire@acme.test',
      displayName: 'Claire Analyst',
      role: 'admin',
      addedByUserId: 'usr_alice',
      createdAt: '2026-12-01T11:00:00Z',
    })
    vi.mocked(api.removeWorkspaceMember).mockResolvedValue(undefined)
    vi.mocked(api.deleteWorkspace).mockResolvedValue(undefined)
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true)
    vi.stubGlobal('confirm', confirm)

    const wrapper = mount(WorkspaceManageModal, {
      props: { workspace: wsFixture },
      attachTo: document.body,
    })
    await flushPromises()

    // Edit name + toggle restricted
    const nameInput = q('[data-e2e="workspace-name-input"]') as HTMLInputElement
    nameInput.value = 'Finance EU'
    nameInput.dispatchEvent(new Event('input'))
    q('[data-e2e="workspace-visibility-restricted"]')?.click()
    await flushPromises()

    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()

    expect(api.updateWorkspace).toHaveBeenCalledWith('ws-1', {
      name: 'Finance EU',
      description: 'Quarterly filings',
      visibility: 'restricted',
    })
    expect(wrapper.emitted('updated')?.[0][0]).toEqual(updated)

    // Pick teammate from autocomplete and add as admin
    const memberInput = q('[data-e2e="workspace-member-input"]') as HTMLInputElement
    memberInput.dispatchEvent(new Event('focus'))
    await flushPromises()

    q('[data-e2e="workspace-org-member-option"]')?.click()
    const roleSelect = q('[data-e2e="workspace-member-role-select"]') as HTMLSelectElement
    roleSelect.value = 'admin'
    roleSelect.dispatchEvent(new Event('change'))
    await flushPromises()

    q('[data-e2e="workspace-member-add-btn"]')?.click()
    await flushPromises()

    expect(api.addWorkspaceMember).toHaveBeenCalledWith('ws-1', {
      userId: 'usr_claire',
      role: 'admin',
    })

    // Remove existing member
    q(
      '[data-e2e="workspace-member-row"][data-member-id="wm-1"] [data-e2e="workspace-member-remove-btn"]',
    )?.click()
    await flushPromises()

    expect(api.removeWorkspaceMember).toHaveBeenCalledWith('ws-1', 'wm-1')

    // Delete workspace: cancelled first, then confirmed
    q('[data-e2e="workspace-delete-btn"]')?.click()
    await flushPromises()
    expect(api.deleteWorkspace).not.toHaveBeenCalled()

    q('[data-e2e="workspace-delete-btn"]')?.click()
    await flushPromises()
    expect(api.deleteWorkspace).toHaveBeenCalledWith('ws-1')
    expect(wrapper.emitted('deleted')?.[0][0]).toBe('ws-1')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('allows workspace owner or org admin to transfer ownership and hides control from delegated admins', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_alice',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
      displayName: 'Alice Owner',
    }
    vi.mocked(api.searchOrgMembers).mockResolvedValue([
      {
        userId: 'usr_alice',
        email: 'alice@acme.test',
        displayName: 'Alice Owner',
        roles: ['editor'],
        lastSeenAt: '2026-12-01T10:00:00Z',
      },
      ...orgMembersFixture,
    ])
    const transferredWs: Workspace = {
      ...wsFixture,
      createdByUserId: 'usr_claire',
      canManage: false,
    }
    vi.mocked(api.transferWorkspaceOwner).mockResolvedValueOnce(transferredWs)

    const wrapper = mount(WorkspaceManageModal, {
      props: { workspace: wsFixture },
      attachTo: document.body,
    })
    await flushPromises()

    expect(q('[data-e2e="workspace-ownership-section"]')).not.toBeNull()
    const ownerInput = q('[data-e2e="workspace-owner-input"]') as HTMLInputElement
    ownerInput.dispatchEvent(new Event('focus'))
    await flushPromises()

    const options = document.body.querySelectorAll('[data-e2e="workspace-owner-option"]')
    expect(options).toHaveLength(1)
    ;(options[0] as HTMLElement).click()
    await flushPromises()

    q('[data-e2e="workspace-owner-transfer-btn"]')?.click()
    await flushPromises()

    expect(api.transferWorkspaceOwner).toHaveBeenCalledWith('ws-1', { ownerUserId: 'usr_claire' })
    expect(wrapper.emitted('updated')?.[0][0]).toMatchObject({ createdByUserId: 'usr_claire' })
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()

    // Non-owner delegated workspace admin cannot transfer ownership
    authStore.principal = {
      userId: 'usr_bob',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
    }
    const delegatedWrapper = mount(WorkspaceManageModal, {
      props: { workspace: wsFixture },
      attachTo: document.body,
    })
    await flushPromises()
    expect(q('[data-e2e="workspace-ownership-section"]')).toBeNull()
    delegatedWrapper.unmount()
  })
})
