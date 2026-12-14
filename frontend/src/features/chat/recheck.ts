/**
 * Looking for the passages of a finished turn again (#493), in its documents
 * as they are now: one turn at a time, the server keeping what it finds.
 * Part of Chat's one store (`store.ts`), which hands it what it needs.
 */
import { ref, type Ref } from 'vue'
import { recheckTurn, toRefusal, type ChatRefusal } from './api'
import { applyRecheck } from './anchorModel'
import type { ChatTurn, OpenConversation } from './types'

interface RecheckParts {
  active: Ref<OpenConversation | null>
  refusal: Ref<ChatRefusal | null>
  replaceTurn: (turnId: string, change: (turn: ChatTurn) => ChatTurn | null) => void
  /** Changes with the conversation on screen: an answer for another is dropped. */
  epoch: () => number
}

export function createRecheck({ active, refusal, replaceTurn, epoch }: RecheckParts) {
  /** The turn whose passages are being looked for again, if any. */
  const rechecking = ref<string | null>(null)

  async function recheck(turnId: string): Promise<void> {
    const turn = active.value?.turns.find((candidate) => candidate.id === turnId)
    if (!turn || turn.status === 'running' || rechecking.value) return
    const mine = epoch()
    refusal.value = null
    rechecking.value = turnId
    try {
      const found = await recheckTurn(turnId)
      if (mine === epoch()) replaceTurn(turnId, (current) => applyRecheck(current, found))
    } catch (e) {
      if (mine === epoch()) refusal.value = toRefusal(e)
    } finally {
      if (mine === epoch()) rechecking.value = null
    }
  }

  return { rechecking, recheck }
}
