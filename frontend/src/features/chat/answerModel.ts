/**
 * The answer of a turn, cut into its sentences. A sentence that carries a
 * citation is drawn in the colour of the document it cites; one the server
 * found without a source is the model's own wording, and is drawn apart.
 *
 * Which sentence cites what is the server's to say (`claims`, sent with the
 * proof once the answer is complete). Until then the sentences are guessed
 * from the punctuation, only to know which words a mark stands behind:
 * nothing is called unsourced before the server says so.
 */
import { splitAnswer } from '@/shared/answerText'
import type { Claim } from './types'

export type AnswerPiece = { kind: 'text'; text: string } | { kind: 'cite'; n: number }

export interface AnswerSentence {
  /**
   * `cited`: it carries the marks of `cites`. `unsourced`: nothing backs it.
   * `plain`: what stands between two sentences, or a sentence nothing is
   * known about yet.
   */
  kind: 'cited' | 'unsourced' | 'plain'
  pieces: AnswerPiece[]
  cites: number[]
}

/** The words and marks of a stretch of answer; no quote is looked for in it. */
function piecesOf(text: string, live: boolean): AnswerPiece[] {
  return splitAnswer(text, [], live).flatMap((part) => (part.kind === 'quote' ? [] : [part]))
}

function sentence(kind: AnswerSentence['kind'], text: string, live = false): AnswerSentence[] {
  const pieces = piecesOf(text, live)
  if (!pieces.length) return []
  const cites = pieces.flatMap((piece) => (piece.kind === 'cite' ? [piece.n] : []))
  return [{ kind, pieces, cites }]
}

/**
 * A sentence ends at its punctuation or at a line end. The marks written
 * right after its full stop are its own, as the server counts them
 * (`domain/claims.py`): a model points once its sentence is said.
 */
const SENTENCE = /[\s\S]*?(?:[.!?…]+(?:[ \t]*⟦\d+⟧)*(?=\s|$)|\n|$)/g

/** The sentences of an answer the server has not cut yet. */
function guessSentences(answer: string, live: boolean): AnswerSentence[] {
  const found: AnswerSentence[] = []
  const stretches = (answer.match(SENTENCE) ?? []).filter(Boolean)
  stretches.forEach((stretch, index) => {
    const last = live && index === stretches.length - 1
    const body = stretch.trim()
    const lead = stretch.slice(0, stretch.indexOf(body))
    const tail = stretch.slice(lead.length + body.length)
    found.push(...sentence('plain', lead))
    const [cut] = sentence('plain', body, last)
    if (cut) found.push({ ...cut, kind: cut.cites.length ? 'cited' : 'plain' })
    found.push(...sentence('plain', tail))
  })
  return found
}

/**
 * The sentences of an answer, in order. `claims` are the server's cut, with
 * offsets that count characters, not UTF-16 units; without them the cut is
 * guessed. While the answer is still being written (`live`), a mark the
 * stream has not finished is held back.
 */
export function buildAnswer(
  answer: string,
  claims: readonly Claim[],
  live = false,
): AnswerSentence[] {
  if (!claims.length) return guessSentences(answer, live)
  const chars = Array.from(answer)
  const text = (from: number, to: number): string => chars.slice(from, to).join('')
  const sentences: AnswerSentence[] = []
  let cursor = 0
  for (const claim of [...claims].sort((a, b) => a.start - b.start)) {
    const start = Math.max(claim.start, cursor)
    const end = Math.min(claim.end, chars.length)
    if (end <= start) continue
    sentences.push(...sentence('plain', text(cursor, start)))
    sentences.push(...sentence(claim.cites.length ? 'cited' : 'unsourced', text(start, end)))
    cursor = end
  }
  sentences.push(...sentence('plain', text(cursor, chars.length), live))
  return sentences
}
