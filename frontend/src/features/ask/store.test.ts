import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { deleteAskThread, fetchAskThread, streamAsk } from './api'
import { turnsFromThread, useAskStore } from './store'
import type { AskCandidate, AskCitation, AskEvent, AskMessage, AskRead, AskRequest } from './types'

vi.mock('./api', () => ({
  fetchAskThread: vi.fn(),
  deleteAskThread: vi.fn(),
  streamAsk: vi.fn(),
}))

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

const CANDIDATES: AskCandidate[] = [
  {
    rank: 1,
    ref: '#/texts/41',
    title: '6.2 Main results',
    breadcrumb: '6 Experiments › 6.2 Main results',
    pageStart: 10,
    pageEnd: 11,
    estTokens: 640,
    score: 1,
    read: true,
    snippet: 'Table 5 reports the mean…',
  },
  {
    rank: 2,
    ref: '#/texts/12',
    title: '3 Method',
    breadcrumb: '3 Method',
    pageStart: 4,
    pageEnd: 5,
    estTokens: 900,
    score: 0.4,
    read: false,
    snippet: 'We train…',
  },
]
const READ: AskRead = {
  ref: '#/texts/41',
  title: '6.2 Main results',
  pageStart: 10,
  pageEnd: 11,
  tokens: 640,
  elementRefs: ['#/texts/41', '#/tables/4'],
}
const CITATION: AskCitation = {
  n: 1,
  ref: '#/tables/4',
  label: 'table',
  sectionRef: '#/texts/41',
  sectionTitle: '6.2 Main results',
  page: 11,
  bbox: [72, 200, 520, 400],
  quote: '4.21 [3.54, 4.86]',
  verified: true,
  marks: [{ page: 11, rect: [0.2, 0.3, 0.4, 0.32] }],
}
const SOURCES = {
  sectionsRead: 1,
  sectionsTotal: 31,
  tokensRead: 640,
  tokensTotal: 30200,
  percent: 2,
}

const selection = (level: 'find' | 'answer', over: Record<string, unknown> = {}): AskEvent => ({
  event: 'selection',
  data: {
    messageId: 'm-answer',
    level,
    confidence: 'ok',
    sectionCount: 31,
    scope: null,
    candidates: CANDIDATES,
    ...over,
  },
})
const done = (over: Record<string, unknown> = {}): AskEvent => ({
  event: 'done',
  data: {
    messageId: 'm-answer',
    found: true,
    answer: null,
    modelId: null,
    durationMs: 10,
    ...over,
  },
})

/** A stream held open: the test hands over its events, then ends it. */
function openStream() {
  const stream = {
    analysisId: '',
    request: null as AskRequest | null,
    signal: undefined as AbortSignal | undefined,
    emit: (_event: AskEvent): void => {},
    end: (): void => {},
    fail: (_error: unknown): void => {},
  }
  vi.mocked(streamAsk).mockImplementationOnce((analysisId, request, onEvent, signal) => {
    stream.analysisId = analysisId
    stream.request = request
    stream.signal = signal
    stream.emit = onEvent
    return new Promise<void>((resolve, reject) => {
      stream.end = resolve
      stream.fail = reject
      signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
    })
  })
  return stream
}

async function standOn(analysisId = 'a1', messages: AskMessage[] = []) {
  vi.mocked(fetchAskThread).mockResolvedValueOnce({ analysisId, messages })
  const store = useAskStore()
  await store.load(analysisId)
  return store
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.mocked(fetchAskThread).mockReset()
  vi.mocked(deleteAskThread).mockReset()
  vi.mocked(streamAsk).mockReset()
})

describe('a turn, event by event', () => {
  it('shows the question at once, then fills with what the backend streams', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('  What is the mean?  ')

    expect(store.running).toBe(true)
    expect(stream.analysisId).toBe('a1')
    expect(stream.request).toEqual({ question: 'What is the mean?' })
    const [turn] = store.turns
    expect(turn).toMatchObject({ question: 'What is the mean?', state: 'running', level: null })
    expect(store.activeTurn?.id).toBe(turn.id)

    stream.emit(selection('answer'))
    expect(turn).toMatchObject({ level: 'answer', sectionCount: 31, messageId: 'm-answer' })
    expect(turn.candidates).toHaveLength(2)

    stream.emit({ event: 'read', data: READ })
    // The same section announced twice is read once.
    stream.emit({ event: 'read', data: READ })
    expect(turn.reads).toEqual([READ])

    stream.emit({ event: 'delta', data: { text: 'The mean is 4.21' } })
    stream.emit({ event: 'delta', data: { text: ' ⟦1⟧.' } })
    expect(turn.answer).toBe('The mean is 4.21 ⟦1⟧.')

    stream.emit({ event: 'citation', data: CITATION })
    expect(turn.citations).toEqual([CITATION])

    stream.emit({ event: 'sources', data: SOURCES })
    expect(turn.sources).toEqual(SOURCES)
    expect(turn.state).toBe('running')

    stream.emit(done({ answer: 'The mean is 4.21 ⟦1⟧.', modelId: 'qwen3:4b' }))
    stream.end()
    await asking

    expect(turn).toMatchObject({ state: 'done', found: true, modelId: 'qwen3:4b', error: null })
    expect(store.running).toBe(false)
  })

  it('opens more sections on a second round, and keeps the citations in order', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    const [turn] = store.turns

    stream.emit(selection('answer'))
    stream.emit({ event: 'read', data: READ })
    stream.emit({ event: 'round', data: { round: 2 } })
    stream.emit({ event: 'read', data: { ...READ, ref: '#/texts/12', title: '3 Method' } })
    expect(turn.round).toBe(2)
    expect(turn.reads.map((read) => read.ref)).toEqual(['#/texts/41', '#/texts/12'])

    stream.emit({ event: 'citation', data: { ...CITATION, n: 2 } })
    stream.emit({ event: 'citation', data: CITATION })
    // A citation sent again replaces the one before.
    stream.emit({ event: 'citation', data: { ...CITATION, n: 2, verified: false } })
    expect(turn.citations.map((citation) => [citation.n, citation.verified])).toEqual([
      [1, true],
      [2, false],
    ])

    stream.emit(done({ answer: 'Because ⟦1⟧ ⟦2⟧.' }))
    stream.end()
    await asking
    // The stored answer wins over the pieces received.
    expect(turn.answer).toBe('Because ⟦1⟧ ⟦2⟧.')
  })

  it('at the find level, ends with the sections read and no answer', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Where are the results?')
    const [turn] = store.turns

    stream.emit(selection('find'))
    stream.emit({ event: 'read', data: READ })
    stream.emit({ event: 'sources', data: SOURCES })
    stream.emit(done())
    stream.end()
    await asking

    expect(turn).toMatchObject({ level: 'find', state: 'done', found: true, answer: '' })
    expect(turn.citations).toEqual([])
    expect(turn.reads).toEqual([READ])
  })

  it('says so when the document does not answer', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Who won the cup?')
    const [turn] = store.turns

    stream.emit(selection('answer', { confidence: 'low' }))
    stream.emit({ event: 'read', data: READ })
    stream.emit({ event: 'delta', data: { text: 'The sections read' } })
    stream.emit({ event: 'sources', data: SOURCES })
    stream.emit(done({ found: false, answer: 'The sections read do not say.' }))
    stream.end()
    await asking

    expect(turn).toMatchObject({
      state: 'done',
      found: false,
      confidence: 'low',
      answer: 'The sections read do not say.',
    })
  })
})

describe('a turn that goes wrong', () => {
  it('ends in error on an error event, and takes nothing after it', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    const [turn] = store.turns

    stream.emit(selection('answer'))
    stream.emit({ event: 'error', data: { message: 'The model is unreachable' } })
    stream.emit({ event: 'delta', data: { text: 'late' } })
    stream.end()
    await asking

    expect(turn).toMatchObject({ state: 'error', error: 'The model is unreachable', answer: '' })
    expect(store.running).toBe(false)
  })

  it('ends in error with the reason when the backend refuses the question', async () => {
    const store = await standOn()
    vi.mocked(streamAsk).mockRejectedValueOnce(new Error('503: Ask is off'))
    await store.ask('Why?')
    expect(store.turns[0]).toMatchObject({ state: 'error', error: '503: Ask is off' })
  })

  it('ends in error when the stream closes without saying how the turn ended', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    stream.emit(selection('answer'))
    stream.end()
    await asking
    expect(store.turns[0]).toMatchObject({ state: 'error', error: null })
  })
})

describe('stop', () => {
  it('aborts the stream and keeps what was received', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    const [turn] = store.turns
    stream.emit(selection('answer'))
    stream.emit({ event: 'delta', data: { text: 'Because' } })

    store.stop()
    await asking

    expect(stream.signal?.aborted).toBe(true)
    expect(turn).toMatchObject({ state: 'done', stopped: true, answer: 'Because', error: null })
    expect(store.running).toBe(false)
    // What the backend still sends is not ours any more.
    stream.emit({ event: 'delta', data: { text: ' it is' } })
    expect(turn.answer).toBe('Because')
  })

  it('lets another question be asked right after', async () => {
    const store = await standOn()
    openStream()
    const first = store.ask('One?')
    store.stop()
    await first
    const stream = openStream()
    const second = store.ask('Two?')
    expect(store.turns.map((turn) => turn.question)).toEqual(['One?', 'Two?'])
    stream.emit(done())
    stream.end()
    await second
  })
})

describe('what is asked', () => {
  it('asks inside a section, and names the sections to read as well', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?', {
      scope: { ref: '#/texts/41', title: '6.2 Main results' },
      alsoRead: ['#/texts/12', '#/texts/12', '#/texts/30'],
    })
    const [turn] = store.turns

    expect(stream.request).toEqual({
      question: 'Why?',
      scopeRef: '#/texts/41',
      alsoRead: ['#/texts/12', '#/texts/30'],
    })
    expect(turn.scope).toEqual({ ref: '#/texts/41', title: '6.2 Main results' })
    expect(turn.alsoRead).toEqual(['#/texts/12', '#/texts/30'])

    // The backend names the section it kept.
    stream.emit(selection('answer', { scope: { ref: '#/texts/40', title: '6 Experiments' } }))
    expect(turn.scope).toEqual({ ref: '#/texts/40', title: '6 Experiments' })
    stream.emit(done())
    stream.end()
    await asking
  })

  it('takes one question at a time, and none that is blank', async () => {
    const store = await standOn()
    await store.ask('   ')
    expect(streamAsk).not.toHaveBeenCalled()

    const stream = openStream()
    const asking = store.ask('One?')
    await store.ask('Two?')
    expect(streamAsk).toHaveBeenCalledTimes(1)
    expect(store.turns).toHaveLength(1)
    stream.emit(done())
    stream.end()
    await asking
  })

  it('asks nothing before it stands on an analysis', async () => {
    const store = useAskStore()
    await store.ask('Why?')
    expect(streamAsk).not.toHaveBeenCalled()
    expect(store.turns).toEqual([])
  })
})

describe('the thread', () => {
  const stored: AskMessage[] = [
    {
      id: 'u1',
      role: 'user',
      content: 'What is the mean?',
      createdAt: '2026-12-09T10:00:00Z',
      scope: { ref: '#/texts/41', title: '6.2 Main results' },
    },
    {
      id: 'm1',
      role: 'assistant',
      content: 'The mean is 4.21 ⟦1⟧.',
      createdAt: '2026-12-09T10:00:04Z',
      level: 'answer',
      found: true,
      confidence: 'ok',
      sectionCount: 31,
      candidates: CANDIDATES,
      reads: [READ],
      citations: [{ ...CITATION, n: 2 }, CITATION],
      sources: SOURCES,
      modelId: 'qwen3:4b',
      appliedSequence: 4,
      stale: false,
    },
  ]

  it('is read as turns: each question with its answer', async () => {
    const store = await standOn('a1', stored)
    expect(fetchAskThread).toHaveBeenCalledWith('a1')
    expect(store.turns).toHaveLength(1)
    expect(store.turns[0]).toMatchObject({
      id: 'm1',
      messageId: 'm1',
      question: 'What is the mean?',
      scope: { ref: '#/texts/41', title: '6.2 Main results' },
      state: 'done',
      level: 'answer',
      found: true,
      answer: 'The mean is 4.21 ⟦1⟧.',
      modelId: 'qwen3:4b',
      stale: false,
    })
    expect(store.turns[0].citations.map((citation) => citation.n)).toEqual([1, 2])
    expect(store.activeTurn?.id).toBe('m1')
  })

  it('skips a question left without its answer', () => {
    const [question, answer] = stored
    const turns = turnsFromThread([question, { ...question, id: 'u2', content: 'Again?' }, answer])
    expect(turns.map((turn) => turn.question)).toEqual(['Again?'])
  })

  it('is read once for the analysis on screen', async () => {
    const store = await standOn('a1', stored)
    await store.load('a1')
    expect(fetchAskThread).toHaveBeenCalledTimes(1)
  })

  it('says so when it cannot be read, and still takes questions', async () => {
    vi.mocked(fetchAskThread).mockRejectedValueOnce(new Error('500: boom'))
    const store = useAskStore()
    await store.load('a1')
    expect(store.threadError).toBe('500: boom')
    expect(store.loading).toBe(false)

    const stream = openStream()
    const asking = store.ask('Why?')
    expect(store.turns).toHaveLength(1)
    stream.emit(done())
    stream.end()
    await asking
  })

  it('keeps a question asked while it was still being read, after the stored turns', async () => {
    let arrive: (value: { analysisId: string; messages: AskMessage[] }) => void = () => {}
    vi.mocked(fetchAskThread).mockReturnValueOnce(new Promise((resolve) => (arrive = resolve)))
    const store = useAskStore()
    const loading = store.load('a1')
    const stream = openStream()
    const asking = store.ask('Meanwhile?')

    arrive({ analysisId: 'a1', messages: stored })
    await loading
    expect(store.turns.map((turn) => turn.question)).toEqual(['What is the mean?', 'Meanwhile?'])
    stream.emit(done())
    stream.end()
    await asking
  })

  it('is read again in place, to learn which answers a saved edit left behind', async () => {
    const store = await standOn('a1', stored)
    const [question, answer] = stored
    vi.mocked(fetchAskThread).mockResolvedValueOnce({
      analysisId: 'a1',
      messages: [question, { ...answer, stale: true }],
    })
    await store.refresh()
    expect(store.turns).toHaveLength(1)
    expect(store.turns[0]).toMatchObject({ id: 'm1', stale: true })
  })

  it('keeps a turn that failed when the thread is read again: it was never stored', async () => {
    const store = await standOn('a1', stored)
    vi.mocked(streamAsk).mockRejectedValueOnce(new Error('503: Ask is off'))
    await store.ask('Why?')
    expect(store.turns).toHaveLength(2)
    vi.mocked(fetchAskThread).mockResolvedValueOnce({ analysisId: 'a1', messages: stored })
    await store.refresh()
    expect(store.turns.map((turn) => turn.state)).toEqual(['done', 'error'])
    expect(store.turns[1].question).toBe('Why?')
  })

  it('is not read again while a turn runs', async () => {
    const store = await standOn('a1', stored)
    const stream = openStream()
    const asking = store.ask('Why?')
    await store.refresh()
    expect(fetchAskThread).toHaveBeenCalledTimes(1)
    stream.emit(done())
    stream.end()
    await asking
  })
})

describe('clear', () => {
  it('deletes the thread and empties the conversation', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    stream.emit(done())
    stream.end()
    await asking
    store.focusCitation(store.turns[0].id, 1)
    vi.mocked(deleteAskThread).mockResolvedValueOnce()

    await store.clear()

    expect(deleteAskThread).toHaveBeenCalledWith('a1')
    expect(store.turns).toEqual([])
    expect(store.activeTurn).toBeNull()
    expect(store.focus).toBeNull()
  })

  it('stops the turn in flight first', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    vi.mocked(deleteAskThread).mockResolvedValueOnce()
    await store.clear()
    await asking
    expect(stream.signal?.aborted).toBe(true)
    expect(store.turns).toEqual([])
    expect(store.running).toBe(false)
  })

  it('keeps the conversation and says so when the thread cannot be deleted', async () => {
    const store = await standOn()
    const stream = openStream()
    const asking = store.ask('Why?')
    stream.emit(done())
    stream.end()
    await asking
    vi.mocked(deleteAskThread).mockRejectedValueOnce(new Error('500: boom'))

    await store.clear()

    expect(store.turns).toHaveLength(1)
    expect(store.threadError).toBe('500: boom')
  })
})

describe('changing analysis', () => {
  it('starts from the thread of the new one and drops what still streams for the old one', async () => {
    const store = await standOn('a1')
    const stream = openStream()
    const asking = store.ask('About the first?')
    stream.emit(selection('answer'))

    vi.mocked(fetchAskThread).mockResolvedValueOnce({ analysisId: 'a2', messages: [] })
    await store.load('a2')

    expect(stream.signal?.aborted).toBe(true)
    expect(store.analysisId).toBe('a2')
    expect(store.turns).toEqual([])
    // A stream that did not stop in time changes nothing here.
    stream.emit({ event: 'delta', data: { text: 'late' } })
    stream.emit(done({ answer: 'late' }))
    await asking
    await flush()
    expect(store.turns).toEqual([])
    expect(store.running).toBe(false)
  })

  it('drops the thread of the old one when it arrives late', async () => {
    let arrive: (value: { analysisId: string; messages: AskMessage[] }) => void = () => {}
    vi.mocked(fetchAskThread).mockReturnValueOnce(new Promise((resolve) => (arrive = resolve)))
    const store = useAskStore()
    const first = store.load('a1')
    vi.mocked(fetchAskThread).mockResolvedValueOnce({ analysisId: 'a2', messages: [] })
    await store.load('a2')

    arrive({
      analysisId: 'a1',
      messages: [
        { id: 'u1', role: 'user', content: 'Old?', createdAt: '' },
        { id: 'm1', role: 'assistant', content: 'Old.', createdAt: '', level: 'answer' },
      ],
    })
    await first
    expect(store.analysisId).toBe('a2')
    expect(store.turns).toEqual([])
    expect(store.loading).toBe(false)
  })

  it('forgets everything on reset', async () => {
    const store = await standOn()
    openStream()
    const asking = store.ask('Why?')
    store.reset()
    await asking
    expect(store.analysisId).toBeNull()
    expect(store.turns).toEqual([])
  })
})

describe('the turn in view', () => {
  it('is the last one, until a citation of another is pointed at', async () => {
    const store = await standOn('a1', [
      { id: 'u1', role: 'user', content: 'One?', createdAt: '' },
      { id: 'm1', role: 'assistant', content: 'One ⟦1⟧.', createdAt: '', citations: [CITATION] },
      { id: 'u2', role: 'user', content: 'Two?', createdAt: '' },
      { id: 'm2', role: 'assistant', content: 'Two.', createdAt: '' },
    ])
    expect(store.activeTurn?.id).toBe('m2')

    store.focusCitation('m1', 1)
    expect(store.activeTurn?.id).toBe('m1')
    expect(store.focus).toEqual({ turnId: 'm1', n: 1, tick: 1 })
    // The same citation pointed at again still moves the tick.
    store.focusCitation('m1', 1)
    expect(store.focus?.tick).toBe(2)

    // A new question takes the view back.
    const stream = openStream()
    const asking = store.ask('Three?')
    expect(store.activeTurn?.question).toBe('Three?')
    expect(store.focus).toBeNull()
    stream.emit(done())
    stream.end()
    await asking
  })

  it('ignores a turn that is not in the conversation', async () => {
    const store = await standOn()
    store.activate('nope')
    expect(store.activeTurnId).toBeNull()
  })
})
