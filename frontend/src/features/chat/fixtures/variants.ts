/**
 * Turns for the tests of the screen that no golden file holds as such. Each
 * is the turn of a golden file with one change, named by its function: the
 * shape stays the server's, only a value moves. What the server sends is
 * never asserted on these: `turnReducer.test.ts` holds that to the files.
 */
import type { ChatTurn } from '../types'
import { turnOf } from './streams'

/**
 * The answer over two documents, the second of its two citations to check:
 * its sentence states a figure the passage does not hold. The one turn with
 * a solid citation and an uncertain one side by side.
 */
export function mixedTurn(): ChatTurn {
  const turn = turnOf('answer_two_documents')
  const [solid, doubted] = turn.citations
  return {
    ...turn,
    citations: [
      solid,
      {
        ...doubted,
        proof: { ...doubted.proof, figures: 'mismatch', missingFigures: ['30'] },
        certainty: { level: 'uncertain', reasons: ['figure_mismatch'] },
      },
    ],
    summary: turn.summary && {
      ...turn.summary,
      citations: { total: 2, solid: 1, uncertain: 1 },
    },
  }
}
