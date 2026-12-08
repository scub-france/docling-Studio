import { describe, expect, it } from 'vitest'
import {
  BAR_HEIGHT,
  DEFAULT_ZOOM,
  collectChangedIds,
  collectPendingRemovals,
  computePageBox,
  computeRevealScroll,
  countByType,
  findPageIndexAt,
  findPagesBetween,
  layoutPages,
  placeBlockBar,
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

describe('placeBlockBar', () => {
  it('puts the bar above the block and the popover under it', () => {
    const placement = placeBlockBar({ x: 70, y: 200, w: 400, h: 50 }, 715)
    expect(placement).toEqual({ top: 200 - BAR_HEIGHT - 6, left: 70, popoverTop: 256 })
  })

  it('puts the bar under a block that touches the top of the page', () => {
    const placement = placeBlockBar({ x: 70, y: 10, w: 400, h: 30 }, 715)
    expect(placement.top).toBe(46)
    expect(placement.popoverTop).toBe(46 + BAR_HEIGHT + 6)
  })

  it('aligns the bar on the right edge of a block on the right side', () => {
    const placement = placeBlockBar({ x: 500, y: 300, w: 150, h: 40 }, 715)
    expect(placement.right).toBe(65)
    expect(placement.left).toBeUndefined()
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

describe('countByType', () => {
  it('counts elements per type, most frequent first', () => {
    expect(countByType([element('a'), element('b', 'table'), element('c')])).toEqual([
      { type: 'text', count: 2 },
      { type: 'table', count: 1 },
    ])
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
    expect(slots.map((slot) => slot.top)).toEqual([56, 280, 404])
    expect(slots.map((slot) => slot.height)).toEqual([200, 100, 200])
    expect(slots[1].width).toBe(100)
    expect(slots[1].scale).toBeCloseTo(1)
  })

  it('finds the page under an offset, each half of a gap going to the nearest page', () => {
    expect(findPageIndexAt(slots, 0)).toBe(0)
    expect(findPageIndexAt(slots, 255)).toBe(0)
    expect(findPageIndexAt(slots, 267)).toBe(0)
    expect(findPageIndexAt(slots, 269)).toBe(1)
    expect(findPageIndexAt(slots, 10_000)).toBe(2)
    expect(findPageIndexAt([], 100)).toBe(0)
  })

  it('lists the pages that touch a range', () => {
    expect(findPagesBetween(slots, 0, 100)).toEqual({ first: 0, last: 0 })
    expect(findPagesBetween(slots, 250, 300)).toEqual({ first: 0, last: 1 })
    expect(findPagesBetween(slots, 0, 1000)).toEqual({ first: 0, last: 2 })
    expect(findPagesBetween(slots, 258, 278)).toBeNull()
  })
})

describe('reveal scroll', () => {
  it('leaves a block that already shows where it is', () => {
    expect(computeRevealScroll({ top: 300, bottom: 340 }, 200, 600)).toBeNull()
  })

  it('centres a block that is out of the view', () => {
    expect(computeRevealScroll({ top: 1000, bottom: 1040 }, 0, 600)).toBe(720)
  })

  it('treats a block under the bar or the view controls as hidden', () => {
    expect(computeRevealScroll({ top: 210, bottom: 250 }, 200, 600)).toBe(0)
    expect(computeRevealScroll({ top: 740, bottom: 780 }, 200, 600)).toBe(460)
  })

  it('aligns a block taller than the view on its top', () => {
    expect(computeRevealScroll({ top: 1000, bottom: 2000 }, 0, 600)).toBe(936)
  })
})
