import { describe, expect, it } from 'vitest'
import { buildRibbons, sizeTwin, TWIN_GUTTER } from './twinGeometry'

describe('sizeTwin', () => {
  it('gives half of the room to the page and the rest to the text', () => {
    const size = sizeTwin(1144, { width: 500, height: 700 })
    expect(size.page).toEqual({ width: 500, height: 700, scale: 1 })
    expect(size.textWidth).toBe(500)
  })

  it('keeps both columns within bounds', () => {
    expect(sizeTwin(3000, { width: 500, height: 700 }).page.width).toBe(620)
    expect(sizeTwin(3000, { width: 500, height: 700 }).textWidth).toBe(620)
    expect(sizeTwin(400, { width: 500, height: 700 }).page.width).toBe(300)
    expect(sizeTwin(400, { width: 500, height: 700 }).textWidth).toBe(300)
  })

  it('sizes an unmeasured stage like a laptop screen', () => {
    expect(sizeTwin(0, { width: 568, height: 800 }).page.width).toBe(568)
  })
})

describe('buildRibbons', () => {
  const link = (id: string, block: number, row: number, left = 0) => ({
    id,
    blockLeft: left,
    blockTop: block,
    blockBottom: block + 20,
    rowTop: row,
    rowBottom: row + 40,
  })

  it('joins the middle of each block to the middle of its row', () => {
    const ribbons = buildRibbons([link('a', 100, 0), link('b', 200, 46)], new Set())
    expect(ribbons.plain).toBe('M0 110C48 110 48 20 96 20M0 210C48 210 48 66 96 66')
    expect(ribbons).toMatchObject({ crossed: '', bands: '', edges: '' })
  })

  it('draws a band from the whole block to the whole row of a selected pair', () => {
    const ribbons = buildRibbons([link('a', 100, 0)], new Set(['a']))
    expect(ribbons.plain).toBe('')
    expect(ribbons.bands).toBe('M0 97C48 97 48 0 96 0L96 40C48 40 48 123 0 123Z')
    expect(ribbons.edges).toBe('M0 97C48 97 48 0 96 0M96 40C48 40 48 123 0 123')
  })

  it('draws apart the block read after one that sits lower in the same column', () => {
    const ribbons = buildRibbons(
      [link('a', 100, 0), link('c', 300, 46), link('b', 200, 92)],
      new Set(),
    )
    expect(ribbons.plain.match(/M0 /g)).toHaveLength(2)
    expect(ribbons.crossed).toBe('M0 210C48 210 48 112 96 112')
  })

  it('takes the top of the next column for the normal order', () => {
    const ribbons = buildRibbons([link('a', 300, 0), link('b', 100, 46, 240)], new Set())
    expect(ribbons.crossed).toBe('')
    expect(ribbons.plain.match(/M0 /g)).toHaveLength(2)
  })

  it('only joins the pairs that show at both ends, and always the selected one', () => {
    const links = [link('a', 100, 0), link('b', 200, 900), link('c', -80, 46), link('d', 300, 700)]
    const ribbons = buildRibbons(links, new Set(['d']), 600)
    // b's row is under the view, c's block above it.
    expect(ribbons.plain).toBe('M0 110C48 110 48 20 96 20')
    expect(ribbons.bands).not.toBe('')
  })

  it('uses the gutter it is given', () => {
    expect(buildRibbons([link('a', 0, 0)], new Set(), Infinity, 40).plain).toBe(
      'M0 10C20 10 20 20 40 20',
    )
    expect(TWIN_GUTTER).toBe(96)
  })
})
