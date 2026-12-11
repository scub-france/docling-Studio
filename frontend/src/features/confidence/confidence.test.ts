import { describe, expect, it } from 'vitest'
import type { Page } from '@/shared/types'
import {
  blockKey,
  formatScore,
  hasBlockScores,
  lowestCriterion,
  matchBlockScores,
  pagesToReview,
  parseConfidence,
  toneOf,
  type DocumentConfidence,
} from './confidence'

function page(pageNumber: number, mean: number, extra: Record<string, unknown> = {}) {
  const grade = mean < 0.5 ? 'poor' : mean < 0.8 ? 'fair' : mean < 0.9 ? 'good' : 'excellent'
  return {
    page_number: pageNumber,
    mean,
    grade,
    parse: 1,
    layout: mean,
    ocr: null,
    table: null,
    blocks: [],
    ...extra,
  }
}

function payload(pages: unknown[], extra: Record<string, unknown> = {}): string {
  return JSON.stringify({
    mean: 0.85,
    grade: 'good',
    parse: 1,
    layout: 0.7,
    ocr: null,
    table: null,
    pages,
    ...extra,
  })
}

function parsed(pages: unknown[]): DocumentConfidence {
  const confidence = parseConfidence(payload(pages))
  if (!confidence) throw new Error('the payload should parse')
  return confidence
}

describe('parseConfidence', () => {
  it('reads the document scores and its pages', () => {
    const confidence = parsed([
      page(1, 0.92),
      page(2, 0.7, { blocks: [{ bbox: [0, 0, 10, 10], score: 0.52 }] }),
    ])
    expect(confidence.mean).toBe(0.85)
    expect(confidence.grade).toBe('good')
    expect(confidence.ocr).toBeNull()
    expect(confidence.pages.map((p) => p.pageNumber)).toEqual([1, 2])
    expect(confidence.pages[1].blocks).toEqual([{ bbox: [0, 0, 10, 10], score: 0.52 }])
  })

  it.each([
    ['nothing', null],
    ['an empty string', ''],
    ['broken JSON', '{'],
    ['a list', '[]'],
    ['no pages', payload([])],
    ['no mean', payload([page(1, 0.9)], { mean: null })],
    ['an unknown grade', payload([page(1, 0.9)], { grade: 'superb' })],
  ])('gives nothing for %s', (_label, json) => {
    expect(parseConfidence(json)).toBeNull()
  })

  it('skips pages and blocks it cannot read, and keeps the rest', () => {
    const confidence = parsed([
      'oops',
      page(1, 0.9, { grade: 'superb' }),
      page(2, 0.9, {
        blocks: [
          { bbox: [0, 0, 10], score: 0.5 },
          { bbox: [0, 0, 10, 10], score: 'high' },
          { bbox: [0, 0, 10, 10], score: 1.4 },
        ],
      }),
    ])
    expect(confidence.pages.map((p) => p.pageNumber)).toEqual([2])
    expect(confidence.pages[0].blocks).toEqual([{ bbox: [0, 0, 10, 10], score: 1 }])
  })
})

describe('block scores', () => {
  const pages: Page[] = [
    {
      page_number: 3,
      width: 600,
      height: 800,
      elements: [
        { type: 'text', bbox: [10, 10, 110, 60], content: '', level: 0 },
        { type: 'table', bbox: [10, 100, 400, 300], content: '', level: 0 },
        { type: 'text', bbox: [10, 400, 110, 420], content: '', level: 0 },
      ],
    },
  ]

  it('ties a score to the item whose box it overlaps', () => {
    const confidence = parsed([
      page(3, 0.7, {
        blocks: [
          { bbox: [10.4, 10.2, 110.1, 59.8], score: 0.91 },
          { bbox: [10, 100, 400, 300], score: 0.52 },
        ],
      }),
    ])
    const scores = matchBlockScores(pages, confidence)
    expect(scores.get(blockKey(3, 0))).toBe(0.91)
    expect(scores.get(blockKey(3, 1))).toBe(0.52)
  })

  it('leaves an item without score when no box is close enough', () => {
    const confidence = parsed([
      page(3, 0.7, { blocks: [{ bbox: [10, 400, 300, 500], score: 0.4 }] }),
    ])
    expect(matchBlockScores(pages, confidence).size).toBe(0)
  })

  it('has nothing to tie without scores, or on a page without blocks', () => {
    expect(matchBlockScores(pages, null).size).toBe(0)
    expect(matchBlockScores(pages, parsed([page(3, 0.7)])).size).toBe(0)
    expect(hasBlockScores(parsed([page(3, 0.7)]))).toBe(false)
    expect(hasBlockScores(null)).toBe(false)
    expect(
      hasBlockScores(parsed([page(3, 0.7, { blocks: [{ bbox: [0, 0, 1, 1], score: 0.4 }] })])),
    ).toBe(true)
  })
})

describe('display rules', () => {
  it('names the lowest measured criterion', () => {
    const [first] = parsed([page(1, 0.7, { parse: 1, layout: 0.58, ocr: 0.71 })]).pages
    expect(lowestCriterion(first)).toEqual({ name: 'layout', score: 0.58 })
    const [bare] = parsed([page(1, 0.7, { parse: null, layout: null })]).pages
    expect(lowestCriterion(bare)).toBeNull()
  })

  it('lists the lowest pages under good first, and no page that reads well', () => {
    const confidence = parsed([
      page(1, 0.95),
      page(2, 0.76),
      page(3, 0.48),
      page(4, 0.78),
      page(5, 0.6),
    ])
    expect(pagesToReview(confidence).map((p) => p.pageNumber)).toEqual([3, 5, 2])
    expect(pagesToReview(parsed([page(1, 0.95), page(2, 0.85)]))).toEqual([])
  })

  it('draws good and excellent the same way', () => {
    expect([toneOf('excellent'), toneOf('good'), toneOf('fair'), toneOf('poor')]).toEqual([
      'ok',
      'ok',
      'fair',
      'poor',
    ])
  })

  it('writes a score with two decimals in the locale', () => {
    expect(formatScore(0.5, 'en')).toBe('0.50')
    expect(formatScore(0.764, 'fr')).toBe('0,76')
  })
})
