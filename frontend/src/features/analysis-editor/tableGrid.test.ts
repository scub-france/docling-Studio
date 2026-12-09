import { describe, expect, it } from 'vitest'

import {
  cellAt,
  clampSlot,
  columnName,
  contains,
  expandSelection,
  isHeaderRow,
  isSingleCell,
  layoutRows,
  rectOf,
  slotName,
  stepFrom,
} from './tableGrid'
import type { EditorTable, EditorTableCell } from './types'

function cell(
  row: number,
  col: number,
  text: string,
  extra: Partial<EditorTableCell> = {},
): EditorTableCell {
  return {
    row,
    col,
    rowSpan: 1,
    colSpan: 1,
    text,
    columnHeader: false,
    rowHeader: false,
    bbox: null,
    ...extra,
  }
}

/**
 *   |    | MMLU (2 cols)  |
 *   |    | FP16  | AWQ    |
 *   | 4B | 6.77  | 4.76   |
 *   | 8B (2 rows) | 5.48 |  .   |   <- (3,2) uncovered
 */
const TABLE: EditorTable = {
  rowCount: 4,
  colCount: 3,
  cells: [
    cell(0, 0, '', { columnHeader: true }),
    cell(0, 1, 'MMLU', { colSpan: 2, columnHeader: true }),
    cell(1, 0, '', { columnHeader: true }),
    cell(1, 1, 'FP16', { columnHeader: true }),
    cell(1, 2, 'AWQ', { columnHeader: true }),
    cell(2, 0, '4B', { rowSpan: 2 }),
    cell(2, 1, '6.77'),
    cell(2, 2, '4.76'),
    cell(3, 1, '5.48'),
  ],
}

describe('cellAt', () => {
  it('finds a cell through any slot it covers, and nothing on an uncovered slot', () => {
    expect(cellAt(TABLE, 0, 2)?.text).toBe('MMLU')
    expect(cellAt(TABLE, 3, 0)?.text).toBe('4B')
    expect(cellAt(TABLE, 3, 2)).toBeNull()
    expect(cellAt(TABLE, 9, 9)).toBeNull()
  })
})

describe('layoutRows', () => {
  it('gives each cell once, where it starts, and a placeholder per uncovered slot', () => {
    const rows = layoutRows(TABLE)

    expect(rows.map((row) => row.map((slot) => slot.cell?.text ?? null))).toEqual([
      ['', 'MMLU'],
      ['', 'FP16', 'AWQ'],
      ['4B', '6.77', '4.76'],
      // The row under the tall cell starts at column 1; (3,2) is a placeholder.
      ['5.48', null],
    ])
    expect(rows[3][1]).toEqual({ row: 3, col: 2, rowSpan: 1, colSpan: 1, cell: null })
    expect(rows[0][1]).toMatchObject({ col: 1, colSpan: 2 })
  })

  it('fills a table with no cell at all with placeholders', () => {
    const rows = layoutRows({ rowCount: 2, colCount: 2, cells: [] })

    expect(rows.map((row) => row.map((slot) => [slot.row, slot.col]))).toEqual([
      [
        [0, 0],
        [0, 1],
      ],
      [
        [1, 0],
        [1, 1],
      ],
    ])
  })
})

describe('expandSelection', () => {
  it('is the cell itself for one plain cell', () => {
    expect(expandSelection(TABLE, { row: 2, col: 1 }, { row: 2, col: 1 })).toEqual({
      row: 2,
      col: 1,
      rowSpan: 1,
      colSpan: 1,
    })
  })

  it('takes a merged cell whole when a slot of it is picked', () => {
    expect(expandSelection(TABLE, { row: 0, col: 2 }, { row: 0, col: 2 })).toEqual({
      row: 0,
      col: 1,
      rowSpan: 1,
      colSpan: 2,
    })
  })

  it('spans from the anchor to the focus, whichever way it was dragged', () => {
    const rect = { row: 2, col: 1, rowSpan: 2, colSpan: 2 }
    expect(expandSelection(TABLE, { row: 2, col: 1 }, { row: 3, col: 2 })).toEqual(rect)
    expect(expandSelection(TABLE, { row: 3, col: 2 }, { row: 2, col: 1 })).toEqual(rect)
  })

  it('grows until it cuts no merged cell, in chain', () => {
    // From FP16 down to 5.48 and left to column 0: the tall 4B cell joins…
    expect(expandSelection(TABLE, { row: 1, col: 1 }, { row: 3, col: 0 })).toEqual({
      row: 1,
      col: 0,
      rowSpan: 3,
      colSpan: 2,
    })
    // …and reaching the header row takes the wide MMLU cell, hence column 2.
    expect(expandSelection(TABLE, { row: 0, col: 1 }, { row: 3, col: 0 })).toEqual({
      row: 0,
      col: 0,
      rowSpan: 4,
      colSpan: 3,
    })
  })
})

describe('selection helpers', () => {
  it('tells a rectangle that is one cell from one that holds several', () => {
    expect(isSingleCell(TABLE, { row: 0, col: 1, rowSpan: 1, colSpan: 2 })).toBe(true)
    expect(isSingleCell(TABLE, { row: 2, col: 1, rowSpan: 1, colSpan: 1 })).toBe(true)
    expect(isSingleCell(TABLE, { row: 3, col: 2, rowSpan: 1, colSpan: 1 })).toBe(true)
    expect(isSingleCell(TABLE, { row: 2, col: 1, rowSpan: 1, colSpan: 2 })).toBe(false)
  })

  it('knows what a rectangle holds', () => {
    const rect = { row: 1, col: 1, rowSpan: 2, colSpan: 2 }
    expect(contains(rect, 2, 2)).toBe(true)
    expect(contains(rect, 3, 2)).toBe(false)
    expect(contains(rect, 1, 0)).toBe(false)
  })

  it('gives the rectangle of a slot: its cell, or itself', () => {
    expect(rectOf(TABLE, { row: 3, col: 0 })).toEqual({ row: 2, col: 0, rowSpan: 2, colSpan: 1 })
    expect(rectOf(TABLE, { row: 3, col: 2 })).toEqual({ row: 3, col: 2, rowSpan: 1, colSpan: 1 })
  })

  it('brings a slot back inside a table that lost rows or columns', () => {
    expect(clampSlot(TABLE, { row: 9, col: 9 })).toEqual({ row: 3, col: 2 })
    expect(clampSlot(TABLE, { row: -1, col: 1 })).toEqual({ row: 0, col: 1 })
  })
})

describe('names', () => {
  it('names columns as a spreadsheet does', () => {
    expect([0, 1, 25, 26, 27, 51, 52, 701, 702].map(columnName)).toEqual([
      'A',
      'B',
      'Z',
      'AA',
      'AB',
      'AZ',
      'BA',
      'ZZ',
      'AAA',
    ])
  })

  it('names a slot by its column and its row', () => {
    expect(slotName({ row: 1, col: 2 })).toBe('C2')
    expect(slotName({ row: 0, col: 0 })).toBe('A1')
  })
})

describe('isHeaderRow', () => {
  it('is true when every cell starting in the row is a header', () => {
    expect(isHeaderRow(TABLE, 0)).toBe(true)
    expect(isHeaderRow(TABLE, 1)).toBe(true)
    expect(isHeaderRow(TABLE, 2)).toBe(false)
    expect(isHeaderRow({ rowCount: 1, colCount: 1, cells: [] }, 0)).toBe(false)
  })
})

describe('stepFrom', () => {
  it('moves one cell in a direction', () => {
    expect(stepFrom(TABLE, { row: 2, col: 1 }, 'right')).toEqual({ row: 2, col: 2 })
    expect(stepFrom(TABLE, { row: 2, col: 1 }, 'down')).toEqual({ row: 3, col: 1 })
    expect(stepFrom(TABLE, { row: 2, col: 1 }, 'left')).toEqual({ row: 2, col: 0 })
    expect(stepFrom(TABLE, { row: 2, col: 1 }, 'up')).toEqual({ row: 1, col: 1 })
  })

  it('steps over the rest of a merged cell', () => {
    expect(stepFrom(TABLE, { row: 0, col: 1 }, 'right')).toBeNull()
    expect(stepFrom(TABLE, { row: 2, col: 0 }, 'down')).toBeNull()
    expect(stepFrom(TABLE, { row: 0, col: 2 }, 'left')).toEqual({ row: 0, col: 0 })
  })

  it('stops at the edges of the table', () => {
    expect(stepFrom(TABLE, { row: 0, col: 0 }, 'up')).toBeNull()
    expect(stepFrom(TABLE, { row: 0, col: 0 }, 'left')).toBeNull()
    expect(stepFrom(TABLE, { row: 3, col: 2 }, 'right')).toBeNull()
    expect(stepFrom(TABLE, { row: 3, col: 2 }, 'down')).toBeNull()
  })
})
