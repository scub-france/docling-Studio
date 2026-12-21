import { apiFetch } from '@/shared/api/http'
import type { ApiKeyCreateInput, ApiKeyCreateResponse, ApiKeyMetadata } from './types'

export function listApiKeys(includeRevoked = true): Promise<ApiKeyMetadata[]> {
  const query = includeRevoked ? 'true' : 'false'
  return apiFetch<ApiKeyMetadata[]>(`/api/auth/tokens?includeRevoked=${query}`)
}

export function createApiKey(payload: ApiKeyCreateInput): Promise<ApiKeyCreateResponse> {
  return apiFetch<ApiKeyCreateResponse>('/api/auth/tokens', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function revokeApiKey(tokenId: string): Promise<ApiKeyMetadata> {
  return apiFetch<ApiKeyMetadata>(`/api/auth/tokens/${encodeURIComponent(tokenId)}`, {
    method: 'DELETE',
  })
}
