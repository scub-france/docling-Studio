import { describe, expect, it } from 'vitest'
import { applyMove, collectDescendants, findMoveTarget } from './readingMoves'

describe('findMoveTarget', () => {
  const ordered = ['h', 'a', 'b', 'c']

  it('moves just before the element read before', () => {
    expect(findMoveTarget(ordered, 'b', 'earlier')).toEqual({
      targetElementId: 'a',
      placement: 'before',
    })
  })

  it('moves just after the element read after', () => {
    expect(findMoveTarget(ordered, 'b', 'later')).toEqual({
      targetElementId: 'c',
      placement: 'after',
    })
  })

  it('has nowhere to go at either end, or off the line', () => {
    expect(findMoveTarget(ordered, 'h', 'earlier')).toBeNull()
    expect(findMoveTarget(ordered, 'c', 'later')).toBeNull()
    expect(findMoveTarget(ordered, 'x', 'later')).toBeNull()
  })

  it('steps over the element’s own section', () => {
    expect(findMoveTarget(ordered, 'h', 'later', new Set(['a', 'b']))).toEqual({
      targetElementId: 'c',
      placement: 'after',
    })
    expect(findMoveTarget(ordered, 'h', 'later', new Set(['a', 'b', 'c']))).toBeNull()
  })
})

describe('collectDescendants', () => {
  it('collects children at every depth', () => {
    const byId = new Map([
      ['s', { children: ['p', 't'] }],
      ['t', { children: ['q'] }],
      ['p', { children: [] }],
    ])
    expect([...collectDescendants(byId, 's')].sort()).toEqual(['p', 'q', 't'])
    expect(collectDescendants(byId, 'p').size).toBe(0)
  })
})

describe('applyMove', () => {
  it('places an element just before or just after its target', () => {
    expect(applyMove(['a', 'b', 'c', 'd'], ['d'], 'b', 'before')).toEqual(['a', 'd', 'b', 'c'])
    expect(applyMove(['a', 'b', 'c', 'd'], ['a'], 'c', 'after')).toEqual(['b', 'c', 'a', 'd'])
  })

  it('moves an element with what moves with it, in their order', () => {
    expect(applyMove(['h', 'p1', 'p2', 'x'], ['h', 'p1', 'p2'], 'x', 'after')).toEqual([
      'x',
      'h',
      'p1',
      'p2',
    ])
  })

  it('leaves the order alone when the target is missing or is being moved', () => {
    expect(applyMove(['a', 'b'], ['a'], 'zz', 'before')).toEqual(['a', 'b'])
    expect(applyMove(['a', 'b'], ['a', 'b'], 'b', 'after')).toEqual(['a', 'b'])
  })
})
