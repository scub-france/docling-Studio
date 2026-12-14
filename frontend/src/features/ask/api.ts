import { apiFetch, readApiError } from '@/shared/api/http'
import { createSseParser, type SseFrame } from '@/shared/api/sse'
import { readTextStream } from '@/shared/api/textStream'
import type { AskEvent, AskRequest, AskThread } from './types'

const base = (analysisId: string) => `/api/analyses/${encodeURIComponent(analysisId)}/ask`

export function fetchAskThread(analysisId: string): Promise<AskThread> {
  return apiFetch<AskThread>(`${base(analysisId)}/thread`)
}

export async function deleteAskThread(analysisId: string): Promise<void> {
  await apiFetch(`${base(analysisId)}/thread`, { method: 'DELETE' })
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
  const response = await fetch(base(analysisId), {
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
