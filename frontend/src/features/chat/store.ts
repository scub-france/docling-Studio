import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import {
  ChatApiError,
  toRefusal,
  type ChatRefusal,
  cancelTurn,
  createConversation,
  readConversation,
  recheckTurn,
  updateConversation,
} from './api'
import { applyRecheck } from './anchorModel'
import { createConversationList } from './conversationList'
import { sizeOfPerimeter } from './perimeter'
import { applyChatEvent, pendingTurn } from './turnReducer'
import { followTurn, submitTurn } from './turnStream'
import type { ChatTurn, ConversationDetail, OpenConversation, PerimeterChoice } from './types'

/**
 * Chat as the server holds it: the conversations, and the one on screen with
 * its turns. A turn runs on the server; here it is only followed, each event
 * counted in by `applyChatEvent`. Nothing about the layout of the page lives
 * here.
 */
export const useChatStore = defineStore('chat', () => {
  const active = ref<OpenConversation | null>(null)
  const loading = ref(false)
  /** The conversation could not be read. */
  const error = ref<string | null>(null)
  const refusal = ref<ChatRefusal | null>(null)
  /** The stream of the running turn could not be kept; the turn may still run. */
  const connectionLost = ref(false)
  /** The turn whose passages are being looked for again, if any. */
  const rechecking = ref<string | null>(null)
  const list = createConversationList(refusal)
  const { conversations, nextBefore, librarySize, loadConversations, loadLibrary } = list

  /** Changes with the conversation on screen: what arrives for another is dropped. */
  let epoch = 0
  let listening: AbortController | null = null

  const runningTurn = computed(
    () => active.value?.turns.find((turn) => turn.status === 'running') ?? null,
  )
  /** What the next question is asked over, as it can be said. */
  const perimeter = computed<PerimeterChoice | null>(() => {
    const open = active.value
    if (!open) return null
    const { perimeter: chosen, perimeterLabel: label } = open.conversation
    const size = sizeOfPerimeter(
      { kind: chosen.kind, label },
      { library: librarySize.value, chosen: open.chosenSize, turns: open.turns },
    )
    return { perimeter: chosen, label, size }
  })

  /** Stop listening to whatever was on screen. The turn itself goes on. */
  function drop(): void {
    epoch += 1
    listening?.abort()
    listening = null
  }

  function replaceTurn(turnId: string, change: (turn: ChatTurn) => ChatTurn | null): void {
    const turns = active.value?.turns
    const index = turns?.findIndex((turn) => turn.id === turnId) ?? -1
    if (!turns || index < 0) return
    const next = change(turns[index])
    if (next) turns[index] = next
    else turns.splice(index, 1)
  }

  /** Bring the list, and the title of the conversation on screen, up to date. */
  async function syncList(): Promise<void> {
    await loadConversations()
    const open = active.value
    const listed = conversations.value.find((item) => item.id === open?.conversation.id)
    if (open && listed) {
      open.conversation = { ...open.conversation, title: listed.title, updatedAt: listed.updatedAt }
    }
  }

  /** Follow a running turn from the last event it holds, until it ends. */
  async function follow(turnId: string): Promise<void> {
    const turn = active.value?.turns.find((candidate) => candidate.id === turnId)
    if (!turn || turn.status !== 'running') return
    listening?.abort()
    const own = new AbortController()
    listening = own
    const mine = epoch
    connectionLost.value = false
    const outcome = await followTurn(
      turnId,
      turn.lastEventId,
      (record) => {
        if (mine === epoch) replaceTurn(turnId, (current) => applyChatEvent(current, record))
      },
      own.signal,
    )
    if (listening === own) listening = null
    if (mine !== epoch || outcome === 'aborted') return
    if (outcome === 'gone') await reload()
    else if (outcome === 'lost') connectionLost.value = true
    else void syncList()
  }

  function show(detail: ConversationDetail, chosenSize: number | null): void {
    const { turns, runningTurnId, ...conversation } = detail
    active.value = { conversation, turns, chosenSize }
    if (runningTurnId) void follow(runningTurnId)
  }

  /** Read the conversation on screen again, and follow its turn if one runs. */
  async function reload(): Promise<void> {
    const open = active.value
    if (!open) return
    listening?.abort()
    listening = null
    const mine = epoch
    try {
      const detail = await readConversation(open.conversation.id)
      if (mine !== epoch) return
      connectionLost.value = false
      show(detail, open.chosenSize)
    } catch (e) {
      if (mine === epoch) error.value = toRefusal(e).message
    }
  }

  /**
   * Put a conversation on screen. A turn that runs is shown as its events so
   * far built it, then followed: this is what a reload of the page does.
   */
  async function open(id: string): Promise<void> {
    if (active.value?.conversation.id === id) return
    close()
    const mine = epoch
    loading.value = true
    try {
      const detail = await readConversation(id)
      if (mine === epoch) show(detail, null)
    } catch (e) {
      if (mine === epoch) error.value = toRefusal(e).message
    } finally {
      if (mine === epoch) loading.value = false
    }
  }

  /** Leave the conversation on screen. A turn that runs keeps running on the server. */
  function close(): void {
    drop()
    active.value = null
    loading.value = false
    error.value = null
    refusal.value = null
    connectionLost.value = false
    rechecking.value = null
  }

  /** Open a new conversation over a perimeter; its id, or null when refused. */
  async function create(choice: PerimeterChoice): Promise<string | null> {
    close()
    const mine = epoch
    try {
      const conversation = await createConversation(choice.perimeter)
      if (mine !== epoch) return null
      active.value = { conversation, turns: [], chosenSize: choice.size }
      return conversation.id
    } catch (e) {
      if (mine === epoch) refusal.value = toRefusal(e)
      return null
    }
  }

  async function rename(id: string, title: string): Promise<void> {
    const renamed = await list.renameListed(id, title)
    const open = active.value
    if (renamed && open?.conversation.id === id) {
      open.conversation = { ...open.conversation, title: renamed.title }
    }
  }

  /** Forget a conversation. The server stops its turn if one runs. */
  async function remove(id: string): Promise<void> {
    if ((await list.forgetListed(id)) && active.value?.conversation.id === id) close()
  }

  /** Choose what the next question is asked over. Not while a turn runs. */
  async function setPerimeter(choice: PerimeterChoice): Promise<void> {
    const open = active.value
    if (!open || runningTurn.value) return
    const mine = epoch
    refusal.value = null
    try {
      const updated = await updateConversation(open.conversation.id, {
        perimeter: choice.perimeter,
      })
      if (mine !== epoch) return
      open.conversation = updated
      open.chosenSize = choice.size
    } catch (e) {
      if (mine === epoch) refusal.value = toRefusal(e)
    }
  }

  /**
   * Ask a question in the conversation on screen. The turn shows at once,
   * under an id made here, then is replaced by the turn the server accepted
   * and followed to its end. When another turn already runs there, that one
   * is followed instead.
   */
  async function ask(question: string): Promise<void> {
    const open = active.value
    const text = question.trim()
    if (!open || !text || runningTurn.value) return
    const mine = epoch
    refusal.value = null
    connectionLost.value = false
    const turnId = crypto.randomUUID()
    const size = perimeter.value?.size ?? 0
    open.turns.push(pendingTurn(turnId, open, text, size, new Date().toISOString()))
    try {
      const accepted = await submitTurn(open.conversation.id, turnId, text)
      if (mine !== epoch) return
      replaceTurn(turnId, () => accepted)
    } catch (e) {
      if (mine !== epoch) return
      replaceTurn(turnId, () => null)
      if (e instanceof ChatApiError && e.code === 'turn_running') await reload()
      else refusal.value = toRefusal(e)
      return
    }
    void syncList()
    await follow(turnId)
  }

  /** Ask the running turn to stop. What it wrote stays; its stream says when it stopped. */
  async function stop(): Promise<void> {
    const turn = runningTurn.value
    if (!turn) return
    const mine = epoch
    try {
      const status = await cancelTurn(turn.id)
      // Already over: no event will say so, the conversation does.
      if (mine === epoch && status !== 'running') await reload()
    } catch (e) {
      if (mine === epoch) refusal.value = toRefusal(e)
    }
  }

  /** Ask the question of a turn again: a new turn, the same words. */
  async function retry(turnId: string): Promise<void> {
    const turn = active.value?.turns.find((candidate) => candidate.id === turnId)
    if (turn) await ask(turn.question)
  }

  /**
   * Look for the passages a finished turn cites again, in its documents as
   * they are now. One at a time; the server keeps what it finds.
   */
  async function recheck(turnId: string): Promise<void> {
    const turn = active.value?.turns.find((candidate) => candidate.id === turnId)
    if (!turn || turn.status === 'running' || rechecking.value) return
    const mine = epoch
    refusal.value = null
    rechecking.value = turnId
    try {
      const found = await recheckTurn(turnId)
      if (mine === epoch) replaceTurn(turnId, (current) => applyRecheck(current, found))
    } catch (e) {
      if (mine === epoch) refusal.value = toRefusal(e)
    } finally {
      if (mine === epoch) rechecking.value = null
    }
  }

  return {
    conversations,
    nextBefore,
    active,
    librarySize,
    loading,
    error,
    refusal,
    connectionLost,
    rechecking,
    runningTurn,
    perimeter,
    loadConversations,
    loadLibrary,
    open,
    close,
    reload,
    create,
    rename,
    remove,
    setPerimeter,
    ask,
    stop,
    retry,
    recheck,
  }
})
