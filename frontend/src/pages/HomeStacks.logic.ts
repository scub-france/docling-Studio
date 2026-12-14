/**
 * The layout of the home page's table (#472): every document a stack of its
 * pages, standing on the plate of the month it was imported in.
 *
 * Pure geometry, unit-tested without a DOM. Coordinates are CSS pixels on the
 * flat table, before the tilt the page gives it.
 */
import type { Document, DocumentAnalysisOverview } from '../shared/types'

/** Stacks per row on a plate. */
export const COLS = 8
/** The footprint of a stack: an A4-ish sheet, seen from above. */
export const FOOT_W = 44
export const FOOT_H = 57
/** A cell: the footprint and the street around it. */
export const CELL_W = 66
export const CELL_H = 80
/** Past this many pages a stack stops growing: a 400-page report would crush the rest. */
export const PAGE_CAP = 60
export const PX_PER_PAGE = 1.6
/** The tallest stack, the one with the cap. */
export const MAX_LIFT = PAGE_CAP * PX_PER_PAGE
/** Sheets drawn when a stack is exploded, at most. */
export const SHEET_CAP = 60

const PLATE_PAD = 28
/** Room for the month printed on the plate, and for the footprints of a selected stack under it. */
const PLATE_HEAD = 104
const PLATE_MIN_W = 320
const GAP = 40
/** Plates are packed in rows no wider than this. */
const ROW_W = 1240

/** The tilt of the table, in degrees. Kept here: the projection below depends on it. */
export const TILT_X = 56
export const TURN_Z = -42

export interface Stack {
  doc: Document
  x: number
  y: number
  /** Height of the stack, in px. */
  height: number
  /** Height of the green band on top: the verified pages of the active analysis. */
  verifiedHeight: number
}

export interface Plate {
  /** `YYYY-MM`, local time. */
  key: string
  /** The first day of the month, for the label. */
  month: Date
  x: number
  y: number
  w: number
  h: number
  stacks: Stack[]
}

export interface Table {
  width: number
  height: number
  plates: Plate[]
  /** Every stack, plate after plate. */
  stacks: Stack[]
}

export function monthKey(iso: string): string {
  const date = new Date(iso)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}

export function stackHeight(pageCount: number | null | undefined): number {
  return Math.min(Math.max(pageCount ?? 1, 1), PAGE_CAP) * PX_PER_PAGE
}

/** The share of the stack that is verified, from the top; 0 without an active analysis. */
export function verifiedHeight(
  pageCount: number | null | undefined,
  entry: DocumentAnalysisOverview | undefined,
): number {
  if (!entry?.currentAnalysisId || !pageCount || entry.verifiedPageCount <= 0) return 0
  const share = Math.min(entry.verifiedPageCount, pageCount) / pageCount
  return Math.max(2, Math.round(stackHeight(pageCount) * share))
}

function plateSize(count: number): { w: number; h: number } {
  const cols = Math.min(COLS, Math.max(count, 1))
  const rows = Math.ceil(count / COLS)
  return {
    w: Math.max(PLATE_MIN_W, PLATE_PAD * 2 + cols * CELL_W - (CELL_W - FOOT_W)),
    h: PLATE_HEAD + rows * CELL_H - (CELL_H - FOOT_H) + PLATE_PAD,
  }
}

/**
 * Group the documents by import month, newest month first and newest
 * document first, then pack the plates in rows.
 */
export function layoutTable(
  documents: readonly Document[],
  overview: ReadonlyMap<string, DocumentAnalysisOverview>,
): Table {
  const sorted = [...documents].sort((a, b) => b.createdAt.localeCompare(a.createdAt))
  const groups = new Map<string, Document[]>()
  for (const doc of sorted) {
    const key = monthKey(doc.createdAt)
    groups.set(key, [...(groups.get(key) ?? []), doc])
  }

  const plates: Plate[] = []
  let x = GAP
  let y = GAP
  let rowH = 0
  let width = 0
  for (const [key, docs] of groups) {
    const { w, h } = plateSize(docs.length)
    if (x > GAP && x + w > ROW_W + GAP) {
      x = GAP
      y += rowH + GAP
      rowH = 0
    }
    const [year, month] = key.split('-').map(Number)
    const stacks = docs.map((doc, i) => ({
      doc,
      x: x + PLATE_PAD + (i % COLS) * CELL_W,
      y: y + PLATE_HEAD + Math.floor(i / COLS) * CELL_H,
      height: stackHeight(doc.pageCount),
      verifiedHeight: verifiedHeight(doc.pageCount, overview.get(doc.id)),
    }))
    plates.push({ key, month: new Date(year, month - 1, 1), x, y, w, h, stacks })
    x += w + GAP
    rowH = Math.max(rowH, h)
    width = Math.max(width, x)
  }

  return {
    width: Math.max(width, GAP * 2),
    height: plates.length ? y + rowH + GAP : GAP * 2,
    plates,
    stacks: plates.flatMap((plate) => plate.stacks),
  }
}

const rad = (deg: number) => (deg * Math.PI) / 180

/** The size on screen of a w x h area of the table once tilted, stacks included. */
export function projectedSize(w: number, h: number): { width: number; height: number } {
  const cos = Math.cos(rad(-TURN_Z))
  const sin = Math.sin(rad(-TURN_Z))
  return {
    width: w * cos + h * sin,
    height: (w * sin + h * cos) * Math.cos(rad(TILT_X)) + MAX_LIFT * Math.sin(rad(TILT_X)),
  }
}

/** The scale that fits a w x h area of the table in the stage, at most `max`. */
export function fitScale(
  w: number,
  h: number,
  stage: { width: number; height: number },
  max: number,
): number {
  const size = projectedSize(w, h)
  const scale = Math.min((stage.width * 0.92) / size.width, (stage.height * 0.84) / size.height)
  return Math.max(0.2, Math.min(max, scale))
}

export type ZoomLevel = 'library' | 'month' | 'document'

export const DOCUMENT_SCALE = 2.2

export interface Camera {
  /** The point of the table brought to the centre of the stage. */
  cx: number
  cy: number
  scale: number
}

/** Where the camera looks at each zoom level: the whole table, the month of the selection, the selection. */
export function cameraFor(
  table: Table,
  level: ZoomLevel,
  selectedId: string | null,
  stage: { width: number; height: number },
): Camera {
  const whole = {
    cx: table.width / 2,
    cy: table.height / 2,
    scale: fitScale(table.width, table.height, stage, 1.2),
  }
  const plate = table.plates.find((p) => p.stacks.some((s) => s.doc.id === selectedId))
  const stack = plate?.stacks.find((s) => s.doc.id === selectedId)
  if (level === 'month' && plate) {
    return {
      cx: plate.x + plate.w / 2,
      cy: plate.y + plate.h / 2,
      scale: fitScale(plate.w, plate.h, stage, 1.8),
    }
  }
  if (level === 'document' && stack) {
    return { cx: stack.x + FOOT_W / 2, cy: stack.y + FOOT_H / 2, scale: DOCUMENT_SCALE }
  }
  return whole
}

/** The sheets of an exploded stack: how many, how far apart, how many green on top. */
export function explodedSheets(
  pageCount: number | null | undefined,
  entry: DocumentAnalysisOverview | undefined,
): { count: number; gap: number; verified: number } {
  const pages = Math.max(pageCount ?? 1, 1)
  const count = Math.min(pages, SHEET_CAP)
  const verifiedPages =
    entry?.currentAnalysisId && entry.verifiedPageCount > 0
      ? Math.min(entry.verifiedPageCount, pages)
      : 0
  return {
    count,
    gap: Math.min(8, 200 / count),
    verified: verifiedPages ? Math.max(1, Math.round((verifiedPages / pages) * count)) : 0,
  }
}

export function matchesQuery(doc: Pick<Document, 'filename'>, query: string): boolean {
  const q = query.trim().toLowerCase()
  return !q || doc.filename.toLowerCase().includes(q)
}
