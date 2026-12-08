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
 * - Heading level: `level` of a section header, at least 1. A title has none.
 * - Depth: how many headings are open above the element. A heading closes the
 *   headings of its level and below; the title sits above every section.
 */
export function buildReadElements(pages: readonly Page[]): SceneElement[] {
  const elements: SceneElement[] = []
  const seen = new Set<string>()
  // Ranks of the open headings, outermost first: 0 for the title, then the levels.
  const open: number[] = []
  for (const page of pages) {
    page.elements.forEach((item, index) => {
      const ref = boxRef(page.page_number, index, item.self_ref)
      if (seen.has(ref)) return
      seen.add(ref)
      const rank = headingRank(item)
      let depth = open.length
      if (rank !== null) {
        while (open.length && open[open.length - 1] >= rank) open.pop()
        depth = open.length
        open.push(rank)
      }
      elements.push({
        id: ref,
        selfRef: ref,
        type: item.type,
        text: item.content || null,
        headingLevel: item.type === 'section_header' ? Math.max(1, item.level) : null,
        depth,
        editable: false,
      })
    })
  }
  return elements
}

function headingRank(item: PageElement): number | null {
  if (item.type === 'title') return 0
  return item.type === 'section_header' ? Math.max(1, item.level) : null
}
