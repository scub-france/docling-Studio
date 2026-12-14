import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BACKEND_STREAMS } from './fixtures/streams'
import { ChatApiError } from './api'
import { BACKOFF_MS, followTurn, readChatEvent, sleep, submitTurn } from './turnStream'
import type { ChatEventRecord } from './events'

const STREAM = BACKEND_STREAMS.one_document
/** The frames of the golden stream, one text each. */
const FRAMES = STREAM.split('\n\n')
  .filter((frame) => frame.trim())
  .map((frame) => `${frame}\n\n`)

function body(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
}

const streamOf = (...chunks: string[]): Response => new Response(body(...chunks), { status: 200 })
const refusal = (status: number, code: string): Response =>
  new Response(JSON.stringify({ detail: code, code }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

const fetchMock = vi.fn<typeof fetch>()
/** The pauses asked for, none of them waited. */
const waits: number[] = []
const noWait = async (ms: number): Promise<void> => {
  waits.push(ms)
}
const afterOf = (call: number): string =>
  new URL(String(fetchMock.mock.calls[call][0]), 'http://studio').searchParams.get('after') ?? ''

beforeEach(() => {
  fetchMock.mockReset()
  waits.length = 0
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

async function follow(after = 0, signal?: AbortSignal) {
  const ids: number[] = []
  const outcome = await followTurn(
    'turn-1',
    after,
    (record: ChatEventRecord) => ids.push(record.id),
    signal,
    noWait,
  )
  return { outcome, ids }
}

describe('readChatEvent', () => {
  it('reads a frame as a numbered event', () => {
    expect(readChatEvent({ id: '3', event: 'answer.delta', data: '{"text":"Hi"}' })).toEqual({
      id: 3,
      event: { event: 'answer.delta', data: { text: 'Hi' } },
    })
  })

  it('gives nothing for a frame without a number, or whose data is not an object', () => {
    expect(readChatEvent({ event: 'answer.delta', data: '{}' })).toBeNull()
    expect(readChatEvent({ id: 'x', event: 'answer.delta', data: '{}' })).toBeNull()
    expect(readChatEvent({ id: '0', event: 'answer.delta', data: '{}' })).toBeNull()
    expect(readChatEvent({ id: '2', event: 'answer.delta', data: '{"text' })).toBeNull()
    expect(readChatEvent({ id: '2', event: 'answer.delta', data: '3' })).toBeNull()
  })

  it('keeps the number of an event it does not know, whatever a prototype holds', () => {
    expect(readChatEvent({ id: '2', event: 'toString', data: '{}' })).toEqual({
      id: 2,
      event: null,
    })
  })
})

describe('followTurn', () => {
  it('hands over every event once, in order, and ends on the last of the turn', async () => {
    fetchMock.mockResolvedValueOnce(streamOf(STREAM))
    const { outcome, ids } = await follow()
    expect(outcome).toBe('ended')
    expect(ids).toEqual([1, 2, 3, 4, 5, 6, 7, 8])
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/chat/turns/turn-1/events?after=0')
    expect(waits).toEqual([])
  })

  it('asks for what follows the events it was given already', async () => {
    fetchMock.mockResolvedValueOnce(streamOf(...FRAMES.slice(5)))
    const { outcome, ids } = await follow(5)
    expect(outcome).toBe('ended')
    expect(ids).toEqual([6, 7, 8])
    expect(afterOf(0)).toBe('5')
  })

  it('skips the heartbeat and reads frames cut anywhere', async () => {
    const text = `: ping\n\n${STREAM}`
    const chunks = text.match(/[\s\S]{1,11}/g) ?? []
    fetchMock.mockResolvedValueOnce(streamOf(...chunks))
    const { outcome, ids } = await follow()
    expect(outcome).toBe('ended')
    expect(ids).toEqual([1, 2, 3, 4, 5, 6, 7, 8])
  })

  it('takes a stream that closed early up again from the last event received', async () => {
    fetchMock
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(0, 3)))
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(3)))
    const { outcome, ids } = await follow()
    expect(outcome).toBe('ended')
    expect(ids).toEqual([1, 2, 3, 4, 5, 6, 7, 8])
    expect(afterOf(1)).toBe('3')
    expect(waits).toEqual([BACKOFF_MS[0]])
  })

  it('drops the events a reconnection replays', async () => {
    fetchMock
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(0, 4)))
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(1)))
    const { ids } = await follow()
    expect(ids).toEqual([1, 2, 3, 4, 5, 6, 7, 8])
  })

  it('reconnects from the last event when one skips a number, and applies nothing after the gap', async () => {
    fetchMock
      .mockResolvedValueOnce(streamOf(FRAMES[0], FRAMES[1], FRAMES[3], FRAMES[4]))
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(2)))
    const { outcome, ids } = await follow()
    expect(outcome).toBe('ended')
    expect(ids).toEqual([1, 2, 3, 4, 5, 6, 7, 8])
    expect(afterOf(1)).toBe('2')
  })

  it('waits longer before each try, five times, then says the stream is lost', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    const { outcome, ids } = await follow()
    expect(outcome).toBe('lost')
    expect(ids).toEqual([])
    expect(waits).toEqual([500, 1000, 2000, 4000, 8000])
    expect(fetchMock).toHaveBeenCalledTimes(6)
  })

  it('starts the pauses over once a try brought something new', async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(0, 2)))
      .mockResolvedValueOnce(new Response(null, { status: 502 }))
      .mockResolvedValueOnce(streamOf(...FRAMES.slice(2)))
    const { outcome } = await follow()
    expect(outcome).toBe('ended')
    expect(waits).toEqual([500, 1000, 500, 1000])
  })

  it('says the turn is gone on 410, and on 404, without trying again', async () => {
    fetchMock.mockResolvedValueOnce(refusal(410, 'turn_finished'))
    expect((await follow()).outcome).toBe('gone')
    fetchMock.mockResolvedValueOnce(refusal(404, 'turn_not_found'))
    expect((await follow()).outcome).toBe('gone')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(waits).toEqual([])
  })

  it('stops when the caller stops listening, and tries nothing more', async () => {
    const controller = new AbortController()
    fetchMock.mockImplementationOnce(async (_url, init) => {
      controller.abort()
      init?.signal?.throwIfAborted()
      return streamOf(STREAM)
    })
    const { outcome, ids } = await follow(0, controller.signal)
    expect(outcome).toBe('aborted')
    expect(ids).toEqual([])
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('stops during a pause between two tries', async () => {
    const controller = new AbortController()
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    const outcome = await followTurn(
      'turn-1',
      0,
      () => {},
      controller.signal,
      (ms, signal) => {
        controller.abort()
        return sleep(ms, signal)
      },
    )
    expect(outcome).toBe('aborted')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('never calls cancel: closing the stream does nothing to the turn', async () => {
    fetchMock.mockResolvedValueOnce(streamOf(STREAM))
    await follow()
    expect(fetchMock.mock.calls.every(([url]) => !String(url).includes('/cancel'))).toBe(true)
  })
})

describe('submitTurn', () => {
  const accepted = (status: number): Response =>
    new Response(JSON.stringify({ turn: { id: 'turn-1', lastEventId: 1 } }), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })

  it('posts the question under the id the client made', async () => {
    fetchMock.mockResolvedValueOnce(accepted(201))
    const turn = await submitTurn('conv-1', 'turn-1', 'Why?', noWait)
    expect(turn).toMatchObject({ id: 'turn-1' })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/chat/conversations/conv-1/turns')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(String(init?.body))).toEqual({ turnId: 'turn-1', question: 'Why?' })
  })

  it('sends the same request again when the network fails: the same id, so nothing starts twice', async () => {
    fetchMock
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(accepted(200))
    await submitTurn('conv-1', 'turn-1', 'Why?', noWait)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(fetchMock.mock.calls[1][1]?.body).toBe(fetchMock.mock.calls[0][1]?.body)
    expect(waits).toEqual([500])
  })

  it('throws a refusal of the server at once, with its code', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({ detail: 'A turn runs', code: 'turn_running', runningTurnId: 'turn-0' }),
        { status: 409, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    const error = await submitTurn('conv-1', 'turn-1', 'Why?', noWait).catch((e) => e)
    expect(error).toBeInstanceOf(ChatApiError)
    expect(error).toMatchObject({ status: 409, code: 'turn_running' })
    expect(error.body.runningTurnId).toBe('turn-0')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('gives up after its tries when the network stays down', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(submitTurn('conv-1', 'turn-1', 'Why?', noWait)).rejects.toThrow('Failed to fetch')
    expect(fetchMock).toHaveBeenCalledTimes(4)
  })
})
