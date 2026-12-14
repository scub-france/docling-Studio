import { adminFetch, adminFetchStream } from '@/shared/api/adminFetch'
import { readApiError } from '@/shared/api/http'
import { readTextLines } from '@/shared/api/textStream'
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
 * Errors (thrown as `Error` by `apiFetch`, which `adminFetch` wraps):
 *  - 400 on invalid values (malformed host URL, empty model, out-of-bounds iterations)
 *  - 403 on a read-only deployment (`DEPLOYMENT_MODE=huggingface`)
 */

/** Effective config + per-field source (`env`/`db`) + diagnostics. */
export function getReasoningConfig(): Promise<ReasoningConfigView> {
  return adminFetch<ReasoningConfigView>('/api/config/reasoning')
}

/** Replace the override set (full-state PUT) and hot-rebuild the runner. */
export function putReasoningConfig(body: ReasoningConfigUpdate): Promise<ReasoningConfigView> {
  return adminFetch<ReasoningConfigView>('/api/config/reasoning', {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

/** Drop the persisted overrides — environment defaults become effective again. */
export function resetReasoningConfig(): Promise<ReasoningConfigView> {
  return adminFetch<ReasoningConfigView>('/api/config/reasoning', { method: 'DELETE' })
}

/**
 * Probe an Ollama host. An unreachable host resolves normally with
 * `reachable: false` — only a malformed URL rejects (400), or 403 read-only.
 */
export function testReasoningConnection(host: string): Promise<ReasoningProbeResult> {
  return adminFetch<ReasoningProbeResult>('/api/config/reasoning/test', {
    method: 'POST',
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
  return adminFetch<ReasoningProbeResult>('/api/config/reasoning/test-key', {
    method: 'POST',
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
  request: { provider: LocalProvider; host: string; model: string },
  onStep: (step: PullStep) => void,
  signal?: AbortSignal,
): Promise<PullStep | null> {
  const { provider, host, model } = request
  const response = await adminFetchStream('/api/config/reasoning/pull', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, host, model }),
    signal,
  })
  if (!response.ok || !response.body) throw await readApiError(response)
  let last: PullStep | null = null
  await readTextLines(response.body, (line) => {
    if (!line.trim()) return
    last = JSON.parse(line) as PullStep
    onStep(last)
  })
  return last
}
