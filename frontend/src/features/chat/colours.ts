/**
 * The colour of a document in a conversation. A document keeps its label
 * ("D1", "D2"…) for the whole conversation, and its colour with it: the same
 * on its staff, under the sentences that cite it and on their marks. A turn
 * reads six documents at most, so six hues tell them apart; the label is
 * always written beside the colour, which is never the only sign.
 */
import { penOf, type AskPen } from '@/features/ask'

/** The four highlighters of Ask, then two more for a fifth and a sixth document. */
const EXTRA_PENS: readonly AskPen[] = [
  { color: '#cbbcff', ink: '#43308f' },
  { color: '#ffc591', ink: '#7a3b06' },
]

export const DOCUMENT_HUES = 4 + EXTRA_PENS.length

/** The number in a label: 3 for "D3"; 1 for a label that holds none. */
export function numberOf(label: string): number {
  const n = Number(/\d+/.exec(label)?.[0])
  return Number.isInteger(n) && n >= 1 ? n : 1
}

/** The pen of the document labelled `label`: six pens, taken in turn. */
export function penOfDocument(label: string): AskPen {
  const index = (numberOf(label) - 1) % DOCUMENT_HUES
  return index < 4 ? penOf(index + 1) : EXTRA_PENS[index - 4]
}

/** The pen as CSS variables, for whatever draws with it. */
export function documentPenStyle(label: string): Record<string, string> {
  const pen = penOfDocument(label)
  return { '--pen': pen.color, '--pen-ink': pen.ink }
}
