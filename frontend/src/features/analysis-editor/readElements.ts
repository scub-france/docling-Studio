import type { Page, PageElement } from '../../shared/types'
import { boxRef } from './scene/sceneModel'
import type { SceneElement } from './scene/types'

/**
 * The elements of a finished analysis as the read view shows them, built from
 * its page projection alone (no editor model is loaded to read).
 *
 * - Order: the pages in order, the items of each page in order. Docling lists
 *   the page items in reading order, so this is the reading order.
 * - Id and ref: the item's `self_ref`, or `"<page_number>:<index>"` for an
 *   item that has none, the same key the scene ties boxes with (`boxRef`).
 *   An item listed on several pages (its boxes) is one element, met first.
 * - Heading level: unknown. `level` of a page item is its depth in Docling's
 *   tree, not the level of a heading, so a section header carries none and the
 *   scene names it without a number.
 * - Depth: 0 for a title or a section header, and for what comes before the
 *   first of them; 1 for what follows one, so a section reads as a block.
 */
export function buildReadElements(pages: readonly Page[]): SceneElement[] {
  const elements: SceneElement[] = []
  const seen = new Set<string>()
  let underHeading = false
  for (const page of pages) {
    page.elements.forEach((item, index) => {
      const ref = boxRef(page.page_number, index, item.self_ref)
      if (seen.has(ref)) return
      seen.add(ref)
      const heading = isHeading(item)
      const depth = heading || !underHeading ? 0 : 1
      if (heading) underHeading = true
      elements.push({
        id: ref,
        selfRef: ref,
        type: item.type,
        text: item.content || null,
        headingLevel: null,
        depth,
        editable: false,
      })
    })
  }
  return elements
}

function isHeading(item: PageElement): boolean {
  return item.type === 'title' || item.type === 'section_header'
}
