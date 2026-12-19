import { apiFetch, apiFetchResponse, readApiError } from '@/shared/api/http'
import { createLineSplitter, readTextStream } from '@/shared/api/textStream'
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
  const lines = createLineSplitter()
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
      for (const line of lines.push(chunk)) readLine(line, frames)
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
  const response = await apiFetchResponse(base(analysisId), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(request),
    signal,
  })
  if (!response.ok) throw await readApiError(response)
  if (!response.body) throw new Error('The answer came without a stream')

  const parser = createSseParser()
  const emit = (chunk: string): void => {
    for (const frame of parser.push(chunk)) {
      const event = toAskEvent(frame)
      if (event) onEvent(event)
    }
  }
  await readTextStream(response.body, emit)
  // A last frame without its blank line still counts.
  emit('\n\n')
}
