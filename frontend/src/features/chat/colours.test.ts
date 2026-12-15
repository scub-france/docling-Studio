import { describe, expect, it } from 'vitest'
import { penOf } from '@/features/ask'
import { DOCUMENT_HUES, documentPenStyle, numberOf, penOfDocument } from './colours'

describe('the colour of a document', () => {
  it('gives the first four documents the highlighters of Ask', () => {
    for (const n of [1, 2, 3, 4]) expect(penOfDocument(`D${n}`)).toBe(penOf(n))
  })

  it('tells six documents apart, then takes the pens again', () => {
    const colours = [1, 2, 3, 4, 5, 6].map((n) => penOfDocument(`D${n}`).color)
    expect(new Set(colours).size).toBe(DOCUMENT_HUES)
    expect(penOfDocument('D7')).toBe(penOfDocument('D1'))
    expect(penOfDocument('D12')).toBe(penOfDocument('D6'))
  })

  it('keeps one colour per label, whatever the label looks like', () => {
    expect(numberOf('D3')).toBe(3)
    expect(numberOf('')).toBe(1)
    expect(numberOf('D0')).toBe(1)
    expect(penOfDocument('nonsense')).toBe(penOfDocument('D1'))
  })

  it('hands the pen over as CSS variables', () => {
    expect(documentPenStyle('D2')).toEqual({ '--pen': penOf(2).color, '--pen-ink': penOf(2).ink })
  })
})
