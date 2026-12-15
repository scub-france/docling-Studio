import type { ChatTurn } from './types'

/**
 * What a running turn is doing, told from the events it has sent so far:
 * choosing its documents, ranking their sections, reading, writing the
 * answer, then checking its citations.
 */
export type TurnPhase = 'selecting' | 'ranking' | 'reading' | 'answering' | 'proving'

export function phaseOf(turn: ChatTurn): TurnPhase {
  if (turn.confidence === null) return 'selecting'
  if (turn.sources) return 'proving'
  if (turn.answer) return 'answering'
  if (turn.reads.length) return 'reading'
  return 'ranking'
}
