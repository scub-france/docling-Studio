import type { RouteLocationRaw } from 'vue-router'

import { ROUTES } from '../../shared/routing/names'
import type { DocumentAnalysisOverview } from '../../shared/types'

/**
 * Where a document opens: on its current analysis, or on the one that is
 * running or failed when it has no other, or on the PDF itself when it was
 * never analysed, which is where an analysis starts.
 */
export function getOpenTarget(
  documentId: string,
  entry: DocumentAnalysisOverview | undefined,
): RouteLocationRaw {
  const analysisId = entry?.currentAnalysisId ?? entry?.latestAnalysis?.id
  return analysisId
    ? { name: ROUTES.ANALYSIS_DETAIL, params: { id: analysisId } }
    : { name: ROUTES.DOC_WORKSPACE, params: { id: documentId } }
}

export interface VerifiedProgress {
  verified: number
  total: number
  percent: number
  complete: boolean
}

/** How far the current analysis of a document is verified; null without one. */
export function getVerifiedProgress(
  pageCount: number | null | undefined,
  entry: DocumentAnalysisOverview | undefined,
): VerifiedProgress | null {
  if (!entry?.currentAnalysisId || !pageCount) return null
  const verified = Math.min(entry.verifiedPageCount, pageCount)
  return {
    verified,
    total: pageCount,
    percent: Math.round((verified / pageCount) * 100),
    complete: verified === pageCount,
  }
}
