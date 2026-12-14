/**
 * Where the quotes of an answer are drawn on a page: the strokes of the
 * highlighter over the quoted words, and the numbered tab of each quote in
 * the margin, level with its first line.
 */
import type { Rect } from '../../../shared/types'
import type { SceneQuote } from './types'

export interface QuoteStroke {
  key: string
  n: number
  color: string
  rect: Rect
  /** Rank of the stroke among those of its quote: they are drawn one after the other. */
  order: number
}

export interface QuoteFlag {
  n: number
  color: string
  ink: string
  /** Top of the tab, in pixels from the top of the page. */
  top: number
}

interface PageBox {
  width: number
  height: number
}

/** Height of a tab, and the least room between two of them. */
export const FLAG_HEIGHT = 20
const FLAG_GAP = 2

/**
 * A highlighter is wider than the letters it covers: the stroke overflows
 * the words a little on every side, by a share of the height of the line.
 */
function strokeRect(
  [left, top, right, bottom]: readonly number[],
  box: PageBox,
  pad: boolean,
): Rect {
  const x = left * box.width
  const y = top * box.height
  const w = (right - left) * box.width
  const h = (bottom - top) * box.height
  const padY = pad ? Math.max(1, h * 0.14) : 0
  const padX = pad ? Math.max(1.5, h * 0.16) : 0
  return { x: x - padX, y: y - padY, w: w + padX * 2, h: h + padY * 2 }
}

/**
 * The strokes of the quotes on one page, from their place in fractions of
 * the page to pixels of the page as drawn. `pad` is off on a thumbnail,
 * where a stroke is a few pixels long.
 */
export function strokesOnPage(
  quotes: readonly SceneQuote[],
  pageNumber: number,
  box: PageBox,
  pad = true,
): QuoteStroke[] {
  return quotes.flatMap((quote) =>
    quote.strokes.flatMap((stroke, order) => {
      if (stroke.pageNumber !== pageNumber) return []
      const rect = strokeRect(stroke.rect, box, pad)
      if (rect.w <= 0 || rect.h <= 0) return []
      return [{ key: `${quote.n}-${order}`, n: quote.n, color: quote.color, rect, order }]
    }),
  )
}

/**
 * The tabs of one page: a quote has one tab, on the page of its first line,
 * level with it. A quote without strokes takes the block of its element
 * instead: `blockTopOf` says where that block starts on this page, or null
 * when it is not on it. Tabs that would overlap are pushed down, in the
 * order of the page.
 */
export function placeFlagsOnPage(
  quotes: readonly SceneQuote[],
  pageNumber: number,
  box: PageBox,
  blockTopOf: (elementId: string) => number | null,
): QuoteFlag[] {
  const flags: QuoteFlag[] = []
  for (const quote of quotes) {
    const [first] = quote.strokes
    let top: number | null = null
    if (first) {
      if (first.pageNumber !== pageNumber) continue
      const [, t, , b] = first.rect
      top = ((t + b) / 2) * box.height - FLAG_HEIGHT / 2
    } else {
      for (const id of quote.elementIds) {
        top = blockTopOf(id)
        if (top !== null) break
      }
    }
    if (top === null) continue
    flags.push({ n: quote.n, color: quote.color, ink: quote.ink, top })
  }
  flags.sort((a, b) => a.top - b.top || a.n - b.n)
  let floor = 0
  for (const flag of flags) {
    flag.top = Math.max(flag.top, floor)
    floor = flag.top + FLAG_HEIGHT + FLAG_GAP
  }
  return flags
}

/** The elements lit in place of strokes, each with the quote that lights it. */
export function citedElements(quotes: readonly SceneQuote[]): Map<string, SceneQuote> {
  const cited = new Map<string, SceneQuote>()
  for (const quote of quotes) {
    if (quote.strokes.length) continue
    for (const id of quote.elementIds) if (!cited.has(id)) cited.set(id, quote)
  }
  return cited
}
