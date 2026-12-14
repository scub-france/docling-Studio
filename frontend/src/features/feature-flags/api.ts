import { apiFetch } from '@/shared/api/http'
import type { AskLevel } from '@/shared/types'

export type ConversionEngine = 'local' | 'remote'
export type DeploymentMode = 'self-hosted' | 'huggingface'
/**
 * What Ask can do on this backend (#462): nothing, or the level of its panel
 * (point at the sections that speak of a question, or also write an answer).
 */
export type AskAvailability = AskLevel | 'off'

export interface HealthResponse {
  status: string
  version?: string
  engine: ConversionEngine
  deploymentMode?: DeploymentMode
  maxPageCount?: number
  maxFileSizeMb?: number
  ingestionAvailable?: boolean
  reasoningAvailable?: boolean
  // ASK_MODE. Missing on an older backend, which always showed Ask: read as
  // 'visible'.
  askMode?: 'hidden' | 'visible'
  // Missing on a backend older than #462, which answered only when
  // `reasoningAvailable`: read from it.
  askLevel?: AskAvailability
  // Who writes the answers when it is a model outside the machine (#464):
  // "Anthropic" or "OpenAI". What Ask reads is sent to them. Null for a local
  // model; missing on an older backend, which had only those.
  askRemote?: string | null
  // The server has an admin token: changing Settings needs it (#466).
  settingsProtected?: boolean
  // 0.6.1 — Surface master flags (#257). Optional for backward compat:
  // studio defaults to false (production target), rag pipeline to true.
  studioModeEnabled?: boolean
  ragPipelineEnabled?: boolean
  // 0.6.0 — RAG-pipeline sub-flags (#210, renamed in #257). Optional so an
  // older backend image without these fields keeps working: missing → true.
  inspectModeEnabled?: boolean
  linkedModeEnabled?: boolean
  analysisEditorEnabled?: boolean
  // The sample document is offered while the library is empty (#458).
  sampleDocumentEnabled?: boolean
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>('/api/health')
}
