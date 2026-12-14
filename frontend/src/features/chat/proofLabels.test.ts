import { describe, expect, it } from 'vitest'
import { appLocale } from '@/shared/appConfig'
import { useI18n } from '@/shared/i18n'
import type { ChatCitation } from './citationTypes'
import { turnOf } from './fixtures/streams'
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

const [SOLID, FIGURES, WORDS] = turnOf('mismatch_and_figures').citations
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
  it('knows nothing until the proof arrives', () => {
    const before = turnOf('mismatch_and_figures', 13).citations[1]
    expect(relationLine(before).status).toBe('pending')
  })

  it('names the figures of the sentence the passage does not hold', () => {
    const line = relationLine(FIGURES)
    expect(line).toMatchObject({
      status: 'figure_mismatch',
      tone: 'doubt',
      params: { figures: '15' },
    })
    expect(said(line)).toContain('15')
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
      relationLine(withProof({ figures: 'none', relates: { status: 'related' } })).status,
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
    expect(extractionLine(extraction({ status: 'unmeasured' })).key).toBe(
      'chat.proof.extraction.unmeasured',
    )
    expect(
      extractionLine(extraction({ status: 'sound', reasons: ['table_not_measured'] })).key,
    ).toBe('chat.proof.extraction.table_not_measured')
    expect(
      extractionLine(extraction({ status: 'sound', reasons: ['not_in_text_layer'] })).key,
    ).toBe('chat.proof.extraction.not_in_text_layer')
    expect(extractionLine(SOLID)).toMatchObject({ status: 'sound', tone: 'plain' })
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
    expect(reasonsShown([WORDS, FIGURES, WORDS])).toEqual([
      'words_not_in_document',
      'figure_mismatch',
    ])
  })
})
