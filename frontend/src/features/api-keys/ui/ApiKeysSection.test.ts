// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuthStore } from '@/features/auth'
import type { Workspace } from '@/features/collaboration'
import SettingsPage from '@/pages/SettingsPage.vue'
import { appLocale } from '@/shared/appConfig'
import { useApiKeysStore } from '../store'
import { API_KEY_PERMISSIONS, type ApiKeyCreateResponse, type ApiKeyMetadata } from '../types'
import ApiKeysSection from './ApiKeysSection.vue'

vi.mock('../api', () => ({
  listApiKeys: vi.fn(),
  createApiKey: vi.fn(),
  revokeApiKey: vi.fn(),
}))

vi.mock('@/features/collaboration/api', () => ({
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
  searchOrgMembers: vi.fn(),
}))

import * as api from '../api'
import * as collabApi from '@/features/collaboration/api'

const workspacesFixture: Workspace[] = [
  {
    id: 'ws-legal',
    name: 'Legal',
    slug: 'legal',
    description: 'Contracts',
    visibility: 'restricted',
    createdByUserId: 'usr_alice',
    createdAt: '2026-12-01T10:00:00Z',
    documentCount: 3,
    memberRole: 'admin',
    canWrite: true,
    canManage: true,
  },
  {
    id: 'ws-finance',
    name: 'Finance',
    slug: 'finance',
    description: null,
    visibility: 'org',
    createdByUserId: 'usr_alice',
    createdAt: '2026-12-01T10:00:00Z',
    documentCount: 5,
    memberRole: 'admin',
    canWrite: true,
    canManage: true,
  },
]

const keysFixture: ApiKeyMetadata[] = [
  {
    id: 'key_1',
    prefix: 'dsk',
    keyPrefix: 'dsk_1111aaaa',
    orgId: 'org-alpha',
    createdByUserId: 'usr_alice',
    allowedPermissions: ['document:read', 'store:write'],
    name: 'Legal Ingest Bot',
    workspaceId: 'ws-legal',
    expiresAt: '2099-06-30T23:59:59Z',
    revokedAt: null,
    createdAt: '2026-12-01T10:00:00Z',
    active: true,
  },
  {
    id: 'key_2',
    prefix: 'dsk',
    keyPrefix: 'dsk_2222bbbb',
    orgId: 'org-alpha',
    createdByUserId: 'usr_alice',
    allowedPermissions: ['document:read'],
    name: 'Legacy CLI',
    workspaceId: null,
    expiresAt: null,
    revokedAt: '2026-12-10T09:00:00Z',
    createdAt: '2026-11-15T08:00:00Z',
    active: false,
  },
]

const q = (selector: string) => document.body.querySelector(selector) as HTMLElement | null

function setAdminPrincipal(): void {
  const auth = useAuthStore()
  auth.mode = 'oidc'
  auth.principal = {
    userId: 'usr_alice',
    orgId: 'org-alpha',
    roles: ['admin'],
    permissions: [
      'document:read',
      'document:write',
      'document:delete',
      'store:read',
      'store:write',
      'store:manage',
      'settings:read',
      'settings:manage',
      'org:manage',
    ],
  }
}

function setViewerPrincipal(): void {
  const auth = useAuthStore()
  auth.mode = 'oidc'
  auth.principal = {
    userId: 'usr_bob',
    orgId: 'org-alpha',
    roles: ['viewer'],
    permissions: ['document:read', 'store:read', 'settings:read'],
  }
}

describe('ApiKeysSection & SettingsPage gating', () => {
  const localStorageSetItem = vi.fn()
  const sessionStorageSetItem = vi.fn()

  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
    vi.clearAllMocks()
    vi.stubGlobal('localStorage', {
      getItem: vi.fn(() => null),
      setItem: localStorageSetItem,
      removeItem: vi.fn(),
      clear: vi.fn(),
      length: 0,
    })
    vi.stubGlobal('sessionStorage', {
      getItem: vi.fn(() => null),
      setItem: sessionStorageSetItem,
      removeItem: vi.fn(),
      clear: vi.fn(),
      length: 0,
    })
    vi.mocked(api.listApiKeys).mockResolvedValue(keysFixture)
    vi.mocked(collabApi.fetchWorkspaces).mockResolvedValue(workspacesFixture)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    document.body.innerHTML = ''
  })

  it('hides ApiKeysSection and makes zero /api/auth/tokens requests without org:manage', async () => {
    setViewerPrincipal()

    const sectionWrapper = mount(ApiKeysSection)
    await flushPromises()

    expect(sectionWrapper.find('[data-e2e="api-keys-section"]').exists()).toBe(false)
    expect(api.listApiKeys).not.toHaveBeenCalled()
    expect(collabApi.fetchWorkspaces).not.toHaveBeenCalled()
    sectionWrapper.unmount()

    const pageWrapper = mount(SettingsPage, {
      global: {
        stubs: {
          SettingsPanel: true,
        },
      },
    })
    await flushPromises()

    expect(pageWrapper.find('[data-e2e="api-keys-section"]').exists()).toBe(false)
    expect(api.listApiKeys).not.toHaveBeenCalled()
    pageWrapper.unmount()
  })

  it('renders ApiKeysSection inside SettingsPage for org:manage admins and lists keys with metadata', async () => {
    setAdminPrincipal()

    const wrapper = mount(SettingsPage, {
      global: {
        stubs: {
          SettingsPanel: true,
        },
      },
    })
    await flushPromises()

    expect(api.listApiKeys).toHaveBeenCalledWith(true)
    expect(collabApi.fetchWorkspaces).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-e2e="api-keys-section"]').exists()).toBe(true)
    expect(wrapper.get('[data-e2e="api-keys-active-count"]').text()).toContain('1 active')

    const rows = wrapper.findAll('[data-e2e="api-key-row"]')
    expect(rows).toHaveLength(2)

    // First row: active, workspace-pinned to Legal
    expect(rows[0].get('[data-e2e="api-key-name"]').text()).toBe('Legal Ingest Bot')
    expect(rows[0].get('[data-e2e="api-key-prefix"]').text()).toBe('dsk_1111aaaa…')
    expect(rows[0].get('[data-e2e="api-key-status"]').attributes('data-status')).toBe('active')
    expect(rows[0].get('[data-e2e="api-key-scope"]').text()).toBe('Legal')
    expect(rows[0].findAll('[data-e2e="api-key-permission-badge"]').map((n) => n.text())).toEqual([
      'document:read',
      'store:write',
    ])

    // Second row: revoked, org-wide, no revoke button
    expect(rows[1].get('[data-e2e="api-key-name"]').text()).toBe('Legacy CLI')
    expect(rows[1].get('[data-e2e="api-key-status"]').attributes('data-status')).toBe('revoked')
    expect(rows[1].get('[data-e2e="api-key-scope"]').text()).toBe('Org-wide')
    expect(rows[1].find('[data-e2e="api-key-revoke-btn"]').exists()).toBe(false)

    wrapper.unmount()
  })

  it('single-user mode: shows the not-enforced notice on API keys and hides Groups in Settings', async () => {
    const auth = useAuthStore()
    auth.mode = 'disabled'
    auth.principal = { userId: 'system', orgId: 'default', roles: [] }

    const wrapper = mount(SettingsPage, {
      global: { stubs: { SettingsPanel: true, GroupsSection: true } },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="api-keys-section"]').exists()).toBe(true)
    expect(wrapper.get('[data-e2e="api-keys-single-user-notice"]').text()).toContain(
      'Keys created here are not checked',
    )
    expect(wrapper.find('[data-e2e="api-keys-create-btn"]').exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'GroupsSection' }).exists()).toBe(false)
    wrapper.unmount()
  })

  it('single-user notice is translated in French', async () => {
    appLocale.value = 'fr'
    const auth = useAuthStore()
    auth.mode = 'disabled'
    auth.principal = { userId: 'system', orgId: 'default', roles: [] }

    const wrapper = mount(ApiKeysSection)
    await flushPromises()

    expect(wrapper.get('[data-e2e="api-keys-single-user-notice"]').text()).toContain(
      "L'authentification est désactivée",
    )
    wrapper.unmount()
  })

  it('oidc mode: no single-user notice and Groups stays in Settings for org:manage', async () => {
    setAdminPrincipal()

    const wrapper = mount(SettingsPage, {
      global: { stubs: { SettingsPanel: true, GroupsSection: true } },
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="api-keys-section"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="api-keys-single-user-notice"]').exists()).toBe(false)
    expect(wrapper.findComponent({ name: 'GroupsSection' }).exists()).toBe(true)
    wrapper.unmount()
  })

  it('toggles showing/hiding revoked keys via includeRevoked query param', async () => {
    setAdminPrincipal()
    vi.mocked(api.listApiKeys)
      .mockResolvedValueOnce(keysFixture)
      .mockResolvedValueOnce([keysFixture[0]])

    const wrapper = mount(ApiKeysSection)
    await flushPromises()

    expect(wrapper.findAll('[data-e2e="api-key-row"]')).toHaveLength(2)

    const toggle = wrapper.get('[data-e2e="api-keys-include-revoked"]')
    await toggle.setValue(false)
    await flushPromises()

    expect(api.listApiKeys).toHaveBeenLastCalledWith(false)
    expect(wrapper.findAll('[data-e2e="api-key-row"]')).toHaveLength(1)
    wrapper.unmount()
  })

  it('creates a workspace-pinned key, reveals plaintext token once with copy, and wipes secret on close', async () => {
    setAdminPrincipal()
    const createdResponse: ApiKeyCreateResponse = {
      id: 'key_created',
      prefix: 'dsk',
      keyPrefix: 'dsk_9999zzzz',
      orgId: 'org-alpha',
      createdByUserId: 'usr_alice',
      allowedPermissions: ['document:read', 'document:write'],
      name: 'Finance Sync',
      workspaceId: 'ws-finance',
      expiresAt: '2099-03-15T23:59:59Z',
      revokedAt: null,
      createdAt: '2026-12-21T16:00:00Z',
      active: true,
      token: 'dsk_9999zzzz_one_time_secret_token_value',
    }
    vi.mocked(api.createApiKey).mockResolvedValue(createdResponse)

    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })

    const wrapper = mount(ApiKeysSection, { attachTo: document.body })
    await flushPromises()

    // Open create modal
    await wrapper.get('[data-e2e="api-keys-create-btn"]').trigger('click')
    await flushPromises()

    // Verify all 11 canonical permission checkboxes are rendered
    for (const perm of API_KEY_PERMISSIONS) {
      expect(q(`[data-e2e="api-key-perm-${perm}"]`)).not.toBeNull()
    }

    // Submit disabled until name and >=1 permission selected
    const submitBtn = q('[data-e2e="api-key-submit-btn"]') as HTMLButtonElement
    expect(submitBtn.disabled).toBe(true)

    // Fill name, select Finance workspace, check 2 permissions, set expiry date
    const nameInput = q('[data-e2e="api-key-name-input"]') as HTMLInputElement
    nameInput.value = 'Finance Sync'
    nameInput.dispatchEvent(new Event('input'))

    const wsSelect = q('[data-e2e="api-key-workspace-select"]') as HTMLSelectElement
    wsSelect.value = 'ws-finance'
    wsSelect.dispatchEvent(new Event('change'))

    const readCb = q('[data-e2e="api-key-perm-document:read"]') as HTMLInputElement
    readCb.checked = true
    readCb.dispatchEvent(new Event('change'))

    const writeCb = q('[data-e2e="api-key-perm-document:write"]') as HTMLInputElement
    writeCb.checked = true
    writeCb.dispatchEvent(new Event('change'))

    const expiresInput = q('[data-e2e="api-key-expires-input"]') as HTMLInputElement
    expiresInput.value = '2099-03-15'
    expiresInput.dispatchEvent(new Event('input'))
    await flushPromises()

    expect(submitBtn.disabled).toBe(false)

    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()

    expect(api.createApiKey).toHaveBeenCalledWith({
      name: 'Finance Sync',
      permissions: ['document:read', 'document:write'],
      workspaceId: 'ws-finance',
      expiresAt: '2099-03-15T23:59:59Z',
    })

    // One-time reveal step displays warning + exact token
    expect(q('[data-e2e="api-key-secret-reveal"]')).not.toBeNull()
    expect(q('[data-e2e="api-key-secret-warning"]')).not.toBeNull()
    expect(q('[data-e2e="api-key-secret-value"]')?.textContent).toBe(
      'dsk_9999zzzz_one_time_secret_token_value',
    )
    expect(q('[data-e2e="api-key-reveal-scope"]')?.textContent?.trim()).toBe('Finance')

    // Copy to clipboard works
    q('[data-e2e="api-key-copy-btn"]')?.click()
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('dsk_9999zzzz_one_time_secret_token_value')

    // Verify zero persistence to Web Storage
    expect(localStorageSetItem).not.toHaveBeenCalled()
    expect(sessionStorageSetItem).not.toHaveBeenCalled()

    // Closing dialog immediately wipes plaintext secret from reactive store state
    const store = useApiKeysStore()
    expect(store.newlyCreatedToken).toBe('dsk_9999zzzz_one_time_secret_token_value')

    q('[data-e2e="api-key-secret-done-btn"]')?.click()
    await flushPromises()

    expect(q('[data-e2e="api-key-create-modal"]')).toBeNull()
    expect(store.newlyCreatedToken).toBeNull()
    expect(store.newlyCreatedKey).toBeNull()

    // New key metadata is in the list (without secret)
    const createdRow = wrapper.get('[data-e2e="api-key-row"][data-key-id="key_created"]')
    expect(createdRow.get('[data-e2e="api-key-name"]').text()).toBe('Finance Sync')
    expect(createdRow.get('[data-e2e="api-key-scope"]').text()).toBe('Finance')

    wrapper.unmount()
  })

  it('requires confirmation before revoking a key and updates row status on confirm', async () => {
    setAdminPrincipal()
    const revoked: ApiKeyMetadata = {
      ...keysFixture[0],
      revokedAt: '2026-12-21T16:15:00Z',
      active: false,
    }
    vi.mocked(api.revokeApiKey).mockResolvedValue(revoked)

    const wrapper = mount(ApiKeysSection)
    await flushPromises()

    const row = wrapper.get('[data-e2e="api-key-row"][data-key-id="key_1"]')

    // Click Revoke -> shows inline confirmation, does not call DELETE yet
    await row.get('[data-e2e="api-key-revoke-btn"]').trigger('click')
    expect(row.find('[data-e2e="api-key-revoke-confirm-box"]').exists()).toBe(true)
    expect(api.revokeApiKey).not.toHaveBeenCalled()

    // Cancel dismisses confirmation without calling DELETE
    await row.get('[data-e2e="api-key-revoke-cancel"]').trigger('click')
    expect(row.find('[data-e2e="api-key-revoke-confirm-box"]').exists()).toBe(false)
    expect(api.revokeApiKey).not.toHaveBeenCalled()

    // Confirm revokes the key
    await row.get('[data-e2e="api-key-revoke-btn"]').trigger('click')
    await row.get('[data-e2e="api-key-revoke-confirm"]').trigger('click')
    await flushPromises()

    expect(api.revokeApiKey).toHaveBeenCalledWith('key_1')
    expect(row.get('[data-e2e="api-key-status"]').attributes('data-status')).toBe('revoked')
    expect(row.find('[data-e2e="api-key-revoke-btn"]').exists()).toBe(false)

    wrapper.unmount()
  })

  it('wipes plaintext secret when closing reveal modal via Escape key', async () => {
    setAdminPrincipal()
    vi.mocked(api.createApiKey).mockResolvedValue({
      ...keysFixture[0],
      id: 'key_esc',
      name: 'Temp Key',
      token: 'dsk_esc_secret_should_disappear',
    })

    const wrapper = mount(ApiKeysSection, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('[data-e2e="api-keys-create-btn"]').trigger('click')
    await flushPromises()

    const nameInput = q('[data-e2e="api-key-name-input"]') as HTMLInputElement
    nameInput.value = 'Temp Key'
    nameInput.dispatchEvent(new Event('input'))

    const readCb = q('[data-e2e="api-key-perm-document:read"]') as HTMLInputElement
    readCb.checked = true
    readCb.dispatchEvent(new Event('change'))
    await flushPromises()

    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()

    const store = useApiKeysStore()
    expect(store.newlyCreatedToken).toBe('dsk_esc_secret_should_disappear')

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()

    expect(q('[data-e2e="api-key-create-modal"]')).toBeNull()
    expect(store.newlyCreatedToken).toBeNull()
    expect(store.newlyCreatedKey).toBeNull()
    wrapper.unmount()
  })

  it('resets store and hides section if caller loses org:manage permission', async () => {
    setAdminPrincipal()

    const wrapper = mount(ApiKeysSection)
    await flushPromises()

    const store = useApiKeysStore()
    expect(store.keys).toHaveLength(2)
    expect(api.listApiKeys).toHaveBeenCalledTimes(1)

    setViewerPrincipal()
    await flushPromises()

    expect(wrapper.find('[data-e2e="api-keys-section"]').exists()).toBe(false)
    expect(store.keys).toEqual([])
    expect(store.newlyCreatedToken).toBeNull()
    expect(api.listApiKeys).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
