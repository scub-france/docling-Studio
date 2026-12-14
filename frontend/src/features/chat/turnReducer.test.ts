import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { createSseParser } from '@/shared/api/sse'
import { BACKEND_STREAMS, HANDMADE_STREAMS, eventsOf, turnOf } from './fixtures/streams'
import { applyChatEvent, blankTurn, emptyAnswer, placeOf, turnFromWire } from './turnReducer'
import { readChatEvent } from './turnStream'
import type { ChatEventRecord } from './events'
import type { ChatTurn } from './types'

const viewOf = (url: URL): unknown => JSON.parse(readFileSync(url, 'utf-8'))
const backendView = (name: string): unknown =>
  viewOf(
    new URL(
      `../../../../document-parser/tests/fixtures/chat_sse/${name}.view.json`,
      import.meta.url,
    ),
  )
const handmadeView = (name: string): unknown =>
  viewOf(new URL(`./fixtures/${name}.view.json`, import.meta.url))

const reduce = (events: ChatEventRecord[], from = blankTurn()): ChatTurn =>
  events.reduce(applyChatEvent, from)

const ALL = [...Object.keys(BACKEND_STREAMS), ...Object.keys(HANDMADE_STREAMS)]

describe('the golden streams of the backend', () => {
  it('are all read: the three scenarios the backend asserts', () => {
    expect(Object.keys(BACKEND_STREAMS).sort()).toEqual([
      'cancelled',
      'find_nothing_readable',
      'one_document',
    ])
  })

  it.each(Object.keys(BACKEND_STREAMS))('%s reduces to the turn the server stores', (name) => {
    // The backend stops at the sections read: its files do not hold the
    // fields a model fills, which a turn keeps empty.
    expect(turnOf(name)).toEqual({ ...emptyAnswer(), ...(backendView(name) as object) })
  })
})

describe('the streams written by hand from the protocol', () => {
  it.each(Object.keys(HANDMADE_STREAMS))('%s reduces to its recorded turn', (name) => {
    expect(turnOf(name)).toEqual(handmadeView(name))
  })
})

describe('applyChatEvent, cut and resumed', () => {
  it.each(ALL)('%s gives the same turn when cut at any frame and resumed', (name) => {
    const events = eventsOf(name)
    const whole = reduce(events)
    for (let cut = 0; cut <= events.length; cut += 1) {
      // What a reload returns at that point, then the stream from there on.
      const stored = turnFromWire(JSON.parse(JSON.stringify(reduce(events.slice(0, cut)))))
      expect(reduce(events.slice(cut), stored), `cut after event ${cut}`).toEqual(whole)
    }
  })

  it.each(ALL)('%s gives the same turn when a reconnection replays events', (name) => {
    const events = eventsOf(name)
    const whole = reduce(events)
    for (let cut = 1; cut <= events.length; cut += 1) {
      const replayed = [...events.slice(0, cut), ...events.slice(Math.max(0, cut - 3))]
      expect(reduce(replayed), `replayed from before event ${cut}`).toEqual(whole)
    }
  })

  it.each(ALL)('%s is read the same whatever the size of the chunks', (name) => {
    const text = HANDMADE_STREAMS[name] ?? BACKEND_STREAMS[name]
    for (const size of [1, 7, 64, 1000]) {
      const parser = createSseParser()
      const events: ChatEventRecord[] = []
      for (let at = 0; at < text.length; at += size) {
        for (const frame of parser.push(text.slice(at, at + size))) {
          const record = readChatEvent(frame)
          if (record) events.push(record)
        }
      }
      expect(reduce(events)).toEqual(turnOf(name))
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
    const midway = reduce(events.slice(0, 9))
    expect(midway.answer).toBe('The compressor is covered for five years ⟦1⟧')
    expect(midway.citations.map((citation) => citation.n)).toEqual([1])
    expect(midway.status).toBe('running')
    expect(midway.standalone).toBe(
      'How long is the heat pump compressor covered, and what voids the warranty?',
    )
    expect(midway.modelId).toBe('qwen3:4b')
  })

  it('lets the proof turn a citation uncertain and name the figures it misses', () => {
    const events = eventsOf('mismatch_and_figures')
    const proofAt = events.findIndex((record) => record.event?.event === 'proof.updated')
    const before = reduce(events.slice(0, proofAt))
    const after = reduce(events.slice(0, proofAt + 1))
    expect(before.citations.map((citation) => citation.certainty.level)).toEqual([
      'solid',
      'solid',
      'uncertain',
    ])
    expect(before.citations[1].proof.figures).toBeUndefined()
    expect(after.citations.map((citation) => citation.certainty.level)).toEqual([
      'solid',
      'uncertain',
      'uncertain',
    ])
    expect(after.citations[1].proof).toMatchObject({
      figures: 'mismatch',
      missingFigures: ['15'],
      passage: { anchoring: 'selected' },
    })
    expect(after.claims.filter((claim) => claim.cites.length === 0)).toHaveLength(1)
    expect(after.relatesMethod).toBe('off')
  })

  it('keeps what was written when the turn fails or is stopped', () => {
    const failed = turnOf('failed_model')
    expect(failed.status).toBe('failed')
    expect(failed.failure).toEqual({
      code: 'model_unavailable',
      message: 'The model qwen3:4b stopped answering.',
      retryable: true,
    })
    expect(failed.answer).toBe('The compressor is covered for five years ⟦1⟧. Other parts')
    expect(failed.citations).toHaveLength(1)

    const stopped = turnOf('cancelled_answer')
    expect(stopped.status).toBe('cancelled')
    expect(stopped.answer).toBe('The compressor is covered for five years ⟦1⟧. Other parts are')
    expect(stopped.finishedAt).toBe('2026-12-14T09:00:02Z')
  })

  it('ends a turn that found nothing without an answer, with what was read', () => {
    const turn = turnOf('not_found_two_rounds')
    expect(turn.found).toBe(false)
    expect(turn.answer).toBe('')
    expect(turn.reads.map((read) => read.round)).toEqual([1, 1, 2])
    expect(turn.sources?.byDocument.map((document) => document.sectionsRead)).toEqual([2, 1])
    expect(turn.confidence).toBe('low')
  })

  it('takes the final answer and what was sent away from the last event', () => {
    const turn = turnOf('mismatch_and_figures')
    expect(turn.sent).toEqual({ provider: 'Anthropic', sections: 3, documents: 1 })
    expect(turn.summary?.citations).toEqual({ total: 3, solid: 1, uncertain: 2 })
    expect(turn.remoteProvider).toBe('Anthropic')
  })
})

describe('turnFromWire', () => {
  it('fills the answer fields a backend leaves out, each turn with its own lists', () => {
    const wire = backendView('one_document') as Parameters<typeof turnFromWire>[0]
    const first = turnFromWire(wire)
    const second = turnFromWire(wire)
    expect(first).toMatchObject({ answer: '', citations: [], claims: [], standalone: null })
    expect(first.citations).not.toBe(second.citations)
  })
})
