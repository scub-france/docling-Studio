import { describe, expect, it } from 'vitest'
import { highlightTerms, questionTerms, splitAnswer } from './answerText'

describe('splitAnswer', () => {
  it('cuts the text around its numbered marks', () => {
    expect(splitAnswer('The mean is 4.21 ⟦1⟧, higher than before ⟦2⟧.')).toEqual([
      { kind: 'text', text: 'The mean is 4.21 ' },
      { kind: 'cite', n: 1 },
      { kind: 'text', text: ', higher than before ' },
      { kind: 'cite', n: 2 },
      { kind: 'text', text: '.' },
    ])
  })

  it('gives plain text as one part, and nothing for nothing', () => {
    expect(splitAnswer('No mark here.')).toEqual([{ kind: 'text', text: 'No mark here.' }])
    expect(splitAnswer('')).toEqual([])
  })

  it('ties the quoted words to their citation', () => {
    const parts = splitAnswer('It reports “4.21 [3.54, 4.86]” ⟦1⟧ overall.', [
      { n: 1, quote: '4.21 [3.54, 4.86]' },
    ])
    expect(parts).toEqual([
      { kind: 'text', text: 'It reports “' },
      { kind: 'quote', text: '4.21 [3.54, 4.86]', n: 1 },
      { kind: 'text', text: '” ' },
      { kind: 'cite', n: 1 },
      { kind: 'text', text: ' overall.' },
    ])
  })

  it('finds a quote whatever its case and its spaces, and keeps the words as written', () => {
    const parts = splitAnswer('Main  results are stable.', [{ n: 2, quote: 'main results' }])
    expect(parts[0]).toEqual({ kind: 'quote', text: 'Main  results', n: 2 })
  })

  it('takes the earliest quote first, and the longest of two starting together', () => {
    const parts = splitAnswer('alpha beta gamma', [
      { n: 1, quote: 'gamma' },
      { n: 2, quote: 'alpha' },
      { n: 3, quote: 'alpha beta' },
    ])
    expect(parts).toEqual([
      { kind: 'quote', text: 'alpha beta', n: 3 },
      { kind: 'text', text: ' ' },
      { kind: 'quote', text: 'gamma', n: 1 },
    ])
  })

  it('does not light up a quote too short to mean anything', () => {
    expect(splitAnswer('a b a', [{ n: 1, quote: 'a' }])).toEqual([{ kind: 'text', text: 'a b a' }])
  })

  it('holds back a mark the stream has not finished, while the answer is live', () => {
    expect(splitAnswer('The mean ⟦', [], true)).toEqual([{ kind: 'text', text: 'The mean ' }])
    expect(splitAnswer('The mean ⟦1', [], true)).toEqual([{ kind: 'text', text: 'The mean ' }])
    expect(splitAnswer('The mean ⟦1⟧', [], true)).toEqual([
      { kind: 'text', text: 'The mean ' },
      { kind: 'cite', n: 1 },
    ])
    // A bracket of the model's own is text at once: only the server writes marks.
    expect(splitAnswer('An interval [3', [], true)).toEqual([
      { kind: 'text', text: 'An interval [3' },
    ])
    expect(splitAnswer('See Smith [3] here', [{ n: 3, quote: 'zzz' }], false)).toEqual([
      { kind: 'text', text: 'See Smith [3] here' },
    ])
    // Once the answer has ended, what is written is shown.
    expect(splitAnswer('An interval [3.54', [], false)).toEqual([
      { kind: 'text', text: 'An interval [3.54' },
    ])
  })
})

describe('highlightTerms', () => {
  it('keeps the words of the question that say something', () => {
    expect(questionTerms('Que montre le tableau des résultats ?')).toEqual([
      'montre',
      'tableau',
      'résultats',
    ])
    expect(questionTerms('What does the table show?')).toEqual(['table', 'show'])
  })

  it('points out the words of the question, with their endings', () => {
    // "result" is not a form of "results": only a word starting like a term counts.
    expect(highlightTerms('Tables report the result; a table per model.', 'table results')).toEqual(
      [
        { text: 'Tables', hit: true },
        { text: ' report the result; a ', hit: false },
        { text: 'table', hit: true },
        { text: ' per model.', hit: false },
      ],
    )
  })

  it('does not light the middle of a word', () => {
    expect(highlightTerms('A stable portable thing', 'table')).toEqual([
      { text: 'A stable portable thing', hit: false },
    ])
  })

  it('gives the snippet whole when the question has no word to find, and nothing for nothing', () => {
    expect(highlightTerms('Some text', 'de la ?')).toEqual([{ text: 'Some text', hit: false }])
    expect(highlightTerms('', 'table')).toEqual([])
  })

  it('takes a question written with characters a pattern would read as its own', () => {
    expect(highlightTerms('cost (usd) is 4', 'cost (usd)?')).toEqual([
      { text: 'cost', hit: true },
      { text: ' (', hit: false },
      { text: 'usd', hit: true },
      { text: ') is 4', hit: false },
    ])
  })
})
