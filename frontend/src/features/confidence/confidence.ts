/**
 * Docling's confidence scores of an analysis, as the backend stores them
 * (`domain/confidence.py`): one score per page on up to four criteria, the
 * means and grades already worked out, and, with the local engine, the layout
 * score of each block. Everything here is pure: parsing, matching a block
 * score to the element drawn on the page, and the few rules of the display.
 */
import type { Page } from '@/shared/types'

export type ConfidenceGrade = 'poor' | 'fair' | 'good' | 'excellent'
export type ConfidenceCriterion = 'parse' | 'layout' | 'ocr' | 'table'

export const CRITERIA: readonly ConfidenceCriterion[] = ['parse', 'layout', 'ocr', 'table']

/** `[left, top, right, bottom]` in page points, origin at the top left. */
type Bbox = readonly [number, number, number, number]

export interface BlockConfidence {
  bbox: Bbox
  score: number
}

export interface ConfidenceScores {
  mean: number
  grade: ConfidenceGrade
  parse: number | null
  layout: number | null
  ocr: number | null
  table: number | null
}

export interface PageConfidence extends ConfidenceScores {
  pageNumber: number
  blocks: readonly BlockConfidence[]
}

export interface DocumentConfidence extends ConfidenceScores {
  pages: readonly PageConfidence[]
}

/**
 * A block whose layout score is under this is pointed out as uncertain: the
 * score under which Docling itself stops calling a page good.
 */
export const UNCERTAIN_BELOW = 0.8
/** Under this, a block is pointed out on the page whether or not the panel is open. */
export const LOW_BELOW = 0.7

/** How sure Docling was of a block: `low` is shown at all times, `unsure` with the panel. */
export type BlockTone = 'sure' | 'unsure' | 'low'

export function blockTone(value: number): BlockTone {
  if (value < LOW_BELOW) return 'low'
  return value < UNCERTAIN_BELOW ? 'unsure' : 'sure'
}

/** A block score belongs to an element when their boxes overlap at least this much. */
const MATCH_IOU = 0.85

const GRADES: ReadonlySet<string> = new Set(['poor', 'fair', 'good', 'excellent'])

function score(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value)
    ? Math.min(1, Math.max(0, value))
    : null
}

function readScores(raw: Record<string, unknown>): ConfidenceScores | null {
  const mean = score(raw.mean)
  if (mean === null || typeof raw.grade !== 'string' || !GRADES.has(raw.grade)) return null
  return {
    mean,
    grade: raw.grade as ConfidenceGrade,
    parse: score(raw.parse),
    layout: score(raw.layout),
    ocr: score(raw.ocr),
    table: score(raw.table),
  }
}

function readBlocks(raw: unknown): BlockConfidence[] {
  if (!Array.isArray(raw)) return []
  return raw.flatMap((block) => {
    const value = score(block?.score)
    const bbox = block?.bbox
    const usable =
      value !== null &&
      Array.isArray(bbox) &&
      bbox.length === 4 &&
      bbox.every((n) => typeof n === 'number' && Number.isFinite(n))
    return usable ? [{ bbox: bbox as unknown as Bbox, score: value }] : []
  })
}

/** The scores of an analysis from its `confidenceJson`; null when absent or unreadable. */
export function parseConfidence(json: string | null | undefined): DocumentConfidence | null {
  if (!json) return null
  let raw: unknown
  try {
    raw = JSON.parse(json)
  } catch {
    return null
  }
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const scores = readScores(record)
  if (!scores || !Array.isArray(record.pages)) return null
  const pages = record.pages.flatMap((page): PageConfidence[] => {
    if (!page || typeof page !== 'object') return []
    const pageScores = readScores(page as Record<string, unknown>)
    const pageNumber = (page as Record<string, unknown>).page_number
    if (!pageScores || typeof pageNumber !== 'number') return []
    return [
      { ...pageScores, pageNumber, blocks: readBlocks((page as { blocks?: unknown }).blocks) },
    ]
  })
  return pages.length ? { ...scores, pages } : null
}

/** Whether the engine handed over the score of each block, not only of each page. */
export function hasBlockScores(confidence: DocumentConfidence | null): boolean {
  return Boolean(confidence?.pages.some((page) => page.blocks.length))
}

function overlap(a: Bbox, b: Bbox): number {
  const width = Math.min(a[2], b[2]) - Math.max(a[0], b[0])
  const height = Math.min(a[3], b[3]) - Math.max(a[1], b[1])
  if (width <= 0 || height <= 0) return 0
  const inter = width * height
  const union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
  return union > 0 ? inter / union : 0
}

/** The key of a page item: its page number and its index in `page.elements`. */
export function blockKey(pageNumber: number, index: number): string {
  return `${pageNumber}:${index}`
}

/**
 * The layout score of each page item, by `blockKey`. A score is tied to an
 * item by its box, not by its ref: an edit that moves or reshapes a block
 * leaves it without score, which is right, a person has looked at it.
 */
export function matchBlockScores(
  pages: readonly Page[],
  confidence: DocumentConfidence | null,
): Map<string, number> {
  const scores = new Map<string, number>()
  if (!confidence) return scores
  const byPage = new Map(confidence.pages.map((page) => [page.pageNumber, page.blocks]))
  for (const page of pages) {
    const blocks = byPage.get(page.page_number)
    if (!blocks?.length) continue
    page.elements.forEach((item, index) => {
      let best = 0
      let found: number | null = null
      for (const block of blocks) {
        const iou = overlap(item.bbox, block.bbox)
        if (iou > best) {
          best = iou
          found = block.score
        }
      }
      if (found !== null && best >= MATCH_IOU) scores.set(blockKey(page.page_number, index), found)
    })
  }
  return scores
}

/** The measured criterion a page (or the document) scores lowest on. */
export function lowestCriterion(
  scores: ConfidenceScores,
): { name: ConfidenceCriterion; score: number } | null {
  let lowest: { name: ConfidenceCriterion; score: number } | null = null
  for (const name of CRITERIA) {
    const value = scores[name]
    if (value !== null && (lowest === null || value < lowest.score)) lowest = { name, score: value }
  }
  return lowest
}

/** The pages to look at first: the lowest means, those under "good" only. */
export function pagesToReview(confidence: DocumentConfidence, limit = 3): PageConfidence[] {
  return confidence.pages
    .filter((page) => page.grade === 'poor' || page.grade === 'fair')
    .sort((a, b) => a.mean - b.mean || a.pageNumber - b.pageNumber)
    .slice(0, limit)
}

/** How a grade is drawn: plain, hatched or red. Good and excellent look the same. */
export function toneOf(grade: ConfidenceGrade): 'ok' | 'fair' | 'poor' {
  return grade === 'poor' || grade === 'fair' ? grade : 'ok'
}

/** A score as it is written: two decimals, with the decimal mark of the locale. */
export function formatScore(value: number, locale: string): string {
  return value.toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
