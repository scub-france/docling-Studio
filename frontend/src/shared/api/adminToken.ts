/**
 * The admin token a browser session unlocked Settings with (#466).
 *
 * Kept in `sessionStorage`: it lasts until the tab is closed and is not
 * shared with other tabs. Sent with every call to the runtime settings
 * (`/api/config/*`); the server ignores it when it has no token of its own.
 */
import { STORAGE_KEYS } from '../storage/keys'

export const ADMIN_TOKEN_HEADER = 'X-Admin-Token'

export function readAdminToken(): string | null {
  try {
    return sessionStorage.getItem(STORAGE_KEYS.adminToken)
  } catch {
    return null
  }
}

export function rememberAdminToken(token: string): void {
  try {
    sessionStorage.setItem(STORAGE_KEYS.adminToken, token)
  } catch {
    // sessionStorage unavailable: the token lasts as long as the page
  }
}

export function forgetAdminToken(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEYS.adminToken)
  } catch {
    // nothing to forget
  }
}

/** The header that carries the token, when this session has one. */
export function buildAdminHeaders(): Record<string, string> {
  const token = readAdminToken()
  return token ? { [ADMIN_TOKEN_HEADER]: token } : {}
}
