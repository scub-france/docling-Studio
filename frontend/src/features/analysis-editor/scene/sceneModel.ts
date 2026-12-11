import type { Page } from '../../../shared/types'
import { isHeadingType, toPixelRect } from '../editorView'
import type { Bbox, SceneElement } from './types'

/**
 * The document as the scene lays it out, as pure functions: which boxes
 * belong to which element, the reading order of the blocks, the rows of Side
 * by side, the headings of the Overview.
 */

/** One box of an element on a page. */
export interface SceneBox {
  pageIndex: number
  pageNumber: number
  /** Index of the item in `page.elements`. */
  index: number
  bbox: Bbox
}

/** The key that ties a page item to its element: its `self_ref`, or its page and index. */
export function boxRef(pageNumber: number, index: number, selfRef?: string): string {
  return selfRef || `${pageNumber}:${index}`
}

/** Every box with an area, by element ref, in page order then item order. */
export function indexBoxes(pages: readonly Page[]): Map<string, SceneBox[]> {
  const boxes = new Map<string, SceneBox[]>()
  pages.forEach((page, pageIndex) => {
    page.elements.forEach((item, index) => {
      if (!toPixelRect(item.bbox, 1)) return
      const ref = boxRef(page.page_number, index, item.self_ref)
      const box = { pageIndex, pageNumber: page.page_number, index, bbox: item.bbox }
      const list = boxes.get(ref)
      if (list) list.push(box)
      else boxes.set(ref, [box])
    })
  })
  return boxes
}

/** Ids of the elements that have a box, in reading order: the blocks the reading line ranks. */
export function orderWithBoxes(
  elements: readonly SceneElement[],
  boxes: ReadonlyMap<string, readonly SceneBox[]>,
): string[] {
  return elements.filter((element) => boxes.has(element.selfRef)).map((element) => element.id)
}

/** How a station on the reading line looks: a disc, a rounded square, a ring. */
export type StationKind = 'head' | 'table' | 'text'

export function stationKind(type: string): StationKind {
  if (isHeadingType(type)) return 'head'
  return type === 'table' ? 'table' : 'text'
}

/** The short mono tag before a row of Side by side: H2 (H when the level is unknown), T, ¶, •, TAB, IMG. */
export function rowTag(element: Pick<SceneElement, 'type' | 'headingLevel'>): string {
  if (element.type === 'title') return 'T'
  if (element.type === 'section_header') return `H${element.headingLevel ?? ''}`
  if (element.type === 'list_item') return '•'
  if (element.type === 'table') return 'TAB'
  if (element.type === 'picture') return 'IMG'
  return '¶'
}

/**
 * The rows of Side by side, by page number, each in reading order. An element
 * is listed on every page it has a box on. One with no box on any page is
 * listed after the element that precedes it in reading order, on the last page
 * of that element, or on the first page when nothing precedes it.
 */
export function groupRowsByPage(
  elements: readonly SceneElement[],
  boxes: ReadonlyMap<string, readonly SceneBox[]>,
  pages: readonly Page[],
): Map<number, string[]> {
  const rows = new Map<number, string[]>(pages.map((page) => [page.page_number, []]))
  let lastPage = pages[0]?.page_number
  for (const element of elements) {
    const own = boxes.get(element.selfRef)
    if (own?.length) {
      const numbers = [...new Set(own.map((box) => box.pageNumber))]
      numbers.forEach((pageNumber) => rows.get(pageNumber)?.push(element.id))
      lastPage = Math.max(...numbers)
    } else if (lastPage !== undefined) {
      rows.get(lastPage)?.push(element.id)
    }
  }
  return rows
}

/** The headings whose first box is on each page, in reading order, for the Overview. */
export function headingsByPage(
  elements: readonly SceneElement[],
  boxes: ReadonlyMap<string, readonly SceneBox[]>,
): Map<number, SceneElement[]> {
  const headings = new Map<number, SceneElement[]>()
  for (const element of elements) {
    const first = isHeadingType(element.type) ? boxes.get(element.selfRef)?.[0] : undefined
    if (!first) continue
    const list = headings.get(first.pageNumber)
    if (list) list.push(element)
    else headings.set(first.pageNumber, [element])
  }
  return headings
}

/** A ref as a test hook suffix: `#/texts/12` gives `texts-12`. */
export function refSlug(ref: string): string {
  return ref.replace(/[^a-zA-Z0-9]+/g, '-').replace(/^-|-$/g, '')
}

/** A text as a test hook suffix: `Editor alpha marker.` gives `editor-alpha-marker`. */
export function textSlug(text: string | null): string {
  return (text ?? '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
}

/**
 * Tint of a block in the Overview: headings orange, tables violet, running
 * text gray. Drawn on the white PDF page, so the same in both themes.
 */
const OVERVIEW_TINTS: Readonly<Record<string, string>> = {
  title: '#f97316',
  section_header: '#f97316',
  table: '#8b5cf6',
  picture: '#22c55e',
  text: '#a1a1aa',
  paragraph: '#a1a1aa',
  list_item: '#71717a',
  list: '#71717a',
}

export function overviewTint(type: string): string {
  return OVERVIEW_TINTS[type] ?? '#9ca3af'
}
