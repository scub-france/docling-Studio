import { describe, expect, it } from 'vitest'
import { MAX_STRIP_BARS, stripBars } from './sectionStrip'
import type { AskCandidate, AskRead } from './types'

function candidate(ref: string, pageStart: number, over: Partial<AskCandidate> = {}): AskCandidate {
  return {
    rank: 1,
    ref,
    title: ref,
    breadcrumb: ref,
    pageStart,
    pageEnd: pageStart,
    estTokens: 100,
    score: 1,
    read: false,
    snippet: '',
    ...over,
  }
}
function read(ref: string, pageStart: number): AskRead {
  return { ref, title: ref, pageStart, pageEnd: pageStart, tokens: 100, elementRefs: [] }
}

describe('stripBars', () => {
  it('draws one bar per section, all at rest before anything is known', () => {
    const bars = stripBars({ sectionCount: 31, candidates: [], reads: [] })
    expect(bars).toHaveLength(31)
    expect(bars.every((bar) => bar.state === 'rest' && bar.ref === null)).toBe(true)
    expect(bars.every((bar) => bar.height > 0 && bar.height < 0.5)).toBe(true)
  })

  it('gives the same heights at every call', () => {
    const input = { sectionCount: 12, candidates: [], reads: [] }
    expect(stripBars(input)).toEqual(stripBars(input))
  })

  it('has no bar when there is no section', () => {
    expect(stripBars({ sectionCount: 0, candidates: [], reads: [] })).toEqual([])
  })

  it('places a section along the strip by the page it starts on', () => {
    const bars = stripBars({
      sectionCount: 11,
      pageCount: 11,
      candidates: [candidate('first', 1), candidate('middle', 6), candidate('last', 11)],
      reads: [],
    })
    expect(bars[0].ref).toBe('first')
    expect(bars[5].ref).toBe('middle')
    expect(bars[10].ref).toBe('last')
  })

  it('lights the sections read, and raises a candidate by its score', () => {
    const bars = stripBars({
      sectionCount: 10,
      pageCount: 10,
      candidates: [
        candidate('a', 1, { score: 1, read: true }),
        candidate('b', 5, { score: 0.5 }),
        candidate('c', 10, { score: 0 }),
      ],
      reads: [read('b', 5)],
    })
    const byRef = new Map(bars.filter((bar) => bar.ref).map((bar) => [bar.ref, bar]))
    // `a` was to be read, `b` was opened in a later round, `c` was only offered.
    expect(byRef.get('a')).toMatchObject({ state: 'read', height: 1 })
    expect(byRef.get('b')?.state).toBe('read')
    expect(byRef.get('b')?.height).toBeCloseTo(0.725)
    expect(byRef.get('c')).toMatchObject({ state: 'candidate', height: 0.45 })
  })

  it('gives two sections of the same page each their bar', () => {
    const bars = stripBars({
      sectionCount: 5,
      pageCount: 5,
      candidates: [candidate('a', 3), candidate('b', 3), candidate('c', 3)],
      reads: [],
    })
    expect(
      bars
        .filter((bar) => bar.ref)
        .map((bar) => bar.ref)
        .sort(),
    ).toEqual(['a', 'b', 'c'])
  })

  it('shows a section read that the ranker did not list', () => {
    const bars = stripBars({ sectionCount: 4, pageCount: 4, candidates: [], reads: [read('x', 4)] })
    expect(bars[3]).toMatchObject({ state: 'read', ref: 'x' })
  })

  it('guesses the length of the document from the candidates without a page count', () => {
    const bars = stripBars({
      sectionCount: 3,
      candidates: [candidate('a', 1), candidate('b', 9)],
      reads: [],
    })
    expect(bars[0].ref).toBe('a')
    expect(bars[2].ref).toBe('b')
  })

  it('keeps a long document within the width of the panel', () => {
    const bars = stripBars({
      sectionCount: 400,
      pageCount: 200,
      candidates: [candidate('a', 200, { read: true })],
      reads: [],
    })
    expect(bars).toHaveLength(MAX_STRIP_BARS)
    expect(bars[MAX_STRIP_BARS - 1].state).toBe('read')
  })
})
