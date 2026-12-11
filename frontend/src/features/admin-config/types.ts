import type { ConfigSource } from '@/shared/types'

export type ReasoningConfigField =
  | 'enabled'
  | 'ollamaHost'
  | 'modelId'
  | 'maxIterations'
  | 'provider'
  | 'anthropicModel'

/** Who writes Ask's answers (#464): a local model, or Claude through Anthropic. */
export type AskProvider = 'ollama' | 'anthropic'

/** The Claude models the panel offers; a saved one outside the list stays selectable. */
export const ANTHROPIC_MODELS = ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5']

/** Read-only reasoning-stack diagnostics surfaced by the admin panel (#317). */
export interface ReasoningDiagnostics {
  depsPresent: boolean
  provenance: string
  available: boolean
}

/** Wire shape of GET/PUT/DELETE `/api/config/reasoning`. */
export interface ReasoningConfigView {
  enabled: boolean
  provider: AskProvider
  anthropicModel: string
  /**
   * Where the Anthropic key in effect comes from: saved here (`db`), the
   * server's environment (`env`), or null when there is none. The key itself
   * is never sent back.
   */
  anthropicKeySource: ConfigSource | null
  ollamaHost: string
  modelId: string
  maxIterations: number
  sources: Record<ReasoningConfigField, ConfigSource>
  providerType: string
  readOnly: boolean
  diagnostics: ReasoningDiagnostics
}

/** Body of PUT `/api/config/reasoning` — full-state replace by design (§6-B). */
export interface ReasoningConfigUpdate {
  enabled: boolean
  ollamaHost: string
  modelId: string
  maxIterations: number
  provider: AskProvider
  anthropicModel: string
  /** Write-only. Absent keeps the saved key, '' forgets it, a value replaces it. */
  anthropicApiKey?: string
}

/** Outcome of POST `/api/config/reasoning/test` — unreachable is a value, not an error. */
export interface ReasoningProbeResult {
  reachable: boolean
  models: string[]
  error: string | null
}

/** Bounds mirrored from the backend contract (`domain/app_config.py`). */
export const MAX_ITERATIONS_MIN = 1
export const MAX_ITERATIONS_MAX = 20
