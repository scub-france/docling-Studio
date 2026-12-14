/**
 * Tests for the search and the selection of the docs library (#354, #485).
 *
 * Pure-function tests only — the frontend doesn't ship a DOM test
 * environment, so `DocsLibraryPage.vue` is not mountable.
 */
import { describe, expect, it } from 'vitest'

import {
  getSelectionState,
  keepListed,
  matchesSearch,
  toggleListed,
  toggleOne,
} from './DocsLibraryPage.logic'
import pageSource from './DocsLibraryPage.vue?raw'

const LISTED = ['d1', 'd2', 'd3']

describe('DocsLibraryPage.vue', () => {
  // It held 1,005 lines before tags (#485): what it gains goes to the
  // library feature, as its bulk bar did.
  it('is shorter than before it showed tags', () => {
    expect(pageSource.split('\n').length).toBeLessThan(1005)
  })
})

describe('matchesSearch', () => {
  const contract = { filename: 'CCAP-2026.pdf', tags: ['Contrâts', 'Appel d’offres'] }

  it('finds a document by a part of its file name', () => {
    expect(matchesSearch(contract, 'ccap')).toBe(true)
  })

  it('finds a document by the label of a tag it carries, whatever the case and accents', () => {
    expect(matchesSearch(contract, 'contrats')).toBe(true)
    expect(matchesSearch(contract, 'OFFRES')).toBe(true)
  })

  it('leaves out a document whose name and tags do not hold the text', () => {
    expect(matchesSearch(contract, 'annexe')).toBe(false)
    expect(matchesSearch({ filename: 'contrats.pdf' }, 'annexe')).toBe(false)
  })

  it('still finds by name a document that carries no tag', () => {
    expect(matchesSearch({ filename: 'contrats.pdf' }, 'contrats')).toBe(true)
  })

  it('lists everything on an empty search', () => {
    expect(matchesSearch({ filename: 'a.pdf' }, '  ')).toBe(true)
  })
})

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
