import { describe, expect, it } from 'vitest'
import { highlightTerms, questionTerms } from './answerText'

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
