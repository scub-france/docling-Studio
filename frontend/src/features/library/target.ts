import type { RouteLocationRaw } from 'vue-router'

import { ROUTES } from '../../shared/routing/names'
import type { AnalysisStatus, AnalysisSummary, DocumentAnalysisOverview } from '../../shared/types'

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

export interface DocumentStatus {
  status: AnalysisStatus | 'NONE'
  /** The analysis still to come or failed whose chip says that status, if any. */
  analysis: AnalysisSummary | null
  /**
   * A run after the active analysis that is still to come or failed: it does
   * not change the status, but the row hints at it so a re-run shows.
   */
  laterRun: AnalysisSummary | null
}

/**
 * Where a document stands is where its active analysis stands, as it opens
 * on it: a later run that is pending, running or failed does not take its
 * place, it is only given as `laterRun`. Without an active analysis, the
 * latest one speaks for it.
 */
export function getDocumentStatus(entry: DocumentAnalysisOverview | undefined): DocumentStatus {
  const latest = entry?.latestAnalysis ?? null
  if (entry?.currentAnalysisId || latest?.status === 'COMPLETED') {
    const laterRun =
      latest && latest.status !== 'COMPLETED' && latest.id !== entry?.currentAnalysisId
        ? latest
        : null
    return { status: 'COMPLETED', analysis: null, laterRun }
  }
  return latest
    ? { status: latest.status, analysis: latest, laterRun: null }
    : { status: 'NONE', analysis: null, laterRun: null }
}
