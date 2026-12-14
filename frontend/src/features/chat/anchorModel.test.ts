import { describe, expect, it } from 'vitest'
import { applyRecheck, canRecheck, studioTarget } from './anchorModel'
import type { AnchorState, ChatCitation } from './citationTypes'
import { staleOf } from './fixtures/stale'
import { turnOf } from './fixtures/streams'

const [CITATION] = turnOf('answer_two_documents').citations
const anchored = (anchorState: AnchorState): ChatCitation => ({ ...CITATION, anchorState })
const RECHECK = {
  analysisId: 'analysis-contract',
  ref: null,
  page: null,
  checkedAt: '2026-12-14T10:00:00Z',
}

describe('applyRecheck', () => {
  it.each(['changed', 'moved'] as const)(
    'gives the turn the server then stores, for a passage %s',
    (scenario) => {
      const { stale, recheck, rechecked } = staleOf(scenario)
      expect(applyRecheck(stale, recheck)).toEqual(rechecked)
    },
  )

  it('turns a citation whose passage changed uncertain, and still shows its original quote', () => {
    const { stale, recheck } = staleOf('changed')
    const [before] = stale.citations
    const [after] = applyRecheck(stale, recheck).citations
    expect(before.anchorState).toEqual({ state: 'edited', recheck: null })
    expect(before.certainty.level).toBe('solid')
    expect(after.anchorState.recheck?.result).toBe('changed')
    expect(after.certainty).toEqual({ level: 'uncertain', reasons: ['changed_since'] })
    expect(after.quote).toBe('Replace the water filter every six months.')
    expect({ ...after, anchorState: before.anchorState, certainty: before.certainty }).toEqual(
      before,
    )
  })

  it('counts the citation again in the summary, as the server does', () => {
    const { stale, recheck } = staleOf('changed')
    expect(stale.summary?.citations).toEqual({ total: 1, solid: 1, uncertain: 0 })
    expect(applyRecheck(stale, recheck).summary?.citations).toEqual({
      total: 1,
      solid: 0,
      uncertain: 1,
    })
  })

  it('leaves alone a citation the answer does not speak of, and the turn it was given', () => {
    const { stale, recheck } = staleOf('changed')
    const before = JSON.stringify(stale)
    const none = applyRecheck(stale, { citations: [], summary: null })
    expect(none.citations).toEqual(stale.citations)
    expect(none.summary).toEqual(stale.summary)
    applyRecheck(stale, recheck)
    expect(JSON.stringify(stale)).toBe(before)
  })
})

describe('canRecheck', () => {
  it('offers to look again when the document moved and nobody looked since', () => {
    expect(canRecheck(anchored({ state: 'edited', recheck: null }))).toBe(true)
    expect(canRecheck(anchored({ state: 'superseded', recheck: null }))).toBe(true)
  })

  it('offers nothing for a document as it was read, nor for one that is gone', () => {
    expect(canRecheck(CITATION)).toBe(false)
    expect(canRecheck(anchored({ state: 'gone', recheck: null }))).toBe(false)
  })

  it('offers nothing once the passage was looked for in the document as it is', () => {
    for (const result of ['unchanged', 'moved', 'changed'] as const) {
      const recheck = { ...RECHECK, result }
      expect(canRecheck(anchored({ state: 'edited', recheck }))).toBe(false)
    }
    expect(canRecheck(staleOf('changed').rechecked.citations[0])).toBe(false)
    expect(canRecheck(staleOf('changed').stale.citations[0])).toBe(true)
  })
})

describe('studioTarget', () => {
  it('is where the turn read the passage', () => {
    expect(studioTarget(CITATION)).toEqual({
      analysisId: 'analysis-contract',
      ref: '#/texts/4',
      page: 1,
    })
    const [unchanged] = staleOf('changed').rechecked.citations
    expect(studioTarget(unchanged)).toEqual({
      analysisId: 'analysis-manual',
      ref: '#/texts/5',
      page: 1,
    })
  })

  it('follows a passage a re-check found elsewhere', () => {
    const [moved] = staleOf('moved').rechecked.citations
    expect(moved.ref).toBe('#/texts/5')
    expect(studioTarget(moved)).toEqual({
      analysisId: 'analysis-manual',
      ref: '#/texts/7',
      page: 2,
    })
  })
})
