import { describe, expect, it } from 'vitest'
import type { AnalysisSummary } from '../../shared/types'
import {
  filterAndSortAnalyses,
  formatAnalysisStatusLabel,
  groupAnalysesByDocument,
  resolveDocumentAnalysisAction,
  shortenAnalysisText,
} from './library'

function makeSummary(
  id: string,
  documentId: string,
  createdAt: string,
  overrides: Partial<AnalysisSummary> = {},
): AnalysisSummary {
  return {
    id,
    documentId,
    documentFilename: `${documentId}.pdf`,
    status: 'COMPLETED',
    createdAt,
    ...overrides,
  }
}

describe('filterAndSortAnalyses', () => {
  it('filters by filename/documentId and sorts newest-first', () => {
    const a1 = makeSummary('a1', 'doc-alpha', '2026-12-01T10:00:00Z', {
      documentFilename: 'Alpha Report.pdf',
    })
    const a2 = makeSummary('a2', 'doc-beta', '2026-12-02T09:00:00Z', {
      documentFilename: 'Beta Spec.pdf',
    })
    const a3 = makeSummary('a3', 'doc-alpha', '2026-12-02T12:00:00Z', {
      documentFilename: 'Alpha Report.pdf',
    })

    expect(filterAndSortAnalyses([a1, a2, a3], '').map((a) => a.id)).toEqual(['a3', 'a2', 'a1'])
    expect(filterAndSortAnalyses([a1, a2, a3], ' alpha ').map((a) => a.id)).toEqual(['a3', 'a1'])
  })
})

describe('groupAnalysesByDocument', () => {
  it('groups analyses by documentId sorted newest-first', () => {
    const older = makeSummary('an-1', 'doc-1', '2026-12-01T10:00:00Z')
    const newer = makeSummary('an-2', 'doc-1', '2026-12-02T12:00:00Z')
    const other = makeSummary('an-3', 'doc-2', '2026-12-01T11:00:00Z')

    const grouped = groupAnalysesByDocument([older, other, newer])

    expect(grouped.get('doc-1')?.map((a) => a.id)).toEqual(['an-2', 'an-1'])
    expect(grouped.get('doc-2')?.map((a) => a.id)).toEqual(['an-3'])
    expect(grouped.get('doc-3')).toBeUndefined()
  })
})

describe('resolveDocumentAnalysisAction', () => {
  it('returns none when empty, direct when single, and newest-first picker when multiple', () => {
    const older = makeSummary('an-1', 'doc-1', '2026-12-01T10:00:00Z')
    const newer = makeSummary('an-2', 'doc-1', '2026-12-02T10:00:00Z')

    expect(resolveDocumentAnalysisAction([])).toEqual({ kind: 'none' })
    expect(resolveDocumentAnalysisAction([older])).toEqual({ kind: 'direct', analysis: older })
    expect(resolveDocumentAnalysisAction([older, newer])).toEqual({
      kind: 'picker',
      analyses: [newer, older],
    })
  })
})

describe('formatAnalysisStatusLabel & shortenAnalysisText', () => {
  it('includes batched page percentage when RUNNING with progress', () => {
    const running = makeSummary('an-run', 'doc-1', '2026-12-02T10:00:00Z', {
      status: 'RUNNING',
      progressTotal: 10,
      progressCurrent: 4,
    })
    expect(formatAnalysisStatusLabel(running, 0, (p) => `${p}%`)).toBe('RUNNING · 40%')

    const done = makeSummary('an-done', 'doc-1', '2026-12-02T10:00:00Z')
    expect(formatAnalysisStatusLabel(done, 0, (p) => `${p}%`)).toBe('COMPLETED')
    expect(shortenAnalysisText('abcdefghijk', 6)).toBe('abcdef...')
  })
})
