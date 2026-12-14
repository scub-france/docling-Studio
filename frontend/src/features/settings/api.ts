import { ADMIN_TOKEN_HEADER } from '@/shared/api/adminToken'
import { apiFetch } from '@/shared/api/http'

/**
 * Check an admin token with the server (#466): resolves when it unlocks
 * Settings, rejects (401) when it does not.
 */
export async function unlockSettings(token: string): Promise<void> {
  await apiFetch<void>('/api/config/unlock', {
    method: 'POST',
    headers: { [ADMIN_TOKEN_HEADER]: token },
  })
}
