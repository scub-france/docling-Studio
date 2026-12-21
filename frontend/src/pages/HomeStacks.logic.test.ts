import { describe, expect, it } from 'vitest'

import type { Document, DocumentAnalysisOverview } from '../shared/types'
import {
  clampPan,
  computeStackHeight,
  computeVerifiedHeight,
  COLS,
  DOCUMENT_SCALE,
  explodeStack,
  FOOT_W,
  FOOTPRINT_CAP,
  groupByMonth,
  layoutTable,
  MAX_LIFT,
  MAX_SCALE,
  MIN_SCALE,
  PAGE_CAP,
  pickThumbnails,
  placeCamera,
  PX_PER_PAGE,
  SHEET_CAP,
  spaceFootprints,
  THUMB_CAP,
  toMonthKey,
  zoomAround,
} from './HomeStacks.logic'

function doc(id: string, createdAt: string, pageCount: number | null = 10): Document {
  return { id, filename: `${id}.pdf`, pageCount, createdAt } as Document
}

function entry(extra: Partial<DocumentAnalysisOverview> = {}): DocumentAnalysisOverview {
  return {
    documentId: 'd',
    analysisCount: 1,
    currentAnalysisId: 'a1',
    latestAnalysis: null,
    verifiedPageCount: 0,
    ...extra,
  }
}

const STAGE = { width: 1200, height: 700 }

describe('stack height', () => {
  it('grows with the pages and stops at the cap', () => {
    expect(computeStackHeight(10)).toBe(10 * PX_PER_PAGE)
    expect(computeStackHeight(PAGE_CAP)).toBe(MAX_LIFT)
    expect(computeStackHeight(400)).toBe(MAX_LIFT)
  })

  it('stays one sheet high without a page count', () => {
    expect(computeStackHeight(null)).toBe(PX_PER_PAGE)
    expect(computeStackHeight(0)).toBe(PX_PER_PAGE)
  })
})

describe('verified band', () => {
  it('is the verified share of the stack, from the top', () => {
    expect(computeVerifiedHeight(20, entry({ verifiedPageCount: 10 }))).toBe(
      Math.round(computeStackHeight(20) / 2),
    )
  })

  it('is empty without a current analysis or a verified page', () => {
    expect(computeVerifiedHeight(20, undefined)).toBe(0)
    expect(
      computeVerifiedHeight(20, entry({ currentAnalysisId: null, verifiedPageCount: 5 })),
    ).toBe(0)
    expect(computeVerifiedHeight(20, entry())).toBe(0)
  })

  it('stays visible for a single verified page of a long document', () => {
    expect(computeVerifiedHeight(400, entry({ verifiedPageCount: 1 }))).toBe(2)
  })
})

describe('layoutTable', () => {
  it('groups the documents by import month, newest month and newest document first', () => {
    const table = layoutTable(
      [
        doc('oct-a', '2026-10-27T10:00:00'),
        doc('dec-a', '2026-12-11T10:00:00'),
        doc('oct-b', '2026-10-29T10:00:00'),
      ],
      new Map(),
    )

    expect(table.plates.map((plate) => plate.key)).toEqual(['2026-12', '2026-10'])
    expect(table.plates[1].stacks.map((stack) => stack.doc.id)).toEqual(['oct-b', 'oct-a'])
    expect(table.stacks.map((stack) => stack.doc.id)).toEqual(['dec-a', 'oct-b', 'oct-a'])
    expect(table.plates[0].month).toEqual(new Date(2026, 11, 1))
  })

  it('lays a month out in rows of eight, inside its plate', () => {
    const docs = Array.from({ length: COLS + 2 }, (_, i) =>
      doc(`d${i}`, `2026-11-${String(20 - i).padStart(2, '0')}T10:00:00`),
    )
    const [plate] = layoutTable(docs, new Map()).plates

    const rows = new Set(plate.stacks.map((stack) => stack.y))
    expect(rows.size).toBe(2)
    expect(plate.stacks[COLS].x).toBe(plate.stacks[0].x)
    for (const stack of plate.stacks) {
      expect(stack.x).toBeGreaterThanOrEqual(plate.x)
      expect(stack.x + FOOT_W).toBeLessThanOrEqual(plate.x + plate.w)
      expect(stack.y).toBeGreaterThan(plate.y)
      expect(stack.y).toBeLessThan(plate.y + plate.h)
    }
  })

  it('wraps plates to a new row and keeps them apart', () => {
    const docs = ['01', '02', '03', '04', '05'].map((m) => doc(`m${m}`, `2026-${m}-15T10:00:00`))
    const { plates, width, height } = layoutTable(docs, new Map())

    expect(new Set(plates.map((plate) => plate.y)).size).toBeGreaterThan(1)
    for (const a of plates) {
      expect(a.x + a.w).toBeLessThanOrEqual(width)
      expect(a.y + a.h).toBeLessThanOrEqual(height)
      for (const b of plates) {
        if (a === b) continue
        const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y
        expect(apart, `${a.key} / ${b.key}`).toBe(true)
      }
    }
  })

  it('reads the verified band from the overview', () => {
    const table = layoutTable(
      [doc('d1', '2026-12-01T10:00:00', 10)],
      new Map([['d1', entry({ documentId: 'd1', verifiedPageCount: 10 })]]),
    )
    expect(table.stacks[0].verifiedHeight).toBe(table.stacks[0].height)
  })

  it('is an empty table without documents', () => {
    expect(layoutTable([], new Map()).stacks).toEqual([])
  })
})

describe('placeCamera', () => {
  const docs = [
    ...Array.from({ length: 12 }, (_, i) => doc(`dec${i}`, '2026-12-05T10:00:00')),
    ...Array.from({ length: 20 }, (_, i) => doc(`oct${i}`, '2026-10-05T10:00:00')),
  ]
  const table = layoutTable(docs, new Map())

  it('frames the whole table at the library level', () => {
    const camera = placeCamera(table, 'library', 'oct3', STAGE)
    expect(camera.cx).toBe(table.width / 2)
    expect(camera.cy).toBe(table.height / 2)
  })

  it('closes in on the month of the selection, then on the selection', () => {
    const library = placeCamera(table, 'library', 'oct3', STAGE)
    const month = placeCamera(table, 'month', 'oct3', STAGE)
    const document = placeCamera(table, 'document', 'oct3', STAGE)
    const october = table.plates.find((plate) => plate.key === '2026-10')!
    const stack = october.stacks.find((s) => s.doc.id === 'oct3')!

    expect(month.cx).toBe(october.x + october.w / 2)
    expect(month.scale).toBeGreaterThan(library.scale)
    expect(document.cx).toBe(stack.x + FOOT_W / 2)
    expect(document.scale).toBe(DOCUMENT_SCALE)
  })

  it('falls back to the whole table without a selection', () => {
    expect(placeCamera(table, 'document', null, STAGE)).toEqual(
      placeCamera(table, 'library', null, STAGE),
    )
  })
})

describe('clampPan', () => {
  const docs = Array.from({ length: 13 }, (_, month) =>
    Array.from({ length: 24 }, (_, i) =>
      doc(`m${month}-${i}`, `2026-${String((month % 12) + 1).padStart(2, '0')}-05T10:00:00`),
    ),
  ).flat()
  const table = layoutTable(docs, new Map())

  it("leaves the camera's own framing alone, even on a stack at the table's edge", () => {
    // A wide screen: the stack centred at Document zoom sits past the limit.
    const wide = { width: 1900, height: 950 }
    for (const d of docs) {
      const camera = placeCamera(table, 'document', d.id, wide)
      const held = clampPan({ x: 0, y: 0 }, table, camera, camera.scale, wide)
      expect(held.x).toBeCloseTo(0)
      expect(held.y).toBeCloseTo(0)
    }
  })

  it('stops a drag at a cap, whatever its length', () => {
    const camera = placeCamera(table, 'library', null, STAGE)
    const far = clampPan({ x: 1e5, y: 1e5 }, table, camera, camera.scale, STAGE)
    expect(clampPan({ x: 1e7, y: 1e7 }, table, camera, camera.scale, STAGE)).toEqual(far)
    expect(far.x).toBeLessThan(STAGE.width)
    expect(far.y).toBeLessThan(STAGE.height)
  })
})

describe('explodeStack', () => {
  it('draws one sheet per page, up to the cap', () => {
    expect(explodeStack(17, undefined).count).toBe(17)
    expect(explodeStack(240, undefined).count).toBe(SHEET_CAP)
  })

  it('keeps an exploded stack under 200 px', () => {
    for (const pages of [1, 17, 40, 240]) {
      const sheets = explodeStack(pages, undefined)
      expect((sheets.count - 1) * sheets.gap).toBeLessThanOrEqual(200)
    }
  })

  it('greens the verified share of the sheets', () => {
    expect(explodeStack(15, entry({ verifiedPageCount: 5 })).verified).toBe(5)
    expect(explodeStack(240, entry({ verifiedPageCount: 120 })).verified).toBe(30)
    expect(explodeStack(240, entry({ verifiedPageCount: 1 })).verified).toBe(1)
    expect(
      explodeStack(15, entry({ currentAnalysisId: null, verifiedPageCount: 5 })).verified,
    ).toBe(0)
  })
})

describe('toMonthKey', () => {
  it('is the year and month', () => {
    expect(toMonthKey('2026-03-15T12:00:00')).toBe('2026-03')
  })
})

describe('groupByMonth', () => {
  it('puts the newest month first, and its newest document first', () => {
    const groups = groupByMonth([
      doc('oct-a', '2026-10-27T10:00:00'),
      doc('dec-a', '2026-12-11T10:00:00'),
      doc('oct-b', '2026-10-29T10:00:00'),
    ])
    expect([...groups.keys()]).toEqual(['2026-12', '2026-10'])
    expect(groups.get('2026-10')!.map((d) => d.id)).toEqual(['oct-b', 'oct-a'])
  })
})

describe('spaceFootprints', () => {
  it('draws one footprint per analysis, each further out, up to the cap', () => {
    expect(spaceFootprints(0)).toEqual([])
    expect(spaceFootprints(2)).toEqual([7, 15])
    expect(spaceFootprints(9)).toHaveLength(FOOTPRINT_CAP)
  })
})

describe('zoomAround', () => {
  const view = { scale: 1, pan: { x: 0, y: 0 } }

  it('keeps the point under the pointer where it is', () => {
    const at = { x: 100, y: -40 }
    const lift = 16
    const next = zoomAround(view, 2, at, lift)
    // A point of the table on screen: pan + lift + scale * (its offset from the camera).
    const before = {
      x: (at.x - view.pan.x) / view.scale,
      y: (at.y - lift - view.pan.y) / view.scale,
    }
    expect(next.scale).toBe(2)
    expect(next.pan.x + before.x * next.scale).toBeCloseTo(at.x)
    expect(next.pan.y + lift + before.y * next.scale).toBeCloseTo(at.y)
  })

  it('stops at the scale limits', () => {
    expect(zoomAround(view, 100, { x: 0, y: 0 }, 0).scale).toBe(MAX_SCALE)
    expect(zoomAround(view, 0.001, { x: 0, y: 0 }, 0).scale).toBe(MIN_SCALE)
    const atMax = { scale: MAX_SCALE, pan: { x: 5, y: 5 } }
    expect(zoomAround(atMax, 2, { x: 10, y: 10 }, 0)).toBe(atMax)
  })
})

describe('pickThumbnails', () => {
  const library = (count: number, months = 1) =>
    layoutTable(
      Array.from({ length: count }, (_, i) =>
        doc(`d${i}`, `2026-${String(12 - (i % months)).padStart(2, '0')}-05T10:00:00`),
      ),
      new Map(),
    )

  it('shows every thumbnail of a small library', () => {
    const table = library(THUMB_CAP)
    expect(pickThumbnails(table, 'library', 'd0')).toHaveLength(THUMB_CAP)
  })

  it('shows only the selection in a large library seen whole', () => {
    expect(pickThumbnails(library(THUMB_CAP + 1), 'library', 'd3')).toEqual(['d3'])
    expect(pickThumbnails(library(THUMB_CAP + 1), 'library', null)).toEqual([])
  })

  it('shows the month of the selection, nearest first, up to the cap', () => {
    const table = library(120, 2)
    const month = table.plates.find((plate) => plate.stacks.some((s) => s.doc.id === 'd10'))!
    const picked = pickThumbnails(table, 'month', 'd10')

    expect(picked).toHaveLength(THUMB_CAP)
    expect(picked[0]).toBe('d10')
    const inMonth = new Set(month.stacks.map((stack) => stack.doc.id))
    expect(picked.every((id) => inMonth.has(id))).toBe(true)
  })

  it('keeps the selection close in, and the month around it', () => {
    const table = library(10)
    const picked = pickThumbnails(table, 'document', 'd4')
    expect(picked[0]).toBe('d4')
    expect(picked).toHaveLength(10)
  })

  it('shows nothing close in without a selection', () => {
    expect(pickThumbnails(library(3), 'month', null)).toEqual([])
  })
})
