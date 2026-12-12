import { adminHeaders } from '@/shared/api/adminToken'
import { apiFetch } from '@/shared/api/http'
import type {
  HostedProvider,
  LocalProvider,
  PullStep,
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

/**
 * Download a model into a local runtime, Ollama or Tetra (#470), at the
 * address typed in the panel. `onStep` gets each step of the runtime's
 * NDJSON stream; aborting `signal` stops the download. Resolves with the last
 * step; rejects when the server refuses the request (400, 403) or the
 * connection breaks.
 */
export async function pullModel(
  provider: LocalProvider,
  host: string,
  model: string,
  onStep: (step: PullStep) => void,
  signal?: AbortSignal,
): Promise<PullStep | null> {
  const response = await fetch('/api/config/reasoning/pull', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...adminHeaders() },
    body: JSON.stringify({ provider, host, model }),
    signal,
  })
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? body.detail : ''
    throw new Error(detail ? `${response.status}: ${detail}` : `API error: ${response.status}`)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let last: PullStep | null = null
  const take = (line: string) => {
    if (!line.trim()) return
    last = JSON.parse(line) as PullStep
    onStep(last)
  }
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    lines.forEach(take)
  }
  take(buffer + decoder.decode())
  return last
}
