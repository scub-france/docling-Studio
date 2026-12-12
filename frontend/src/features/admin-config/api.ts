import { adminHeaders } from '@/shared/api/adminToken'
import { apiFetch } from '@/shared/api/http'
import type {
  HostedProvider,
  ReasoningConfigUpdate,
  ReasoningConfigView,
  ReasoningProbeResult,
} from './types'

/**
 * Runtime reasoning config API (#317). Env vars are bootstrap defaults; the
 * backend persists overrides in SQLite and rebuilds the reasoning runner in
 * place on every write — no restart involved.
 *
 * Errors (thrown as `Error` by `apiFetch`):
 *  - 400 on invalid values (malformed host URL, empty model, out-of-bounds iterations)
 *  - 403 on a read-only deployment (`DEPLOYMENT_MODE=huggingface`)
 */

/** Effective config + per-field source (`env`/`db`) + diagnostics. */
export function getReasoningConfig(): Promise<ReasoningConfigView> {
  return apiFetch<ReasoningConfigView>('/api/config/reasoning', { headers: adminHeaders() })
}

/** Replace the override set (full-state PUT) and hot-rebuild the runner. */
export function putReasoningConfig(body: ReasoningConfigUpdate): Promise<ReasoningConfigView> {
  return apiFetch<ReasoningConfigView>('/api/config/reasoning', {
    method: 'PUT',
    headers: adminHeaders(),
    body: JSON.stringify(body),
  })
}

/** Drop the persisted overrides — environment defaults become effective again. */
export function resetReasoningConfig(): Promise<ReasoningConfigView> {
  return apiFetch<ReasoningConfigView>('/api/config/reasoning', {
    method: 'DELETE',
    headers: adminHeaders(),
  })
}

/**
 * Probe an Ollama host. An unreachable host resolves normally with
 * `reachable: false` — only a malformed URL rejects (400), or 403 read-only.
 */
export function testReasoningConnection(host: string): Promise<ReasoningProbeResult> {
  return apiFetch<ReasoningProbeResult>('/api/config/reasoning/test', {
    method: 'POST',
    headers: adminHeaders(),
    body: JSON.stringify({ host }),
  })
}

/**
 * Check the key and the model of a hosted provider (#464). Without `apiKey`,
 * the key in effect on the server is checked; `baseUrl` is the address of the
 * `custom` provider (#468), the saved one when absent. A refused key resolves
 * normally with `reachable: false`.
 */
export function testProviderKey(
  provider: HostedProvider,
  model: string,
  apiKey?: string,
  baseUrl?: string,
): Promise<ReasoningProbeResult> {
  return apiFetch<ReasoningProbeResult>('/api/config/reasoning/test-key', {
    method: 'POST',
    headers: adminHeaders(),
    body: JSON.stringify({
      provider,
      model,
      ...(apiKey ? { apiKey } : {}),
      ...(baseUrl ? { baseUrl } : {}),
    }),
  })
}
