/**
 * The layout of the home page's table (#472): every document a stack of its
 * pages, standing on the plate of the month it was imported in.
 *
 * Pure geometry, unit-tested without a DOM. Coordinates are CSS pixels on the
 * flat table, before the tilt the page gives it.
 */
import { getVerifiedProgress } from '../features/library'
import type { Document, DocumentAnalysisOverview } from '../shared/types'

/** Stacks per row on a plate. */
export const COLS = 8
/** The footprint of a stack: an A4-ish sheet, seen from above. Also set on the page as CSS variables. */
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
/** An exploded stack stays under this height, and its sheets this far apart at most. */
const EXPLODED_MAX_HEIGHT = 200
const SHEET_GAP_MAX = 8
/** A single verified page of a long document must still show. */
const VERIFIED_MIN_HEIGHT = 2

/** Footprints drawn under a selected stack, one per analysis, at most. */
export const FOOTPRINT_CAP = 4
/** The first footprint's margin around the stack, and the step to the next one. */
const FOOTPRINT_INSET = 7
const FOOTPRINT_STEP = 8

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

/**
 * Thumbnails requested for one view, at most. Each one is a request to an
 * API that rate-limits every user from one bucket: a library of a few
 * hundred documents would empty it for everyone.
 */
export const THUMB_CAP = 40

export interface Stack {
  doc: Document
  x: number
  y: number
  /** Height of the stack, in px. */
  height: number
  /** Height of the green band on top: the verified pages of the current analysis. */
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

export function toMonthKey(iso: string): string {
  const date = new Date(iso)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`
}

export function computeStackHeight(pageCount: number | null | undefined): number {
  return Math.min(Math.max(pageCount ?? 1, 1), PAGE_CAP) * PX_PER_PAGE
}

/** The share of the stack that is verified, from the top; 0 without a current analysis. */
export function computeVerifiedHeight(
  pageCount: number | null | undefined,
  entry: DocumentAnalysisOverview | undefined,
): number {
  const progress = getVerifiedProgress(pageCount, entry)
  if (!progress?.verified) return 0
  const share = progress.verified / progress.total
  return Math.max(VERIFIED_MIN_HEIGHT, Math.round(computeStackHeight(pageCount) * share))
}

function measurePlate(count: number): { w: number; h: number } {
  const cols = Math.min(COLS, Math.max(count, 1))
  const rows = Math.ceil(count / COLS)
  return {
    w: Math.max(PLATE_MIN_W, PLATE_PAD * 2 + cols * CELL_W - (CELL_W - FOOT_W)),
    h: PLATE_HEAD + rows * CELL_H - (CELL_H - FOOT_H) + PLATE_PAD,
  }
}

/** The documents by import month, newest month first and newest document first. */
export function groupByMonth(documents: readonly Document[]): Map<string, Document[]> {
  const sorted = [...documents].sort((a, b) => b.createdAt.localeCompare(a.createdAt))
  const groups = new Map<string, Document[]>()
  for (const doc of sorted) {
    const key = toMonthKey(doc.createdAt)
    const group = groups.get(key)
    if (group) group.push(doc)
    else groups.set(key, [doc])
  }
  return groups
}

/** A plate at (x, y), its documents placed in rows of `COLS`. */
function buildPlate(
  key: string,
  docs: Document[],
  at: { x: number; y: number },
  overview: ReadonlyMap<string, DocumentAnalysisOverview>,
): Plate {
  const { w, h } = measurePlate(docs.length)
  const [year, month] = key.split('-').map(Number)
  const stacks = docs.map((doc, i) => ({
    doc,
    x: at.x + PLATE_PAD + (i % COLS) * CELL_W,
    y: at.y + PLATE_HEAD + Math.floor(i / COLS) * CELL_H,
    height: computeStackHeight(doc.pageCount),
    verifiedHeight: computeVerifiedHeight(doc.pageCount, overview.get(doc.id)),
  }))
  return { key, month: new Date(year, month - 1, 1), x: at.x, y: at.y, w, h, stacks }
}

/** A plate `w` wide that would pass the end of the row starts the next one. */
function wrapRow(row: { x: number; y: number; height: number }, w: number): void {
  if (row.x === GAP || row.x + w <= ROW_W + GAP) return
  row.x = GAP
  row.y += row.height + GAP
  row.height = 0
}

/** Group the documents by import month, then pack the plates in rows. */
export function layoutTable(
  documents: readonly Document[],
  overview: ReadonlyMap<string, DocumentAnalysisOverview>,
): Table {
  const plates: Plate[] = []
  const row = { x: GAP, y: GAP, height: 0 }
  let width = 0
  for (const [key, docs] of groupByMonth(documents)) {
    wrapRow(row, measurePlate(docs.length).w)
    const plate = buildPlate(key, docs, row, overview)
    plates.push(plate)
    row.x += plate.w + GAP
    row.height = Math.max(row.height, plate.h)
    width = Math.max(width, row.x)
  }
  return {
    width: Math.max(width, GAP * 2),
    height: plates.length ? row.y + row.height + GAP : GAP * 2,
    plates,
    stacks: plates.flatMap((plate) => plate.stacks),
  }
}

const toRadians = (deg: number) => (deg * Math.PI) / 180

/** The size on screen of a w x h area of the table once tilted, stacks included. */
export function projectSize(w: number, h: number): { width: number; height: number } {
  const cos = Math.cos(toRadians(-TURN_Z))
  const sin = Math.sin(toRadians(-TURN_Z))
  return {
    width: w * cos + h * sin,
    height:
      (w * sin + h * cos) * Math.cos(toRadians(TILT_X)) + MAX_LIFT * Math.sin(toRadians(TILT_X)),
  }
}

/** The camera never goes further than this, nor closer than that, even zoomed by hand. */
export const MIN_SCALE = 0.2
export const MAX_SCALE = 5
/** Share of the stage a fitted area may fill: room for the overlays around it. */
const FIT_SHARE_W = 0.92
const FIT_SHARE_H = 0.84

/** The scale that fits a w x h area of the table in the stage, at most `max`. */
export function fitScale(
  w: number,
  h: number,
  stage: { width: number; height: number },
  max: number,
): number {
  const size = projectSize(w, h)
  const scale = Math.min(
    (stage.width * FIT_SHARE_W) / size.width,
    (stage.height * FIT_SHARE_H) / size.height,
  )
  return Math.max(MIN_SCALE, Math.min(max, scale))
}

export type ZoomLevel = 'library' | 'month' | 'document'

/** The closest the camera comes when it fits the whole table, then a month. */
const LIBRARY_MAX_SCALE = 1.2
const MONTH_MAX_SCALE = 1.8
export const DOCUMENT_SCALE = 2.2
/**
 * The table sits a little low on the stage, under the title. Close in, the
 * exploded stack rises: the table moves down further to make room, by a
 * length of the table, so it grows with the scale.
 */
const TABLE_LIFT = 16
const DOCUMENT_LIFT = 80

export interface Camera {
  /** The point of the table brought to the centre of the stage. */
  cx: number
  cy: number
  scale: number
  /** How far down the table is moved on the stage, in screen px. */
  lift: number
}

/** Where the camera looks at each zoom level: the whole table, the month of the selection, the selection. */
export function placeCamera(
  table: Table,
  level: ZoomLevel,
  selectedId: string | null,
  stage: { width: number; height: number },
): Camera {
  const plate = findPlate(table, selectedId)
  const stack = plate?.stacks.find((s) => s.doc.id === selectedId)
  if (level === 'document' && stack) return focusStack(stack)
  if (level === 'month' && plate) {
    const scale = fitScale(plate.w, plate.h, stage, MONTH_MAX_SCALE)
    return { cx: plate.x + plate.w / 2, cy: plate.y + plate.h / 2, scale, lift: TABLE_LIFT }
  }
  const scale = fitScale(table.width, table.height, stage, LIBRARY_MAX_SCALE)
  return { cx: table.width / 2, cy: table.height / 2, scale, lift: TABLE_LIFT }
}

/** Close in on one stack, its centre in the middle of the stage. */
function focusStack(stack: Stack): Camera {
  return {
    cx: stack.x + FOOT_W / 2,
    cy: stack.y + FOOT_H / 2,
    scale: DOCUMENT_SCALE,
    lift: DOCUMENT_LIFT * DOCUMENT_SCALE,
  }
}

function findPlate(table: Table, docId: string | null): Plate | undefined {
  return table.plates.find((p) => p.stacks.some((s) => s.doc.id === docId))
}

export interface FreeView {
  /** The scale on screen: the camera's, times the zoom by hand. */
  scale: number
  /** The move by hand, in screen px, on top of the camera's lift. */
  pan: { x: number; y: number }
}

/**
 * Zoom by `factor` keeping the point `at` (screen px from the centre of the
 * stage) where it is, within the scale limits. The same view when the limit
 * is already reached.
 */
export function zoomAround(
  view: FreeView,
  factor: number,
  at: { x: number; y: number },
  lift: number,
): FreeView {
  const scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, view.scale * factor))
  const k = scale / view.scale
  if (k === 1) return view
  const x = view.pan.x
  const y = lift + view.pan.y
  return { scale, pan: { x: at.x - k * (at.x - x), y: at.y - k * (at.y - y) - lift } }
}

/** How far from the middle of the stage the table's centre may be dragged, as a share of half the stage. */
const PAN_REACH = 0.6

/** Where the table's centre lands on the stage, from the camera's point, once tilted. */
function projectTableCentre(table: Table, camera: Camera): { x: number; y: number } {
  const vx = table.width / 2 - camera.cx
  const vy = table.height / 2 - camera.cy
  const cos = Math.cos(toRadians(TURN_Z))
  const sin = Math.sin(toRadians(TURN_Z))
  return {
    x: camera.scale * (vx * cos - vy * sin),
    y: camera.lift + camera.scale * (vx * sin + vy * cos) * Math.cos(toRadians(TILT_X)),
  }
}

/** Hold `value`, the pan along one axis, so the table's centre, `offset` from the middle, stays within reach. */
function holdWithinReach(value: number, offset: number, half: number, stageHalf: number): number {
  const limit = Math.max(PAN_REACH * stageHalf, half - (1 - PAN_REACH) * stageHalf)
  // The camera's own framing (no pan) is always allowed, even when it puts
  // the centre past the limit (a stack near the edge, zoomed in): the first
  // drag must not make the table jump.
  const low = Math.min(-limit - offset, 0)
  const high = Math.max(limit - offset, 0)
  return Math.min(high, Math.max(low, value))
}

/**
 * The move by hand, held so the table cannot be dragged out of sight. Its
 * centre stays in the middle of the stage, within `PAN_REACH` of the way to
 * each edge. A table larger than the stage, zoomed in, can still be moved
 * until its edge comes past the middle, so every part of it can be reached.
 * Where the camera itself frames the table past that limit, the hand can
 * still bring it back toward the middle, but not push it further out.
 * `camera` carries the scale in effect, the free zoom included.
 */
export function clampPan(
  pan: { x: number; y: number },
  table: Table,
  camera: Camera,
  stage: { width: number; height: number },
): { x: number; y: number } {
  const centre = projectTableCentre(table, camera)
  const size = projectSize(table.width, table.height)
  const halfWidth = (camera.scale * size.width) / 2
  const halfHeight = (camera.scale * size.height) / 2
  return {
    x: holdWithinReach(pan.x, centre.x, halfWidth, stage.width / 2),
    y: holdWithinReach(pan.y, centre.y, halfHeight, stage.height / 2),
  }
}

/** The sheets of an exploded stack: how many, how far apart, how many green on top. */
export function explodeStack(
  pageCount: number | null | undefined,
  entry: DocumentAnalysisOverview | undefined,
): { count: number; gap: number; verified: number } {
  const pages = Math.max(pageCount ?? 1, 1)
  const count = Math.min(pages, SHEET_CAP)
  const verifiedPages = getVerifiedProgress(pageCount, entry)?.verified ?? 0
  return {
    count,
    gap: Math.min(SHEET_GAP_MAX, EXPLODED_MAX_HEIGHT / count),
    verified: verifiedPages ? Math.max(1, Math.round((verifiedPages / pages) * count)) : 0,
  }
}

/** How far each footprint under a selected stack stands out of it, in px: one per analysis. */
export function spaceFootprints(analysisCount: number): number[] {
  return Array.from(
    { length: Math.min(analysisCount, FOOTPRINT_CAP) },
    (_, k) => FOOTPRINT_INSET + k * FOOTPRINT_STEP,
  )
}

/**
 * The documents whose thumbnail a view asks for, `THUMB_CAP` at most. The
 * whole library only when it is small: a stack there is a few px wide and
 * its page could not be read anyway. Closer in, the stacks of the month of
 * the selection, nearest first. The selected document is always in.
 */
export function pickThumbnails(
  table: Table,
  level: ZoomLevel,
  selectedId: string | null,
): string[] {
  if (level === 'library') {
    if (table.stacks.length <= THUMB_CAP) return table.stacks.map((stack) => stack.doc.id)
    return selectedId ? [selectedId] : []
  }
  const plate = findPlate(table, selectedId)
  const selected = plate?.stacks.find((s) => s.doc.id === selectedId)
  if (!plate || !selected) return []
  const distance = (stack: Stack) => Math.hypot(stack.x - selected.x, stack.y - selected.y)
  return [...plate.stacks]
    .sort((a, b) => distance(a) - distance(b))
    .slice(0, THUMB_CAP)
    .map((stack) => stack.doc.id)
}
