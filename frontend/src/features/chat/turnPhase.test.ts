import { describe, expect, it } from 'vitest'
import { eventsOf, turnOf } from './fixtures/streams'
import { phaseOf } from './turnPhase'

describe('phaseOf', () => {
  it('follows a turn through its phases, event by event', () => {
    const events = eventsOf('answer_two_documents')
    const phases = events.map((record, index) => [
      record.event?.event,
      phaseOf(turnOf('answer_two_documents', index + 1)),
    ])
    // Each event with the phase it leaves the turn in, said once.
    const steps = phases.filter(
      ([name, phase], index) => name !== phases[index - 1]?.[0] || phase !== phases[index - 1]?.[1],
    )
    expect(steps).toEqual([
      ['turn.started', 'selecting'],
      ['documents.selected', 'ranking'],
      ['sections.ranked', 'ranking'],
      ['section.read', 'reading'],
      ['answer.delta', 'answering'],
      ['citation.added', 'answering'],
      ['answer.delta', 'answering'],
      ['citation.added', 'answering'],
      ['sources.summarised', 'proving'],
      ['proof.updated', 'proving'],
      ['turn.completed', 'proving'],
    ])
  })

  it('goes back to reading when a round found nothing and another opens', () => {
    const events = eventsOf('not_found_two_rounds')
    const roundAt = events.findIndex((record) => record.event?.event === 'round.started')
    // The first round said the excerpts do not answer: nothing of it was written.
    expect(turnOf('not_found_two_rounds', roundAt + 1).answer).toBe('')
    expect(phaseOf(turnOf('not_found_two_rounds', roundAt + 1))).toBe('reading')
  })
})
