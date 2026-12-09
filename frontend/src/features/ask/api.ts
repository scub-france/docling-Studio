import { apiFetch } from '@/shared/api/http'
import type { AskEvent, AskRequest, AskThread } from './types'

const base = (analysisId: string) => `/api/analyses/${encodeURIComponent(analysisId)}/ask`

export function fetchAskThread(analysisId: string): Promise<AskThread> {
  return apiFetch<AskThread>(`${base(analysisId)}/thread`)
}

export async function deleteAskThread(analysisId: string): Promise<void> {
  await apiFetch(`${base(analysisId)}/thread`, { method: 'DELETE' })
}

/** One frame of a `text/event-stream`: its event name and its data, still text. */
export interface SseFrame {
  event: string
  data: string
}

/**
 * Cuts a `text/event-stream` into frames. The text arrives in chunks that
 * split anywhere, in the middle of a line or of a frame: what is not finished
 * waits for the next chunk. A frame ends at a blank line; comment lines (`:`)
 * and unknown fields are skipped.
 */
export function createSseParser() {
  let pending = ''
  let afterCr = false
  let event = ''
  let data: string[] = []

  function readLine(line: string, frames: SseFrame[]): void {
    if (line === '') {
      if (data.length) frames.push({ event: event || 'message', data: data.join('\n') })
      event = ''
      data = []
      return
    }
    if (line.startsWith(':')) return
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    let value = colon < 0 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
  }

  return {
    /** The frames this chunk completes, in order. */
    push(chunk: string): SseFrame[] {
      const frames: SseFrame[] = []
      if (!chunk) return frames
      // A CRLF cut in two: the CR ended its line with the chunk before.
      const text = afterCr && chunk.startsWith('\n') ? chunk.slice(1) : chunk
      afterCr = chunk.endsWith('\r')
      const lines = (pending + text).split(/\r\n|\n|\r/)
      // The last piece is a line that has not ended yet.
      pending = lines.pop() ?? ''
      for (const line of lines) readLine(line, frames)
      return frames
    },
  }
}

const EVENTS: ReadonlySet<string> = new Set([
  'selection',
  'read',
  'round',
  'delta',
  'citation',
  'sources',
  'done',
  'error',
])

/** A frame as an Ask event; null for a frame Ask does not know, or whose data is not JSON. */
export function toAskEvent(frame: SseFrame): AskEvent | null {
  if (!EVENTS.has(frame.event)) return null
  try {
    return { event: frame.event, data: JSON.parse(frame.data) } as AskEvent
  } catch {
    return null
  }
}

/** What the backend said before the stream opened: the `detail` of its JSON, else the status. */
async function readRefusal(response: Response): Promise<string> {
  try {
    const body = await response.json()
    if (typeof body?.detail === 'string') return `${response.status}: ${body.detail}`
  } catch {
    // Not JSON: the status says enough.
  }
  return `API error: ${response.status}`
}

/**
 * Ask a question about an analysis and hand over the events of the turn as
 * they arrive. Resolves when the stream ends; rejects when the backend
 * refuses the question (404, 409, 422, 503), when the network fails, or with
 * an `AbortError` when `signal` aborts.
 */
export async function streamAsk(
  analysisId: string,
  request: AskRequest,
  onEvent: (event: AskEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(base(analysisId), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(request),
    signal,
  })
  if (!response.ok) throw new Error(await readRefusal(response))
  if (!response.body) throw new Error('The answer came without a stream')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const parser = createSseParser()
  const emit = (chunk: string): void => {
    for (const frame of parser.push(chunk)) {
      const event = toAskEvent(frame)
      if (event) onEvent(event)
    }
  }
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      emit(decoder.decode(value, { stream: true }))
    }
    // A last frame without its blank line still counts.
    emit(`${decoder.decode()}\n\n`)
  } finally {
    reader.releaseLock?.()
  }
}
