// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useApiKeysStore } from './store'
import {
  API_KEY_PERMISSIONS,
  getApiKeyStatus,
  type ApiKeyCreateResponse,
  type ApiKeyMetadata,
} from './types'

vi.mock('./api', () => ({
  listApiKeys: vi.fn(),
  createApiKey: vi.fn(),
  revokeApiKey: vi.fn(),
}))

import * as api from './api'

const activeKey: ApiKeyMetadata = {
  id: 'key_active1',
  prefix: 'dsk',
  keyPrefix: 'dsk_abc12345',
  orgId: 'org-alpha',
  createdByUserId: 'usr_alice',
  allowedPermissions: ['document:read', 'store:write'],
  name: 'CI Pipeline',
  workspaceId: 'ws-1',
  expiresAt: '2099-12-31T23:59:59Z',
  revokedAt: null,
  createdAt: '2026-12-01T10:00:00Z',
  active: true,
}

const revokedKey: ApiKeyMetadata = {
  ...activeKey,
  id: 'key_revoked1',
  keyPrefix: 'dsk_rev99999',
  name: 'Old Runner',
  workspaceId: null,
  revokedAt: '2026-12-10T12:00:00Z',
  active: false,
}

describe('useApiKeysStore', () => {
  const localStorageSetItem = vi.fn()
  const sessionStorageSetItem = vi.fn()

  beforeEach(() => {
    setActivePinia(createPinia())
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
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('exposes the canonical 11-permission union', () => {
    expect(API_KEY_PERMISSIONS).toHaveLength(11)
    expect(new Set(API_KEY_PERMISSIONS)).toEqual(
      new Set([
        'document:read',
        'document:write',
        'document:delete',
        'store:read',
        'store:write',
        'store:manage',
        'settings:read',
        'settings:manage',
        'mcp:read',
        'org:manage',
        'platform:manage',
      ]),
    )
  })

  it('derives active, revoked, and expired statuses accurately', () => {
    const nowMs = Date.parse('2026-12-21T12:00:00Z')
    expect(getApiKeyStatus(activeKey, nowMs)).toBe('active')
    expect(getApiKeyStatus(revokedKey, nowMs)).toBe('revoked')
    expect(
      getApiKeyStatus(
        {
          ...activeKey,
          expiresAt: '2026-12-01T00:00:00Z',
          active: false,
        },
        nowMs,
      ),
    ).toBe('expired')
  })

  it('loads keys and toggles includeRevoked cleanly', async () => {
    vi.mocked(api.listApiKeys)
      .mockResolvedValueOnce([activeKey, revokedKey])
      .mockResolvedValueOnce([activeKey])

    const store = useApiKeysStore()
    await store.load()

    expect(api.listApiKeys).toHaveBeenCalledWith(true)
    expect(store.keys).toHaveLength(2)
    expect(store.activeCount).toBe(1)

    await store.setIncludeRevoked(false)

    expect(api.listApiKeys).toHaveBeenLastCalledWith(false)
    expect(store.includeRevoked).toBe(false)
    expect(store.keys).toEqual([activeKey])
  })

  it('creates a key, keeps token only in memory, and clears it on demand', async () => {
    const created: ApiKeyCreateResponse = {
      ...activeKey,
      id: 'key_new1',
      name: 'Ingest Bot',
      keyPrefix: 'dsk_new12345',
      token: 'dsk_new12345_super_secret_plaintext_value',
    }
    vi.mocked(api.createApiKey).mockResolvedValue(created)

    const store = useApiKeysStore()
    await store.create({
      name: 'Ingest Bot',
      permissions: ['document:read', 'store:write'],
      workspaceId: 'ws-1',
      expiresAt: '2099-12-31T23:59:59Z',
    })

    expect(store.newlyCreatedToken).toBe('dsk_new12345_super_secret_plaintext_value')
    expect(store.newlyCreatedKey?.id).toBe('key_new1')
    expect(store.keys).toHaveLength(1)
    expect('token' in store.keys[0]).toBe(false)
    expect(localStorageSetItem).not.toHaveBeenCalled()
    expect(sessionStorageSetItem).not.toHaveBeenCalled()

    store.clearNewlyCreatedToken()
    expect(store.newlyCreatedToken).toBeNull()
    expect(store.newlyCreatedKey).toBeNull()
  })

  it('updates key in place on revoke when includeRevoked is true, and removes when false', async () => {
    const revokedVersion: ApiKeyMetadata = {
      ...activeKey,
      revokedAt: '2026-12-21T16:00:00Z',
      active: false,
    }
    vi.mocked(api.revokeApiKey).mockResolvedValue(revokedVersion)

    const store = useApiKeysStore()
    store.keys = [activeKey]
    store.includeRevoked = true

    await store.revoke(activeKey.id)
    expect(api.revokeApiKey).toHaveBeenCalledWith(activeKey.id)
    expect(store.keys).toEqual([revokedVersion])
    expect(store.activeCount).toBe(0)

    store.keys = [activeKey]
    store.includeRevoked = false

    await store.revoke(activeKey.id)
    expect(store.keys).toEqual([])
  })

  it('captures load and action errors cleanly and wipes state on reset', async () => {
    vi.mocked(api.listApiKeys).mockRejectedValueOnce(new Error('500: server error'))

    const store = useApiKeysStore()
    await store.load()
    expect(store.loadError).toBe('500: server error')

    store.newlyCreatedToken = 'dsk_temp_secret'
    store.reset()

    expect(store.keys).toEqual([])
    expect(store.loadError).toBeNull()
    expect(store.newlyCreatedToken).toBeNull()
  })
})
