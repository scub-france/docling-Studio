import { describe, expect, it } from 'vitest'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import vocabulary from '../../../../document-parser/tests/fixtures/chat_vocabulary.json'
import type { ChatCitation } from './citationTypes'
import { CHAT_EVENT_NAMES } from './events'
import { STREAMS, eventsOf, turnOf } from './fixtures/streams'
import {
  REASONS,
  anchorLine,
  extractionLine,
  passageLine,
  reasonLabel,
  reasonMeaning,
  relationLine,
  type ProofLine,
} from './proofLabels'

/**
 * Every word the server can say of a turn, as the backend lists them from
 * its own types (`document-parser/tests/test_chat_vocabulary.py`). A word
 * added there and unknown here fails in this file.
 */
const LOCALES = ['fr', 'en'] as const
const [CITATION] = turnOf('answer_two_documents').citations

/** What a key reads as in a language; the key itself when the language has no word for it. */
function say(key: string, locale: (typeof LOCALES)[number], params = {}): string {
  appLocale.value = locale
  const text = useI18n().t(key, params)
  appLocale.value = 'fr'
  return text
}

function expectSaid(key: string): void {
  for (const locale of LOCALES) expect(say(key, locale), `${key} in ${locale}`).not.toBe(key)
}

function expectLine(line: ProofLine | null, word: string): void {
  expect(line, word).not.toBeNull()
  for (const locale of LOCALES) {
    expect(say(line!.key, locale, line!.params), `${word} in ${locale}`).not.toBe(line!.key)
  }
}

const withProof = (over: Partial<ChatCitation['proof']>): ChatCitation => ({
  ...CITATION,
  proof: { ...CITATION.proof, ...over },
})

describe('the proof of a citation', () => {
  it.each(vocabulary.anchorings)('says how a passage %s was obtained', (anchoring) => {
    const line = passageLine(withProof({ passage: { anchoring, onPage: true } } as never))
    expect(line.status).toBe(anchoring)
    expectLine(line, anchoring)
  })

  it.each(vocabulary.figuresChecks)('says what figures %s mean for the relation', (figures) => {
    expectLine(relationLine(withProof({ figures, missingFigures: ['30'] } as never)), figures)
  })

  it.each(vocabulary.relatesStatuses)('says a relation %s', (status) => {
    const closer = { ref: '#/texts/3', label: 'D2' }
    const line = relationLine(withProof({ figures: 'none', relates: { status, closer } } as never))
    expectLine(line, status)
    // Unmeasured is the line of a relation nobody looked at: the others name themselves.
    expect(line.status).toBe(status)
  })

  it.each(vocabulary.extractionStatuses)('says an extraction %s', (status) => {
    const extraction = { ...CITATION.proof.extraction, status, reasons: [] }
    const line = extractionLine(withProof({ extraction } as never))
    expect(line.status).toBe(status)
    expectLine(line, status)
  })

  it.each(vocabulary.extractionReasons)('has words for the observation %s', (reason) => {
    expectSaid(`chat.proof.extraction.${reason}`)
    // Each is said by a line of its own when it is what there is to say.
    const fragile = reason.endsWith('_low')
    const extraction = {
      status: fragile ? 'fragile' : 'sound',
      reasons: [reason],
      ocr: true,
      scores: { ocr: 0.5, parse: 0.5, layout: 0.5 },
      block: 0.5,
    }
    expect(extractionLine(withProof({ extraction } as never)).key).toBe(
      `chat.proof.extraction.${reason}`,
    )
  })

  it('knows every reason a citation is to check for, in the order of the links', () => {
    expect([...REASONS]).toEqual(vocabulary.certaintyReasons)
    for (const reason of vocabulary.certaintyReasons) {
      expectSaid(reasonLabel(reason))
      expectSaid(reasonMeaning(reason))
    }
  })

  it.each(vocabulary.certaintyLevels)('names a citation %s', (level) => {
    expectSaid(`chat.clip.${level}`)
  })

  it('says every state of an anchor but the one there is nothing to say of', () => {
    const anchored = (anchorState: unknown) => ({ ...CITATION, anchorState }) as ChatCitation
    expect(vocabulary.anchorStates[0]).toBe('current')
    expect(anchorLine(anchored({ state: 'current', recheck: null }))).toBeNull()
    for (const state of vocabulary.anchorStates.slice(1)) {
      const line = anchorLine(anchored({ state, recheck: null }))
      expect(line?.status).toBe(state)
      expectLine(line, state)
    }
  })

  it.each(vocabulary.recheckResults)('says a re-check that found the passage %s', (result) => {
    const recheck = { result, ref: null, page: null, checkedAt: '2026-12-14T10:00:00Z' }
    const line = anchorLine({ ...CITATION, anchorState: { state: 'edited', recheck } } as never)
    expect(line?.status).toBe(result)
    expectLine(line, result)
  })
})

describe('how a turn ends, and what refuses a question', () => {
  it.each(vocabulary.failureCodes)('says the failure %s', (code) => {
    expectSaid(`chat.failure.${code}`)
  })

  it.each(vocabulary.skippedReasons)('says why a document was not read: %s', (reason) => {
    expectSaid(`chat.skipped.${reason}`)
  })

  it.each(vocabulary.refusalCodes.filter((code) => code !== 'perimeter_empty'))(
    'says the refusal %s',
    (code) => expectSaid(`chat.refusal.${code}`),
  )

  it.each(vocabulary.emptyReasons)('says why a perimeter has nothing to read: %s', (reason) => {
    expectSaid(`chat.refusal.perimeter_empty.${reason}`)
  })
})

describe('the words the screen holds on to without saying them', () => {
  // A list the server lengthens fails here, where the screen decides what to do with the new word.
  it('are the ones this client was written for', () => {
    expect(vocabulary.turnStatuses).toEqual([
      'running',
      'completed',
      'failed',
      'cancelled',
      'interrupted',
    ])
    expect(vocabulary.turnLevels).toEqual(['find', 'answer'])
    expect(vocabulary.perimeterKinds).toEqual(['library', 'tag', 'document'])
    expect(vocabulary.selectionConfidences).toEqual(['ok', 'low'])
    expect(vocabulary.keptReasons).toEqual(['ranked', 'previous', 'perimeter'])
    expect(vocabulary.relatesMethods).toEqual(['cross-encoder', 'off', 'unmeasured'])
  })

  it('names every event the golden streams send', () => {
    const sent = new Set(
      Object.keys(STREAMS).flatMap((name) => eventsOf(name).map((record) => record.event?.event)),
    )
    expect(sent.has(undefined)).toBe(false)
    for (const name of sent) expect(Object.keys(CHAT_EVENT_NAMES)).toContain(name)
  })
})
