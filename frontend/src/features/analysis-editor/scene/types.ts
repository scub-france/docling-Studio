/** What the analysis scene draws, independent of the editor store. */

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
}

/** A box that a pending edit removes: it stays on its page under a veil with this label. */
export interface SceneVeil {
  pageNumber: number
  bbox: Bbox
  label: string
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
  /** Page of the box the bar is tied to, and that box's size in points. */
  pageNumber: number | null
  size: { width: number; height: number } | null
  /** Where the bar's popover opens, from the top of the bar. */
  popover: { offset: number; align: 'left' | 'right' }
  /** Open Side by side on the single selected element, its text field focused. */
  editText: () => void
  clear: () => void
}
