import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { deleteAskThread, fetchAskThread, streamAsk } from './api'
import type { AskEvent, AskMessage, AskOptions, AskRequest, AskScope, AskTurn } from './types'

function newTurn(id: string, question: string, scope: AskScope | null): AskTurn {
  return {
    id,
    messageId: null,
    question,
    scope,
    alsoRead: [],
    state: 'running',
    level: null,
    confidence: 'ok',
    sectionCount: 0,
    unreadableSections: 0,
    candidates: [],
    reads: [],
    round: 1,
    answer: '',
    citations: [],
    sources: null,
    found: null,
    modelId: null,
    error: null,
    stopped: false,
    stale: false,
  }
}

/** One event of the stream, applied to the turn it belongs to. */
export function applyAskEvent(turn: AskTurn, { event, data }: AskEvent): void {
  switch (event) {
    case 'selection':
      turn.messageId = data.messageId
      turn.level = data.level
      turn.confidence = data.confidence
      turn.sectionCount = data.sectionCount
      turn.unreadableSections = data.unreadableSections ?? 0
      // The backend names the section it kept: a ref inside it was enough to ask.
      turn.scope = data.scope
      turn.candidates = data.candidates
      break
    case 'read':
      if (!turn.reads.some((read) => read.ref === data.ref)) turn.reads.push(data)
      break
    case 'round':
      turn.round = data.round
      break
    case 'delta':
      turn.answer += data.text
      break
    case 'citation':
      turn.citations = [...turn.citations.filter((citation) => citation.n !== data.n), data].sort(
        (a, b) => a.n - b.n,
      )
      break
    case 'sources':
      turn.sources = data
      break
    case 'done':
      turn.messageId = data.messageId
      turn.found = data.found
      // The whole answer, as it is stored: it wins over the pieces received.
      if (data.answer !== null) turn.answer = data.answer
      turn.modelId = data.modelId
      turn.state = 'done'
      break
    case 'error':
      turn.error = data.message
      turn.state = 'error'
      break
  }
}

/** The stored thread as turns: each question with the answer that follows it. */
export function turnsFromThread(messages: readonly AskMessage[]): AskTurn[] {
  const turns: AskTurn[] = []
  let question: AskMessage | null = null
  for (const message of messages) {
    if (message.role === 'user') {
      question = message
      continue
    }
    if (!question) continue
    turns.push({
      ...newTurn(message.id, question.content, question.scope ?? null),
      messageId: message.id,
      state: 'done',
      level: message.level ?? null,
      confidence: message.confidence ?? 'ok',
      sectionCount: message.sectionCount ?? 0,
      unreadableSections: message.unreadableSections ?? 0,
      candidates: message.candidates ?? [],
      reads: message.reads ?? [],
      answer: message.content ?? '',
      citations: [...(message.citations ?? [])].sort((a, b) => a.n - b.n),
      sources: message.sources ?? null,
      found: message.found ?? null,
      modelId: message.modelId ?? null,
      stale: message.stale ?? false,
    })
    question = null
  }
  return turns
}

const messageOf = (error: unknown): string =>
  error instanceof Error ? error.message : String(error)

/**
 * The conversation about the analysis on screen: its stored thread, and the
 * turn in flight, built event by event as the backend streams it. There is
 * one thread per analysis; changing analysis starts from its own, and
 * whatever was still streaming for the one before is dropped.
 */
export const useAskStore = defineStore('ask', () => {
  const analysisId = ref<string | null>(null)
  const turns = ref<AskTurn[]>([])
  const loading = ref(false)
  /** The thread could not be read, or cleared: said in the panel, apart from the turns. */
  const threadError = ref<string | null>(null)
  /** The turn whose citations are drawn on the page; the last one unless another is picked. */
  const activeTurnId = ref<string | null>(null)
  /** The citation last pointed at; the tick moves each time, even for the same one. */
  const focus = ref<{ turnId: string; n: number; tick: number } | null>(null)

  /** Changes with the analysis: what arrives for an older one is not ours any more. */
  let epoch = 0
  let loaded = false
  let controller: AbortController | null = null
  let turnSeq = 0

  const running = computed(() => turns.value.some((turn) => turn.state === 'running'))
  const activeTurn = computed(
    () =>
      turns.value.find((turn) => turn.id === activeTurnId.value) ??
      turns.value[turns.value.length - 1] ??
      null,
  )

  /** Forget everything and stand on another analysis (or on none). */
  function reset(id: string | null = null): void {
    epoch += 1
    controller?.abort()
    controller = null
    loaded = false
    analysisId.value = id
    turns.value = []
    loading.value = false
    threadError.value = null
    activeTurnId.value = null
    focus.value = null
  }

  /** Read the thread of an analysis; nothing to do when it is the one on screen. */
  async function load(id: string): Promise<void> {
    if (analysisId.value === id && (loaded || loading.value)) return
    reset(id)
    const mine = epoch
    loading.value = true
    try {
      const thread = await fetchAskThread(id)
      if (mine !== epoch) return
      // A question asked while the thread was on its way comes after it.
      turns.value = [...turnsFromThread(thread.messages), ...turns.value]
    } catch (error) {
      if (mine === epoch) threadError.value = messageOf(error)
    } finally {
      if (mine === epoch) {
        loading.value = false
        loaded = true
      }
    }
  }

  /**
   * Read the thread again, in place: the saved edits of the analysis can
   * leave an answer behind (`stale`). A turn in flight is left alone.
   */
  async function refresh(): Promise<void> {
    const id = analysisId.value
    if (!id || !loaded || running.value) return
    const mine = epoch
    try {
      const thread = await fetchAskThread(id)
      if (mine !== epoch || running.value) return
      const fresh = turnsFromThread(thread.messages)
      // The turns asked on this visit keep their local id: the same turn stays in view.
      const localId = new Map(turns.value.map((turn) => [turn.messageId, turn.id]))
      // A turn that was stopped or failed was never stored: it stays where it was asked.
      const unstored = turns.value.filter((turn) => turn.state !== 'done')
      turns.value = [
        ...fresh.map((turn) => ({ ...turn, id: localId.get(turn.messageId) ?? turn.id })),
        ...unstored,
      ]
    } catch {
      // The thread on screen stays: a failed refresh says nothing new.
    }
  }

  /**
   * Ask a question about the analysis on screen. The turn shows at once and
   * fills as the events arrive; one question at a time.
   */
  async function ask(question: string, options: AskOptions = {}): Promise<void> {
    const id = analysisId.value
    const text = question.trim()
    if (!id || !text || running.value) return
    const scope = options.scope ?? null
    const alsoRead = [...new Set(options.alsoRead ?? [])]
    turnSeq += 1
    turns.value.push({ ...newTurn(`turn-${turnSeq}`, text, scope), alsoRead })
    // The reactive turn, not the object pushed: the events must be seen.
    const turn = turns.value[turns.value.length - 1]
    activeTurnId.value = turn.id
    focus.value = null

    const request: AskRequest = { question: text }
    if (scope) request.scopeRef = scope.ref
    if (alsoRead.length) request.alsoRead = alsoRead

    const mine = epoch
    const own = new AbortController()
    controller = own
    try {
      await streamAsk(
        id,
        request,
        (event) => {
          if (mine === epoch && turn.state === 'running') applyAskEvent(turn, event)
        },
        own.signal,
      )
      // The stream closed without saying how the turn ended.
      if (mine === epoch && turn.state === 'running') turn.state = 'error'
    } catch (error) {
      if (mine === epoch && turn.state === 'running') {
        turn.error = messageOf(error)
        turn.state = 'error'
      }
    } finally {
      if (controller === own) controller = null
    }
  }

  /** Stop the turn in flight: what was received stays, nothing more comes. */
  function stop(): void {
    const turn = turns.value.find((candidate) => candidate.state === 'running')
    if (turn) {
      turn.stopped = true
      turn.state = 'done'
    }
    controller?.abort()
    controller = null
  }

  /** Delete the thread of the analysis on screen. */
  async function clear(): Promise<void> {
    const id = analysisId.value
    if (!id) return
    stop()
    const mine = epoch
    threadError.value = null
    try {
      await deleteAskThread(id)
      if (mine !== epoch) return
      turns.value = []
      activeTurnId.value = null
      focus.value = null
    } catch (error) {
      if (mine === epoch) threadError.value = messageOf(error)
    }
  }

  /** Draw the citations of this turn on the page. */
  function activate(turnId: string): void {
    if (turns.value.some((turn) => turn.id === turnId)) activeTurnId.value = turnId
  }

  /** A citation was pointed at, in the answer or in its sources. */
  function focusCitation(turnId: string, n: number): void {
    activate(turnId)
    focus.value = { turnId, n, tick: (focus.value?.tick ?? 0) + 1 }
  }

  return {
    analysisId,
    turns,
    loading,
    threadError,
    activeTurnId,
    activeTurn,
    focus,
    running,
    load,
    refresh,
    reset,
    ask,
    stop,
    clear,
    activate,
    focusCitation,
  }
})
