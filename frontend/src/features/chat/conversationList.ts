/**
 * The list of conversations, as the rail shows it: a page at a time, last
 * changed first, with the size of the library they can be asked over. It is
 * the part of Chat's state that does not depend on which conversation is on
 * screen; `store.ts` builds it into the feature's one store.
 */
import { ref, type Ref } from 'vue'
import {
  deleteConversation,
  fetchPerimeters,
  listConversations,
  toRefusal,
  updateConversation,
  type ChatRefusal,
} from './api'
import type { Conversation, ConversationSummary } from './types'

export function createConversationList(refusal: Ref<ChatRefusal | null>) {
  const conversations = ref<ConversationSummary[]>([])
  const nextBefore = ref<string | null>(null)
  /** The readable documents of the library; null until the server said. */
  const librarySize = ref<number | null>(null)

  /** The conversations, last changed first; with `more`, the page after those listed. */
  async function loadConversations(more = false): Promise<void> {
    if (more && !nextBefore.value) return
    try {
      const page = await listConversations(more ? (nextBefore.value ?? undefined) : undefined)
      conversations.value = more ? [...conversations.value, ...page.items] : page.items
      nextBefore.value = page.nextBefore
    } catch (e) {
      // The list on screen stays; the conversation that is open is not hidden by it.
      refusal.value = toRefusal(e)
    }
  }

  /** How large the library is, to say it before any question is asked. */
  async function loadLibrary(): Promise<void> {
    try {
      librarySize.value = (await fetchPerimeters('')).library.size
    } catch {
      // The size stays unsaid: the perimeter is still named.
    }
  }

  /** Rename a conversation on the server and in the list; null when refused. */
  async function renameListed(id: string, title: string): Promise<Conversation | null> {
    try {
      const renamed = await updateConversation(id, { title })
      const listed = conversations.value.find((item) => item.id === id)
      if (listed) listed.title = renamed.title
      return renamed
    } catch (e) {
      refusal.value = toRefusal(e)
      return null
    }
  }

  /** Delete a conversation on the server and from the list; false when refused. */
  async function forgetListed(id: string): Promise<boolean> {
    try {
      await deleteConversation(id)
      conversations.value = conversations.value.filter((item) => item.id !== id)
      return true
    } catch (e) {
      refusal.value = toRefusal(e)
      return false
    }
  }

  return {
    conversations,
    nextBefore,
    librarySize,
    loadConversations,
    loadLibrary,
    renameListed,
    forgetListed,
  }
}
