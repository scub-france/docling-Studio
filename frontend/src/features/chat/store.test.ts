import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import {
  ChatApiError,
  cancelTurn,
  createConversation,
  deleteConversation,
  fetchPerimeters,
  listConversations,
  openTurnEvents,
  readConversation,
  recheckTurn,
  startTurn,
  updateConversation,
} from './api'
import { staleOf } from './fixtures/stale'
import { STORED_TURNS, turnOf } from './fixtures/streams'
import { asWire, closedStream, conversationOf, framesOf, openStream } from './fixtures/wire'
import { PREPARING_POLL_MS } from './conversationList'
import { useChatStore } from './store'
import type { Conversation, ConversationDetail } from './types'

vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  readConversation: vi.fn(),
  updateConversation: vi.fn(),
  deleteConversation: vi.fn(),
  fetchPerimeters: vi.fn(),
  startTurn: vi.fn(),
  cancelTurn: vi.fn(),
  recheckTurn: vi.fn(),
  openTurnEvents: vi.fn(),
}))

const TURN = '00000000-0000-4000-8000-000000000001'
const CONV = '00000000-0000-0000-0000-000000000001'
const FRAMES = framesOf('one_document')
const settle = async (): Promise<void> => {
  for (let i = 0; i < 20; i += 1) await new Promise((resolve) => setTimeout(resolve, 0))
}
const afterOf = (call: number): number => vi.mocked(openTurnEvents).mock.calls[call][1]
const signalOf = (call: number): AbortSignal => vi.mocked(openTurnEvents).mock.calls[call][2]!
const empty = (over: Partial<ConversationDetail> = {}): ConversationDetail =>
  conversationOf([], { id: CONV, ...over })
const conversationRow = (detail: ConversationDetail): Conversation => ({
  id: detail.id,
  title: detail.title,
  perimeter: detail.perimeter,
  perimeterLabel: detail.perimeterLabel,
  createdAt: detail.createdAt,
  updatedAt: detail.updatedAt,
})

beforeEach(() => {
  setActivePinia(createPinia())
  vi.resetAllMocks()
  vi.mocked(listConversations).mockResolvedValue({ items: [], nextBefore: null })
  vi.stubGlobal('crypto', { randomUUID: () => TURN })
})

describe('opening a conversation', () => {
  it('shows its turns as the server stored them', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document')]))
    const store = useChatStore()
    await store.open(CONV)
    expect(store.active?.turns).toEqual([turnOf('one_document')])
    expect(store.runningTurn).toBeNull()
    expect(openTurnEvents).not.toHaveBeenCalled()
    expect(store.loading).toBe(false)
  })

  it('reloaded during a turn: shows the turn still running, follows it from its last event, and sees it finish', async () => {
    // What a reload gets after three events, then the stream from there on.
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    const store = useChatStore()
    await store.open(CONV)

    expect(store.runningTurn?.id).toBe(TURN)
    expect(store.active?.turns[0]).toEqual(turnOf('one_document', 3))
    expect(openTurnEvents).toHaveBeenCalledTimes(1)
    expect(afterOf(0)).toBe(3)

    stream.send(FRAMES[3], FRAMES[4])
    await settle()
    expect(store.active?.turns[0]).toEqual(turnOf('one_document', 5))
    expect(store.runningTurn).not.toBeNull()

    stream.send(...FRAMES.slice(5))
    stream.end()
    await settle()
    expect(store.active?.turns[0]).toEqual(turnOf('one_document'))
    expect(store.runningTurn).toBeNull()
  })

  it('does not read again the conversation already on screen', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document')]))
    const store = useChatStore()
    await store.open(CONV)
    await store.open(CONV)
    expect(readConversation).toHaveBeenCalledTimes(1)
  })

  it('drops the reply for a conversation that is no longer the one asked for', async () => {
    let answerFirst!: (detail: ConversationDetail) => void
    vi.mocked(readConversation)
      .mockReturnValueOnce(new Promise((resolve) => (answerFirst = resolve)))
      .mockResolvedValueOnce(empty({ id: 'conv-2', title: 'Second' }))
    const store = useChatStore()
    const first = store.open(CONV)
    await store.open('conv-2')
    answerFirst(conversationOf([turnOf('one_document')]))
    await first
    expect(store.active?.conversation.id).toBe('conv-2')
    expect(store.active?.turns).toEqual([])
  })

  it('says so when the conversation cannot be read', async () => {
    vi.mocked(readConversation).mockRejectedValue(
      new ChatApiError(404, 'conversation_not_found', 'No such conversation'),
    )
    const store = useChatStore()
    await store.open(CONV)
    expect(store.active).toBeNull()
    expect(store.error).toBe('No such conversation')
  })

  it('leaving stops listening, and never stops the turn', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    const store = useChatStore()
    await store.open(CONV)
    store.close()
    expect(signalOf(0).aborted).toBe(true)
    expect(cancelTurn).not.toHaveBeenCalled()
    expect(store.active).toBeNull()
    // What still arrives for it is dropped.
    stream.send(FRAMES[3])
    await settle()
    expect(store.active).toBeNull()
  })
})

describe('asking', () => {
  async function opened(detail = empty()) {
    vi.mocked(readConversation).mockResolvedValue(detail)
    const store = useChatStore()
    await store.open(detail.id)
    return store
  }

  it('shows the question at once, then the turn the server accepted, then follows it to its end', async () => {
    const store = await opened()
    let accept!: (turn: ReturnType<typeof asWire>) => void
    vi.mocked(startTurn).mockReturnValue(new Promise((resolve) => (accept = resolve)))
    vi.mocked(openTurnEvents).mockResolvedValue(closedStream(...FRAMES.slice(1)))

    const asked = store.ask('  How often should the water filter be replaced?  ')
    // Before the server answered: the turn is there, running, under the id made here.
    expect(store.active?.turns).toHaveLength(1)
    expect(store.active?.turns[0]).toMatchObject({
      id: TURN,
      status: 'running',
      lastEventId: 0,
      question: 'How often should the water filter be replaced?',
    })
    expect(vi.mocked(startTurn).mock.calls[0]).toEqual([
      CONV,
      TURN,
      'How often should the water filter be replaced?',
    ])

    accept(asWire(turnOf('one_document', 1)))
    await asked
    expect(afterOf(0)).toBe(1)
    expect(store.active?.turns).toEqual([turnOf('one_document')])
    expect(store.refusal).toBeNull()
  })

  it('asks nothing while a turn runs, nor for an empty question', async () => {
    const store = await opened(conversationOf([turnOf('one_document', 3)]))
    await store.ask('Another one?')
    await store.ask('   ')
    expect(startTurn).not.toHaveBeenCalled()
    store.close()
  })

  it('follows the turn that already runs when the server says one does', async () => {
    const store = await opened()
    vi.mocked(startTurn).mockRejectedValue(
      new ChatApiError(409, 'turn_running', 'A turn runs', { runningTurnId: TURN }),
    )
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 2)]))
    vi.mocked(openTurnEvents).mockResolvedValue(closedStream(...FRAMES.slice(2)))
    await store.ask('Asked from another tab?')
    await settle()
    // The question refused is gone; the turn that runs is on screen, followed to its end.
    expect(afterOf(0)).toBe(2)
    expect(store.active?.turns).toEqual([turnOf('one_document')])
    expect(store.refusal).toBeNull()
  })

  it('takes the question back and says why when the perimeter has nothing to read', async () => {
    const store = await opened()
    vi.mocked(startTurn).mockRejectedValue(
      new ChatApiError(409, 'perimeter_empty', 'Nothing to read', { reason: 'none_analysed' }),
    )
    await store.ask('Anything?')
    expect(store.active?.turns).toEqual([])
    expect(store.refusal).toEqual({
      code: 'perimeter_empty',
      reason: 'none_analysed',
      message: 'Nothing to read',
    })
    expect(openTurnEvents).not.toHaveBeenCalled()
  })

  it('reads the conversation instead when the events of the turn are gone', async () => {
    const store = await opened()
    vi.mocked(startTurn).mockResolvedValue(asWire(turnOf('one_document', 1)))
    vi.mocked(openTurnEvents).mockResolvedValue(new Response(null, { status: 410 }))
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document')]))
    await store.ask('How often?')
    expect(store.active?.turns).toEqual([turnOf('one_document')])
    expect(store.connectionLost).toBe(false)
  })

  it('brings the list up to date once the turn is accepted, and takes the title the server gave', async () => {
    const store = await opened()
    vi.mocked(startTurn).mockResolvedValue(asWire(turnOf('one_document', 1)))
    vi.mocked(openTurnEvents).mockResolvedValue(closedStream(...FRAMES.slice(1)))
    const listed = {
      ...conversationRow(empty()),
      title: 'How often should the water filter…',
      turnCount: 1,
      runningTurnId: null,
    }
    vi.mocked(listConversations).mockResolvedValue({ items: [listed], nextBefore: null })
    await store.ask('How often should the water filter be replaced?')
    await settle()
    expect(store.conversations).toEqual([listed])
    expect(store.active?.conversation.title).toBe('How often should the water filter…')
  })

  it('asks the question of a turn again as a new turn', async () => {
    const store = await opened(conversationOf([turnOf('failed_model')]))
    vi.mocked(startTurn).mockResolvedValue(asWire({ ...turnOf('one_document', 1), id: TURN }))
    vi.mocked(openTurnEvents).mockResolvedValue(closedStream())
    void store.retry(TURN)
    expect(vi.mocked(startTurn).mock.calls[0][2]).toBe(
      'How often should the water filter be replaced, unplugged?',
    )
    store.close()
  })
})

describe('stopping', () => {
  it('asks the server to stop, and keeps what was written once the stream says it stopped', async () => {
    const frames = framesOf('cancelled_answer')
    // The reader stops while the second sentence is being written.
    const at = frames.length - 3
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('cancelled_answer', at)]))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    vi.mocked(cancelTurn).mockResolvedValue('running')
    const store = useChatStore()
    await store.open(CONV)

    await store.stop()
    expect(cancelTurn).toHaveBeenCalledWith(TURN)
    // The fetch is not aborted: the stream itself says how the turn ended.
    expect(signalOf(0).aborted).toBe(false)
    expect(store.runningTurn).not.toBeNull()

    stream.send(...frames.slice(at))
    stream.end()
    await settle()
    const stopped = store.active?.turns[0]
    expect(stopped?.status).toBe('cancelled')
    expect(stopped?.answer).toBe(
      'Either party ends the contract with a notice of sixty days. ⟦1⟧ Frost damage ',
    )
    expect(stopped?.citations).toHaveLength(1)

    // After a reload the server returns the same turn: still stopped, with its text.
    store.close()
    expect(stopped).toEqual(STORED_TURNS.cancelled_answer)
    vi.mocked(readConversation).mockResolvedValue(conversationOf([STORED_TURNS.cancelled_answer]))
    await store.open(CONV)
    expect(store.active?.turns[0]).toEqual(turnOf('cancelled_answer'))
    expect(openTurnEvents).toHaveBeenCalledTimes(1)
  })

  it('stops a turn asked for while the server had not accepted it yet, once it has', async () => {
    vi.mocked(readConversation).mockResolvedValue(empty())
    const store = useChatStore()
    await store.open(CONV)
    let accept!: (turn: ReturnType<typeof asWire>) => void
    vi.mocked(startTurn).mockReturnValue(new Promise((resolve) => (accept = resolve)))
    const stream = openStream()
    vi.mocked(openTurnEvents).mockResolvedValue(stream.response)
    vi.mocked(cancelTurn).mockResolvedValue('running')

    const asked = store.ask('How often should the water filter be replaced?')
    await store.stop()
    // The server does not know the turn yet: nothing is asked of it, nothing refused.
    expect(cancelTurn).not.toHaveBeenCalled()
    expect(store.refusal).toBeNull()

    accept(asWire(turnOf('one_document', 1)))
    await settle()
    expect(cancelTurn).toHaveBeenCalledWith(TURN)
    expect(cancelTurn).toHaveBeenCalledTimes(1)
    stream.send(...FRAMES.slice(1))
    stream.end()
    await asked
  })

  it('reads the conversation when the turn was over already', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
    vi.mocked(openTurnEvents).mockRejectedValue(new TypeError('Failed to fetch'))
    const store = useChatStore()
    await store.open(CONV)
    vi.mocked(cancelTurn).mockResolvedValue('completed')
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document')]))
    await store.stop()
    await settle()
    expect(store.active?.turns[0].status).toBe('completed')
    store.close()
  })
})

describe('the perimeter', () => {
  it('is changed on the server, and its size is the one the menu gave', async () => {
    vi.mocked(readConversation).mockResolvedValue(empty())
    const store = useChatStore()
    await store.open(CONV)
    expect(store.perimeter).toEqual({
      perimeter: { kind: 'library', tag: null, documentId: null },
      label: '',
      size: null,
    })
    const tagged = { kind: 'tag', tag: 'contracts' } as const
    vi.mocked(updateConversation).mockResolvedValue({
      ...conversationRow(empty()),
      perimeter: tagged,
      perimeterLabel: 'Contracts',
    })
    await store.setPerimeter({ perimeter: tagged, label: 'Contracts', size: 7 })
    expect(updateConversation).toHaveBeenCalledWith(CONV, { perimeter: tagged })
    expect(store.perimeter).toEqual({ perimeter: tagged, label: 'Contracts', size: 7 })
  })

  it('is not changed while a turn runs', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
    vi.mocked(openTurnEvents).mockResolvedValue(openStream().response)
    const store = useChatStore()
    await store.open(CONV)
    await store.setPerimeter({ perimeter: { kind: 'library' }, label: '', size: 3 })
    expect(updateConversation).not.toHaveBeenCalled()
    store.close()
  })

  it('says the refusal of the server', async () => {
    vi.mocked(readConversation).mockResolvedValue(empty())
    const store = useChatStore()
    await store.open(CONV)
    vi.mocked(updateConversation).mockRejectedValue(
      new ChatApiError(409, 'turn_running', 'A turn runs'),
    )
    await store.setPerimeter({ perimeter: { kind: 'library' }, label: '', size: 3 })
    expect(store.refusal?.code).toBe('turn_running')
  })

  it('takes the size of the library from the server, and of a past perimeter from its turn', async () => {
    vi.mocked(fetchPerimeters).mockResolvedValue({
      library: { size: 206, preparing: 2 },
      tags: [],
      documents: [],
    })
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('find_library')]))
    const store = useChatStore()
    await store.open(CONV)
    expect(store.perimeter?.size).toBe(11)
    await store.loadLibrary()
    expect(store.librarySize).toBe(206)
    expect(store.perimeter?.size).toBe(206)
    store.stopLibrary()
  })
})

describe('a library whose documents are being prepared', () => {
  afterEach(() => vi.useRealTimers())

  it('says how many are prepared, and asks again until none is left', async () => {
    vi.useFakeTimers()
    vi.mocked(fetchPerimeters)
      .mockResolvedValueOnce({ library: { size: 0, preparing: 6 }, tags: [], documents: [] })
      .mockResolvedValueOnce({ library: { size: 4, preparing: 2 }, tags: [], documents: [] })
      .mockResolvedValueOnce({ library: { size: 6, preparing: 0 }, tags: [], documents: [] })
    const store = useChatStore()

    await store.loadLibrary()
    expect([store.librarySize, store.libraryPreparing]).toEqual([0, 6])
    await vi.advanceTimersByTimeAsync(PREPARING_POLL_MS)
    expect([store.librarySize, store.libraryPreparing]).toEqual([4, 2])
    await vi.advanceTimersByTimeAsync(PREPARING_POLL_MS)
    expect([store.librarySize, store.libraryPreparing]).toEqual([6, 0])
    await vi.advanceTimersByTimeAsync(5 * PREPARING_POLL_MS)
    expect(fetchPerimeters).toHaveBeenCalledTimes(3)
  })

  it('stops asking once the page is left', async () => {
    vi.useFakeTimers()
    vi.mocked(fetchPerimeters).mockResolvedValue({
      library: { size: 0, preparing: 6 },
      tags: [],
      documents: [],
    })
    const store = useChatStore()
    await store.loadLibrary()
    store.stopLibrary()
    await vi.advanceTimersByTimeAsync(5 * PREPARING_POLL_MS)
    expect(fetchPerimeters).toHaveBeenCalledTimes(1)
  })
})

describe('the conversations', () => {
  const row = (id: string, title: string) => ({
    ...conversationRow(empty({ id, title })),
    turnCount: 1,
    runningTurnId: null,
  })

  it('are listed, a page at a time', async () => {
    vi.mocked(listConversations)
      .mockResolvedValueOnce({
        items: [row('a', 'A')],
        nextBefore: '2026-12-01T00:00:00Z',
        nextBeforeId: 'a',
      })
      .mockResolvedValueOnce({ items: [row('b', 'B')], nextBefore: null })
    const store = useChatStore()
    await store.loadConversations()
    await store.loadConversations(true)
    expect(vi.mocked(listConversations).mock.calls).toEqual([
      [undefined],
      [{ before: '2026-12-01T00:00:00Z', beforeId: 'a' }],
    ])
    expect(store.conversations.map((item) => item.id)).toEqual(['a', 'b'])
    await store.loadConversations(true)
    expect(listConversations).toHaveBeenCalledTimes(2)
  })

  it('keeps the pages loaded below the first when a turn brings the list up to date', async () => {
    const at = (id: string, title: string, updatedAt: string) => ({ ...row(id, title), updatedAt })
    const first = [at(CONV, 'A', '2026-12-03T00:00:00Z'), at('b', 'B', '2026-12-02T00:00:00Z')]
    const more = [at('c', 'C', '2026-12-01T00:00:00Z'), at('d', 'D', '2026-11-30T00:00:00Z')]
    const cursor = { nextBefore: '2026-12-02T00:00:00Z', nextBeforeId: 'b' }
    vi.mocked(listConversations)
      .mockResolvedValueOnce({ items: first, ...cursor })
      .mockResolvedValueOnce({ items: more, nextBefore: '2026-11-30T00:00:00Z', nextBeforeId: 'd' })
    const store = useChatStore()
    await store.loadConversations()
    await store.loadConversations(true)

    // A turn of the open conversation ends: the list is read again from its first page.
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
    vi.mocked(openTurnEvents).mockResolvedValue(closedStream(...FRAMES.slice(3)))
    vi.mocked(listConversations).mockResolvedValue({
      items: [at(CONV, 'A', '2026-12-04T00:00:00Z'), first[1]],
      ...cursor,
    })
    await store.open(CONV)
    await settle()

    expect(store.conversations.map((item) => item.id)).toEqual([CONV, 'b', 'c', 'd'])
    expect(store.nextBefore).toBe('2026-11-30T00:00:00Z')
  })

  it('keeps the conversation on screen when the list cannot be read', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document')]))
    const store = useChatStore()
    await store.open(CONV)
    vi.mocked(listConversations).mockRejectedValue(new ChatApiError(503, 'chat_off', 'Chat is off'))
    await store.loadConversations()
    expect(store.error).toBeNull()
    expect(store.refusal?.code).toBe('chat_off')
    expect(store.active?.turns).toHaveLength(1)
  })

  it('creates one over a perimeter and puts it on screen', async () => {
    vi.mocked(createConversation).mockResolvedValue(conversationRow(empty()))
    const store = useChatStore()
    const id = await store.create({ perimeter: { kind: 'library' }, label: '', size: 12 })
    expect(id).toBe(CONV)
    expect(createConversation).toHaveBeenCalledWith({ kind: 'library' })
    expect(store.active?.turns).toEqual([])
    expect(store.perimeter?.size).toBe(12)
    // Opening it by its address reads nothing again.
    await store.open(CONV)
    expect(readConversation).not.toHaveBeenCalled()
  })

  it('renames one in the list and on screen', async () => {
    vi.mocked(listConversations).mockResolvedValue({ items: [row(CONV, 'Old')], nextBefore: null })
    vi.mocked(readConversation).mockResolvedValue(empty({ title: 'Old' }))
    vi.mocked(updateConversation).mockResolvedValue(conversationRow(empty({ title: 'New' })))
    const store = useChatStore()
    await store.loadConversations()
    await store.open(CONV)
    await store.rename(CONV, 'New')
    expect(updateConversation).toHaveBeenCalledWith(CONV, { title: 'New' })
    expect(store.conversations[0].title).toBe('New')
    expect(store.active?.conversation.title).toBe('New')
  })

  it('forgets one, and leaves it when it was on screen', async () => {
    vi.mocked(listConversations).mockResolvedValue({
      items: [row(CONV, 'A'), row('b', 'B')],
      nextBefore: null,
    })
    vi.mocked(readConversation).mockResolvedValue(empty())
    vi.mocked(deleteConversation).mockResolvedValue()
    const store = useChatStore()
    await store.loadConversations()
    await store.open(CONV)
    await store.remove(CONV)
    expect(store.conversations.map((item) => item.id)).toEqual(['b'])
    expect(store.active).toBeNull()
  })
})

describe('a stream that cannot be kept', () => {
  it('says the connection is lost, and takes the turn up again on demand', async () => {
    vi.useFakeTimers()
    try {
      vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
      vi.mocked(openTurnEvents).mockRejectedValue(new TypeError('Failed to fetch'))
      const store = useChatStore()
      await store.open(CONV)
      await vi.advanceTimersByTimeAsync(20_000)
      expect(store.connectionLost).toBe(true)
      expect(store.runningTurn).not.toBeNull()

      vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 5)]))
      vi.mocked(openTurnEvents).mockResolvedValue(closedStream(...FRAMES.slice(5)))
      await store.reload()
      await vi.advanceTimersByTimeAsync(100)
      expect(store.connectionLost).toBe(false)
      expect(store.active?.turns[0]).toEqual(turnOf('one_document'))
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('re-checking the citations of a turn', () => {
  async function stale(scenario: 'changed' | 'moved' = 'changed') {
    const files = staleOf(scenario)
    vi.mocked(readConversation).mockResolvedValue(conversationOf([files.stale]))
    const store = useChatStore()
    await store.open(CONV)
    return { store, ...files }
  }

  it('shows a citation of a document edited since as the server says it', async () => {
    const { store } = await stale()
    expect(store.active?.turns[0].citations[0].anchorState).toEqual({
      state: 'edited',
      recheck: null,
    })
    expect(recheckTurn).not.toHaveBeenCalled()
  })

  it('asks the server to look again, and shows the turn as the server then stores it', async () => {
    const { store, recheck, rechecked } = await stale()
    vi.mocked(recheckTurn).mockResolvedValue(recheck)
    await store.recheck(TURN)
    expect(recheckTurn).toHaveBeenCalledWith(TURN)
    expect(store.active?.turns[0]).toEqual(rechecked)
    expect(store.rechecking).toBeNull()
    // What a reload of the conversation returns is that same turn.
    store.close()
    vi.mocked(readConversation).mockResolvedValue(conversationOf([rechecked]))
    await store.open(CONV)
    expect(store.active?.turns[0]).toEqual(rechecked)
    expect(recheckTurn).toHaveBeenCalledTimes(1)
  })

  it('says it is looking while it does, and takes one asking at a time', async () => {
    const { store, recheck } = await stale('moved')
    let answer!: (found: typeof recheck) => void
    vi.mocked(recheckTurn).mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const first = store.recheck(TURN)
    expect(store.rechecking).toBe(TURN)
    await store.recheck(TURN)
    expect(recheckTurn).toHaveBeenCalledTimes(1)
    answer(recheck)
    await first
    expect(store.rechecking).toBeNull()
    expect(store.active?.turns[0].citations[0].anchorState.recheck?.result).toBe('moved')
  })

  it('says a refusal of the server, and leaves the turn as it was', async () => {
    const { store, stale: before } = await stale()
    vi.mocked(recheckTurn).mockRejectedValue(
      new ChatApiError(409, 'turn_running', 'A turn of this conversation is still running'),
    )
    await store.recheck(TURN)
    expect(store.refusal?.code).toBe('turn_running')
    expect(store.active?.turns[0]).toEqual(before)
    expect(store.rechecking).toBeNull()
  })

  it('does not ask for a turn that runs, nor for one that is not on screen', async () => {
    vi.mocked(readConversation).mockResolvedValue(conversationOf([turnOf('one_document', 3)]))
    vi.mocked(openTurnEvents).mockResolvedValue(openStream().response)
    const store = useChatStore()
    await store.open(CONV)
    await store.recheck(TURN)
    await store.recheck('another-turn')
    expect(recheckTurn).not.toHaveBeenCalled()
    store.close()
  })

  it('drops an answer that arrives once another conversation is on screen', async () => {
    const { store, recheck } = await stale()
    let answer!: (found: typeof recheck) => void
    vi.mocked(recheckTurn).mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const asked = store.recheck(TURN)
    vi.mocked(readConversation).mockResolvedValue(
      conversationOf([STORED_TURNS.one_document], { id: 'conv-2' }),
    )
    await store.open('conv-2')
    answer(recheck)
    await asked
    expect(store.active?.conversation.id).toBe('conv-2')
    expect(store.active?.turns[0]).toEqual(STORED_TURNS.one_document)
    expect(store.rechecking).toBeNull()
  })
})
