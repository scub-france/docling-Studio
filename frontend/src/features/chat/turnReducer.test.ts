import { describe, expect, it } from 'vitest'
import { createSseParser } from '@/shared/api/sse'
import { STORED_TURNS, STREAMS, eventsOf, streamOf, turnOf } from './fixtures/streams'
import { applyChatEvent, blankTurn, placeOf } from './turnReducer'
import { readChatEvent } from './turnStream'
import type { ChatEventRecord } from './events'
import type { ChatTurn } from './types'

const reduce = (events: ChatEventRecord[], from = blankTurn()): ChatTurn =>
  events.reduce(applyChatEvent, from)

/** A turn as a reload returns it: through JSON. */
const reloaded = (turn: ChatTurn): ChatTurn => JSON.parse(JSON.stringify(turn)) as ChatTurn

const SCENARIOS = Object.keys(STREAMS)

describe('the golden streams of the backend', () => {
  it('are all read, each with the turn the server stores for it', () => {
    expect(SCENARIOS.sort()).toEqual([
      'answer_two_documents',
      'cancelled',
      'cancelled_answer',
      'failed_model',
      'find_library',
      'find_nothing_readable',
      'mismatch_and_figures',
      'not_found_two_rounds',
      'one_document',
    ])
    expect(Object.keys(STORED_TURNS).sort()).toEqual(SCENARIOS)
  })

  it.each(SCENARIOS)('%s reduces to the turn the server stores', (name) => {
    expect(turnOf(name)).toEqual(STORED_TURNS[name])
  })

  it.each(SCENARIOS)('%s holds no event this client does not know', (name) => {
    expect(eventsOf(name).filter((record) => record.event === null)).toEqual([])
  })
})

describe('applyChatEvent, cut and resumed', () => {
  it.each(SCENARIOS)('%s gives the same turn when cut at any frame and resumed', (name) => {
    const events = eventsOf(name)
    for (let cut = 0; cut <= events.length; cut += 1) {
      // What a reload returns at that point, then the stream from there on.
      const stored = reloaded(reduce(events.slice(0, cut)))
      expect(reduce(events.slice(cut), stored), `cut after event ${cut}`).toEqual(
        STORED_TURNS[name],
      )
    }
  })

  it.each(SCENARIOS)('%s gives the same turn when a reconnection replays events', (name) => {
    const events = eventsOf(name)
    for (let cut = 1; cut <= events.length; cut += 1) {
      const replayed = [...events.slice(0, cut), ...events.slice(Math.max(0, cut - 3))]
      expect(reduce(replayed), `replayed from before event ${cut}`).toEqual(STORED_TURNS[name])
    }
  })

  it.each(SCENARIOS)('%s is read the same whatever the size of the chunks', (name) => {
    const text = streamOf(name)
    for (const size of [1, 7, 64, 1000]) {
      const parser = createSseParser()
      const events: ChatEventRecord[] = []
      for (let at = 0; at < text.length; at += size) {
        for (const frame of parser.push(text.slice(at, at + size))) {
          const record = readChatEvent(frame)
          if (record) events.push(record)
        }
      }
      expect(reduce(events)).toEqual(STORED_TURNS[name])
    }
  })

  it('returns the turn itself for an event already held, and for one that leaves a gap', () => {
    const events = eventsOf('one_document')
    const turn = reduce(events.slice(0, 3))
    expect(applyChatEvent(turn, events[1])).toBe(turn)
    expect(applyChatEvent(turn, events[4])).toBe(turn)
    expect(placeOf(turn, 2)).toBe('seen')
    expect(placeOf(turn, 4)).toBe('next')
    expect(placeOf(turn, 5)).toBe('gap')
  })

  it('does not change the turn it is given', () => {
    const events = eventsOf('answer_two_documents')
    let turn = blankTurn()
    for (const event of events) {
      const before = JSON.stringify(turn)
      const next = applyChatEvent(turn, event)
      expect(JSON.stringify(turn)).toBe(before)
      turn = next
    }
  })

  it('counts an event it does not know, and changes nothing else', () => {
    const events = eventsOf('one_document')
    const turn = reduce(events.slice(0, 2))
    const unknown = readChatEvent({ id: '3', event: 'documents.reranked', data: '{"x":1}' })
    expect(unknown).toEqual({ id: 3, event: null })
    expect(applyChatEvent(turn, unknown!)).toEqual({ ...turn, lastEventId: 3 })
  })

  it('accepts nothing once the turn is over', () => {
    const over = turnOf('cancelled')
    const late: ChatEventRecord = {
      id: over.lastEventId + 1,
      event: { event: 'answer.delta', data: { text: 'more' } },
    }
    expect(applyChatEvent(over, late)).toBe(over)
  })
})

describe('what the events of an answer build', () => {
  it('writes the answer delta by delta, and numbers its citations as they come', () => {
    const events = eventsOf('answer_two_documents')
    const first = events.findIndex((record) => record.event?.event === 'citation.added')
    const midway = reduce(events.slice(0, first + 1))
    expect(midway.answer).toBe('Either party ends the contract with a notice of sixty days. ⟦1⟧')
    expect(midway.citations.map((citation) => citation.n)).toEqual([1])
    expect(midway.status).toBe('running')
    expect(midway.modelId).toBe('stub')
  })

  it('keeps the second link of a citation unknown until the proof says it', () => {
    const events = eventsOf('mismatch_and_figures')
    const proofAt = events.findIndex((record) => record.event?.event === 'proof.updated')
    const before = reduce(events.slice(0, proofAt))
    const after = reduce(events.slice(0, proofAt + 1))
    expect(before.citations.map((citation) => citation.proof.figures)).toEqual([null, null])
    expect(before.citations.map((citation) => citation.proof.relates)).toEqual([null, null])
    expect(before.claims).toEqual([])
    expect(after.citations.map((citation) => citation.proof.figures)).toEqual(['none', 'mismatch'])
    expect(after.citations[1].proof).toMatchObject({
      missingFigures: ['30'],
      relates: { status: 'unmeasured', closer: null },
      passage: { anchoring: 'selected' },
    })
    expect(after.claims.filter((claim) => claim.cites.length === 0)).toHaveLength(1)
    expect(after.relatesMethod).toBe('off')
  })

  it('lets the proof add a reason to a citation, and take none away', () => {
    const events = eventsOf('mismatch_and_figures')
    const proofAt = events.findIndex((record) => record.event?.event === 'proof.updated')
    const reasons = (turn: ChatTurn) => turn.citations.map((citation) => citation.certainty.reasons)
    expect(reasons(reduce(events.slice(0, proofAt)))).toEqual([
      ['words_not_in_document', 'fragile_extraction'],
      ['fragile_extraction'],
    ])
    expect(reasons(reduce(events.slice(0, proofAt + 1)))).toEqual([
      ['words_not_in_document', 'fragile_extraction'],
      ['figure_mismatch', 'fragile_extraction'],
    ])
  })

  it('keeps what was written when the turn fails or is stopped', () => {
    const failed = turnOf('failed_model')
    expect(failed.status).toBe('failed')
    expect(failed.failure).toEqual({
      code: 'model_unavailable',
      message: 'The model stub stopped answering.',
      retryable: true,
    })
    expect(failed.answer).toBe('Replace the water filter every six months. ⟦1⟧')
    expect(failed.citations).toHaveLength(1)

    const stopped = turnOf('cancelled_answer')
    expect(stopped.status).toBe('cancelled')
    expect(stopped.answer).toBe(
      'Either party ends the contract with a notice of sixty days. ⟦1⟧ Frost damage ',
    )
    expect(stopped.citations.map((citation) => citation.proof.figures)).toEqual([null])
    expect(stopped.finishedAt).toBe('2026-12-14T09:00:06Z')
  })

  it('ends a turn that found nothing on what was read, with no words of the model', () => {
    const turn = turnOf('not_found_two_rounds')
    expect(turn.found).toBe(false)
    // The outcome says it: no sentence is streamed that it would then replace.
    expect(turn.answer).toBe('')
    expect(turn.citations).toEqual([])
    // Nothing was proved: a turn that found nothing sends no `proof.updated`.
    expect(turn.claims).toEqual([])
    expect(turn.relatesMethod).toBeNull()
    expect(turn.reads.map((read) => read.round)).toEqual([1, 1, 1, 2, 2])
    expect(turn.sources?.byDocument.map((document) => document.sectionsRead)).toEqual([5])
  })

  it('takes the counts and what was sent to the model from the last event', () => {
    const turn = turnOf('mismatch_and_figures')
    expect(turn.sent).toEqual({ provider: null, sections: 3, documents: 1 })
    expect(turn.summary?.citations).toEqual({ total: 2, solid: 0, uncertain: 2 })
    expect(turn.summary?.claims).toEqual({ total: 3, unsourced: 1 })
  })

  it('says of a turn no model answers that nothing was sent, and counts no citation', () => {
    const turn = turnOf('find_library')
    expect(turn.level).toBe('find')
    expect(turn.modelId).toBeNull()
    expect(turn.sent).toEqual({ provider: null, sections: 0, documents: 0 })
    expect(turn.summary?.citations.total).toBe(0)
  })
})
