import { describe, expect, it } from 'vitest'
import { buildThread, leaderPath, type StationInput } from './threadGeometry'

function block(id: string, top: number, height = 20, kind: StationInput['kind'] = 'text') {
  return { id, kind, left: 60, top, height }
}

describe('buildThread', () => {
  it('puts a station in the margin left of each block, at its middle', () => {
    const { stations } = buildThread([block('a', 100), block('h', 200, 30, 'head')])
    expect(stations).toEqual([
      { id: 'a', kind: 'text', x: 43, y: 110, r: 10, left: 60, back: false, compact: false },
      { id: 'h', kind: 'head', x: 43, y: 215, r: 11.5, left: 60, back: false, compact: false },
    ])
  })

  it('moves the spine just outside the page when the margin cannot hold a station', () => {
    // 20 px of margin: a station there would sit on the text or on the edge.
    const thread = buildThread([
      { ...block('a', 0), left: 20 },
      { ...block('b', 100), left: 20 },
    ])
    expect(thread.stations.map((station) => station.x)).toEqual([-14, -14])
    // Off the page there is no text to stand out from: no white halo.
    expect(thread.forward).not.toBe('')
    expect(thread.halo).toBe('')
  })

  it('gives each step its own path, in reading order', () => {
    const thread = buildThread([block('a', 100), block('b', 200), block('c', 300)])
    expect(thread.steps).toHaveLength(2)
    expect(thread.steps.join('')).toBe(thread.forward)
  })

  it('puts a dot in the gap when the room beside a block is too thin for a station', () => {
    // A label 60..110 and its value starting at 118: 8 px between them.
    const { stations } = buildThread([
      { ...block('label', 100), width: 50 },
      { ...block('value', 100), left: 118, width: 200 },
    ])
    expect(stations[1]).toMatchObject({ compact: true, r: 4.5, x: 113 })
  })

  it('turns a page dense once many stations had to shrink: dots, but the headings and the ends', () => {
    // Ten one-line blocks 12 px apart (all crowded), a heading and a last paragraph well apart.
    const lines = Array.from({ length: 10 }, (_, index) => block(`l${index}`, 100 + index * 12, 10))
    const thread = buildThread([
      block('first', 20),
      ...lines,
      block('head', 300, 30, 'head'),
      block('plain', 400),
      block('last', 500),
    ])
    expect(thread.dense).toBe(true)
    const full = thread.stations.filter((station) => !station.compact).map((station) => station.id)
    expect(full).toEqual(['first', 'head', 'last'])
  })

  it('leaves a page alone when only a few stations are crowded', () => {
    const thread = buildThread([
      block('a', 20),
      block('b', 100, 10),
      block('c', 112, 10),
      ...Array.from({ length: 8 }, (_, index) => block(`p${index}`, 200 + index * 60)),
    ])
    expect(thread.dense).toBe(false)
    expect(thread.stations.filter((station) => station.compact)).toHaveLength(2)
  })

  it('puts a block with nothing on its left on the margin spine, wherever it starts', () => {
    // A centred title and an indented list item under running text.
    const { stations } = buildThread([
      { ...block('title', 40), left: 220 },
      block('text', 100),
      { ...block('item', 160), left: 78 },
    ])
    expect(stations.map((station) => station.x)).toEqual([43, 43, 43])
    // The leader of a selected station still reaches the block itself.
    expect(stations[0].left).toBe(220)
  })

  it('keeps the station of a block beside it when another block is on its left', () => {
    // Two columns: the right one starts at 320, level with the left one.
    const { stations } = buildThread([
      block('left', 100, 200),
      { ...block('right', 120), left: 320 },
    ])
    expect(stations.map((station) => station.x)).toEqual([43, 303])
  })

  it('draws a step to another spine as a light jump, and a new column is not a step back', () => {
    // Two blocks down the left column, then the top of the right column.
    const thread = buildThread([
      block('one', 100, 100),
      block('two', 300, 200),
      { ...block('right', 100), left: 320 },
    ])
    expect(thread.forward).toBe('M43 150C43 275 43 275 43 400')
    expect(thread.jumps).toBe('M43 400C173 400 173 110 303 110')
    expect(thread.backward).toBe('')
    expect(thread.stations[2].back).toBe(false)
    // Jumps cross the page: no white halo under them.
    expect(thread.halo).toBe(thread.forward)
    expect(thread.run).toBe('M43 150C43 275 43 275 43 400C173 400 173 110 303 110')
  })

  it('shrinks to dots the stations that would overlap on the same spine', () => {
    // Two one-line blocks 12 px apart, then a block well below them.
    const { stations } = buildThread([
      block('name', 100, 10),
      block('mail', 112, 10),
      block('text', 200),
    ])
    expect(stations.map((station) => [station.y, station.compact, station.r])).toEqual([
      [105, true, 4.5],
      [117, true, 4.5],
      [210, false, 10],
    ])
  })

  it('joins consecutive blocks down the page with a straight curve', () => {
    const thread = buildThread([block('a', 100), block('b', 200)])
    expect(thread.forward).toBe('M43 110C43 160 43 160 43 210')
    expect(thread.backward).toBe('')
    expect(thread.halo).toBe(thread.forward)
    expect(thread.run).toBe('M43 110C43 160 43 160 43 210')
  })

  it('bows a little around stations it jumps over', () => {
    const thread = buildThread([block('a', 100), block('c', 300), block('b', 200)])
    // a to c jumps over b: control points 12 px out, a quarter of the drop in.
    expect(thread.forward.startsWith('M43 110C31 160 31 260 43 310')).toBe(true)
  })

  it('draws a step back up the page apart, with an arrowhead, and flags its target', () => {
    const thread = buildThread([block('a', 100), block('c', 300), block('b', 200)])
    expect(thread.backward).toBe('M43 310C7 310 -5 210 25 210')
    expect(thread.arrows).toBe('M31 210l-8 -4.5v9z')
    expect(thread.stations.map((station) => station.back)).toEqual([false, false, true])
    expect(thread.halo).toBe(thread.forward + thread.backward)
    // The glint runs the whole line in reading order, backward step included.
    expect(thread.run.endsWith('C7 310 7 210 43 210')).toBe(true)
  })

  it('adds dotted stubs where the line comes from or goes on to another page', () => {
    const blocks = [block('a', 100), block('b', 200)]
    expect(buildThread(blocks).stubs).toBe('')
    expect(buildThread(blocks, { continuesBefore: true, continuesAfter: true }).stubs).toBe(
      'M43 74L43 96M43 224L43 246',
    )
  })

  it('draws small for an Overview thumbnail: dots, no arrowheads, no stubs', () => {
    const thread = buildThread([block('a', 100), block('b', 50)], {
      map: true,
      continuesBefore: true,
    })
    expect(thread.stations[0]).toMatchObject({ x: 52, r: 4 })
    expect(thread.backward).not.toBe('')
    expect(thread.arrows).toBe('')
    expect(thread.stubs).toBe('')
  })

  it('draws no line through a single station or none', () => {
    expect(buildThread([block('a', 100)]).run).toBe('')
    expect(buildThread([])).toMatchObject({ stations: [], halo: '', jumps: '', run: '' })
  })
})

describe('leaderPath', () => {
  it('ties a station to the left edge of its block', () => {
    const [station] = buildThread([block('a', 100)]).stations
    expect(leaderPath(station)).toBe('M53 110L59 110')
  })
})
