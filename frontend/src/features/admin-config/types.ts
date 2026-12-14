import type { ConfigSource } from '@/shared/types'

export type ReasoningConfigField =
  | 'enabled'
  | 'ollamaHost'
  | 'modelId'
  | 'maxIterations'
  | 'provider'
  | 'customBaseUrl'
  | 'tetraHost'
  | 'tetraModel'

/** The runtimes on a machine of one's own; both speak Ollama's API (#470). */
export const LOCAL_PROVIDERS = ['ollama', 'tetra'] as const
export type LocalProvider = (typeof LOCAL_PROVIDERS)[number]
export const DEFAULT_TETRA_HOST = 'http://localhost:11435'
export const DEFAULT_TETRA_MODEL = 'qwen3:4b'

/**
 * The providers called over the network: what Ask reads is sent to them.
 * Every one but Claude speaks OpenAI's protocol; `custom` is one at an
 * address the admin types.
 */
export const HOSTED_PROVIDERS = [
  'anthropic',
  'openai',
  'mistral',
  'gemini',
  'openrouter',
  'groq',
  'deepseek',
  'custom',
] as const
export type HostedProvider = (typeof HOSTED_PROVIDERS)[number]

/**
 * Who writes Ask's answers (#464, #468, #470): a local model, through Ollama
 * or Tetra, or a hosted one. Derived from the two lists, so a provider is
 * named once.
 */
export type AskProvider = LocalProvider | HostedProvider

export const isLocal = (provider: AskProvider): provider is LocalProvider =>
  (LOCAL_PROVIDERS as readonly AskProvider[]).includes(provider)

/** A local runtime in the form: where it answers and the model it runs. */
export interface LocalRuntimeSettings {
  host: string
  model: string
}

/** A hosted provider as the server holds it: never its key, only where it comes from. */
export interface HostedProviderView {
  model: string
  modelSource: ConfigSource
  /** `db` (saved here), `env` (the server's environment), or null when it has none. */
  keySource: ConfigSource | null
}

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
  /** Absent from a server older than #468. */
  hosted?: Partial<Record<HostedProvider, HostedProviderView>>
  /** The address of the `custom` provider's OpenAI-compatible API; absent from a server older than #468. */
  customBaseUrl?: string
  ollamaHost: string
  modelId: string
  /** Tetra's address and model (#470); absent from a server older than it. */
  tetraHost?: string
  tetraModel?: string
  maxIterations: number
  sources: Record<ReasoningConfigField, ConfigSource>
  providerType: string
  readOnly: boolean
  /** The server has an admin token this session has not brought (#466): read-only until unlocked. */
  locked?: boolean
  diagnostics: ReasoningDiagnostics
}

/** Body of PUT `/api/config/reasoning` — full-state replace by design (§6-B). */
export interface ReasoningConfigUpdate {
  enabled: boolean
  ollamaHost: string
  modelId: string
  maxIterations: number
  provider: AskProvider
  models: Partial<Record<HostedProvider, string>>
  customBaseUrl: string
  tetraHost: string
  tetraModel: string
  /** Write-only, by provider. Absent keeps the saved key, '' forgets it, a value replaces it. */
  apiKeys?: Partial<Record<HostedProvider, string>>
}

/** Outcome of POST `/api/config/reasoning/test` — unreachable is a value, not an error. */
export interface ReasoningProbeResult {
  reachable: boolean
  models: string[]
  error: string | null
}

/** One step of a model download (#470), as the runtime reports it. */
export interface PullStep {
  status: string
  /** Bytes in all and bytes done, while a file comes down. */
  total: number | null
  completed: number | null
  /** Set: the download stopped there. */
  error: string | null
}

/** Bounds mirrored from the backend contract (`domain/app_config.py`). */
export const MAX_ITERATIONS_MIN = 1
export const MAX_ITERATIONS_MAX = 20
