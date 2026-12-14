/**
 * From the citations of a turn to what is drawn of their pages: the strokes
 * the scene passes over the quoted words, and the piece of page a clipping
 * cuts out around them. Everything is in fractions of the page, as the
 * server gives the marks, so no page size is needed to place them.
 */
import { ZOOM_LEVELS, computePageBox, type SceneQuote } from '@/features/analysis-editor'
import type { ChatCitation } from './citationTypes'
import { penOfDocument } from './colours'

/** A rectangle in fractions of its page: `[left, top, right, bottom]`. */
export type Region = [number, number, number, number]

/** The density the page images of the clippings are asked at. */
export const CLIP_DPI = 110
const POINTS_PER_INCH = 72

/** The citations of one analysis, as the scene draws them: in the colour of their document. */
export function quotesOf(citations: readonly ChatCitation[], analysisId: string): SceneQuote[] {
  return citations
    .filter((citation) => citation.analysisId === analysisId)
    .map((citation) => {
      const pen = penOfDocument(citation.label)
      return {
        n: citation.n,
        color: pen.color,
        ink: pen.ink,
        strokes: citation.marks.map((mark) => ({ pageNumber: mark.page, rect: mark.rect })),
        // Without marks (a scan), the block the citation points at is lit instead.
        elementIds: citation.marks.length ? [] : [citation.ref],
      }
    })
}

/** The sentence of a clipping, cut around the words the model pointed with. */
export interface CutQuote {
  before: string
  pointed: string
  after: string
}

/**
 * The quote of a citation in three parts: what the model pointed with, and
 * what the document says around it. Everything is the document's text; the
 * places are the server's, counted in characters. Without a place, or with
 * one the quote does not hold, nothing is pointed.
 */
export function cutQuote(citation: ChatCitation): CutQuote {
  const chars = Array.from(citation.quote)
  const [start, end] = citation.proof.passage.pointed ?? [0, 0]
  if (start < 0 || end <= start || end > chars.length) {
    return { before: citation.quote, pointed: '', after: '' }
  }
  return {
    before: chars.slice(0, start).join(''),
    pointed: chars.slice(start, end).join(''),
    after: chars.slice(end).join(''),
  }
}

/** The page a clipping is cut from: where its marks are, else the page of its block. */
export function clipPage(citation: ChatCitation): number | null {
  return citation.marks[0]?.page ?? citation.page
}

/** The marks of a citation on the page of its clipping. */
export function clipStrokes(citation: ChatCitation): Region[] {
  const page = clipPage(citation)
  return citation.marks.filter((mark) => mark.page === page).map((mark) => mark.rect)
}

/**
 * What a clipping frames: the marks, all of them; without marks, the block,
 * whose box is in page points and needs the size of the page image
 * (`natural`, in pixels at `CLIP_DPI`) to become fractions. Null when
 * neither is known.
 */
export function clipRegion(
  citation: ChatCitation,
  natural: { width: number; height: number } | null,
): Region | null {
  const strokes = clipStrokes(citation)
  if (strokes.length) {
    return [
      Math.min(...strokes.map((rect) => rect[0])),
      Math.min(...strokes.map((rect) => rect[1])),
      Math.max(...strokes.map((rect) => rect[2])),
      Math.max(...strokes.map((rect) => rect[3])),
    ]
  }
  if (!citation.bbox || !natural || !natural.width || !natural.height) return null
  const scale = CLIP_DPI / POINTS_PER_INCH
  const [left, top, right, bottom] = citation.bbox
  return [
    (left * scale) / natural.width,
    (top * scale) / natural.height,
    (right * scale) / natural.width,
    (bottom * scale) / natural.height,
  ]
}

/** The width a page is drawn at behind the frame of a clipping, in pixels: its words stay readable. */
export const SHEET_WIDTH = 560
/** Page left before the region, as a fraction of the page width. */
const SIDE = 0.03

/**
 * Where the page sits behind the frame of a clipping so that `region` shows:
 * moved left by `left` (a fraction of the page's width), so the frame starts
 * just before the first word, and up until the middle of the region,
 * `centre` (a fraction of the page's height), is at the middle of the frame.
 * Without a region, the top of the page shows.
 */
export function placeSheet(region: Region | null): { left: number; centre: number } {
  if (!region) return { left: 0, centre: 0 }
  return { left: Math.max(region[0] - SIDE, 0), centre: (region[1] + region[3]) / 2 }
}

/** Room the scene keeps on each side of a page, in pixels. */
const SCENE_SIDES = 48

/**
 * The zoom the unfolded page opens at: the largest step of the scene at
 * which a page fits a column `columnWidth` pixels wide, the smallest step
 * when none does.
 */
export function fitZoom(columnWidth: number, page: { width: number; height: number }): number {
  const fitting = ZOOM_LEVELS.filter(
    (level) => computePageBox(page, level).width + SCENE_SIDES <= columnWidth,
  )
  return fitting.length ? Math.max(...fitting) : Math.min(...ZOOM_LEVELS)
}
