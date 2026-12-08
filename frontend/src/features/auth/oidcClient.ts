import {
  UserManager,
  WebStorageStateStore,
  type User,
  type UserManagerSettings,
} from 'oidc-client-ts'
import type { AuthConfigResponse } from '@/shared/auth'

export const DEFAULT_OIDC_CLIENT_ID = 'docling-studio'
export const DEFAULT_OIDC_SCOPES = ['openid', 'profile', 'email']

export interface OidcClient {
  readonly settings: UserManagerSettings
  startLogin(extraQueryParams?: Record<string, string>): Promise<void>
  completeLoginCallback(callbackUrl?: string): Promise<User>
  logout(): Promise<void>
  getAccessToken(): Promise<string | null>
}

function resolveOrigin(): string {
  if (
    typeof window !== 'undefined' &&
    window.location?.origin &&
    window.location.origin !== 'null'
  ) {
    return window.location.origin
  }
  return 'http://localhost'
}

export function resolveAuthorityUrl(issuerUrl: string, origin = resolveOrigin()): string {
  const trimmed = issuerUrl.trim()
  if (/^https?:\/\//i.test(trimmed)) {
    return trimmed.replace(/\/$/, '')
  }
  return new URL(trimmed, origin).toString().replace(/\/$/, '')
}

export function buildOidcSettings(
  config: AuthConfigResponse,
  origin = resolveOrigin(),
): UserManagerSettings {
  const rawIssuer = config.issuerUrl?.trim() || '/api/fake-oidc'
  const authority = resolveAuthorityUrl(rawIssuer, origin)
  const scopes = config.scopes?.length ? config.scopes : DEFAULT_OIDC_SCOPES

  const sessionStore =
    typeof window !== 'undefined' && window.sessionStorage
      ? new WebStorageStateStore({ store: window.sessionStorage })
      : undefined

  return {
    authority,
    client_id: config.clientId || DEFAULT_OIDC_CLIENT_ID,
    redirect_uri: `${origin}/auth/callback`,
    post_logout_redirect_uri: origin,
    response_type: 'code',
    scope: scopes.join(' '),
    automaticSilentRenew: false,
    ...(sessionStore ? { userStore: sessionStore, stateStore: sessionStore } : {}),
  }
}

export function createOidcClient(config: AuthConfigResponse): OidcClient {
  const settings = buildOidcSettings(config)
  const userManager = new UserManager(settings)

  return {
    settings,
    async startLogin(extraQueryParams?: Record<string, string>): Promise<void> {
      const hasExtra = extraQueryParams && Object.keys(extraQueryParams).length > 0
      await userManager.signinRedirect(hasExtra ? { extraQueryParams } : undefined)
    },
    async completeLoginCallback(callbackUrl?: string): Promise<User> {
      return userManager.signinRedirectCallback(callbackUrl)
    },
    async logout(): Promise<void> {
      await userManager.removeUser()
      await userManager.clearStaleState()
    },
    async getAccessToken(): Promise<string | null> {
      const user = await userManager.getUser()
      if (!user || user.expired || !user.access_token) {
        return null
      }
      return user.access_token
    },
  }
}
