import type { Rect } from '../../shared/types'
import type { AnalysisEditCommand, AnalysisEditHistoryEntry, EditorElement } from './types'

/**
 * View logic of the analysis editor, as pure functions: page zoom, where the
 * block bar sits on the page, and which elements carry an edit mark.
 */

/** Zoom steps of the page view, in percent of the page's printed size. */
export const ZOOM_LEVELS = [50, 75, 90, 100, 125, 150, 200] as const
/** About 715 px for an A4 page: the page and its block bar fit a laptop screen. */
export const DEFAULT_ZOOM = 90
/** CSS pixels per PDF point at 100 %: 96 dpi over 72 points per inch. */
const PX_PER_POINT = 96 / 72

/** The next zoom step in `direction`, or the same zoom at either end. */
export function stepZoom(zoom: number, direction: 1 | -1): number {
  if (direction > 0) return ZOOM_LEVELS.find((level) => level > zoom) ?? zoom
  return [...ZOOM_LEVELS].reverse().find((level) => level < zoom) ?? zoom
}

/** Display size of a page at `zoom`, and the factor from page points to pixels. */
export function computePageBox(
  page: { width: number; height: number },
  zoom: number,
): { width: number; height: number; scale: number } {
  const scale = (zoom / 100) * PX_PER_POINT
  return {
    width: Math.round(page.width * scale),
    height: Math.round(page.height * scale),
    scale,
  }
}

/** Space above the first page (clear of the structure chip) and between two pages, in pixels. */
export const STAGE_PAD_TOP = 56
export const PAGE_GAP = 24

/** Where one page sits in the scrolled column: its top from the start of the column, and its size. */
export interface PageSlot {
  top: number
  width: number
  height: number
  scale: number
}

/** The pages stacked one under the other at `zoom`, each with its place in the column. */
export function layoutPages(
  pages: readonly { width: number; height: number }[],
  zoom: number,
): PageSlot[] {
  let top = STAGE_PAD_TOP
  return pages.map((page) => {
    const slot = { top, ...computePageBox(page, zoom) }
    top += slot.height + PAGE_GAP
    return slot
  })
}

/** Index of the page at `offset` in the column: the one it falls in, or the nearest above. */
export function findPageIndexAt(slots: readonly PageSlot[], offset: number): number {
  let index = 0
  for (let i = 1; i < slots.length; i += 1) {
    if (slots[i].top - PAGE_GAP / 2 > offset) break
    index = i
  }
  return index
}

/** First and last index of the pages that touch `[from, to]`; null when none does. */
export function findPagesBetween(
  slots: readonly PageSlot[],
  from: number,
  to: number,
): { first: number; last: number } | null {
  let first = -1
  let last = -1
  slots.forEach((slot, index) => {
    if (slot.top + slot.height < from || slot.top > to) return
    if (first < 0) first = index
    last = index
  })
  return first < 0 ? null : { first, last }
}

/**
 * Scroll offset that brings `[top, bottom]` into a view of `viewHeight` at
 * `scrollTop`, or null when it already shows. `clearTop` and `clearBottom`
 * are the strips the block bar and the view controls cover. A block is
 * centred; one taller than the view is aligned on its top.
 */
export function computeRevealScroll(
  span: { top: number; bottom: number },
  scrollTop: number,
  viewHeight: number,
  clearTop = 64,
  clearBottom = 72,
): number | null {
  const visible =
    span.top >= scrollTop + clearTop && span.bottom <= scrollTop + viewHeight - clearBottom
  if (visible) return null
  const height = span.bottom - span.top
  const target =
    height > viewHeight - clearTop - clearBottom
      ? span.top - clearTop
      : span.top + height / 2 - viewHeight / 2
  return Math.max(0, Math.round(target))
}

/** A `[l, t, r, b]` top-left page bbox in pixels; null when it has no area. */
export function toPixelRect(bbox: [number, number, number, number], scale: number): Rect | null {
  const [l, t, r, b] = bbox
  const w = (r - l) * scale
  const h = (b - t) * scale
  if (w <= 0 || h <= 0) return null
  return { x: l * scale, y: t * scale, w, h }
}

/**
 * Margin added around a block's frame, in pixels. Docling's boxes hug the
 * glyphs, so a frame drawn on the box itself cuts through the text.
 */
export const BLOCK_PAD = 3

/** The rect grown by `pad` on every side. */
export function inflateRect(rect: Rect, pad: number): Rect {
  return { x: rect.x - pad, y: rect.y - pad, w: rect.w + pad * 2, h: rect.h + pad * 2 }
}

/** Height of the block bar, and the gap kept between it, its block and its popover. */
export const BAR_HEIGHT = 40
const GAP = 6

/** Position of the block bar and of its popover, relative to the page frame. */
export interface BarPlacement {
  top: number
  /** Set when the bar starts at the block's left edge. */
  left?: number
  /** Set when the bar ends at the block's right edge (block on the right side). */
  right?: number
  /** Top of the popover (text editor, details): under the block, never over it. */
  popoverTop: number
}

/**
 * The bar goes just above the block, or just under it when the block touches
 * the top of the page. Its popover opens under the block, so the block stays
 * visible while its text is edited.
 */
export function placeBlockBar(block: Rect, frameWidth: number): BarPlacement {
  const above = block.y - BAR_HEIGHT - GAP >= 0
  const top = above ? block.y - BAR_HEIGHT - GAP : block.y + block.h + GAP
  const popoverTop = above ? block.y + block.h + GAP : top + BAR_HEIGHT + GAP
  if (block.x + block.w / 2 > frameWidth * 0.6) {
    return { top, right: Math.max(0, frameWidth - block.x - block.w), popoverTop }
  }
  return { top, left: Math.max(0, block.x), popoverTop }
}

/** Element ids a command changes in place: the element left with the new text, level or position. */
function listChangedIds(type: string, payload: Record<string, unknown>): string[] {
  if (type === 'mergeText') {
    const ids = payload.elementIds
    return Array.isArray(ids) && typeof ids[0] === 'string' ? [ids[0]] : []
  }
  if (type === 'replaceText' || type === 'setHeadingLevel' || type === 'moveElement') {
    return typeof payload.elementId === 'string' ? [payload.elementId] : []
  }
  return []
}

/**
 * Elements changed by an active saved edit or a pending one: they carry the
 * edit mark on the page and in the tree. Deleted elements are not listed.
 */
export function collectChangedIds(
  pending: readonly AnalysisEditCommand[],
  history: readonly AnalysisEditHistoryEntry[],
): Set<string> {
  const ids = new Set<string>()
  for (const entry of history) {
    if (entry.active !== true) continue
    listChangedIds(entry.commandType, entry.payload).forEach((id) => ids.add(id))
  }
  for (const command of pending) {
    listChangedIds(command.type, command as unknown as Record<string, unknown>).forEach((id) =>
      ids.add(id),
    )
  }
  return ids
}

/** Why an element is no longer in the draft. */
export type RemovalKind = 'deleted' | 'merged'

/**
 * Saved elements that the pending commands remove, each with the reason: the
 * page keeps their box under a veil until the draft is saved or discarded.
 * Deleting a section also removes its children.
 */
export function collectPendingRemovals(
  pending: readonly AnalysisEditCommand[],
  savedElements: readonly EditorElement[],
): Map<string, RemovalKind> {
  const byId = new Map(savedElements.map((element) => [element.id, element]))
  const removals = new Map<string, RemovalKind>()
  const remove = (id: string, kind: RemovalKind): void => {
    if (removals.has(id)) return
    removals.set(id, kind)
    byId.get(id)?.children.forEach((child) => remove(child, kind))
  }
  for (const command of pending) {
    if (command.type === 'deleteElement') remove(command.elementId, 'deleted')
    else if (command.type === 'deleteElements')
      command.elementIds.forEach((id) => remove(id, 'deleted'))
    else if (command.type === 'mergeText')
      command.elementIds.slice(1).forEach((id) => remove(id, 'merged'))
  }
  return removals
}

/** Number of elements of each type, most frequent first, for the layers legend. */
export function countByType(elements: readonly EditorElement[]): { type: string; count: number }[] {
  const counts = new Map<string, number>()
  for (const element of elements) counts.set(element.type, (counts.get(element.type) ?? 0) + 1)
  return [...counts.entries()]
    .map(([type, count]) => ({ type, count }))
    .sort((a, b) => b.count - a.count || a.type.localeCompare(b.type))
}

/** Title and section headings: they get the level menu and take children. */
export function isHeadingType(type: string): boolean {
  return type === 'title' || type === 'section_header'
}
