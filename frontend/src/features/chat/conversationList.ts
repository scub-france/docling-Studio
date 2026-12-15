/**
 * The list of conversations, as the rail shows it: a page at a time, last
 * changed first, with the size of the library they can be asked over. It is
 * the part of Chat's state that does not depend on which conversation is on
 * screen; `store.ts` builds it into the feature's one store.
 */
import { computed, ref, type Ref } from 'vue'
import {
  deleteConversation,
  fetchPerimeters,
  listConversations,
  toRefusal,
  updateConversation,
  type ChatRefusal,
} from './api'
import type {
  Conversation,
  ConversationCursor,
  ConversationPage,
  ConversationSummary,
} from './types'

/** Whether `item` is listed after `last`: changed earlier, or at the same time with a smaller id. */
function listedAfter(item: ConversationSummary, last: ConversationSummary): boolean {
  const [time, lastTime] = [Date.parse(item.updatedAt), Date.parse(last.updatedAt)]
  return time < lastTime || (time === lastTime && item.id < last.id)
}

/** How often the size of a library whose documents are being prepared is asked again. */
export const PREPARING_POLL_MS = 3000

function cursorOf(page: ConversationPage): ConversationCursor | null {
  return page.nextBefore ? { before: page.nextBefore, beforeId: page.nextBeforeId ?? null } : null
}

export function createConversationList(refusal: Ref<ChatRefusal | null>) {
  const conversations = ref<ConversationSummary[]>([])
  /** Where the page after those listed starts; null when they are all listed. */
  const next = ref<ConversationCursor | null>(null)
  const nextBefore = computed(() => next.value?.before ?? null)
  /** The readable documents of the library; null until the server said. */
  const librarySize = ref<number | null>(null)
  /** Documents whose card is still being built: readable once it is. */
  const libraryPreparing = ref(0)
  let preparingTimer: ReturnType<typeof setTimeout> | null = null

  /** The conversations, last changed first; with `more`, the page after those listed. */
  async function loadConversations(more = false): Promise<void> {
    if (more && !next.value) return
    try {
      const page = await listConversations(more ? (next.value ?? undefined) : undefined)
      const listed = new Set(page.items.map((item) => item.id))
      conversations.value = more
        ? [...conversations.value.filter((item) => !listed.has(item.id)), ...page.items]
        : page.items
      next.value = cursorOf(page)
    } catch (e) {
      // The list on screen stays; the conversation that is open is not hidden by it.
      refusal.value = toRefusal(e)
    }
  }

  /**
   * The first page read again, the pages loaded after it kept: what changed
   * comes first, and nothing scrolled to is taken away.
   */
  async function refreshConversations(): Promise<void> {
    try {
      const page = await listConversations()
      const fresh = new Set(page.items.map((item) => item.id))
      const last = page.items[page.items.length - 1]
      const older =
        page.nextBefore && last
          ? conversations.value.filter((item) => !fresh.has(item.id) && listedAfter(item, last))
          : []
      conversations.value = [...page.items, ...older]
      if (!older.length) next.value = cursorOf(page)
    } catch (e) {
      refusal.value = toRefusal(e)
    }
  }

  /**
   * How large the library is, to say it before any question is asked. While
   * documents are being prepared, it is asked again until none is left.
   */
  async function loadLibrary(): Promise<void> {
    stopLibrary()
    try {
      const { library } = await fetchPerimeters('')
      librarySize.value = library.size
      libraryPreparing.value = library.preparing
      if (library.preparing > 0) preparingTimer = setTimeout(loadLibrary, PREPARING_POLL_MS)
    } catch {
      // The size stays unsaid: the perimeter is still named.
    }
  }

  /** Stop asking how the preparing documents are getting on. */
  function stopLibrary(): void {
    if (preparingTimer !== null) clearTimeout(preparingTimer)
    preparingTimer = null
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
    libraryPreparing,
    loadConversations,
    refreshConversations,
    loadLibrary,
    stopLibrary,
    renameListed,
    forgetListed,
  }
}
