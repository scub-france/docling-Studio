import type {
  Analysis,
  AnalysisSummary,
  ChunkingOptions,
  PipelineOptions,
} from '../../shared/types'
import { apiFetch } from '@/shared/api/http'

/** Import a completed analysis represented by a serialized DoclingDocument. */
export function importAnalysis(
  documentId: string,
  document: Record<string, unknown>,
): Promise<Analysis> {
  return apiFetch<Analysis>('/api/analyses/import', {
    method: 'POST',
    body: JSON.stringify({ documentId, document }),
  })
}

export function createAnalysis(
  documentId: string,
  pipelineOptions: PipelineOptions | null = null,
  chunkingOptions: ChunkingOptions | null = null,
): Promise<Analysis> {
  const body: Record<string, unknown> = { documentId }
  if (pipelineOptions) {
    body.pipelineOptions = pipelineOptions
  }
  if (chunkingOptions) {
    body.chunkingOptions = chunkingOptions
  }
  return apiFetch<Analysis>('/api/analyses', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

/** Every analysis without its content: light enough to poll (#354). */
export function fetchAnalysisSummaries(): Promise<AnalysisSummary[]> {
  return apiFetch<AnalysisSummary[]>('/api/analyses/summaries')
}

export function fetchAnalysis(id: string): Promise<Analysis> {
  return apiFetch<Analysis>(`/api/analyses/${id}`)
}

export function deleteAnalysis(id: string): Promise<unknown> {
  return apiFetch(`/api/analyses/${id}`, { method: 'DELETE' })
}

/** Every analysis of one document, without content: enough to count them. */
export function fetchDocumentAnalysisSummaries(docId: string): Promise<AnalysisSummary[]> {
  return apiFetch<AnalysisSummary[]>(
    `/api/analyses/summaries?documentId=${encodeURIComponent(docId)}`,
  )
}
