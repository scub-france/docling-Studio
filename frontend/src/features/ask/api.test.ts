import { afterEach, describe, expect, it, vi } from 'vitest'
import { createSseParser, deleteAskThread, fetchAskThread, streamAsk, toAskEvent } from './api'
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

describe('createSseParser', () => {
  it('reads a frame: its event and its data', () => {
    const parser = createSseParser()
    expect(parser.push('event: delta\ndata: {"text":"Hi"}\n\n')).toEqual([
      { event: 'delta', data: '{"text":"Hi"}' },
    ])
  })

  it('reads several frames arriving in one chunk, in order', () => {
    const parser = createSseParser()
    const frames = parser.push(frame('read', { ref: '#/texts/1' }) + frame('delta', { text: 'a' }))
    expect(frames.map((item) => item.event)).toEqual(['read', 'delta'])
  })

  it('waits for the rest of a frame cut anywhere: in a name, in the data, before the blank line', () => {
    const parser = createSseParser()
    expect(parser.push('eve')).toEqual([])
    expect(parser.push('nt: delta\nda')).toEqual([])
    expect(parser.push('ta: {"text":"Bon')).toEqual([])
    expect(parser.push('jour"}\n')).toEqual([])
    expect(parser.push('\n')).toEqual([{ event: 'delta', data: '{"text":"Bonjour"}' }])
  })

  it('gives every frame once, whatever the size of the chunks', () => {
    const text =
      frame('selection', { level: 'answer' }) + frame('delta', { text: 'é à' }) + frame('done', {})
    for (const size of [1, 2, 3, 7, 64]) {
      const parser = createSseParser()
      const frames = []
      for (let at = 0; at < text.length; at += size)
        frames.push(...parser.push(text.slice(at, at + size)))
      expect(frames.map((item) => item.event)).toEqual(['selection', 'delta', 'done'])
      expect(JSON.parse(frames[1].data)).toEqual({ text: 'é à' })
    }
  })

  it('reads CRLF line ends, even when a chunk stops between the CR and the LF', () => {
    const parser = createSseParser()
    expect(parser.push('event: delta\r')).toEqual([])
    expect(parser.push('\ndata: {"text":"x"}\r\n\r')).toEqual([
      { event: 'delta', data: '{"text":"x"}' },
    ])
    expect(parser.push('\nevent: done\r\ndata: {}\r\n\r\n')).toEqual([
      { event: 'done', data: '{}' },
    ])
  })

  it('skips comments and unknown fields, joins the lines of a data, and names a bare frame "message"', () => {
    const parser = createSseParser()
    expect(parser.push(': keep-alive\n\nid: 4\nretry: 10\ndata: a\ndata: b\n\n')).toEqual([
      { event: 'message', data: 'a\nb' },
    ])
  })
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
