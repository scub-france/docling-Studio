import { describe, expect, it } from 'vitest'

import { listCarriedLabels, listTagOptions, matchesTag, splitChips, type TagCount } from './tags'

const TAGS: TagCount[] = [
  { key: 'annexes', label: 'Annexes', count: 1 },
  { key: 'appel d’offres', label: 'Appel d’offres', count: 4 },
  { key: 'contrats', label: 'Contrâts', count: 2 },
]

describe('matchesTag', () => {
  it('finds a label by a part of it, whatever the case and accents', () => {
    expect(matchesTag(['Contrâts'], 'contra')).toBe(true)
    expect(matchesTag(['contrats'], 'CONTRÂTS')).toBe(true)
    expect(matchesTag(['Annexes', 'Appel d’offres'], 'offre')).toBe(true)
  })

  it('does not find what no label holds', () => {
    expect(matchesTag(['Contrats'], 'annexe')).toBe(false)
    expect(matchesTag([], 'contrats')).toBe(false)
  })

  it('lets everything through on an empty search', () => {
    expect(matchesTag([], '  ')).toBe(true)
  })
})

describe('listTagOptions', () => {
  it('lists every tag with its count while nothing is typed', () => {
    expect(listTagOptions(TAGS, '  ')).toEqual([
      { label: 'Annexes', count: 1 },
      { label: 'Appel d’offres', count: 4 },
      { label: 'Contrâts', count: 2 },
    ])
  })

  it('keeps the tags that contain the text, and offers the text first as a new tag', () => {
    expect(listTagOptions(TAGS, 'a  nn')).toEqual([{ label: 'a nn', count: null }])
    expect(listTagOptions(TAGS, 'ann')).toEqual([
      { label: 'ann', count: null },
      { label: 'Annexes', count: 1 },
    ])
  })

  it('offers no new tag when one bears that name, whatever the case and accents', () => {
    expect(listTagOptions(TAGS, ' CONTRATS ')).toEqual([{ label: 'Contrâts', count: 2 }])
  })

  it('offers the text alone when there is no tag yet', () => {
    expect(listTagOptions([], ' Pénalités ')).toEqual([{ label: 'Pénalités', count: null }])
    expect(listTagOptions([], '')).toEqual([])
  })
})

describe('listCarriedLabels', () => {
  it('gives each label of the documents once', () => {
    const documents = [{ tags: ['Contrats', 'Annexes'] }, { tags: ['Contrats'] }, {}]
    expect(listCarriedLabels(documents)).toEqual(['Contrats', 'Annexes'])
  })
})

describe('splitChips', () => {
  it('shows three labels and leaves the others out', () => {
    expect(splitChips(['a', 'b', 'c'])).toEqual({ shown: ['a', 'b', 'c'], hidden: [] })
    expect(splitChips(['a', 'b', 'c', 'd', 'e'])).toEqual({
      shown: ['a', 'b', 'c'],
      hidden: ['d', 'e'],
    })
  })
})
