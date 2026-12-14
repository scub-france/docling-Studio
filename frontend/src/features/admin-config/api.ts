import { adminFetch, adminFetchStream } from '@/shared/api/adminFetch'
import { readApiError } from '@/shared/api/http'
import { readTextLines } from '@/shared/api/textStream'
import type {
  HostedProvider,
  LocalProvider,
  PullStep,
  AskModelConfigUpdate,
  AskModelConfigView,
  AskModelProbeResult,
} from './types'

/**
 * The Ask model config API (#317): the model that writes Ask's answers. Env
 * vars are bootstrap defaults; the backend persists overrides in SQLite and
 * rebuilds the chat model in place on every write — no restart involved.
 *
 * Errors (thrown as `Error` by `apiFetch`, which `adminFetch` wraps):
 *  - 400 on invalid values (malformed host URL, empty model)
 *  - 403 on a read-only deployment (`DEPLOYMENT_MODE=huggingface`)
 */

/** Effective config + per-field source (`env`/`db`) + diagnostics. */
export function getAskModelConfig(): Promise<AskModelConfigView> {
  return adminFetch<AskModelConfigView>('/api/config/ask')
}

/** Replace the override set (full-state PUT) and hot-rebuild the chat model. */
export function putAskModelConfig(body: AskModelConfigUpdate): Promise<AskModelConfigView> {
  return adminFetch<AskModelConfigView>('/api/config/ask', {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

/** Drop the persisted overrides — environment defaults become effective again. */
export function resetAskModelConfig(): Promise<AskModelConfigView> {
  return adminFetch<AskModelConfigView>('/api/config/ask', { method: 'DELETE' })
}

/**
 * Probe a local runtime, Ollama or Tetra, at `host`. An unreachable host resolves normally with
 * `reachable: false` — only a malformed URL rejects (400), or 403 read-only.
 */
export function testLocalRuntime(host: string): Promise<AskModelProbeResult> {
  return adminFetch<AskModelProbeResult>('/api/config/ask/test', {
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
): Promise<AskModelProbeResult> {
  return adminFetch<AskModelProbeResult>('/api/config/ask/test-key', {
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
  const response = await adminFetchStream('/api/config/ask/pull', {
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
