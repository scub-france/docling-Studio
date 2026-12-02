import { apiFetch } from '@/shared/api/http'
import type {
  FeatureFlagAdminView,
  FlagAdminQuery,
  FlagOverrideDeleteParams,
  FlagOverrideUpsertPayload,
} from './types'

function buildQuery(params: Record<string, string | undefined>): string {
  const qs = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') {
      qs.set(key, value)
    }
  }
  const encoded = qs.toString()
  return encoded ? `?${encoded}` : ''
}

export async function fetchFeatureFlagsAdmin(
  query: FlagAdminQuery = {},
): Promise<FeatureFlagAdminView> {
  const suffix = buildQuery({
    scopeType: query.scopeType,
    orgId: query.orgId,
    userId: query.userId,
  })
  return apiFetch<FeatureFlagAdminView>(`/api/config/feature-flags${suffix}`)
}

export async function upsertFeatureFlagOverride(
  payload: FlagOverrideUpsertPayload,
): Promise<FeatureFlagAdminView> {
  return apiFetch<FeatureFlagAdminView>('/api/config/feature-flags/overrides', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      scopeType: payload.scopeType,
      orgId: payload.orgId ?? '',
      userId: payload.userId ?? '',
      flagKey: payload.flagKey,
      value: payload.value,
    }),
  })
}

export async function deleteFeatureFlagOverrides(
  params: FlagOverrideDeleteParams,
): Promise<FeatureFlagAdminView> {
  const suffix = buildQuery({
    scopeType: params.scopeType,
    orgId: params.orgId,
    userId: params.userId,
    flagKey: params.flagKey,
  })
  return apiFetch<FeatureFlagAdminView>(`/api/config/feature-flags/overrides${suffix}`, {
    method: 'DELETE',
  })
}
