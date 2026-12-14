import { apiFetch } from '@/shared/api/http'
import type { DocumentAnalysisOverview } from '@/shared/types'
import type { TagCount } from './tags'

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

/** Every tag a document carries, with how many do (#485). */
export function fetchTags(): Promise<TagCount[]> {
  return apiFetch<TagCount[]>('/api/tags')
}

/** Put a tag on several documents; those that carry it are left as they are. */
export function tagDocuments(documentIds: string[], tag: string): Promise<unknown> {
  return apiFetch('/api/documents/tags', {
    method: 'POST',
    body: JSON.stringify({ documentIds, tag }),
  })
}

/** Take a tag off several documents; a tag on no document is gone. */
export function untagDocuments(documentIds: string[], tag: string): Promise<unknown> {
  return apiFetch('/api/documents/tags/remove', {
    method: 'POST',
    body: JSON.stringify({ documentIds, tag }),
  })
}
