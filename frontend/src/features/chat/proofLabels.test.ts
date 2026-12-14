import { describe, expect, it } from 'vitest'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import type { ChatCitation } from './citationTypes'
import { eventsOf, turnOf } from './fixtures/streams'
import {
  REASONS,
  anchorLine,
  extractionLine,
  isGone,
  passageLine,
  reasonLabel,
  reasonMeaning,
  reasonsShown,
  relationLine,
  type ProofLine,
} from './proofLabels'

// A citation nothing doubts; then one whose words the document does not
// hold, and one whose sentence states a figure its passage does not hold.
const [SOLID] = turnOf('answer_two_documents').citations
const [WORDS, FIGURES] = turnOf('mismatch_and_figures').citations
const withProof = (over: Partial<ChatCitation['proof']>): ChatCitation => ({
  ...SOLID,
  proof: { ...SOLID.proof, ...over },
})
const extraction = (over: Partial<ChatCitation['proof']['extraction']>): ChatCitation =>
  withProof({ extraction: { ...SOLID.proof.extraction, ...over } })
const said = (line: ProofLine, locale: 'fr' | 'en' = 'en'): string => {
  appLocale.value = locale
  const text = useI18n().t(line.key, line.params)
  appLocale.value = 'fr'
  return text
}

describe('passageLine', () => {
  it.each(['exact', 'relocated', 'selected', 'mismatch'] as const)(
    'says how a passage %s was obtained',
    (anchoring) => {
      const line = passageLine(withProof({ passage: { anchoring, onPage: true } }))
      expect(line.status).toBe(anchoring)
      expect(line.tone).toBe(anchoring === 'mismatch' ? 'doubt' : 'plain')
      expect(said(line)).not.toBe(line.key)
      expect(said(line, 'fr')).not.toBe(line.key)
    },
  )
})

describe('relationLine', () => {
  it('knows nothing until the proof arrives, nor for a turn that stopped before', () => {
    const events = eventsOf('mismatch_and_figures')
    const proofAt = events.findIndex((record) => record.event?.event === 'proof.updated')
    const before = turnOf('mismatch_and_figures', proofAt).citations[1]
    expect(before.proof.figures).toBeNull()
    expect(relationLine(before).status).toBe('pending')
    expect(relationLine(turnOf('cancelled_answer').citations[0]).status).toBe('pending')
    expect(relationLine(turnOf('failed_model').citations[0]).status).toBe('pending')
  })

  it('names the figures of the sentence the passage does not hold', () => {
    const line = relationLine(FIGURES)
    expect(line).toMatchObject({
      status: 'figure_mismatch',
      tone: 'doubt',
      params: { figures: '30' },
    })
    expect(said(line)).toContain('30')
  })

  it('says of a figure that may still be right that it is not there as written, without doubting', () => {
    const line = relationLine(withProof({ figures: 'unchecked', missingFigures: ['1,200'] }))
    expect(line).toMatchObject({ status: 'unchecked', tone: 'plain' })
    expect(said(line)).toContain('1,200')
    expect(said(line, 'fr')).toContain('1,200')
  })

  it('says a closer passage was read, and which', () => {
    const line = relationLine(
      withProof({
        figures: 'none',
        relates: { status: 'weak', closer: { ref: '#/texts/3', label: 'D1' } },
      }),
    )
    expect(line).toMatchObject({ status: 'weak', tone: 'doubt', params: { label: 'D1' } })
  })

  it('says the figures match, or the passage relates, without ever certifying more', () => {
    expect(relationLine(withProof({ figures: 'match' })).status).toBe('match')
    expect(
      relationLine(withProof({ figures: 'none', relates: { status: 'related', closer: null } }))
        .status,
    ).toBe('related')
    expect(relationLine(SOLID).status).toBe('unmeasured')
    expect(said(relationLine(SOLID))).not.toMatch(/support|confirm/i)
  })
})

describe('extractionLine', () => {
  it('shows a human check or correction as good news', () => {
    expect(extractionLine(extraction({ status: 'checked' }))).toMatchObject({
      status: 'checked',
      tone: 'good',
    })
    expect(extractionLine(extraction({ status: 'corrected' }))).toMatchObject({
      status: 'corrected',
      tone: 'good',
    })
  })

  it('names the score that makes an extraction fragile', () => {
    const ocr = extractionLine(
      extraction({ status: 'fragile', reasons: ['ocr_low'], ocr: true, scores: { ocr: 0.64 } }),
    )
    expect(ocr).toMatchObject({ status: 'fragile', tone: 'doubt', params: { score: '0.64' } })
    expect(said(ocr)).toContain('0.64')
    const block = extractionLine(
      extraction({ status: 'fragile', reasons: ['block_low'], block: 0.5 }),
    )
    expect(block.params.score).toBe('0.50')
    expect(extractionLine(extraction({ status: 'fragile', reasons: [] })).key).toBe(
      'chat.proof.extraction.fragile',
    )
  })

  it('says what is not measured, and why when it knows', () => {
    expect(extractionLine(extraction({ status: 'unmeasured', reasons: [] })).key).toBe(
      'chat.proof.extraction.unmeasured',
    )
    expect(
      extractionLine(extraction({ status: 'sound', reasons: ['table_not_measured'] })).key,
    ).toBe('chat.proof.extraction.table_not_measured')
    expect(
      extractionLine(extraction({ status: 'sound', reasons: ['not_in_text_layer'] })).key,
    ).toBe('chat.proof.extraction.not_in_text_layer')
    expect(extractionLine(extraction({ status: 'sound', reasons: [] }))).toMatchObject({
      status: 'sound',
      tone: 'plain',
    })
    // The documents of the golden files have no text layer: their citations say so.
    expect(extractionLine(SOLID)).toMatchObject({
      status: 'unmeasured',
      key: 'chat.proof.extraction.not_in_text_layer',
    })
    expect(extractionLine(WORDS)).toMatchObject({
      status: 'fragile',
      tone: 'doubt',
      key: 'chat.proof.extraction.ocr_low',
      params: { score: '0.62' },
    })
  })
})

describe('anchorLine', () => {
  const anchored = (anchorState: ChatCitation['anchorState']): ChatCitation => ({
    ...SOLID,
    anchorState,
  })

  it('says nothing for a live citation, nor for one whose document did not move', () => {
    expect(anchorLine(SOLID)).toBeNull()
    expect(anchorLine(anchored({ state: 'current', recheck: null }))).toBeNull()
  })

  it.each(['edited', 'superseded', 'gone'] as const)('says the document was %s since', (state) => {
    const line = anchorLine(anchored({ state, recheck: null }))
    expect(line?.status).toBe(state)
    expect(said(line!)).not.toBe(line!.key)
    expect(isGone(anchored({ state, recheck: null }))).toBe(state === 'gone')
  })

  it('reports what a re-check found', () => {
    const checked = (result: 'unchanged' | 'moved' | 'changed') =>
      anchorLine(
        anchored({ state: 'edited', recheck: { result, checkedAt: '2026-12-14T10:00:00Z' } }),
      )
    expect(checked('unchanged')?.status).toBe('unchanged')
    expect(checked('moved')?.status).toBe('moved')
    expect(checked('changed')).toMatchObject({ status: 'changed', tone: 'doubt' })
  })
})

describe('the reasons a citation is to check for', () => {
  it.each(['fr', 'en'] as const)('each have a label and an entry in the key, in %s', (locale) => {
    appLocale.value = locale
    const { t } = useI18n()
    for (const reason of REASONS) {
      expect(t(reasonLabel(reason)), reason).not.toBe(reasonLabel(reason))
      expect(t(reasonMeaning(reason)), reason).not.toBe(reasonMeaning(reason))
    }
    appLocale.value = 'fr'
  })

  it('are listed once each, in the order of the links, for the citations shown', () => {
    expect(reasonsShown([SOLID])).toEqual([])
    expect(reasonsShown([FIGURES, WORDS, FIGURES])).toEqual([
      'words_not_in_document',
      'figure_mismatch',
      'fragile_extraction',
    ])
  })
})
