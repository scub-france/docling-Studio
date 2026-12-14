import { afterEach, describe, expect, it, vi } from 'vitest'
import { deleteAskThread, fetchAskThread, streamAsk, toAskEvent } from './api'
import type { AskEvent } from './types'

const frame = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`

/** A response whose body arrives in the given chunks. */
function streamOf(chunks: string[], init: ResponseInit = {}): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(body, {
    status: 200,
    headers: { 'content-type': 'text/event-stream' },
    ...init,
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('toAskEvent', () => {
  it('parses the data of a known event', () => {
    expect(toAskEvent({ event: 'round', data: '{"round":2}' })).toEqual({
      event: 'round',
      data: { round: 2 },
    })
  })

  it('drops an event Ask does not know, and data that is not JSON', () => {
    expect(toAskEvent({ event: 'ping', data: '{}' })).toBeNull()
    expect(toAskEvent({ event: 'delta', data: '{"text":' })).toBeNull()
  })
})

describe('streamAsk', () => {
  it('posts the question to the analysis and hands over the events as they arrive', async () => {
    const text =
      frame('selection', { messageId: 'm1', level: 'answer' }) + frame('delta', { text: 'Hi' })
    // The stream is cut in the middle of the second frame.
    const cut = text.length - 9
    const fetchMock = vi.fn().mockResolvedValue(streamOf([text.slice(0, cut), text.slice(cut)]))
    vi.stubGlobal('fetch', fetchMock)
    const events: AskEvent[] = []

    await streamAsk('a/1', { question: 'Why?', scopeRef: '#/texts/4' }, (event) =>
      events.push(event),
    )

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/analyses/a%2F1/ask')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ question: 'Why?', scopeRef: '#/texts/4' })
    expect(events).toEqual([
      { event: 'selection', data: { messageId: 'm1', level: 'answer' } },
      { event: 'delta', data: { text: 'Hi' } },
    ])
  })

  it('reads a character cut between two chunks, and a last frame without its blank line', async () => {
    const bytes = new TextEncoder().encode('event: delta\ndata: {"text":"é"}')
    const split = bytes.length - 3
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, split))
        controller.enqueue(bytes.slice(split))
        controller.close()
      },
    })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(body)))
    const events: AskEvent[] = []
    await streamAsk('a1', { question: 'q' }, (event) => events.push(event))
    expect(events).toEqual([{ event: 'delta', data: { text: 'é' } }])
  })

  it('rejects with the reason the backend gave before the stream opened', async () => {
    const refusal = new Response(JSON.stringify({ detail: 'Ask is off' }), {
      status: 503,
      headers: { 'content-type': 'application/json' },
    })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(refusal))
    await expect(streamAsk('a1', { question: 'q' }, () => {})).rejects.toThrow('503: Ask is off')
  })

  it('rejects with the status when the refusal says nothing', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('nope', { status: 409 })))
    await expect(streamAsk('a1', { question: 'q' }, () => {})).rejects.toThrow('API error: 409')
  })

  it('stops reading when aborted: nothing more is handed over', async () => {
    const controller = new AbortController()
    const encoder = new TextEncoder()
    let push: (text: string) => void = () => {}
    const body = new ReadableStream<Uint8Array>({
      start(stream) {
        push = (text) => stream.enqueue(encoder.encode(text))
        controller.signal.addEventListener('abort', () =>
          stream.error(new DOMException('Aborted', 'AbortError')),
        )
      },
    })
    const fetchMock = vi.fn().mockResolvedValue(new Response(body))
    vi.stubGlobal('fetch', fetchMock)
    const events: AskEvent[] = []

    const reading = streamAsk(
      'a1',
      { question: 'q' },
      (event) => events.push(event),
      controller.signal,
    )
    push(frame('delta', { text: 'one' }))
    await vi.waitFor(() => expect(events).toHaveLength(1))
    controller.abort()

    await expect(reading).rejects.toMatchObject({ name: 'AbortError' })
    expect(fetchMock.mock.calls[0][1].signal).toBe(controller.signal)
    expect(events).toEqual([{ event: 'delta', data: { text: 'one' } }])
  })
})

describe('the thread', () => {
  it('is read and deleted on the analysis id', async () => {
    const thread = { analysisId: 'a1', messages: [] }
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(thread), { status: 200 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)

    expect(await fetchAskThread('a1')).toEqual(thread)
    await deleteAskThread('a1')

    expect(fetchMock.mock.calls[0][0]).toBe('/api/analyses/a1/ask/thread')
    expect(fetchMock.mock.calls[1][0]).toBe('/api/analyses/a1/ask/thread')
    expect(fetchMock.mock.calls[1][1].method).toBe('DELETE')
  })
})
