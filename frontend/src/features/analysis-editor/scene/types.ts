/** What the analysis scene draws, independent of the editor store. */
import type { PageReviewStatus } from '../../../shared/types'

/** `[left, top, right, bottom]` in page points, origin at the top left. */
export type Bbox = [number, number, number, number]

/** The three ways to look at the document: every page small, one column, a page beside its text. */
export type SceneView = 'overview' | 'page' | 'twin'

/**
 * One element of the document, as the scene shows it. The scene receives the
 * elements in reading order.
 */
export interface SceneElement {
  id: string
  /**
   * Ties the element to its boxes on the pages: the Docling `self_ref` of the
   * page items, or `"<page_number>:<index>"` for an item that has none.
   */
  selfRef: string
  type: string
  text: string | null
  headingLevel: number | null
  /** Depth in the document tree: 0 for a top-level element. */
  depth: number
  /** Its text can be typed in Side by side (edit mode only). */
  editable: boolean
  /** It can be moved in the reading order: its row can be dragged (edit mode only). */
  movable?: boolean
}

/** A box that a pending edit removes: it stays on its page under a veil with this label. */
export interface SceneVeil {
  pageNumber: number
  bbox: Bbox
  label: string
}

/**
 * Words quoted from the document, drawn on the pages as a highlighter would:
 * one stroke per line, one colour per quote, and its number on a tab in the
 * margin. The scene only draws them; it does not know who quotes.
 */
export interface SceneQuote {
  n: number
  /** The colour of the strokes, and of the number written on its tab. */
  color: string
  ink: string
  /** One stroke per line, in fractions of its page (0 to 1), origin at the top left. */
  strokes: readonly { pageNumber: number; rect: Bbox }[]
  /** Without strokes (the page has no text there): the elements lit instead, in the same colour. */
  elementIds: readonly string[]
}

/** What the slot of the block bar receives. */
export interface SceneBarProps {
  /** The selected element ids, as given to the scene. */
  ids: readonly string[]
  view: SceneView
  /** The reading line is shown: the bar may offer to move the block in it. */
  readingLine: boolean
  /** Rank of a single selected element in the reading order, when it has a box. */
  rank: number | undefined
  /** Page of the box the bar speaks of, and that box's size in points. */
  pageNumber: number | null
  size: { width: number; height: number } | null
  clear: () => void
}

/** Attribution of a verified page mark. */
export interface PageReviewAttribution {
  verifiedByUserId?: string | null
  verifiedByName?: string | null
}

/**
 * The verified state of the pages (#459), as the scene shows it. The scene
 * only draws it and says which page the viewer wants to mark.
 */
export interface ScenePageReviews {
  /** Marked pages by page number; a page without a mark is absent. */
  statuses: ReadonlyMap<number, PageReviewStatus>
  /** Pages holding unsaved edits: they are verified once saved. */
  unsaved: ReadonlySet<number>
  /** Pages whose mark is being written. */
  busy: ReadonlySet<number>
  /** Optional verifier attribution by page number. */
  verifiedBy?: ReadonlyMap<number, PageReviewAttribution>
}

/**
 * Docling's confidence scores, as the scene draws them: the score of a page
 * under its thumbnail, and, where a page is shown at full size, the score of
 * each block: in the margin beside it in Page view, on its row in Side by side. The scene does not compute anything: the labels arrive
 * written.
 */
export interface SceneBlockScore {
  /** The score itself, to tell two boxes of one element apart. */
  value: number
  label: string
  tone: 'sure' | 'unsure' | 'low'
}

export interface SceneConfidence {
  /** The rated pages, by page number. */
  pages: ReadonlyMap<number, { label: string; tone: 'ok' | 'fair' | 'poor' }>
  /**
   * The scores of the page items to show, by `"<page_number>:<index>"`, each
   * with how sure Docling was: `low` in red, `unsure` in amber, `sure` quiet.
   * Null when there is none to show.
   */
  blocks: ReadonlyMap<string, SceneBlockScore> | null
}

/** What a page shows: its mark, or `todo` when it has none. */
export type PageReviewMark = PageReviewStatus | 'todo'

export function reviewMarkOf(reviews: ScenePageReviews, pageNumber: number): PageReviewMark {
  // Unsaved edits on a verified page already read as a change to look at.
  if (reviews.unsaved.has(pageNumber) && reviews.statuses.has(pageNumber)) return 'modified'
  return reviews.statuses.get(pageNumber) ?? 'todo'
}
