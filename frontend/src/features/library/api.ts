import { apiFetch } from '@/shared/api/http'
import type { DocumentAnalysisOverview } from '@/shared/types'

/** For each listed document: its current analysis, how many it has, the state
 * of the most recent one and its verified pages (#460). No analysis content. */
export function fetchAnalysisOverview(): Promise<DocumentAnalysisOverview[]> {
  return apiFetch<DocumentAnalysisOverview[]>('/api/documents/analysis-overview')
}

/** Make a completed analysis the one the document opens on. */
export function selectCurrentAnalysis(
  documentId: string,
  analysisId: string,
): Promise<{ documentId: string; currentAnalysisId: string }> {
  return apiFetch(`/api/documents/${encodeURIComponent(documentId)}/current-analysis`, {
    method: 'PUT',
    body: JSON.stringify({ analysisId }),
  })
}
