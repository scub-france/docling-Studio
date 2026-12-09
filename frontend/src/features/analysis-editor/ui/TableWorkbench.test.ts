// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'

import type { EditorElement, EditorTable, EditorTableCell, TableOperation } from '../types'
import TableWorkbench from './TableWorkbench.vue'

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
    bbox: [100 + col * 60, 200 + row * 20, 160 + col * 60, 220 + row * 20],
    ...extra,
  }
}

/**
 *   |      | MMLU (2 cols)  |
 *   |      | FP16  | AWQ    |
 *   | 4B   | 6.77  | 4.76   |
 */
const TABLE: EditorTable = {
  rowCount: 3,
  colCount: 3,
  cells: [
    cell(0, 0, '', { columnHeader: true }),
    cell(0, 1, 'MMLU', { colSpan: 2, columnHeader: true, bbox: [160, 200, 280, 220] }),
    cell(1, 0, '', { columnHeader: true }),
    cell(1, 1, 'FP16', { columnHeader: true }),
    cell(1, 2, 'AWQ', { columnHeader: true }),
    cell(2, 0, '4B'),
    cell(2, 1, '6.77'),
    cell(2, 2, '4.76'),
  ],
}

function element(table: EditorTable = TABLE): EditorElement {
  return {
    id: 'a1:#/tables/0',
    selfRef: '#/tables/0',
    parentId: null,
    type: 'table',
    text: '| … |',
    headingLevel: null,
    children: [],
    provenance: [{ page: 3, bbox: [100, 200, 280, 260] }],
    editable: false,
    supportedOperations: ['editTable'],
    nonEditableReason: null,
    table,
  }
}

const PAGE = { page_number: 3, width: 600, height: 800, elements: [] }
const hook = (name: string) => `[data-e2e="${name}"]`
const at = (row: number, col: number) => hook(`analysis-table-cell-${row}-${col}`)

let wrapper: VueWrapper

function mountBench(props: Record<string, unknown> = {}): VueWrapper {
  wrapper = mount(TableWorkbench, {
    props: { documentId: 'd1', element: element(), page: PAGE, ...props },
    attachTo: document.body,
  })
  return wrapper
}

const edits = () =>
  (wrapper.emitted('edit') ?? []).map(([operation]) => operation as TableOperation)
const input = () => wrapper.get(hook('analysis-table-cell-input'))
const pick = (row: number, col: number, shiftKey = false) =>
  wrapper.get(at(row, col)).trigger('click', { shiftKey })

describe('TableWorkbench', () => {
  afterEach(() => {
    wrapper?.unmount()
    document.body.innerHTML = ''
  })

  it('has no detectable Axe violations, with a cell and with a range selected', async () => {
    mountBench()
    const check = async () => {
      // jsdom has no canvas; axe then skips its icon-ligature check quietly.
      vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
      const results = await axe.run(wrapper.element, {
        rules: { 'color-contrast': { enabled: false } },
      })
      return results.violations.map((violation) => violation.id)
    }

    expect(await check()).toEqual([])
    await pick(2, 1)
    await pick(2, 2, true)
    expect(await check()).toEqual([])
  })

  it('draws the grid with its merged cells, its headers and its margins', () => {
    mountBench()

    expect(wrapper.get(hook('analysis-table-editor')).attributes('data-rows')).toBe('3')
    const group = wrapper.get(at(0, 1))
    expect(group.attributes('colspan')).toBe('2')
    expect(group.attributes('data-header')).toBe('true')
    expect(wrapper.get(at(2, 2)).attributes('data-header')).toBe('false')
    // Column letters and row numbers, as in a spreadsheet.
    expect(wrapper.findAll('.grid-letter').map((th) => th.text())).toEqual(['A', 'B', 'C'])
    expect(wrapper.findAll('.grid-number').map((th) => th.text())).toEqual(['1', '2', '3'])
    // Header rows are flagged in the margin.
    expect(wrapper.findAll('.grid-number').map((th) => th.attributes('data-header'))).toEqual([
      'true',
      'true',
      'false',
    ])
  })

  it('opens on the first cell, with its text in the field', () => {
    mountBench()

    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('A1')
    expect((input().element as HTMLTextAreaElement).value).toBe('')
    expect(wrapper.get(at(0, 0)).attributes('aria-selected')).toBe('true')
  })

  it('shows the crop of the table, and lights the cell being corrected on it', async () => {
    mountBench()
    const frame = wrapper.get('.crop-frame').element as HTMLElement
    const image = wrapper.get('.crop-page')
    // 196 page points wide with its padding, drawn 460 px wide.
    expect(frame.style.width).toBe('460px')
    expect(image.attributes('src')).toContain('/api/documents/d1/preview?page=3')

    await pick(2, 2)

    const mark = wrapper.get(hook('analysis-table-crop-mark')).element as HTMLElement
    const scale = 460 / 196
    expect(parseFloat(mark.style.left)).toBeCloseTo((220 - 92) * scale, 3)
    expect(parseFloat(mark.style.top)).toBeCloseTo((240 - 192) * scale, 3)
    expect(parseFloat(mark.style.width)).toBeCloseTo(60 * scale, 3)
  })

  it('has no crop without a page, and still closes', async () => {
    mountBench({ page: null })

    expect(wrapper.find(hook('analysis-table-crop')).exists()).toBe(false)
    await wrapper.get(hook('analysis-table-close')).trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('sends the text of a cell when the cell is left, and only if it changed', async () => {
    mountBench()
    await pick(2, 2)
    expect((input().element as HTMLTextAreaElement).value).toBe('4.76')

    await input().trigger('blur')
    expect(edits()).toEqual([])

    await input().setValue('4.67')
    await input().trigger('blur')
    expect(edits()).toEqual([{ operation: 'setCellText', row: 2, col: 2, text: '4.67' }])
  })

  it('sends a text once when leaving the cell asks twice', async () => {
    mountBench()
    await pick(2, 2)
    await input().setValue('4.67')

    // The field loses the focus, then the click lands on another cell.
    await input().trigger('blur')
    await pick(2, 1)

    expect(edits()).toEqual([{ operation: 'setCellText', row: 2, col: 2, text: '4.67' }])
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('B3')
  })

  it('moves with Tab and Enter, sending what was typed on the way', async () => {
    mountBench()
    await pick(1, 1)
    await input().setValue('FP-16')

    await input().trigger('keydown', { key: 'Tab' })
    expect(edits()).toEqual([{ operation: 'setCellText', row: 1, col: 1, text: 'FP-16' }])
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('C2')

    // Tab at the end of a row goes to the start of the next.
    await input().trigger('keydown', { key: 'Tab' })
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('A3')

    // Shift+Tab goes back, to the end of the row above.
    await input().trigger('keydown', { key: 'Tab', shiftKey: true })
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('C2')

    await input().trigger('keydown', { key: 'Enter' })
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('C3')
    expect(edits()).toHaveLength(1)
  })

  it('answers a key event that carries a code but no key', async () => {
    mountBench()
    await pick(2, 1)

    await input().trigger('keydown', { key: '', keyCode: 9 })
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('C3')

    await input().setValue('typed')
    await input().trigger('keydown', { key: 'Unidentified', keyCode: 27 })
    expect((input().element as HTMLTextAreaElement).value).toBe('4.76')
  })

  it('gives a cell its text back on Escape, and leaves the table on the next', async () => {
    mountBench()
    await pick(2, 1)
    await input().setValue('9.99')

    const first = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
    input().element.dispatchEvent(first)
    await wrapper.vm.$nextTick()

    expect(first.defaultPrevented).toBe(true)
    expect((input().element as HTMLTextAreaElement).value).toBe('6.77')

    expect(wrapper.emitted('close')).toBeUndefined()

    const second = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
    input().element.dispatchEvent(second)
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(edits()).toEqual([])
  })

  it('merges the cells of a selection extended with Shift, and only then', async () => {
    mountBench()
    await pick(2, 1)
    const merge = wrapper.get(hook('analysis-table-merge'))
    expect(merge.attributes('disabled')).toBeDefined()

    await pick(2, 2, true)
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('B3:C3')
    expect(merge.attributes('disabled')).toBeUndefined()
    expect(wrapper.get(at(2, 2)).attributes('aria-selected')).toBe('true')

    await merge.trigger('click')
    expect(edits()).toEqual([{ operation: 'mergeCells', row: 2, col: 1, rowSpan: 1, colSpan: 2 }])
  })

  it('takes a merged cell whole into a selection that touches it', async () => {
    mountBench()
    await pick(1, 1)
    await pick(0, 1, true)

    // MMLU spans B and C: the selection grows to hold it.
    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('B1:C2')
    await wrapper.get(hook('analysis-table-merge')).trigger('click')
    expect(edits()).toEqual([{ operation: 'mergeCells', row: 0, col: 1, rowSpan: 2, colSpan: 2 }])
  })

  it('splits a merged cell, and only a merged cell', async () => {
    mountBench()
    const split = wrapper.get(hook('analysis-table-split'))
    await pick(2, 1)
    expect(split.attributes('disabled')).toBeDefined()

    await pick(0, 1)
    expect(split.attributes('disabled')).toBeUndefined()
    await split.trigger('click')
    expect(edits()).toEqual([{ operation: 'splitCell', row: 0, col: 1 }])
  })

  it('adds a row under the selection and a column to its right', async () => {
    mountBench()
    await pick(0, 1)

    await wrapper.get(hook('analysis-table-insert-row')).trigger('click')
    await wrapper.get(hook('analysis-table-insert-column')).trigger('click')

    // Right of the merged cell, which ends at column C.
    expect(edits()).toEqual([
      { operation: 'insertRow', row: 1 },
      { operation: 'insertColumn', col: 3 },
    ])
  })

  it('marks a row as header or takes the mark off, the button saying which it is', async () => {
    mountBench()
    const header = wrapper.get(hook('analysis-table-header'))
    await pick(2, 0)
    expect(header.attributes('aria-pressed')).toBe('false')
    await header.trigger('click')

    await pick(1, 1)
    expect(header.attributes('aria-pressed')).toBe('true')
    await header.trigger('click')

    expect(edits()).toEqual([
      { operation: 'setHeaderRow', row: 2, header: true },
      { operation: 'setHeaderRow', row: 1, header: false },
    ])
  })

  it('deletes the row or the column of the cell, without sending the text typed in it', async () => {
    mountBench()
    await pick(2, 1)
    await input().setValue('typed')

    await wrapper.get(hook('analysis-table-delete-row')).trigger('click')
    await wrapper.get(hook('analysis-table-delete-column')).trigger('click')

    expect(edits()).toEqual([
      { operation: 'deleteRow', row: 2 },
      { operation: 'deleteColumn', col: 1 },
    ])
  })

  it('sends the text being typed before a correction of the structure', async () => {
    mountBench()
    await pick(2, 1)
    await input().setValue('6.70')

    await wrapper.get(hook('analysis-table-insert-row')).trigger('click')

    expect(edits()).toEqual([
      { operation: 'setCellText', row: 2, col: 1, text: '6.70' },
      { operation: 'insertRow', row: 3 },
    ])
  })

  it('cannot delete the last row or the last column', () => {
    mountBench({
      element: element({ rowCount: 1, colCount: 1, cells: [cell(0, 0, 'only')] }),
    })

    expect(wrapper.get(hook('analysis-table-delete-row')).attributes('disabled')).toBeDefined()
    expect(wrapper.get(hook('analysis-table-delete-column')).attributes('disabled')).toBeDefined()
  })

  it('holds its corrections while one is being applied', () => {
    mountBench({ busy: true })

    for (const name of ['insert-row', 'insert-column', 'header', 'delete-row', 'delete-column']) {
      expect(wrapper.get(hook(`analysis-table-${name}`)).attributes('disabled')).toBeDefined()
    }
  })

  it('follows the table when a correction takes the selected row away', async () => {
    mountBench()
    await pick(2, 2)

    await wrapper.setProps({
      element: element({ ...TABLE, rowCount: 2, cells: TABLE.cells.filter((c) => c.row < 2) }),
    })

    expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('C2')
    expect((input().element as HTMLTextAreaElement).value).toBe('AWQ')
  })

  it('shows the text the table brings back for the cell it is on', async () => {
    mountBench()
    await pick(2, 2)

    await wrapper.setProps({
      element: element({
        ...TABLE,
        cells: TABLE.cells.map((c) => (c.row === 2 && c.col === 2 ? { ...c, text: '4.67' } : c)),
      }),
    })

    expect((input().element as HTMLTextAreaElement).value).toBe('4.67')
  })

  it('says why a correction was refused', () => {
    mountBench({ error: 'This cell is not merged' })

    const alert = wrapper.get(hook('analysis-table-error'))
    expect(alert.attributes('role')).toBe('alert')
    expect(alert.text()).toBe('This cell is not merged')
  })

  it('types into a slot Docling left without a cell', async () => {
    mountBench({
      element: element({ rowCount: 1, colCount: 2, cells: [cell(0, 0, 'a')] }),
    })
    expect(wrapper.get(at(0, 1)).classes()).toContain('grid-cell--empty')

    await pick(0, 1)
    await input().setValue('new')
    await input().trigger('blur')

    expect(edits()).toEqual([{ operation: 'setCellText', row: 0, col: 1, text: 'new' }])
  })

  describe('a table Docling read without any cell', () => {
    const NONE: EditorTable = { rowCount: 0, colCount: 0, cells: [] }

    it('says so instead of showing an empty grid, and keeps the crop', () => {
      mountBench({ element: element(NONE) })

      expect(wrapper.find(hook('analysis-table-empty')).exists()).toBe(true)
      expect(wrapper.find(hook('analysis-table-grid')).exists()).toBe(false)
      expect(wrapper.find(hook('analysis-table-cell-input')).exists()).toBe(false)
      expect(wrapper.find(hook('analysis-table-crop')).exists()).toBe(true)
      // No cell is selected: the bar does not name one.
      expect(wrapper.get(hook('analysis-table-selection')).text()).not.toContain('A1')
    })

    it('starts the grid with a first row, at the start of the table', async () => {
      mountBench({ element: element(NONE) })

      await wrapper.get(hook('analysis-table-start')).trigger('click')
      await wrapper.get(hook('analysis-table-insert-row')).trigger('click')
      await wrapper.get(hook('analysis-table-insert-column')).trigger('click')

      // Never "under the selection": there is none, and the server would refuse row 1.
      expect(edits()).toEqual([
        { operation: 'insertRow', row: 0 },
        { operation: 'insertRow', row: 0 },
        { operation: 'insertColumn', col: 0 },
      ])
    })

    it('offers only what an empty table can take', () => {
      mountBench({ element: element(NONE) })

      for (const name of ['merge', 'split', 'header', 'delete-row', 'delete-column']) {
        expect(wrapper.get(hook(`analysis-table-${name}`)).attributes('disabled')).toBeDefined()
      }
      for (const name of ['insert-row', 'insert-column']) {
        expect(wrapper.get(hook(`analysis-table-${name}`)).attributes('disabled')).toBeUndefined()
      }
    })

    it('shows the grid as soon as the table has a cell', async () => {
      mountBench({ element: element(NONE) })

      await wrapper.setProps({
        element: element({ rowCount: 1, colCount: 1, cells: [cell(0, 0, '')] }),
      })

      expect(wrapper.find(hook('analysis-table-empty')).exists()).toBe(false)
      expect(wrapper.get(hook('analysis-table-selection')).text()).toContain('A1')
      expect(wrapper.find(hook('analysis-table-cell-input')).exists()).toBe(true)
    })

    it('sends nothing when it is closed', async () => {
      mountBench({ element: element(NONE) })

      await wrapper.get(hook('analysis-table-close')).trigger('click')

      expect(edits()).toEqual([])
      expect(wrapper.emitted('close')).toHaveLength(1)
    })
  })

  it('sends what was typed when it is closed', async () => {
    mountBench()
    await pick(2, 0)
    await input().setValue('4 B')

    await wrapper.get(hook('analysis-table-close')).trigger('click')

    expect(edits()).toEqual([{ operation: 'setCellText', row: 2, col: 0, text: '4 B' }])
    expect(wrapper.emitted('close')).toHaveLength(1)
  })
})
