import type { StationKind } from './sceneModel'

/**
 * Geometry of the reading line on one page, as pure functions.
 *
 * The line runs in the left margin, never through the text: one station per
 * block, joined to the next one by a smooth curve. A block with nothing to
 * its left (running text, a centred title, an indented list item) puts its
 * station on the margin of the page, so the line of a one-column page is a
 * straight spine. A block that has another one to its left (a second column,
 * the next author in a row) keeps its station beside itself, in the gap. A step that jumps over other stations bows out a little; a step back
 * up the page bows out wide and is drawn apart, in the error color, with an
 * arrowhead on the station it reaches. Paths are SVG `d` strings in the
 * page's pixels; an empty string draws nothing.
 */

/** A block that gets a station: its first box on the page, in page pixels. */
export interface StationInput {
  id: string
  kind: StationKind
  left: number
  top: number
  height: number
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
  /** Every step, drawn wide in white under the line so it reads on any page. */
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
  const stations: Station[] = inputs.map((input) => {
    const anchor = hasBlockOnItsLeft(input, inputs) ? input.left : margin
    return {
      id: input.id,
      kind: input.kind,
      x: Math.round(Math.max(rad + 4, anchor - size.gutter)),
      y: Math.round(input.top + input.height / 2),
      r: input.kind === 'head' ? rad + size.headExtra : rad,
      left: input.left,
      back: false,
      compact: false,
    }
  })
  compactCrowded(stations, size.dot)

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
    if (q.y < p.y - 2 && q.x <= p.x + 1) {
      // Back up the page: out wide to the left, ending on an arrowhead just
      // short of the station it reaches.
      const bow = size.backBow
      const tip = q.x - q.r - 2
      backward += `M${p.x} ${p.y}C${p.x - bow} ${p.y} ${tip - bow} ${q.y} ${tip - 6} ${q.y}`
      run += `C${p.x - bow} ${p.y} ${q.x - bow} ${q.y} ${q.x} ${q.y}`
      if (!map) arrows += `M${tip} ${q.y}l-8 -4.5v9z`
      q.back = true
    } else if (Math.abs(q.x - p.x) > 1) {
      const mid = Math.round((p.x + q.x) / 2)
      const curve = `C${mid} ${p.y} ${mid} ${q.y} ${q.x} ${q.y}`
      jumps += `M${p.x} ${p.y}${curve}`
      run += curve
    } else if (skips) {
      const bow = size.skipBow
      const k = Math.round((hi - lo) / 4)
      const curve = `C${p.x - bow} ${p.y + k} ${q.x - bow} ${q.y - k} ${q.x} ${q.y}`
      forward += `M${p.x} ${p.y}${curve}`
      run += curve
    } else {
      const k = Math.max(8, Math.round((q.y - p.y) / 2))
      const curve = `C${p.x} ${p.y + k} ${q.x} ${q.y - k} ${q.x} ${q.y}`
      forward += `M${p.x} ${p.y}${curve}`
      run += curve
    }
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
    halo: forward + backward,
    forward,
    jumps,
    backward,
    arrows,
    stubs,
    run: stations.length > 1 ? `M${stations[0].x} ${stations[0].y}${run}` : '',
  }
}

/** Another block starts further left and shares some of this block's height. */
function hasBlockOnItsLeft(block: StationInput, all: readonly StationInput[]): boolean {
  return all.some(
    (other) =>
      other !== block &&
      other.left < block.left - 8 &&
      other.top < block.top + block.height &&
      other.top + other.height > block.top,
  )
}

/**
 * Stations that share a spine and would overlap (short lines one under the
 * other, the words of a figure) shrink to dots: pushing them apart would
 * carry them away from their blocks.
 */
function compactCrowded(stations: Station[], dot: number): void {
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
  for (const station of stations) if (station.compact) station.r = dot
}

/** The short tie from a selected station to its block. */
export function leaderPath(station: Station): string {
  return `M${station.x + station.r} ${station.y}L${station.left - 1} ${station.y}`
}
