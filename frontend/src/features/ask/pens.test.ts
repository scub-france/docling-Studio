import { describe, expect, it } from 'vitest'
import { ASK_PENS, penOf, penStyle } from './pens'

describe('penOf', () => {
  it('gives each citation number its pen, the four taken in turn', () => {
    expect(penOf(1)).toBe(ASK_PENS[0])
    expect(penOf(2)).toBe(ASK_PENS[1])
    expect(penOf(4)).toBe(ASK_PENS[3])
    expect(penOf(5)).toBe(ASK_PENS[0])
    expect(penOf(10)).toBe(ASK_PENS[1])
  })

  it('falls back on the first pen for a number that is not one', () => {
    expect(penOf(0)).toBe(ASK_PENS[0])
    expect(penOf(-3)).toBe(ASK_PENS[0])
    expect(penOf(Number.NaN)).toBe(ASK_PENS[0])
  })

  it('writes the pen as CSS variables', () => {
    expect(penStyle(2)).toEqual({ '--pen': '#ff9ec4', '--pen-ink': '#8a1a4b' })
  })
})
