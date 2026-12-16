import { describe, expect, it } from 'vitest'

import type { AnalysisStatus, AnalysisSummary, DocumentAnalysisOverview } from '../../shared/types'
import { getDocumentStatus } from './target'

function summary(id: string, status: AnalysisStatus): AnalysisSummary {
  return {
    id,
    documentId: 'd1',
    documentFilename: 'd1.pdf',
    status,
    errorMessage: null,
    progressCurrent: null,
    progressTotal: null,
    startedAt: null,
    completedAt: null,
    createdAt: '2026-12-01T10:00:00Z',
  } as AnalysisSummary
}

function entry(extra: Partial<DocumentAnalysisOverview> = {}): DocumentAnalysisOverview {
  return {
    documentId: 'd1',
    currentAnalysisId: null,
    analysisCount: 0,
    latestAnalysis: null,
    verifiedPageCount: 0,
    ...extra,
  }
}

describe('getDocumentStatus', () => {
  it('says completed for a document with an active analysis, whatever ran after it', () => {
    for (const later of ['PENDING', 'RUNNING', 'FAILED'] as const) {
      expect(
        getDocumentStatus(entry({ currentAnalysisId: 'a1', latestAnalysis: summary('a2', later) })),
      ).toEqual({ status: 'COMPLETED', analysis: null })
    }
  })

  it('says completed for a completed latest analysis, active or not', () => {
    const latest = summary('a2', 'COMPLETED')
    expect(getDocumentStatus(entry({ currentAnalysisId: 'a1', latestAnalysis: latest }))).toEqual({
      status: 'COMPLETED',
      analysis: null,
    })
    expect(getDocumentStatus(entry({ latestAnalysis: latest }))).toEqual({
      status: 'COMPLETED',
      analysis: null,
    })
  })

  it('follows the latest analysis of a document with no active one', () => {
    const latest = summary('a1', 'RUNNING')
    expect(getDocumentStatus(entry({ latestAnalysis: latest }))).toEqual({
      status: 'RUNNING',
      analysis: latest,
    })
  })

  it('says none for a document never analysed, or not known', () => {
    expect(getDocumentStatus(entry())).toEqual({ status: 'NONE', analysis: null })
    expect(getDocumentStatus(undefined)).toEqual({ status: 'NONE', analysis: null })
  })
})
