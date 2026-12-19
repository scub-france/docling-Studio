import { apiFetch } from '@/shared/api/http'
import type { AuthConfigResponse, PrincipalView } from '@/shared/auth'

export const DEV_PERSONA_GRANT_TYPE = 'urn:docling-studio:params:oauth:grant-type:dev-persona'

export interface DevPersonaTokenResponse {
  access_token: string
  id_token?: string
  expires_in?: number
}

function isNotFoundError(err: unknown): boolean {
  if (
    err &&
    typeof err === 'object' &&
    'status' in err &&
    (err as { status?: unknown }).status === 404
  ) {
    return true
  }
  if (err instanceof Error) {
    return /^(?:404\b|API error:\s*404\b)/.test(err.message)
  }
  return false
}

export async function fetchAuthConfig(): Promise<AuthConfigResponse> {
  try {
    return await apiFetch<AuthConfigResponse>('/api/auth/config', { skipAuth: true })
  } catch (err) {
    if (isNotFoundError(err)) {
      return { mode: 'disabled' }
    }
    throw err
  }
}

export async function fetchCurrentPrincipal(): Promise<PrincipalView> {
  return apiFetch<PrincipalView>('/api/auth/me')
}

export async function requestDevPersonaToken(
  issuerUrl: string,
  personaId: string,
): Promise<DevPersonaTokenResponse> {
  const tokenUrl = `${issuerUrl.replace(/\/$/, '')}/token`
  return apiFetch<DevPersonaTokenResponse>(tokenUrl, {
    method: 'POST',
    skipAuth: true,
    body: JSON.stringify({
      grant_type: DEV_PERSONA_GRANT_TYPE,
      persona_id: personaId,
    }),
  })
}
