import { describe, expect, it } from 'vitest'
import { FLAG_HEIGHT, citedElements, placeFlagsOnPage, strokesOnPage } from './quoteMarks'
import type { SceneQuote } from './types'

const BOX = { width: 600, height: 800 }

function quote(n: number, over: Partial<SceneQuote> = {}): SceneQuote {
  return { n, color: `#00000${n}`, ink: '#111111', strokes: [], elementIds: [], ...over }
}

describe('strokesOnPage', () => {
  it('places a stroke from fractions of the page to pixels of the page as drawn', () => {
    const quotes = [quote(1, { strokes: [{ pageNumber: 3, rect: [0.25, 0.5, 0.75, 0.5625] }] })]
    const [stroke] = strokesOnPage(quotes, 3, BOX, false)
    expect(stroke).toMatchObject({ n: 1, color: '#000001', order: 0 })
    expect(stroke.rect).toEqual({ x: 150, y: 400, w: 300, h: 50 })
  })

  it('follows the size the page is drawn at', () => {
    const quotes = [quote(1, { strokes: [{ pageNumber: 1, rect: [0.25, 0.5, 0.75, 0.5625] }] })]
    const [stroke] = strokesOnPage(quotes, 1, { width: 1200, height: 1600 }, false)
    expect(stroke.rect).toEqual({ x: 300, y: 800, w: 600, h: 100 })
  })

  it('overflows the words a little, as a highlighter does', () => {
    const quotes = [quote(1, { strokes: [{ pageNumber: 1, rect: [0.25, 0.5, 0.75, 0.5625] }] })]
    const [stroke] = strokesOnPage(quotes, 1, BOX)
    expect(stroke.rect.x).toBeLessThan(150)
    expect(stroke.rect.y).toBeLessThan(400)
    expect(stroke.rect.w).toBeGreaterThan(300)
    expect(stroke.rect.h).toBeGreaterThan(50)
    // Evenly: the words stay in the middle of the stroke.
    expect(stroke.rect.x + stroke.rect.w / 2).toBeCloseTo(300)
    expect(stroke.rect.y + stroke.rect.h / 2).toBeCloseTo(425)
  })

  it('keeps the strokes of this page only, each with its rank in its quote', () => {
    const quotes = [
      quote(1, {
        strokes: [
          { pageNumber: 2, rect: [0.1, 0.9, 0.9, 0.92] },
          { pageNumber: 3, rect: [0.1, 0.1, 0.5, 0.12] },
          { pageNumber: 3, rect: [0.1, 0.13, 0.3, 0.15] },
        ],
      }),
      quote(2, { strokes: [{ pageNumber: 3, rect: [0.1, 0.5, 0.4, 0.52] }] }),
    ]
    const strokes = strokesOnPage(quotes, 3, BOX)
    expect(strokes.map((stroke) => [stroke.n, stroke.order, stroke.key])).toEqual([
      [1, 1, '1-1'],
      [1, 2, '1-2'],
      [2, 0, '2-0'],
    ])
    expect(strokesOnPage(quotes, 4, BOX)).toEqual([])
  })

  it('drops a stroke that has no size', () => {
    const quotes = [quote(1, { strokes: [{ pageNumber: 1, rect: [0.5, 0.5, 0.5, 0.5] }] })]
    expect(strokesOnPage(quotes, 1, BOX, false)).toEqual([])
  })
})

describe('placeFlagsOnPage', () => {
  const nowhere = () => null

  it('puts the tab of a quote level with its first line', () => {
    const quotes = [
      quote(1, {
        strokes: [
          { pageNumber: 3, rect: [0.1, 0.5, 0.5, 0.525] },
          { pageNumber: 3, rect: [0.1, 0.53, 0.3, 0.555] },
        ],
      }),
    ]
    const [flag] = placeFlagsOnPage(quotes, 3, BOX, nowhere)
    expect(flag).toMatchObject({ n: 1, color: '#000001', ink: '#111111' })
    // The middle of the line (410px) is the middle of the tab.
    expect(flag.top + FLAG_HEIGHT / 2).toBeCloseTo(410)
  })

  it('gives a quote one tab, on the page of its first line', () => {
    const quotes = [
      quote(1, {
        strokes: [
          { pageNumber: 2, rect: [0.1, 0.95, 0.9, 0.97] },
          { pageNumber: 3, rect: [0.1, 0.05, 0.5, 0.07] },
        ],
      }),
    ]
    expect(placeFlagsOnPage(quotes, 2, BOX, nowhere)).toHaveLength(1)
    expect(placeFlagsOnPage(quotes, 3, BOX, nowhere)).toEqual([])
  })

  it('falls back on the block of the element when the quote has no stroke', () => {
    const quotes = [quote(2, { elementIds: ['missing', 'table-4'] })]
    const blockTop = (id: string) => (id === 'table-4' ? 320 : null)
    expect(placeFlagsOnPage(quotes, 5, BOX, blockTop)).toEqual([
      { n: 2, color: '#000002', ink: '#111111', top: 320 },
    ])
    // Its block is not on this page: no tab here.
    expect(placeFlagsOnPage(quotes, 5, BOX, nowhere)).toEqual([])
  })

  it('pushes down the tabs that would overlap, in the order of the page', () => {
    const line = (top: number): SceneQuote['strokes'] => [
      { pageNumber: 1, rect: [0.1, top, 0.5, top + 0.025] },
    ]
    const quotes = [
      quote(3, { strokes: line(0.5125) }),
      quote(1, { strokes: line(0.5) }),
      quote(2, { strokes: line(0.5) }),
      quote(4, { strokes: line(0.9) }),
    ]
    const flags = placeFlagsOnPage(quotes, 1, BOX, nowhere)
    expect(flags.map((flag) => flag.n)).toEqual([1, 2, 3, 4])
    expect(flags[0].top).toBeCloseTo(400)
    expect(flags[1].top - flags[0].top).toBeGreaterThanOrEqual(FLAG_HEIGHT)
    expect(flags[2].top - flags[1].top).toBeGreaterThanOrEqual(FLAG_HEIGHT)
    // Far from the others, the last one stays level with its line.
    expect(flags[3].top + FLAG_HEIGHT / 2).toBeCloseTo(730)
  })
})

describe('citedElements', () => {
  it('lights the element of a quote the page cannot place, in the colour of the quote', () => {
    const placed = quote(1, {
      strokes: [{ pageNumber: 1, rect: [0, 0, 1, 1] }],
      elementIds: ['a'],
    })
    const unplaced = quote(2, { elementIds: ['b'] })
    const cited = citedElements([placed, unplaced, quote(3, { elementIds: ['b', 'c'] })])
    expect([...cited.keys()]).toEqual(['b', 'c'])
    // The first quote that cites an element gives it its colour.
    expect(cited.get('b')?.n).toBe(2)
    expect(cited.get('c')?.n).toBe(3)
  })
})
