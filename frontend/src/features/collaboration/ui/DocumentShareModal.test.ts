// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import type { Document } from '@/shared/types'
import { useAuthStore } from '@/features/auth'
import { useCollaborationStore } from '../store'
import type { DocumentShare, OrgMember, Workspace } from '../types'
import DocumentShareModal from './DocumentShareModal.vue'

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
  fetchShareLinks: vi.fn(async () => []),
  createShareLink: vi.fn(),
  revokeShareLink: vi.fn(),
  shareLinkUrl: vi.fn((token: string) => `http://app.test/share-link#${token}`),
  fetchGroups: vi.fn().mockResolvedValue([]),
}))

import * as api from '../api'

function makeDoc(overrides: Partial<Document> = {}): Document {
  return {
    id: 'doc-1',
    filename: 'contract.pdf',
    contentType: 'application/pdf',
    fileSize: 2048,
    pageCount: 5,
    createdAt: '2026-12-01T10:00:00Z',
    lifecycleState: 'Parsed',
    lifecycleStateAt: null,
    visibility: 'org',
    workspaceId: null,
    canEdit: true,
    canDelete: true,
    canManageAccess: true,
    ...overrides,
  }
}

const workspacesFixture: Workspace[] = [
  {
    id: 'ws-legal',
    name: 'Legal',
    slug: 'legal',
    description: null,
    visibility: 'restricted',
    createdByUserId: 'usr_alice',
    createdAt: '2026-12-01T10:00:00Z',
    documentCount: 3,
    memberRole: 'admin',
    canWrite: true,
    canManage: true,
  },
]

const orgMembersFixture: OrgMember[] = [
  {
    userId: 'usr_claire',
    email: 'claire@acme.test',
    displayName: 'Claire Viewer',
    roles: ['viewer'],
    lastSeenAt: '2026-12-01T10:00:00Z',
  },
]

const existingShare: DocumentShare = {
  id: 'sh-1',
  documentId: 'doc-1',
  userId: 'usr_bob',
  email: 'bob@acme.test',
  displayName: 'Bob Editor',
  role: 'viewer',
  grantedByUserId: 'usr_alice',
  createdAt: '2026-12-01T10:00:00Z',
}

const q = (selector: string) => document.body.querySelector(selector) as HTMLElement | null

describe('DocumentShareModal', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(api.fetchWorkspaces).mockResolvedValue(workspacesFixture)
    vi.mocked(api.fetchDocumentShares).mockResolvedValue([existingShare])
    vi.mocked(api.searchOrgMembers).mockResolvedValue(orgMembersFixture)
  })

  it('shows the share-link section only when sign-in is on', async () => {
    vi.mocked(api.fetchShareLinks).mockResolvedValue([])
    const disabled = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()
    expect(q('[data-e2e="share-links-section"]')).toBeNull()
    disabled.unmount()

    useAuthStore().mode = 'fake-oidc'
    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()
    expect(q('[data-e2e="share-links-section"]')).not.toBeNull()
    expect(api.fetchShareLinks).toHaveBeenCalledWith('doc-1')
    wrapper.unmount()
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('toggles visibility, moves workspace, and emits updated documents', async () => {
    const doc = makeDoc()
    vi.mocked(api.updateDocumentAccess)
      .mockResolvedValueOnce(makeDoc({ visibility: 'private' }))
      .mockResolvedValueOnce(makeDoc({ visibility: 'private', workspaceId: 'ws-legal' }))

    const wrapper = mount(DocumentShareModal, {
      props: { doc },
      attachTo: document.body,
    })
    await flushPromises()

    q('[data-e2e="doc-visibility-private"]')?.click()
    await flushPromises()

    expect(api.updateDocumentAccess).toHaveBeenCalledWith('doc-1', { visibility: 'private' })
    expect(wrapper.emitted('updated')?.[0][0]).toMatchObject({ visibility: 'private' })

    const select = q('[data-e2e="doc-workspace-select"]') as HTMLSelectElement
    select.value = 'ws-legal'
    select.dispatchEvent(new Event('change'))
    await flushPromises()

    expect(api.updateDocumentAccess).toHaveBeenCalledWith('doc-1', { workspaceId: 'ws-legal' })
    expect(wrapper.emitted('updated')?.[1][0]).toMatchObject({ workspaceId: 'ws-legal' })
    wrapper.unmount()
  })

  it('picks a teammate from autocomplete, invites an arbitrary email, changes role, and revokes', async () => {
    const claireShare: DocumentShare = {
      id: 'sh-2',
      documentId: 'doc-1',
      userId: 'usr_claire',
      email: 'claire@acme.test',
      displayName: 'Claire Viewer',
      role: 'editor',
      grantedByUserId: 'usr_alice',
      createdAt: '2026-12-01T11:00:00Z',
    }
    const pendingShare: DocumentShare = {
      id: 'sh-3',
      documentId: 'doc-1',
      userId: null,
      email: 'external@partner.test',
      displayName: null,
      role: 'viewer',
      grantedByUserId: 'usr_alice',
      createdAt: '2026-12-01T11:05:00Z',
    }
    vi.mocked(api.upsertDocumentShare)
      .mockResolvedValueOnce(claireShare)
      .mockResolvedValueOnce(pendingShare)
      .mockResolvedValueOnce({ ...existingShare, role: 'editor' })
    vi.mocked(api.revokeDocumentShare).mockResolvedValue(undefined)

    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()

    // Focus input -> autocomplete suggestions appear
    const input = q('[data-e2e="share-member-input"]') as HTMLInputElement
    input.dispatchEvent(new Event('focus'))
    await flushPromises()

    expect(api.searchOrgMembers).toHaveBeenCalled()
    q('[data-e2e="share-org-member-option"]')?.click()
    q('[data-e2e="share-role-editor"]')?.click()
    await flushPromises()

    q('[data-e2e="share-add-btn"]')?.click()
    await flushPromises()

    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      userId: 'usr_claire',
      role: 'editor',
    })

    // Arbitrary email invite with viewer role
    input.value = 'external@partner.test'
    input.dispatchEvent(new Event('input'))
    q('[data-e2e="share-role-viewer"]')?.click()
    await flushPromises()

    q('[data-e2e="share-add-btn"]')?.click()
    await flushPromises()

    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      email: 'external@partner.test',
      role: 'viewer',
    })

    // Change existing share role
    const roleSelect = q(
      '[data-e2e="doc-share-row"][data-share-id="sh-1"] [data-e2e="doc-share-role-select"]',
    ) as HTMLSelectElement
    roleSelect.value = 'editor'
    roleSelect.dispatchEvent(new Event('change'))
    await flushPromises()

    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      userId: 'usr_bob',
      role: 'editor',
    })

    // Revoke share
    q('[data-e2e="doc-share-row"][data-share-id="sh-1"] [data-e2e="doc-share-revoke-btn"]')?.click()
    await flushPromises()

    expect(api.revokeDocumentShare).toHaveBeenCalledWith('doc-1', 'sh-1')
    expect(useCollaborationStore().documentShares['doc-1'].some((s) => s.id === 'sh-1')).toBe(false)
    wrapper.unmount()
  })

  it('sends an optional expiry from the date picker and resets it after sharing', async () => {
    vi.mocked(api.fetchDocumentShares).mockResolvedValue([])
    vi.mocked(api.upsertDocumentShare).mockImplementation(async (_docId, payload) => ({
      ...existingShare,
      id: 'sh-new',
      userId: payload.userId ?? null,
      expiresAt: payload.expiresAt ?? null,
      expired: false,
    }))

    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()

    const expiryInput = q('[data-e2e="share-expiry-input"]') as HTMLInputElement
    expect(expiryInput).not.toBeNull()
    expect(expiryInput.type).toBe('date')
    // The picker cannot go before today.
    expect(expiryInput.min).toMatch(/^\d{4}-\d{2}-\d{2}$/)

    const input = q('[data-e2e="share-member-input"]') as HTMLInputElement
    input.dispatchEvent(new Event('focus'))
    await flushPromises()
    q('[data-e2e="share-org-member-option"]')?.click()
    await flushPromises()

    expiryInput.value = '2099-03-15'
    expiryInput.dispatchEvent(new Event('input'))
    await flushPromises()

    q('[data-e2e="share-add-btn"]')?.click()
    await flushPromises()

    // End of the picked day, local time, sent as a UTC ISO instant.
    const expected = new Date('2099-03-15T23:59:59.999').toISOString()
    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      userId: 'usr_claire',
      role: 'viewer',
      expiresAt: expected,
    })
    expect(expiryInput.value).toBe('')

    // The new row shows its expiry.
    const expires = q(
      '[data-e2e="doc-share-row"][data-share-id="sh-new"] [data-e2e="doc-share-expires"]',
    )
    expect(expires?.getAttribute('datetime')).toBe(expected)
    expect(expires?.textContent).toContain('2099')
    wrapper.unmount()
  })

  it('shows expiry and expired state in the share list, and keeps expiry on role change', async () => {
    vi.mocked(api.fetchDocumentShares).mockResolvedValue([
      { ...existingShare, expiresAt: '2099-01-10T12:00:00Z', expired: false },
      {
        ...existingShare,
        id: 'sh-old',
        userId: 'usr_dan',
        email: 'dan@acme.test',
        displayName: 'Dan Former',
        expiresAt: '2020-01-01T00:00:00Z',
        expired: true,
      },
      { ...existingShare, id: 'sh-forever', userId: 'usr_zoe', expiresAt: null, expired: false },
    ])
    vi.mocked(api.upsertDocumentShare).mockResolvedValueOnce({
      ...existingShare,
      role: 'editor',
      expiresAt: '2099-01-10T12:00:00Z',
      expired: false,
    })

    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()

    const row = (id: string) =>
      q(`[data-e2e="doc-share-row"][data-share-id="${id}"]`) as HTMLElement

    expect(row('sh-1').querySelector('[data-e2e="doc-share-expires"]')?.textContent).toContain(
      '2099',
    )
    expect(row('sh-1').querySelector('[data-e2e="doc-share-expired"]')).toBeNull()

    expect(row('sh-old').classList.contains('share-row--expired')).toBe(true)
    expect(row('sh-old').querySelector('[data-e2e="doc-share-expired"]')).not.toBeNull()
    expect(row('sh-old').querySelector('[data-e2e="doc-share-expires"]')).toBeNull()

    expect(row('sh-forever').querySelector('[data-e2e="doc-share-expires"]')).toBeNull()
    expect(row('sh-forever').querySelector('[data-e2e="doc-share-expired"]')).toBeNull()

    // Changing the role omits `expiresAt`, so the backend keeps the current expiry.
    const roleSelect = row('sh-1').querySelector(
      '[data-e2e="doc-share-role-select"]',
    ) as HTMLSelectElement
    roleSelect.value = 'editor'
    roleSelect.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      userId: 'usr_bob',
      role: 'editor',
    })
    wrapper.unmount()
  })

  it('shares with a group from the picker, shows the group chip, and edits its role by groupId', async () => {
    const groupShare: DocumentShare = {
      id: 'sh-g1',
      documentId: 'doc-1',
      userId: null,
      email: null,
      displayName: 'Legal Team',
      role: 'viewer',
      grantedByUserId: 'usr_alice',
      createdAt: '2026-12-01T12:00:00Z',
      granteeType: 'group',
      groupId: 'grp-legal',
      groupName: 'Legal Team',
    }
    vi.mocked(api.fetchGroups).mockResolvedValue([
      { id: 'grp-legal', name: 'Legal Team', memberCount: 3, createdAt: '2026-12-01T09:00:00Z' },
      { id: 'grp-ops', name: 'Ops', memberCount: 1, createdAt: '2026-12-01T09:00:00Z' },
    ])
    vi.mocked(api.upsertDocumentShare)
      .mockResolvedValueOnce(groupShare)
      .mockResolvedValueOnce({ ...groupShare, role: 'editor' })

    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()

    const input = q('[data-e2e="share-member-input"]') as HTMLInputElement
    input.dispatchEvent(new Event('focus'))
    await flushPromises()
    expect(api.fetchGroups).toHaveBeenCalledTimes(1)

    // Typing filters groups by name.
    input.value = 'leg'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    const options = document.body.querySelectorAll('[data-e2e="share-group-option"]')
    expect(options).toHaveLength(1)
    expect(options[0].textContent).toContain('Legal Team')
    ;(options[0] as HTMLElement).click()
    await flushPromises()

    q('[data-e2e="share-add-btn"]')?.click()
    await flushPromises()
    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      groupId: 'grp-legal',
      role: 'viewer',
    })

    const row = q('[data-e2e="doc-share-row"][data-share-id="sh-g1"]')
    expect(row?.textContent).toContain('Legal Team')
    expect(row?.querySelector('[data-e2e="doc-share-group-chip"]')).not.toBeNull()

    // The shared group is no longer offered.
    input.value = ''
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    const remaining = Array.from(
      document.body.querySelectorAll('[data-e2e="share-group-option"]'),
    ).map((el) => el.textContent ?? '')
    expect(remaining.some((text) => text.includes('Legal Team'))).toBe(false)
    expect(remaining.some((text) => text.includes('Ops'))).toBe(true)

    const roleSelect = row?.querySelector('[data-e2e="doc-share-role-select"]') as HTMLSelectElement
    roleSelect.value = 'editor'
    roleSelect.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(api.upsertDocumentShare).toHaveBeenLastCalledWith('doc-1', {
      groupId: 'grp-legal',
      role: 'editor',
    })
    wrapper.unmount()
  })

  it('shares with a group with an expiry and shows the expired state of a group grant', async () => {
    vi.mocked(api.fetchDocumentShares).mockResolvedValue([
      {
        ...existingShare,
        id: 'sh-g-old',
        userId: null,
        email: null,
        displayName: 'Ops',
        granteeType: 'group',
        groupId: 'grp-ops',
        groupName: 'Ops',
        expiresAt: '2020-01-01T00:00:00Z',
        expired: true,
      },
    ])
    vi.mocked(api.fetchGroups).mockResolvedValue([
      { id: 'grp-legal', name: 'Legal Team', memberCount: 3, createdAt: '2026-12-01T09:00:00Z' },
      { id: 'grp-ops', name: 'Ops', memberCount: 1, createdAt: '2026-12-01T09:00:00Z' },
    ])
    vi.mocked(api.upsertDocumentShare).mockImplementation(async (_docId, payload) => ({
      ...existingShare,
      id: 'sh-g-new',
      userId: null,
      email: null,
      displayName: 'Legal Team',
      granteeType: 'group',
      groupId: payload.groupId ?? null,
      groupName: 'Legal Team',
      expiresAt: payload.expiresAt ?? null,
      expired: false,
    }))

    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc() },
      attachTo: document.body,
    })
    await flushPromises()

    const oldRow = q('[data-e2e="doc-share-row"][data-share-id="sh-g-old"]') as HTMLElement
    expect(oldRow.querySelector('[data-e2e="doc-share-group-chip"]')).not.toBeNull()
    expect(oldRow.querySelector('[data-e2e="doc-share-expired"]')).not.toBeNull()
    expect(oldRow.classList.contains('share-row--expired')).toBe(true)

    const input = q('[data-e2e="share-member-input"]') as HTMLInputElement
    input.dispatchEvent(new Event('focus'))
    await flushPromises()
    q('[data-e2e="share-group-option"]')?.click()
    await flushPromises()

    const expiryInput = q('[data-e2e="share-expiry-input"]') as HTMLInputElement
    expiryInput.value = '2099-03-15'
    expiryInput.dispatchEvent(new Event('input'))
    q('[data-e2e="share-add-btn"]')?.click()
    await flushPromises()

    const expected = new Date('2099-03-15T23:59:59.999').toISOString()
    expect(api.upsertDocumentShare).toHaveBeenCalledWith('doc-1', {
      groupId: 'grp-legal',
      role: 'viewer',
      expiresAt: expected,
    })
    const expires = q(
      '[data-e2e="doc-share-row"][data-share-id="sh-g-new"] [data-e2e="doc-share-expires"]',
    )
    expect(expires?.getAttribute('datetime')).toBe(expected)
    wrapper.unmount()
  })

  it('hides sharing controls for sample documents and closes on Escape', async () => {
    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc({ isSample: true }) },
      attachTo: document.body,
    })
    await flushPromises()

    expect(q('[data-e2e="share-sample-notice"]')).not.toBeNull()
    expect(q('[data-e2e="doc-visibility-toggle"]')).toBeNull()
    expect(q('[data-e2e="doc-shares-section"]')).toBeNull()
    expect(api.fetchDocumentShares).not.toHaveBeenCalled()

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('single-user mode: never offers Transfer ownership (there is no one to hand it to)', async () => {
    expect(useAuthStore().isSingleUser).toBe(true)
    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc({ canManageAccess: true }) },
      attachTo: document.body,
    })
    await flushPromises()
    expect(q('[data-e2e="doc-ownership-section"]')).toBeNull()
    expect(q('[data-e2e="share-links-section"]')).toBeNull()
    wrapper.unmount()
  })

  it('allows owner or org admin to transfer ownership and hides control from delegated non-owners', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_eve',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
      displayName: 'Eve Owner',
    }
    vi.mocked(api.searchOrgMembers).mockResolvedValue([
      {
        userId: 'usr_eve',
        email: 'eve@acme.test',
        displayName: 'Eve Owner',
        roles: ['editor'],
        lastSeenAt: '2026-12-01T10:00:00Z',
      },
      ...orgMembersFixture,
    ])
    const transferredDoc = makeDoc({
      createdByUserId: 'usr_claire',
      canManageAccess: false,
    })
    vi.mocked(api.transferDocumentOwner).mockResolvedValueOnce(transferredDoc)

    const wrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc({ createdByUserId: 'usr_eve' }) },
      attachTo: document.body,
    })
    await flushPromises()

    expect(q('[data-e2e="doc-ownership-section"]')).not.toBeNull()
    const ownerInput = q('[data-e2e="doc-owner-input"]') as HTMLInputElement
    ownerInput.dispatchEvent(new Event('focus'))
    await flushPromises()

    // Excludes current owner (usr_eve) from suggestions
    const options = document.body.querySelectorAll('[data-e2e="doc-owner-option"]')
    expect(options).toHaveLength(1)
    ;(options[0] as HTMLElement).click()
    await flushPromises()

    q('[data-e2e="doc-owner-transfer-btn"]')?.click()
    await flushPromises()

    expect(api.transferDocumentOwner).toHaveBeenCalledWith('doc-1', { ownerUserId: 'usr_claire' })
    expect(wrapper.emitted('updated')?.[0][0]).toMatchObject({ createdByUserId: 'usr_claire' })
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()

    // Delegated non-owner workspace admin (canManageAccess: true, but not owner/org-admin)
    const nonOwnerWrapper = mount(DocumentShareModal, {
      props: { doc: makeDoc({ createdByUserId: 'usr_alice', canManageAccess: true }) },
      attachTo: document.body,
    })
    await flushPromises()
    expect(q('[data-e2e="doc-ownership-section"]')).toBeNull()
    nonOwnerWrapper.unmount()
  })
})
