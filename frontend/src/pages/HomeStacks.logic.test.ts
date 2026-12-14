import { describe, expect, it } from 'vitest'

import type { Document, DocumentAnalysisOverview } from '../shared/types'
import {
  cameraFor,
  COLS,
  DOCUMENT_SCALE,
  explodedSheets,
  FOOT_W,
  layoutTable,
  matchesQuery,
  MAX_LIFT,
  monthKey,
  PAGE_CAP,
  PX_PER_PAGE,
  SHEET_CAP,
  stackHeight,
  verifiedHeight,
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
    expect(stackHeight(10)).toBe(10 * PX_PER_PAGE)
    expect(stackHeight(PAGE_CAP)).toBe(MAX_LIFT)
    expect(stackHeight(400)).toBe(MAX_LIFT)
  })

  it('stays one sheet high without a page count', () => {
    expect(stackHeight(null)).toBe(PX_PER_PAGE)
    expect(stackHeight(0)).toBe(PX_PER_PAGE)
  })
})

describe('verified band', () => {
  it('is the verified share of the stack, from the top', () => {
    expect(verifiedHeight(20, entry({ verifiedPageCount: 10 }))).toBe(
      Math.round(stackHeight(20) / 2),
    )
  })

  it('is empty without an active analysis or a verified page', () => {
    expect(verifiedHeight(20, undefined)).toBe(0)
    expect(verifiedHeight(20, entry({ currentAnalysisId: null, verifiedPageCount: 5 }))).toBe(0)
    expect(verifiedHeight(20, entry())).toBe(0)
  })

  it('stays visible for a single verified page of a long document', () => {
    expect(verifiedHeight(400, entry({ verifiedPageCount: 1 }))).toBe(2)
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

describe('cameraFor', () => {
  const docs = [
    ...Array.from({ length: 12 }, (_, i) => doc(`dec${i}`, '2026-12-05T10:00:00')),
    ...Array.from({ length: 20 }, (_, i) => doc(`oct${i}`, '2026-10-05T10:00:00')),
  ]
  const table = layoutTable(docs, new Map())

  it('frames the whole table at the library level', () => {
    const camera = cameraFor(table, 'library', 'oct3', STAGE)
    expect(camera.cx).toBe(table.width / 2)
    expect(camera.cy).toBe(table.height / 2)
  })

  it('closes in on the month of the selection, then on the selection', () => {
    const library = cameraFor(table, 'library', 'oct3', STAGE)
    const month = cameraFor(table, 'month', 'oct3', STAGE)
    const document = cameraFor(table, 'document', 'oct3', STAGE)
    const october = table.plates.find((plate) => plate.key === '2026-10')!
    const stack = october.stacks.find((s) => s.doc.id === 'oct3')!

    expect(month.cx).toBe(october.x + october.w / 2)
    expect(month.scale).toBeGreaterThan(library.scale)
    expect(document.cx).toBe(stack.x + FOOT_W / 2)
    expect(document.scale).toBe(DOCUMENT_SCALE)
  })

  it('falls back to the whole table without a selection', () => {
    expect(cameraFor(table, 'document', null, STAGE)).toEqual(
      cameraFor(table, 'library', null, STAGE),
    )
  })
})

describe('explodedSheets', () => {
  it('draws one sheet per page, up to the cap', () => {
    expect(explodedSheets(17, undefined).count).toBe(17)
    expect(explodedSheets(240, undefined).count).toBe(SHEET_CAP)
  })

  it('keeps an exploded stack under 200 px', () => {
    for (const pages of [1, 17, 40, 240]) {
      const sheets = explodedSheets(pages, undefined)
      expect((sheets.count - 1) * sheets.gap).toBeLessThanOrEqual(200)
    }
  })

  it('greens the verified share of the sheets', () => {
    expect(explodedSheets(15, entry({ verifiedPageCount: 5 })).verified).toBe(5)
    expect(explodedSheets(240, entry({ verifiedPageCount: 120 })).verified).toBe(30)
    expect(explodedSheets(240, entry({ verifiedPageCount: 1 })).verified).toBe(1)
    expect(
      explodedSheets(15, entry({ currentAnalysisId: null, verifiedPageCount: 5 })).verified,
    ).toBe(0)
  })
})

describe('matchesQuery', () => {
  it('matches part of the file name, whatever the case, and everything when empty', () => {
    expect(matchesQuery({ filename: 'Manual_Install.pdf' }, 'manual')).toBe(true)
    expect(matchesQuery({ filename: 'report.pdf' }, 'manual')).toBe(false)
    expect(matchesQuery({ filename: 'report.pdf' }, '  ')).toBe(true)
  })
})

describe('monthKey', () => {
  it('is the year and month', () => {
    expect(monthKey('2026-03-15T12:00:00')).toBe('2026-03')
  })
})
