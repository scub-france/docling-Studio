import type { StationKind } from './sceneModel'

/**
 * Geometry of the reading line on one page, as pure functions.
 *
 * The line runs in the left margin, never through the text: one station per
 * block, joined to the next one by a smooth curve. A block with nothing to
 * its left (running text, a centred title, an indented list item) puts its
 * station on the margin of the page, so the line of a one-column page is a
 * straight spine. A block that has another one to its left (a second column,
 * the next author in a row) keeps its station beside itself, in the gap. A
 * step that jumps over other stations bows out a little; a step back up the
 * page bows out wide and is drawn apart, in the error color, with an
 * arrowhead on the station it reaches.
 *
 * Three things keep the line off the text on a crowded page. When the page's
 * own margin is too thin to hold a station, the spine moves just outside the
 * page, onto the canvas (negative x). When the gap beside a block is too thin,
 * its station is a dot in that gap. And when a good share of the stations
 * already had to shrink, the page is `dense`: every station becomes a dot but
 * the headings and the two ends, and the numbers show on demand (the drawing
 * opens the station under the pointer and its two neighbours).
 *
 * Paths are SVG `d` strings in the page's pixels; an empty string draws nothing.
 */

/** A block that gets a station: its first box on the page, in page pixels. */
export interface StationInput {
  id: string
  kind: StationKind
  left: number
  top: number
  height: number
  /** Width of the block; without it the gap to a block on its left is not known. */
  width?: number
}

export interface Station {
  id: string
  kind: StationKind
  /** Centre of the station. */
  x: number
  y: number
  r: number
  /** Left edge of its block, where the leader of a selected station ends. */
  left: number
  /** Reached by a step back up the page: ringed in the error color. */
  back: boolean
  /**
   * Too close to a neighbour on the same spine to carry its number: drawn as
   * a small dot, which opens to a full station when hovered or selected.
   */
  compact: boolean
}

export interface Thread {
  stations: Station[]
  /** `steps[i]` is the path from station `i` to station `i + 1`, to draw one step apart. */
  steps: string[]
  /** Too many stations for all to carry a number: most are dots (see above). */
  dense: boolean
  /** The steps drawn on the page, wide in white under the line so it reads on any page. */
  halo: string
  /** Steps down the page along one spine. */
  forward: string
  /**
   * Steps from one spine to another (the next column, a block set beside
   * another): drawn light and dotted, because they cross the page.
   */
  jumps: string
  /** Steps back up the page. */
  backward: string
  /** Arrowheads of the backward steps. */
  arrows: string
  /** Dotted ends: the line comes from the page before, goes on to the next. */
  stubs: string
  /** The whole line as one continuous path, in reading order, for the glint. */
  run: string
}

export interface ThreadOptions {
  /** Small, for an Overview thumbnail: dots, no arrowheads, no stubs. */
  map?: boolean
  /** The first station of the page is not the first of the document. */
  continuesBefore?: boolean
  /** The last station of the page is not the last of the document. */
  continuesAfter?: boolean
}

const SIZES = {
  page: { gutter: 17, diameter: 20, headExtra: 1.5, skipBow: 12, backBow: 36, dot: 4.5 },
  map: { gutter: 8, diameter: 8, headExtra: 1, skipBow: 5, backBow: 14, dot: 3 },
} as const
/** Length of a stub, and the gap it keeps from its station. */
const STUB = 26
const STUB_GAP = 4

/** Place a station beside each block and draw the line through them, in the given order. */
export function buildThread(inputs: readonly StationInput[], options: ThreadOptions = {}): Thread {
  const map = Boolean(options.map)
  const size = map ? SIZES.map : SIZES.page
  const rad = size.diameter / 2
  const margin = Math.min(...inputs.map((input) => input.left))
  // The spine of the page: in its margin, or just outside the page when the
  // margin cannot hold a station without touching the text or the edge.
  const inMargin = margin - size.gutter
  const spine = Math.round(inMargin - rad < 3 ? -(rad + 4) : inMargin)
  const stations: Station[] = inputs.map((input) => {
    const gap = gapOnItsLeft(input, inputs)
    const station: Station = {
      id: input.id,
      kind: input.kind,
      x: gap === null ? spine : Math.round(input.left - size.gutter),
      y: Math.round(input.top + input.height / 2),
      r: input.kind === 'head' ? rad + size.headExtra : rad,
      left: input.left,
      back: false,
      compact: false,
    }
    // Beside its block, in a gap too thin for a full station: a dot in the
    // middle of what room there is.
    if (gap !== null && gap < size.gutter + rad + 2) {
      station.compact = true
      station.x = Math.round(input.left - Math.max(size.dot + 1, Math.min(gap, size.gutter) / 2))
    }
    return station
  })
  compactCrowded(stations)
  const dense = !map && settleDense(stations)
  for (const station of stations) if (station.compact) station.r = size.dot

  const steps: string[] = []
  let halo = ''
  let forward = ''
  let jumps = ''
  let backward = ''
  let arrows = ''
  let run = ''
  for (let i = 1; i < stations.length; i += 1) {
    const p = stations[i - 1]
    const q = stations[i]
    const lo = Math.min(p.y, q.y)
    const hi = Math.max(p.y, q.y)
    const skips = stations.some((o) => o !== p && o !== q && o.y > lo + 1 && o.y < hi - 1)
    // Going up is a mistake unless it leads to a spine further right: the top
    // of the next column is above the bottom of this one, and that is the
    // normal order.
    // A step along a spine that runs outside the page has no text to stand
    // out from: no white halo under it, and less room to bow out.
    const outside = p.x < 0 && q.x < 0
    let step: string
    if (q.y < p.y - 2 && q.x <= p.x + 1) {
      // Back up the page: out wide to the left, ending on an arrowhead just
      // short of the station it reaches.
      const bow = outside ? Math.round(size.backBow * 0.6) : size.backBow
      const tip = q.x - q.r - 2
      step = `M${p.x} ${p.y}C${p.x - bow} ${p.y} ${tip - bow} ${q.y} ${tip - 6} ${q.y}`
      backward += step
      if (!outside) halo += step
      run += `C${p.x - bow} ${p.y} ${q.x - bow} ${q.y} ${q.x} ${q.y}`
      if (!map) arrows += `M${tip} ${q.y}l-8 -4.5v9z`
      q.back = true
    } else if (Math.abs(q.x - p.x) > 1) {
      const mid = Math.round((p.x + q.x) / 2)
      const curve = `C${mid} ${p.y} ${mid} ${q.y} ${q.x} ${q.y}`
      step = `M${p.x} ${p.y}${curve}`
      jumps += step
      run += curve
    } else if (skips) {
      const bow = size.skipBow
      const k = Math.round((hi - lo) / 4)
      const curve = `C${p.x - bow} ${p.y + k} ${q.x - bow} ${q.y - k} ${q.x} ${q.y}`
      step = `M${p.x} ${p.y}${curve}`
      forward += step
      if (!outside) halo += step
      run += curve
    } else {
      const k = Math.max(8, Math.round((q.y - p.y) / 2))
      const curve = `C${p.x} ${p.y + k} ${q.x} ${q.y - k} ${q.x} ${q.y}`
      step = `M${p.x} ${p.y}${curve}`
      forward += step
      if (!outside) halo += step
      run += curve
    }
    steps.push(step)
  }

  let stubs = ''
  if (stations.length && !map) {
    const first = stations[0]
    const last = stations[stations.length - 1]
    if (options.continuesBefore) {
      stubs += `M${first.x} ${first.y - first.r - STUB}L${first.x} ${first.y - first.r - STUB_GAP}`
    }
    if (options.continuesAfter) {
      stubs += `M${last.x} ${last.y + last.r + STUB_GAP}L${last.x} ${last.y + last.r + STUB}`
    }
  }

  return {
    stations,
    steps,
    dense,
    halo,
    forward,
    jumps,
    backward,
    arrows,
    stubs,
    run: stations.length > 1 ? `M${stations[0].x} ${stations[0].y}${run}` : '',
  }
}

/**
 * The room between a block and the nearest block that starts further left
 * and shares some of its height; null when nothing is on its left. A
 * neighbour of unknown width leaves the room unknown: wide enough.
 */
function gapOnItsLeft(block: StationInput, all: readonly StationInput[]): number | null {
  let gap: number | null = null
  for (const other of all) {
    if (
      other === block ||
      other.left >= block.left - 8 ||
      other.top >= block.top + block.height ||
      other.top + other.height <= block.top
    )
      continue
    const room =
      other.width === undefined ? Infinity : Math.max(0, block.left - (other.left + other.width))
    gap = gap === null ? room : Math.min(gap, room)
  }
  return gap
}

/** At least this many stations, and this share of them already dots: the page is dense. */
const DENSE_MIN = 8
const DENSE_SHARE = 0.3

/**
 * On a page where many stations already had to shrink, a few numbered ones
 * among the dots read as noise: every station becomes a dot, but the headings
 * and the two ends of the line, which stay as landmarks unless they are
 * crowded themselves. Tells whether the page is dense.
 */
function settleDense(stations: Station[]): boolean {
  const dots = stations.filter((station) => station.compact).length
  if (stations.length < DENSE_MIN || dots < stations.length * DENSE_SHARE) return false
  stations.forEach((station, index) => {
    const landmark = station.kind === 'head' || index === 0 || index === stations.length - 1
    if (!landmark) station.compact = true
  })
  return true
}

/**
 * Stations that share a spine and would overlap (short lines one under the
 * other, the words of a figure) shrink to dots: pushing them apart would
 * carry them away from their blocks.
 */
function compactCrowded(stations: Station[]): void {
  const byHeight = [...stations].sort((a, b) => a.y - b.y)
  byHeight.forEach((station, index) => {
    const above = byHeight
      .slice(0, index)
      .reverse()
      .find((other) => Math.abs(other.x - station.x) <= 1)
    if (above && station.y - above.y < above.r + station.r + 2) {
      above.compact = true
      station.compact = true
    }
  })
}

/** The short tie from a selected station to its block. */
export function leaderPath(station: Station): string {
  return `M${station.x + station.r} ${station.y}L${station.left - 1} ${station.y}`
}
