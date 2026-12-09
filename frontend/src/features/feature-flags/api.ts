import { apiFetch } from '@/shared/api/http'

export type ConversionEngine = 'local' | 'remote'
export type DeploymentMode = 'self-hosted' | 'huggingface'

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
