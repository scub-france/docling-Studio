/**
 * Tests for the selection of the docs library (#354).
 *
 * Pure-function tests only — the frontend doesn't ship a DOM test
 * environment, so `DocsLibraryPage.vue` is not mountable.
 */
import { describe, expect, it } from 'vitest'

import type { AnalysisSummary } from '../shared/types'
import {
  getSelectionState,
  groupAnalysesByDocument,
  keepListed,
  resolveDocumentAnalysisAction,
  toggleListed,
  toggleOne,
} from './DocsLibraryPage.logic'

function makeSummary(id: string, documentId: string, createdAt: string): AnalysisSummary {
  return {
    id,
    documentId,
    documentFilename: `${documentId}.pdf`,
    status: 'COMPLETED',
    createdAt,
  }
}

const LISTED = ['d1', 'd2', 'd3']

describe('getSelectionState', () => {
  it('tells none, some or all of the listed documents apart', () => {
    expect(getSelectionState(new Set(), LISTED)).toBe('none')
    expect(getSelectionState(new Set(['d2']), LISTED)).toBe('some')
    expect(getSelectionState(new Set(LISTED), LISTED)).toBe('all')
  })

  it('is none on an empty list', () => {
    expect(getSelectionState(new Set(), [])).toBe('none')
  })
})

describe('toggleListed', () => {
  it('selects every listed document when some are not', () => {
    expect(toggleListed(new Set(['d2']), LISTED)).toEqual(new Set(LISTED))
  })

  it('clears the selection once every listed document is selected', () => {
    expect(toggleListed(new Set(LISTED), LISTED)).toEqual(new Set())
  })
})

describe('toggleOne', () => {
  it('adds a document, then removes it', () => {
    const once = toggleOne(new Set(), 'd1')
    expect(once).toEqual(new Set(['d1']))
    expect(toggleOne(once, 'd1')).toEqual(new Set())
  })

  it('returns a new set rather than mutating the current one', () => {
    const selected = new Set(['d1'])
    toggleOne(selected, 'd2')
    expect(selected).toEqual(new Set(['d1']))
  })
})

describe('keepListed', () => {
  it('drops the documents the filter or a deletion took off the list', () => {
    expect(keepListed(new Set(['d1', 'gone']), LISTED)).toEqual(new Set(['d1']))
  })
})

describe('groupAnalysesByDocument', () => {
  it('groups analyses per document sorted newest-first', () => {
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
  it('returns none when a document has no analyses', () => {
    expect(resolveDocumentAnalysisAction([])).toEqual({ kind: 'none' })
  })

  it('navigates directly when exactly one analysis exists', () => {
    const single = makeSummary('an-1', 'doc-1', '2026-12-02T10:00:00Z')
    expect(resolveDocumentAnalysisAction([single])).toEqual({
      kind: 'direct',
      analysis: single,
    })
  })

  it('opens the picker popup when multiple analyses exist', () => {
    const first = makeSummary('an-1', 'doc-1', '2026-12-01T10:00:00Z')
    const second = makeSummary('an-2', 'doc-1', '2026-12-02T10:00:00Z')
    expect(resolveDocumentAnalysisAction([second, first])).toEqual({
      kind: 'picker',
      analyses: [second, first],
    })
  })
})
