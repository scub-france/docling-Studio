import type { Permission } from '@/shared/auth'

/** Canonical 11-key permission union accepted by `POST /api/auth/tokens`. */
export const API_KEY_PERMISSIONS: readonly Permission[] = [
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
] as const

export interface ApiKeyPermissionGroup {
  id: 'document' | 'store' | 'settings' | 'mcp' | 'admin'
  labelKey: string
  permissions: readonly Permission[]
}

export const API_KEY_PERMISSION_GROUPS: readonly ApiKeyPermissionGroup[] = [
  {
    id: 'document',
    labelKey: 'apiKeys.permGroup.document',
    permissions: ['document:read', 'document:write', 'document:delete'],
  },
  {
    id: 'store',
    labelKey: 'apiKeys.permGroup.store',
    permissions: ['store:read', 'store:write', 'store:manage'],
  },
  {
    id: 'settings',
    labelKey: 'apiKeys.permGroup.settings',
    permissions: ['settings:read', 'settings:manage'],
  },
  {
    id: 'mcp',
    labelKey: 'apiKeys.permGroup.mcp',
    permissions: ['mcp:read'],
  },
  {
    id: 'admin',
    labelKey: 'apiKeys.permGroup.admin',
    permissions: ['org:manage', 'platform:manage'],
  },
] as const

export interface ApiKeyMetadata {
  id: string
  prefix: string
  keyPrefix: string
  orgId: string
  createdByUserId: string
  allowedPermissions: Permission[]
  name: string
  workspaceId: string | null
  expiresAt: string | null
  revokedAt: string | null
  createdAt: string
  active: boolean
}

export interface ApiKeyCreateInput {
  name: string
  permissions: Permission[]
  expiresAt?: string | null
  workspaceId?: string | null
}

/** One-time creation response including the plaintext `token` (`dsk_...`). */
export interface ApiKeyCreateResponse extends ApiKeyMetadata {
  token: string
}

export type ApiKeyStatus = 'active' | 'revoked' | 'expired'

export function isApiKeyExpired(key: ApiKeyMetadata, nowMs: number = Date.now()): boolean {
  if (!key.expiresAt) return false
  const ts = new Date(key.expiresAt).getTime()
  return Number.isFinite(ts) && ts <= nowMs
}

export function getApiKeyStatus(key: ApiKeyMetadata, nowMs: number = Date.now()): ApiKeyStatus {
  if (key.revokedAt) return 'revoked'
  if (!key.active || isApiKeyExpired(key, nowMs)) return 'expired'
  return 'active'
}
