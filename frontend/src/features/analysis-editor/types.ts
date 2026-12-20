import type { Analysis } from '../../shared/types'

export interface EditorProvenance {
  page: number
  bbox: [number, number, number, number]
}

export type AnalysisEditCommand =
  | { type: 'replaceText'; elementId: string; text: string }
  | { type: 'mergeText'; elementIds: string[]; separator: string }
  | { type: 'setHeadingLevel'; elementId: string; level: number }
  | {
      type: 'moveElement'
      elementId: string
      targetElementId: string
      placement: 'before' | 'after' | 'inside'
    }
  | { type: 'deleteElement'; elementId: string }
  | { type: 'deleteElements'; elementIds: string[] }
  | ({ type: 'editTable'; elementId: string } & TableOperation)

/** One correction of a table's grid (#461). Rows and columns count from 0. */
export type TableOperation =
  | { operation: 'setCellText'; row: number; col: number; text: string }
  | { operation: 'mergeCells'; row: number; col: number; rowSpan: number; colSpan: number }
  | { operation: 'splitCell'; row: number; col: number }
  | { operation: 'insertRow'; row: number }
  | { operation: 'deleteRow'; row: number }
  | { operation: 'insertColumn'; col: number }
  | { operation: 'deleteColumn'; col: number }
  | { operation: 'setHeaderRow'; row: number; header: boolean }

/** One cell of a table; a merged cell spans several rows or columns. */
export interface EditorTableCell {
  row: number
  col: number
  rowSpan: number
  colSpan: number
  text: string
  columnHeader: boolean
  rowHeader: boolean
  /** `[left, top, right, bottom]` on the table's page; null when unknown. */
  bbox: [number, number, number, number] | null
}

/** The grid of a table element: its size and its cells in reading order. */
export interface EditorTable {
  rowCount: number
  colCount: number
  cells: EditorTableCell[]
}

export interface EditorElement {
  id: string
  selfRef: string
  parentId: string | null
  type: string
  text: string | null
  headingLevel: number | null
  children: string[]
  provenance: EditorProvenance[]
  editable: boolean
  supportedOperations: string[]
  nonEditableReason: string | null
  /** The grid of a table element (#461); null or missing for the others. */
  table?: EditorTable | null
}

export interface EditorTreeNode {
  elementId: string
  type: string
  label: string
  children: EditorTreeNode[]
}

export interface AnalysisEditorModel {
  baseAnalysisId: string
  elements: EditorElement[]
}

export interface AnalysisEditorResponse {
  model: AnalysisEditorModel
  tree: EditorTreeNode[]
  readingOrder: string[]
  result: Analysis
  appliedThroughSequence: number
  chunksStale: boolean
}

export interface AnalysisEditSaveResponse {
  result: Analysis
  baseAnalysisId: string
  appliedThroughSequence: number
  chunksStale: boolean
  /** The editor state after the save; null or missing when the server did not send it. */
  editor?: AnalysisEditorResponse | null
  /** The history after the save; null or missing when the server did not send it. */
  history?: AnalysisEditHistoryEntry[] | null
}

export interface AnalysisEditHistoryEntry {
  id: string
  sequence: number
  commandVersion: number
  commandType: string
  payload: Record<string, unknown>
  commandHash: string
  createdAt: string
  active: boolean | null
  createdByUserId?: string | null
  createdByName?: string | null
}

export interface AnalysisEditRequest {
  commands: AnalysisEditCommand[]
  expectedAppliedThroughSequence: number
}

/** Revert (`active: false`) or reapply a saved edit, checked against the stream head. */
export interface AnalysisEditActiveChange {
  sequence: number
  active: boolean
  expectedAppliedThroughSequence: number
}

export { parseAnalysisPages } from '../../shared/analysisPages'
