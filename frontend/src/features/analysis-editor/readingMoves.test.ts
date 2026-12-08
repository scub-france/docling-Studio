import { describe, expect, it } from 'vitest'
import { collectDescendants, findMoveTarget } from './readingMoves'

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
