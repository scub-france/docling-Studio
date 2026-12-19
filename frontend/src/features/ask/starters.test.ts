import { describe, expect, it } from 'vitest'
import { starterQuestions } from './starters'

const t = (key: string, params: Record<string, string | number> = {}) =>
  `${key}${Object.keys(params).length ? ` ${JSON.stringify(params)}` : ''}`

describe('starterQuestions', () => {
  it('asks about a table, a section and the whole document', () => {
    const questions = starterQuestions(
      {
        headings: ['Abstract', 'Method', 'Main results', 'Limits', 'References'],
        tablePages: [11, 14],
      },
      t,
    )
    expect(questions).toEqual([
      'ask.starter.table {"page":11}',
      'ask.starter.section {"title":"Main results"}',
      'ask.starter.about',
    ])
  })

  it('always offers the question about the whole document', () => {
    expect(starterQuestions({ headings: [], tablePages: [] }, t)).toEqual(['ask.starter.about'])
  })

  it('leaves out what the document does not have', () => {
    expect(starterQuestions({ headings: ['Only one'], tablePages: [] }, t)).toEqual([
      'ask.starter.section {"title":"Only one"}',
      'ask.starter.about',
    ])
  })

  it('shortens a heading too long for a button, and skips empty ones', () => {
    const long = `A very long heading ${'that goes on '.repeat(8)}`
    const [question] = starterQuestions({ headings: ['  ', long], tablePages: [] }, t)
    const title = JSON.parse(question.replace('ask.starter.section ', '')).title as string
    expect(title.length).toBeLessThanOrEqual(48)
    expect(title.endsWith('…')).toBe(true)
  })
})
