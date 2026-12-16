/**
 * Tests for the selection of the docs library (#354).
 *
 * Pure-function tests only — the frontend doesn't ship a DOM test
 * environment, so `DocsLibraryPage.vue` is not mountable.
 */
import { describe, expect, it } from 'vitest'

import {
  keepListed,
  getSelectionState,
  lastActivityAt,
  toggleListed,
  toggleOne,
} from './DocsLibraryPage.logic'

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

describe('lastActivityAt', () => {
  const imported = '2025-01-01T00:00:00Z'

  it('is the import date when the document was never analysed', () => {
    expect(lastActivityAt(imported, null)).toBe(imported)
  })

  it('is the latest moment of the latest analysis', () => {
    const latest = {
      createdAt: '2025-01-02T00:00:00Z',
      startedAt: '2025-01-02T00:01:00Z',
      completedAt: '2025-01-02T00:05:00Z',
    }
    expect(lastActivityAt(imported, latest)).toBe('2025-01-02T00:05:00Z')
    expect(lastActivityAt(imported, { ...latest, completedAt: null })).toBe('2025-01-02T00:01:00Z')
  })
})
