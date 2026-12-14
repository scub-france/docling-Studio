import { describe, expect, it } from 'vitest'
import { penOfDocument } from './colours'
import { turnOf } from './fixtures/streams'
import {
  CLIP_DPI,
  clipPage,
  clipRegion,
  clipStrokes,
  cutQuote,
  fitZoom,
  placeSheet,
  quotesOf,
} from './pageBinding'

const TURN = turnOf('answer_two_documents')
// The documents of the golden files have no text layer, so no citation of
// theirs has marks: the warranty's is given one here, as a PDF with text has.
const RECT: [number, number, number, number] = [0.09, 0.21, 0.61, 0.23]
const [MANUAL, SCANNED] = TURN.citations
const WARRANTY = { ...SCANNED, marks: [{ page: 1, rect: RECT }] }

describe('quotesOf', () => {
  it('gives the scene the citations of one analysis, in the colour of their document', () => {
    expect(quotesOf([MANUAL, WARRANTY], 'analysis-warranty')).toEqual([
      {
        n: 2,
        color: penOfDocument('D2').color,
        ink: penOfDocument('D2').ink,
        strokes: [{ pageNumber: 1, rect: RECT }],
        elementIds: [],
      },
    ])
  })

  it('lights the block instead when the page holds no mark for the words', () => {
    expect(SCANNED.marks).toEqual([])
    expect(quotesOf(TURN.citations, 'analysis-warranty')[0]).toMatchObject({
      strokes: [],
      elementIds: ['#/texts/2'],
    })
  })
})

describe('cutQuote', () => {
  const pointing = (quote: string, pointed: [number, number] | null) => ({
    ...MANUAL,
    quote,
    proof: { ...MANUAL.proof, passage: { ...MANUAL.proof.passage, pointed } },
  })

  it('cuts the sentence around the words the server says the model pointed with', () => {
    // As the backend sends it: the whole sentence but its full stop.
    expect(MANUAL.proof.passage.pointed).toEqual([0, 58])
    expect(cutQuote(MANUAL)).toEqual({
      before: '',
      pointed: 'Either party ends the contract with a notice of sixty days',
      after: '.',
    })
    expect(cutQuote(pointing('Replace the water filter every six months.', [12, 41]))).toEqual({
      before: 'Replace the ',
      pointed: 'water filter every six months',
      after: '.',
    })
  })

  it('marks nothing when the model gave no words, or words the document does not hold', () => {
    expect(SCANNED.proof.passage).toMatchObject({ anchoring: 'selected', pointed: null })
    expect(cutQuote(SCANNED)).toEqual({ before: SCANNED.quote, pointed: '', after: '' })
    const [mismatch] = turnOf('mismatch_and_figures').citations
    expect(mismatch.proof.passage).toMatchObject({ anchoring: 'mismatch', pointed: null })
    expect(cutQuote(mismatch).pointed).toBe('')
  })

  it('counts the places in characters, as the server does, not in UTF-16 units', () => {
    expect(cutQuote(pointing('Voir 📄 la clause 4.', [7, 18]))).toEqual({
      before: 'Voir 📄 ',
      pointed: 'la clause 4',
      after: '.',
    })
  })

  it('loses no character, and marks nothing at a place the sentence does not hold', () => {
    for (const pointed of [
      [5, 5],
      [9, 4],
      [-1, 3],
      [0, 999],
    ] as [number, number][]) {
      expect(cutQuote(pointing('Drain the tank.', pointed))).toEqual({
        before: 'Drain the tank.',
        pointed: '',
        after: '',
      })
    }
    const cut = cutQuote(pointing('Drain the tank.', [6, 14]))
    expect(cut.before + cut.pointed + cut.after).toBe('Drain the tank.')
  })
})

describe('the piece of page a clipping cuts out', () => {
  it('frames the marks of the citation, on their page', () => {
    const two = {
      ...MANUAL,
      marks: [
        { page: 2, rect: [0.1, 0.3, 0.8, 0.32] as [number, number, number, number] },
        { page: 2, rect: [0.1, 0.33, 0.5, 0.35] as [number, number, number, number] },
        { page: 3, rect: [0.1, 0.05, 0.5, 0.07] as [number, number, number, number] },
      ],
    }
    expect(clipPage(two)).toBe(2)
    expect(clipStrokes(two)).toHaveLength(2)
    expect(clipRegion(two, null)).toEqual([0.1, 0.3, 0.8, 0.35])
  })

  it('frames the block when there is no mark, once the size of the page image is known', () => {
    const scanned = {
      ...MANUAL,
      marks: [],
      bbox: [72, 144, 360, 216] as [number, number, number, number],
    }
    expect(clipPage(scanned)).toBe(MANUAL.page)
    expect(clipRegion(scanned, null)).toBeNull()
    // A US Letter page (612 × 792 points) drawn at the density the clippings ask for.
    const natural = { width: (612 * CLIP_DPI) / 72, height: (792 * CLIP_DPI) / 72 }
    const region = clipRegion(scanned, natural)!
    expect(region.map((value) => Number(value.toFixed(3)))).toEqual([0.118, 0.182, 0.588, 0.273])
  })

  it('has nothing to frame without marks nor a block', () => {
    expect(
      clipRegion({ ...MANUAL, marks: [], bbox: null }, { width: 900, height: 1200 }),
    ).toBeNull()
  })
})

describe('placeSheet', () => {
  it('shows the top of the page when there is nothing to frame', () => {
    expect(placeSheet(null)).toEqual({ left: 0, centre: 0 })
  })

  it('starts the frame just before the first word, at the height of the region', () => {
    const placed = placeSheet([0.12, 0.4, 0.9, 0.42])
    expect(placed.left).toBeCloseTo(0.09)
    expect(placed.centre).toBeCloseTo(0.41)
  })

  it('never starts before the edge of the page', () => {
    expect(placeSheet([0.01, 0.1, 0.05, 0.12]).left).toBe(0)
  })
})

describe('fitZoom', () => {
  const LETTER = { width: 612, height: 792 }

  it('opens the page at the largest step that fits the column', () => {
    // A US Letter page is 816 px wide at 100 %.
    expect(fitZoom(600, LETTER)).toBe(50)
    expect(fitZoom(700, LETTER)).toBe(75)
    expect(fitZoom(900, LETTER)).toBe(100)
  })

  it('falls back to the smallest step in a column too narrow for any', () => {
    expect(fitZoom(300, LETTER)).toBe(50)
  })
})
