/**
 * A citation against its document as it is now (docs/design/chat-tab.md
 * §6.5). The server says where each citation of a stored turn stands, and,
 * on demand, looks for its passage again. Here: when that is worth asking,
 * what the answer changes in a turn, and where a passage that moved is now.
 *
 * Pure.
 */
import type { ChatCitation } from './citationTypes'
import type { ChatTurn, TurnRecheck } from './types'

/**
 * Whether looking for the passage again would say something new: its
 * document was edited or analysed again since, and nobody looked since.
 * Nothing can be looked for in a document that is gone.
 */
export function canRecheck(citation: ChatCitation): boolean {
  const { state, recheck } = citation.anchorState
  return (state === 'edited' || state === 'superseded') && recheck === null
}

/**
 * A turn once its passages were looked for again: each citation takes the
 * anchor and the certainty the server found, and the summary its counts.
 * What the turn showed (the quote, its place, the links of its proof) stays.
 */
export function applyRecheck(turn: ChatTurn, recheck: TurnRecheck): ChatTurn {
  const found = new Map(recheck.citations.map((citation) => [citation.n, citation]))
  return {
    ...turn,
    citations: turn.citations.map((citation) => {
      const again = found.get(citation.n)
      if (!again) return citation
      return { ...citation, anchorState: again.anchorState, certainty: again.certainty }
    }),
    summary: recheck.summary ?? turn.summary,
  }
}

/** Where a citation is read in Studio: where its passage is now when a re-check found it moved. */
export function studioTarget(citation: ChatCitation): {
  analysisId: string
  ref: string
  page: number | null
} {
  const { recheck } = citation.anchorState
  if (recheck?.result === 'moved' && recheck.ref !== null) {
    return { analysisId: recheck.analysisId, ref: recheck.ref, page: recheck.page }
  }
  return { analysisId: citation.analysisId, ref: citation.ref, page: citation.page }
}
