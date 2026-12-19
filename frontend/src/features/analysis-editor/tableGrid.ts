/**
 * Reading and selecting in the grid of a table (#461). Pure helpers, unit
 * tested without a DOM. The corrections themselves are the server's: the
 * client only says which one, on which slot.
 *
 * Rows and columns count from 0. A cell covers one slot, or a rectangle of
 * them when it is merged; a slot no cell covers is an empty cell that does
 * not exist yet.
 */
import type { EditorTable, EditorTableCell } from './types'

export interface Slot {
  row: number
  col: number
}

/** A rectangle of slots. */
export interface SlotRect extends Slot {
  rowSpan: number
  colSpan: number
}

/** What one `<td>` shows: a cell, or an uncovered slot (`cell` null). */
export interface GridSlot extends SlotRect {
  cell: EditorTableCell | null
}

export function cellAt(table: EditorTable, row: number, col: number): EditorTableCell | null {
  return (
    table.cells.find(
      (cell) =>
        cell.row <= row &&
        row < cell.row + cell.rowSpan &&
        cell.col <= col &&
        col < cell.col + cell.colSpan,
    ) ?? null
  )
}

/**
 * The table as rows of `<td>`: each cell once, where it starts, and a 1x1
 * placeholder for every slot no cell covers, so each row keeps its columns.
 */
export function layoutRows(table: EditorTable): GridSlot[][] {
  const covered = new Set<string>()
  for (const cell of table.cells) {
    for (let r = cell.row; r < cell.row + cell.rowSpan; r++) {
      for (let c = cell.col; c < cell.col + cell.colSpan; c++) covered.add(`${r}:${c}`)
    }
  }
  const rows: GridSlot[][] = Array.from({ length: table.rowCount }, () => [])
  for (const cell of table.cells) {
    if (cell.row >= table.rowCount) continue
    rows[cell.row].push({
      row: cell.row,
      col: cell.col,
      rowSpan: cell.rowSpan,
      colSpan: cell.colSpan,
      cell,
    })
  }
  for (let r = 0; r < table.rowCount; r++) {
    for (let c = 0; c < table.colCount; c++) {
      if (!covered.has(`${r}:${c}`))
        rows[r].push({ row: r, col: c, rowSpan: 1, colSpan: 1, cell: null })
    }
    rows[r].sort((a, b) => a.col - b.col)
  }
  return rows
}

/** The rectangle a slot stands for: its cell's, or itself when uncovered. */
export function rectOf(table: EditorTable, slot: Slot): SlotRect {
  const cell = cellAt(table, slot.row, slot.col)
  return cell
    ? { row: cell.row, col: cell.col, rowSpan: cell.rowSpan, colSpan: cell.colSpan }
    : { row: slot.row, col: slot.col, rowSpan: 1, colSpan: 1 }
}

/**
 * The smallest rectangle holding both slots that cuts through no merged
 * cell: a cell it touches is taken whole, as a spreadsheet does. A merge of
 * this rectangle is therefore always one the table accepts.
 */
export function expandSelection(table: EditorTable, anchor: Slot, focus: Slot): SlotRect {
  let top = Math.min(anchor.row, focus.row)
  let left = Math.min(anchor.col, focus.col)
  let bottom = Math.max(anchor.row, focus.row)
  let right = Math.max(anchor.col, focus.col)
  let grew = true
  while (grew) {
    grew = false
    for (const cell of table.cells) {
      const cellBottom = cell.row + cell.rowSpan - 1
      const cellRight = cell.col + cell.colSpan - 1
      const overlaps =
        cell.row <= bottom && cellBottom >= top && cell.col <= right && cellRight >= left
      if (!overlaps) continue
      if (cell.row < top || cellBottom > bottom || cell.col < left || cellRight > right) {
        top = Math.min(top, cell.row)
        left = Math.min(left, cell.col)
        bottom = Math.max(bottom, cellBottom)
        right = Math.max(right, cellRight)
        grew = true
      }
    }
  }
  return { row: top, col: left, rowSpan: bottom - top + 1, colSpan: right - left + 1 }
}

export function contains(rect: SlotRect, row: number, col: number): boolean {
  return (
    rect.row <= row &&
    row < rect.row + rect.rowSpan &&
    rect.col <= col &&
    col < rect.col + rect.colSpan
  )
}

/** Whether a rectangle is exactly one cell, merged or not, or one uncovered slot. */
export function isSingleCell(table: EditorTable, rect: SlotRect): boolean {
  const own = rectOf(table, rect)
  return (
    own.row === rect.row &&
    own.col === rect.col &&
    own.rowSpan === rect.rowSpan &&
    own.colSpan === rect.colSpan
  )
}

/** The slot nearest to the one given that the table still has. */
export function clampSlot(table: EditorTable, slot: Slot): Slot {
  return {
    row: Math.max(0, Math.min(slot.row, table.rowCount - 1)),
    col: Math.max(0, Math.min(slot.col, table.colCount - 1)),
  }
}

/** A, B … Z, AA, AB …: the letters of a column, as in a spreadsheet. */
export function columnName(col: number): string {
  let name = ''
  for (let n = col + 1; n > 0; n = Math.floor((n - 1) / 26)) {
    name = String.fromCharCode(65 + ((n - 1) % 26)) + name
  }
  return name
}

/** "C2": the column letters and the row number of a slot. */
export function slotName(slot: Slot): string {
  return `${columnName(slot.col)}${slot.row + 1}`
}

/** Whether every cell starting in a row is a column header (an empty row is not). */
export function isHeaderRow(table: EditorTable, row: number): boolean {
  const cells = table.cells.filter((cell) => cell.row === row)
  return cells.length > 0 && cells.every((cell) => cell.columnHeader)
}

/**
 * The slot to move to from a cell, one step in a direction, skipping the
 * rest of a merged cell; null at the edge of the table.
 */
export function stepFrom(
  table: EditorTable,
  from: Slot,
  direction: 'left' | 'right' | 'up' | 'down',
): Slot | null {
  const rect = rectOf(table, from)
  const next: Slot =
    direction === 'right'
      ? { row: from.row, col: rect.col + rect.colSpan }
      : direction === 'left'
        ? { row: from.row, col: rect.col - 1 }
        : direction === 'down'
          ? { row: rect.row + rect.rowSpan, col: from.col }
          : { row: rect.row - 1, col: from.col }
  if (next.row < 0 || next.col < 0 || next.row >= table.rowCount || next.col >= table.colCount)
    return null
  return next
}
