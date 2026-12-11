/**
 * Geometry of Side by side, as pure functions: how wide the page and the text
 * column are, and the ribbons that join each block to its row.
 */

/** Width of the band between the page and the rows, where the ribbons run. */
export const TWIN_GUTTER = 96
/** Horizontal padding of the view, on both sides together. */
const TWIN_PAD = 48

export interface TwinSize {
  page: { width: number; height: number; scale: number }
  textWidth: number
}

/**
 * Half of the room for the page, the rest for the text, each within bounds so
 * neither gets too small or too wide to read. A stage not measured yet (0)
 * gets the size of a laptop screen.
 */
export function sizeTwin(stageWidth: number, page: { width: number; height: number }): TwinSize {
  const room = (stageWidth > 0 ? stageWidth : 1280) - TWIN_PAD - TWIN_GUTTER
  const width = Math.round(Math.min(620, Math.max(300, room * 0.5)))
  const scale = page.width > 0 ? width / page.width : 1
  return {
    page: { width, height: Math.round(page.height * scale), scale },
    textWidth: Math.round(Math.min(620, Math.max(300, room - width))),
  }
}

/** A block of the page and its row, both from the top of the view, in pixels. */
export interface RibbonLink {
  id: string
  /** Left edge of the block on its page: tells a new column from a step back. */
  blockLeft: number
  blockTop: number
  blockBottom: number
  rowTop: number
  rowBottom: number
}

export interface Ribbons {
  /** Thin lines from the middle of a block to the middle of its row. */
  plain: string
  /** Lines of blocks read after a block that sits lower in the same column. */
  crossed: string
  /** Filled bands from the full height of a selected block to the full height of its row. */
  bands: string
  /** The two edges of each band. */
  edges: string
}

/**
 * The ribbons of the rows in reading order; `selected` pairs get a band
 * instead of a line. The page and the rows scroll apart: with a `viewHeight`,
 * a line is only drawn when both its ends show in the view, so the gutter
 * joins what is on screen; a selected pair is always drawn, towards wherever
 * its other half is.
 */
export function buildRibbons(
  links: readonly RibbonLink[],
  selected: ReadonlySet<string>,
  viewHeight = Infinity,
  gutter = TWIN_GUTTER,
): Ribbons {
  const mid = gutter / 2
  const centres = links.map((link) => Math.round((link.blockTop + link.blockBottom) / 2))
  const shows = (top: number, bottom: number): boolean => bottom > 0 && top < viewHeight
  const ribbons: Ribbons = { plain: '', crossed: '', bands: '', edges: '' }
  links.forEach((link, i) => {
    if (selected.has(link.id)) {
      // The band hugs the block with the same margin as its selection ring.
      const lt = Math.round(link.blockTop) - 3
      const lb = Math.round(link.blockBottom) + 3
      const rt = Math.round(link.rowTop)
      const rb = Math.round(link.rowBottom)
      const up = `M0 ${lt}C${mid} ${lt} ${mid} ${rt} ${gutter} ${rt}`
      const down = `C${mid} ${rb} ${mid} ${lb} 0 ${lb}`
      ribbons.bands += `${up}L${gutter} ${rb}${down}Z`
      ribbons.edges += `${up}M${gutter} ${rb}${down}`
      return
    }
    if (!shows(link.blockTop, link.blockBottom) || !shows(link.rowTop, link.rowBottom)) return
    const yl = centres[i]
    const yr = Math.round((link.rowTop + link.rowBottom) / 2)
    const line = `M0 ${yl}C${mid} ${yl} ${mid} ${yr} ${gutter} ${yr}`
    // Read after a block that sits lower on the page, without having moved
    // right: the order is wrong there, so the line is drawn apart. Going up
    // to a block further right is the top of the next column, the normal order.
    const previous = links[i - 1]
    const crossed =
      previous !== undefined &&
      centres[i] < centres[i - 1] - 2 &&
      link.blockLeft <= previous.blockLeft + 1
    if (crossed) ribbons.crossed += line
    else ribbons.plain += line
  })
  return ribbons
}
