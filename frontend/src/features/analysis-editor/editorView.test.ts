import { describe, expect, it } from 'vitest'
import {
  DEFAULT_ZOOM,
  collectChangedIds,
  collectPendingPages,
  collectPendingRemovals,
  computePageBox,
  computeRevealScroll,
  findPageIndexAt,
  findPagesBetween,
  layoutPages,
  stepZoom,
  inflateRect,
  toPixelRect,
} from './editorView'
import type { AnalysisEditHistoryEntry, EditorElement } from './types'

function element(id: string, type = 'text', children: string[] = []): EditorElement {
  return {
    id,
    selfRef: `#/texts/${id}`,
    parentId: null,
    type,
    text: id,
    headingLevel: null,
    children,
    provenance: [],
    editable: true,
    supportedOperations: [],
    nonEditableReason: null,
  }
}

function entry(
  sequence: number,
  commandType: string,
  payload: Record<string, unknown>,
  active: boolean | null = true,
): AnalysisEditHistoryEntry {
  return {
    id: `c${sequence}`,
    sequence,
    commandVersion: 1,
    commandType,
    payload,
    commandHash: 'h',
    createdAt: '2026-01-01T00:00:00Z',
    active,
  }
}

describe('zoom', () => {
  it('steps through the zoom levels and stops at both ends', () => {
    expect(stepZoom(DEFAULT_ZOOM, 1)).toBe(100)
    expect(stepZoom(DEFAULT_ZOOM, -1)).toBe(75)
    expect(stepZoom(200, 1)).toBe(200)
    expect(stepZoom(50, -1)).toBe(50)
  })

  it('sizes an A4 page at 96 px per inch times the zoom', () => {
    expect(computePageBox({ width: 595.92, height: 842.88 }, 100)).toMatchObject({
      width: 795,
      height: 1124,
    })
    expect(computePageBox({ width: 595.92, height: 842.88 }, 90).width).toBe(715)
  })

  it('maps a bbox to pixels and drops an empty one', () => {
    expect(toPixelRect([10, 20, 30, 50], 2)).toEqual({ x: 20, y: 40, w: 40, h: 60 })
    expect(toPixelRect([10, 20, 10, 50], 2)).toBeNull()
    expect(inflateRect({ x: 20, y: 40, w: 40, h: 60 }, 3)).toEqual({ x: 17, y: 37, w: 46, h: 66 })
  })
})

describe('collectChangedIds', () => {
  it('marks elements changed by active saved edits and pending edits', () => {
    const history = [
      entry(1, 'replaceText', { elementId: 'a', text: 'x' }),
      entry(2, 'setHeadingLevel', { elementId: 'b', level: 2 }, false),
      entry(3, 'mergeText', { elementIds: ['c', 'd'], separator: ' ' }),
      entry(4, 'setCommandActive', { targetSequence: 2, active: false }, null),
      entry(5, 'deleteElement', { elementId: 'e' }),
    ]
    const ids = collectChangedIds(
      [
        { type: 'moveElement', elementId: 'f', targetElementId: 'a', placement: 'after' },
        { type: 'deleteElements', elementIds: ['g'] },
      ],
      history,
    )
    expect([...ids].sort()).toEqual(['a', 'c', 'f'])
  })
})

describe('collectPendingRemovals', () => {
  it('veils deleted elements, their children, and merged continuations', () => {
    const saved = [element('s', 'section_header', ['p1', 'p2']), element('p1'), element('p2')]
    const removals = collectPendingRemovals(
      [
        { type: 'mergeText', elementIds: ['m1', 'm2', 'm3'], separator: ' ' },
        { type: 'deleteElement', elementId: 's' },
      ],
      saved,
    )
    expect(Object.fromEntries(removals)).toEqual({
      m2: 'merged',
      m3: 'merged',
      s: 'deleted',
      p1: 'deleted',
      p2: 'deleted',
    })
  })
})

describe('collectPendingPages', () => {
  const on = (id: string, ...pages: number[]): EditorElement => ({
    ...element(id),
    provenance: pages.map((page) => ({ page, bbox: [0, 0, 1, 1] })),
  })

  it('names no page while nothing is pending', () => {
    expect(collectPendingPages([], [on('a', 1)], [on('a', 1)])).toEqual(new Set())
  })

  it('names the page of an element whose text or level is pending', () => {
    const elements = [on('a', 1), on('b', 2), on('c', 3)]
    const pages = collectPendingPages(
      [
        { type: 'replaceText', elementId: 'a', text: 'x' },
        { type: 'setHeadingLevel', elementId: 'c', level: 2 },
      ],
      elements,
      elements,
    )
    expect(pages).toEqual(new Set([1, 3]))
  })

  it('names the pages of a deleted element from the saved model, the draft no longer has it', () => {
    const pages = collectPendingPages(
      [{ type: 'deleteElement', elementId: 'gone' }],
      [on('kept', 1)],
      [on('kept', 1), on('gone', 4)],
    )
    expect(pages).toEqual(new Set([4]))
  })

  it('names both ends of a move and every element of a merge', () => {
    const elements = [on('a', 1), on('b', 2), on('c', 3), on('d', 5, 6)]
    const pages = collectPendingPages(
      [
        { type: 'moveElement', elementId: 'a', targetElementId: 'b', placement: 'after' },
        { type: 'mergeText', elementIds: ['c', 'd'], separator: ' ' },
      ],
      elements,
      elements,
    )
    expect(pages).toEqual(new Set([1, 2, 3, 5, 6]))
  })
})

describe('page column', () => {
  // At 75 % a page point is one pixel: the pages are 200, 100 and 200 px tall.
  const slots = layoutPages(
    [
      { width: 100, height: 200 },
      { width: 100, height: 100 },
      { width: 100, height: 200 },
    ],
    75,
  )

  it('stacks the pages under the top padding, a gap apart', () => {
    expect(slots.map((slot) => slot.top)).toEqual([64, 288, 412])
    expect(slots.map((slot) => slot.height)).toEqual([200, 100, 200])
    expect(slots[1].width).toBe(100)
    expect(slots[1].scale).toBeCloseTo(1)
  })

  it('finds the page under an offset, each half of a gap going to the nearest page', () => {
    expect(findPageIndexAt(slots, 0)).toBe(0)
    expect(findPageIndexAt(slots, 263)).toBe(0)
    expect(findPageIndexAt(slots, 275)).toBe(0)
    expect(findPageIndexAt(slots, 277)).toBe(1)
    expect(findPageIndexAt(slots, 10_000)).toBe(2)
    expect(findPageIndexAt([], 100)).toBe(0)
  })

  it('lists the pages that touch a range', () => {
    expect(findPagesBetween(slots, 0, 100)).toEqual({ first: 0, last: 0 })
    expect(findPagesBetween(slots, 250, 300)).toEqual({ first: 0, last: 1 })
    expect(findPagesBetween(slots, 0, 1000)).toEqual({ first: 0, last: 2 })
    expect(findPagesBetween(slots, 266, 286)).toBeNull()
  })
})

describe('reveal scroll', () => {
  it('leaves a block that already shows where it is', () => {
    expect(
      computeRevealScroll({ top: 300, bottom: 340 }, { scrollTop: 200, height: 600 }),
    ).toBeNull()
  })

  it('centres a block that is out of the view', () => {
    expect(computeRevealScroll({ top: 1000, bottom: 1040 }, { scrollTop: 0, height: 600 })).toBe(
      720,
    )
  })

  it('treats a block under the bar or the dock as hidden', () => {
    expect(computeRevealScroll({ top: 210, bottom: 250 }, { scrollTop: 200, height: 600 })).toBe(0)
    expect(computeRevealScroll({ top: 740, bottom: 780 }, { scrollTop: 200, height: 600 })).toBe(
      460,
    )
  })

  it('aligns a block taller than the view on its top', () => {
    expect(computeRevealScroll({ top: 1000, bottom: 2000 }, { scrollTop: 0, height: 600 })).toBe(
      976,
    )
  })
})
