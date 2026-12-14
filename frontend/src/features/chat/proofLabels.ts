/**
 * The proof of a citation, as words (docs/design/chat-tab.md §6): one line
 * per link of the chain — the passage, its relation to the sentence, the
 * extraction under it — each with its status, then why the citation is to
 * check, reason by reason. Every reason has a short label and an entry in
 * the key of the margin: nothing is shown that the key does not explain.
 *
 * Pure: a line is an i18n key and its parameters, never a sentence.
 */
import type { CertaintyReason, ChatCitation } from './citationTypes'

/** `good`: a human or the document vouches for it. `doubt`: a reason to check. */
export type ProofTone = 'good' | 'plain' | 'doubt'

export interface ProofLine {
  /** What the line reports, for a test or a style to hold on to. */
  status: string
  /** The i18n key of the sentence, and what it is filled with. */
  key: string
  params: Record<string, string | number>
  tone: ProofTone
}

const line = (
  status: string,
  key: string,
  tone: ProofTone = 'plain',
  params: Record<string, string | number> = {},
): ProofLine => ({ status, key: `chat.proof.${key}`, params, tone })

/** Link 1 — how the passage shown was obtained from what the model pointed at. */
export function passageLine(citation: ChatCitation): ProofLine {
  const { anchoring } = citation.proof.passage
  return line(anchoring, `passage.${anchoring}`, anchoring === 'mismatch' ? 'doubt' : 'plain')
}

/**
 * Link 2 — whether the passage backs the sentence. Only ever a reason to
 * doubt: figures of the sentence the passage does not hold, or a passage
 * read that is closer to the sentence. Until the answer is complete, and for
 * a turn that stopped before, it was not checked: the server says null.
 */
export function relationLine(citation: ChatCitation): ProofLine {
  const { figures, missingFigures, relates } = citation.proof
  if (figures === null) return line('pending', 'relation.pending')
  if (figures === 'mismatch') {
    const missing = missingFigures.join(', ')
    return line('figure_mismatch', 'relation.figure_mismatch', 'doubt', { figures: missing })
  }
  if (relates?.status === 'weak') {
    return line('weak', 'relation.weak', 'doubt', { label: relates.closer?.label ?? '' })
  }
  if (figures === 'unchecked') {
    const missing = missingFigures.join(', ')
    return line('unchecked', 'relation.unchecked', 'plain', { figures: missing })
  }
  if (figures === 'match') return line('match', 'relation.match')
  if (relates?.status === 'related') return line('related', 'relation.related')
  return line('unmeasured', 'relation.unmeasured')
}

const SCORE_OF: Record<string, 'ocr' | 'parse' | 'layout'> = {
  ocr_low: 'ocr',
  parse_low: 'parse',
  layout_low: 'layout',
}

/** Link 3 — how far the text under the passage can be trusted as a reading of the page. */
export function extractionLine(citation: ChatCitation): ProofLine {
  const { status, reasons, scores, block } = citation.proof.extraction
  if (status === 'checked') return line(status, 'extraction.checked', 'good')
  if (status === 'corrected') return line(status, 'extraction.corrected', 'good')
  if (status === 'fragile') {
    const reason = reasons.find((item) => item in SCORE_OF || item === 'block_low')
    const score = reason === 'block_low' ? block : scores[SCORE_OF[reason ?? ''] ?? 'ocr']
    if (reason && typeof score === 'number') {
      return line(status, `extraction.${reason}`, 'doubt', { score: score.toFixed(2) })
    }
    return line(status, 'extraction.fragile', 'doubt')
  }
  if (reasons.includes('not_in_text_layer')) return line(status, 'extraction.not_in_text_layer')
  if (reasons.includes('table_not_measured')) return line(status, 'extraction.table_not_measured')
  return line(status, `extraction.${status}`)
}

/**
 * What became of the document since the citation was made, when the server
 * said and it is not "nothing": edited, analysed again, deleted, or what a
 * re-check found. Null when there is nothing to say.
 */
export function anchorLine(citation: ChatCitation): ProofLine | null {
  const anchor = citation.anchorState
  if (!anchor) return null
  if (anchor.recheck) {
    const { result } = anchor.recheck
    return line(result, `anchor.${result}`, result === 'changed' ? 'doubt' : 'plain')
  }
  if (anchor.state === 'current') return null
  return line(anchor.state, `anchor.${anchor.state}`, anchor.state === 'gone' ? 'doubt' : 'plain')
}

/** Every reason a citation can be to check for, in the order of the links. */
export const REASONS: readonly CertaintyReason[] = [
  'words_not_in_document',
  'figure_mismatch',
  'weak_relation',
  'fragile_extraction',
  'changed_since',
]

/** The short label of a reason, as a clipping carries it. */
export const reasonLabel = (reason: string): string => `chat.reason.${reason}.label`
/** What a reason means, as the key of the margin says it. */
export const reasonMeaning = (reason: string): string => `chat.reason.${reason}.meaning`

/** The reasons the citations shown carry, each once, in the order of the links. */
export function reasonsShown(citations: readonly ChatCitation[]): CertaintyReason[] {
  const shown = new Set(citations.flatMap((citation) => citation.certainty.reasons))
  return REASONS.filter((reason) => shown.has(reason))
}

/** The image of a citation can no longer be asked for: its document is gone. */
export function isGone(citation: ChatCitation): boolean {
  return citation.anchorState?.state === 'gone'
}
