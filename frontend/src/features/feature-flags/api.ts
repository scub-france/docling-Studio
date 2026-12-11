import { apiFetch } from '@/shared/api/http'

export type ConversionEngine = 'local' | 'remote'
export type DeploymentMode = 'self-hosted' | 'huggingface'
/**
 * What Ask can do on this backend (#462): nothing, point at the sections
 * that speak of a question (`find`), or also write an answer (`answer`).
 */
export type AskLevel = 'off' | 'find' | 'answer'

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
  askLevel?: AskLevel
  // True when a model outside the machine writes the answers (#464): what
  // Ask reads is sent to it. Missing on an older backend, which had none.
  askRemote?: boolean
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
