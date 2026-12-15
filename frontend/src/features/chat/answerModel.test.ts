import { describe, expect, it } from 'vitest'
import { buildAnswer, type AnswerSentence } from './answerModel'
import { turnOf } from './fixtures/streams'

const textOf = (sentence: AnswerSentence): string =>
  sentence.pieces.map((piece) => (piece.kind === 'text' ? piece.text : `⟦${piece.n}⟧`)).join('')
const shape = (sentences: AnswerSentence[]) =>
  sentences.map((sentence) => [sentence.kind, textOf(sentence)])

describe('buildAnswer, cut by the server', () => {
  it('draws each claim as a sentence: cited, or without a source', () => {
    const turn = turnOf('mismatch_and_figures')
    expect(shape(buildAnswer(turn.answer, turn.claims))).toEqual([
      ['cited', 'Replace the water filter every six months. ⟦1⟧'],
      ['plain', ' '],
      ['cited', 'It says so 30 times. ⟦2⟧'],
      ['plain', ' '],
      ['unsourced', 'Nothing else is said.'],
    ])
  })

  it('loses no character of the answer, whatever the claims', () => {
    const turn = turnOf('answer_two_documents')
    expect(buildAnswer(turn.answer, turn.claims).map(textOf).join('')).toBe(turn.answer)
    const odd = [
      { index: 0, start: 10, end: 5, cites: [] },
      { index: 1, start: 4, end: 9999, cites: [1] },
      { index: 2, start: 2, end: 8, cites: [] },
    ]
    expect(buildAnswer(turn.answer, odd).map(textOf).join('')).toBe(turn.answer)
  })

  it('tells which marks a sentence carries', () => {
    const turn = turnOf('answer_two_documents')
    const cited = buildAnswer(turn.answer, turn.claims).filter((s) => s.kind === 'cited')
    expect(cited.map((sentence) => sentence.cites)).toEqual([[1], [2]])
  })

  it('counts the offsets in characters, as the server does, not in UTF-16 units', () => {
    const answer = 'Voir 📄 ici ⟦1⟧. Fin.'
    const first = Array.from('Voir 📄 ici ⟦1⟧.').length
    const claims = [
      { index: 0, start: 0, end: first, cites: [1] },
      { index: 1, start: first + 1, end: Array.from(answer).length, cites: [] },
    ]
    expect(shape(buildAnswer(answer, claims))).toEqual([
      ['cited', 'Voir 📄 ici ⟦1⟧.'],
      ['plain', ' '],
      ['unsourced', 'Fin.'],
    ])
  })
})

describe('buildAnswer, before the server has cut it', () => {
  it('guesses the sentence a mark stands behind, and calls nothing unsourced', () => {
    const answer = 'The filter lasts 6.5 months ⟦1⟧. Upkeep matters. Never run it bare ⟦2⟧.'
    expect(shape(buildAnswer(answer, []))).toEqual([
      ['cited', 'The filter lasts 6.5 months ⟦1⟧.'],
      ['plain', ' '],
      ['plain', 'Upkeep matters.'],
      ['plain', ' '],
      ['cited', 'Never run it bare ⟦2⟧.'],
    ])
  })

  it('keeps a mark stuck to the punctuation with its sentence, and cuts at a line end', () => {
    expect(shape(buildAnswer('One.⟦1⟧ Two\nThree', []))).toEqual([
      ['cited', 'One.⟦1⟧'],
      ['plain', ' '],
      ['plain', 'Two'],
      ['plain', '\n'],
      ['plain', 'Three'],
    ])
  })

  it('gives a sentence the marks written after its full stop, as the server does', () => {
    for (const name of ['answer_two_documents', 'mismatch_and_figures']) {
      const turn = turnOf(name)
      const cut = buildAnswer(turn.answer, turn.claims)
      const guessed = buildAnswer(turn.answer, [])
      expect(guessed.map(textOf)).toEqual(cut.map(textOf))
      expect(guessed.map((sentence) => sentence.cites)).toEqual(cut.map((s) => s.cites))
    }
  })

  it('holds back a mark the stream has not finished writing', () => {
    expect(shape(buildAnswer('Covered for five years ⟦1', [], true))).toEqual([
      ['plain', 'Covered for five years '],
    ])
    expect(shape(buildAnswer('Covered for five years ⟦1⟧', [], true))).toEqual([
      ['cited', 'Covered for five years ⟦1⟧'],
    ])
  })

  it('reads the partial answer of a stopped turn', () => {
    const turn = turnOf('cancelled_answer')
    expect(turn.claims).toEqual([])
    expect(shape(buildAnswer(turn.answer, turn.claims))).toEqual([
      ['cited', 'Either party ends the contract with a notice of sixty days. ⟦1⟧'],
      ['plain', ' '],
      ['plain', 'Frost damage'],
      ['plain', ' '],
    ])
  })

  it('has nothing to draw for an empty answer', () => {
    expect(buildAnswer('', [])).toEqual([])
  })
})
