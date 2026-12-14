import { describe, expect, it } from 'vitest'
import { eventsOf, turnOf } from './fixtures/streams'
import { phaseOf } from './turnPhase'

describe('phaseOf', () => {
  it('follows a turn through its phases, event by event', () => {
    const phases = eventsOf('answer_two_documents').map((_, index) =>
      phaseOf(turnOf('answer_two_documents', index + 1)),
    )
    expect(phases.slice(0, 13)).toEqual([
      'selecting', // turn.started
      'selecting', // question.rewritten
      'ranking', // documents.selected
      'ranking', // sections.ranked
      'reading', // section.read
      'reading',
      'answering', // answer.delta
      'answering',
      'answering', // citation.added
      'answering',
      'answering',
      'answering',
      'proving', // sources.summarised
    ])
  })

  it('goes back to reading when a round found nothing and another opens', () => {
    expect(phaseOf(turnOf('not_found_two_rounds', 7))).toBe('reading')
  })
})
