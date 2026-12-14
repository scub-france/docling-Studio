/**
 * The transport of a turn. A turn runs on the server whoever listens: this
 * module asks it (a POST that can be sent again without starting twice),
 * follows its events, and takes the stream up again where it was cut.
 * Nothing here knows what an event means.
 */
import type { SseFrame } from '@/shared/api/sse'
import { createSseParser } from '@/shared/api/sse'
import { readTextStream } from '@/shared/api/textStream'
import { ChatApiError, openTurnEvents, startTurn } from './api'
import { CHAT_EVENT_NAMES, type ChatEvent, type ChatEventRecord } from './events'
import type { WireTurn } from './types'

/** How long to wait before each new try, in milliseconds. */
export const BACKOFF_MS: readonly number[] = [500, 1000, 2000, 4000, 8000]

const TERMINAL: ReadonlySet<string> = new Set(['turn.completed', 'turn.failed', 'turn.cancelled'])

export type Wait = (ms: number, signal?: AbortSignal) => Promise<void>

/** Resolves after `ms`; rejects with an `AbortError` when `signal` aborts first. */
export const sleep: Wait = (ms, signal) =>
  new Promise((resolve, reject) => {
    const abort = (): void => {
      clearTimeout(timer)
      reject(new DOMException('Aborted', 'AbortError'))
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', abort)
      resolve()
    }, ms)
    if (signal?.aborted) abort()
    else signal?.addEventListener('abort', abort, { once: true })
  })

const isAbort = (error: unknown): boolean =>
  error instanceof DOMException && error.name === 'AbortError'

/**
 * A frame as a numbered event. Null for a frame without a number, or whose
 * data is not an object: nothing can be counted from it. An event of a name
 * this client does not know keeps its number and loses its data.
 */
export function readChatEvent(frame: SseFrame): ChatEventRecord | null {
  const id = Number(frame.id)
  if (!frame.id || !Number.isInteger(id) || id < 1) return null
  if (!Object.hasOwn(CHAT_EVENT_NAMES, frame.event)) return { id, event: null }
  try {
    const data: unknown = JSON.parse(frame.data)
    if (!data || typeof data !== 'object') return null
    return { id, event: { event: frame.event, data } as ChatEvent }
  } catch {
    return null
  }
}

/**
 * How following a turn ended:
 * - `ended`: its last event was received;
 * - `gone`: the turn is over and the server dropped its events (410), or it
 *   no longer exists (404): read the conversation instead;
 * - `lost`: the stream could not be kept after every try; the turn may still run;
 * - `aborted`: the caller stopped listening.
 */
export type FollowOutcome = 'ended' | 'gone' | 'lost' | 'aborted'

type Pass = 'ended' | 'gone' | 'cut'

/**
 * Follow the events of a turn numbered above `after`, each handed over once
 * and in order. An event already received is dropped; one that skips a
 * number cuts the connection, which is opened again from the last one
 * received. A stream that closes before the last event of the turn is taken
 * up again after a pause (`BACKOFF_MS`); a try that brought something new
 * starts the pauses over. Stopping to listen does nothing to the turn.
 */
export async function followTurn(
  turnId: string,
  after: number,
  onEvent: (record: ChatEventRecord) => void,
  signal?: AbortSignal,
  wait: Wait = sleep,
): Promise<FollowOutcome> {
  let cursor = after
  let ended = false

  /** One connection, read until it closes, is cut, or the turn ends. */
  async function listen(): Promise<Pass> {
    const cut = new AbortController()
    const stop = (): void => cut.abort()
    signal?.addEventListener('abort', stop, { once: true })
    try {
      const response = await openTurnEvents(turnId, cursor, cut.signal)
      if (response.status === 410 || response.status === 404) return 'gone'
      if (!response.ok || !response.body) return 'cut'
      const parser = createSseParser()
      await readTextStream(response.body, (text) => {
        for (const frame of parser.push(text)) {
          const record = readChatEvent(frame)
          if (ended || cut.signal.aborted || !record || record.id <= cursor) continue
          if (record.id !== cursor + 1) {
            // A number was skipped: what follows cannot be applied.
            cut.abort()
            return
          }
          cursor = record.id
          onEvent(record)
          ended = TERMINAL.has(frame.event)
        }
      })
      return ended ? 'ended' : 'cut'
    } catch (error) {
      if (signal?.aborted) throw error
      // The network failed, or the connection was cut on a gap.
      return ended ? 'ended' : 'cut'
    } finally {
      signal?.removeEventListener('abort', stop)
    }
  }

  try {
    let tries = 0
    for (;;) {
      if (signal?.aborted) return 'aborted'
      const before = cursor
      const pass = await listen()
      if (pass !== 'cut') return pass
      if (cursor > before) tries = 0
      if (tries >= BACKOFF_MS.length) return 'lost'
      await wait(BACKOFF_MS[tries], signal)
      tries += 1
    }
  } catch (error) {
    if (signal?.aborted || isAbort(error)) return 'aborted'
    throw error
  }
}

/** Tries of a question the network did not carry, after the first. */
const SUBMIT_RETRIES = 3

/**
 * Ask a question as the turn `turnId`. When the network fails, the same
 * request is sent again: the server starts a turn id once, so a request that
 * did arrive is not asked twice. A refusal of the server is thrown at once.
 */
export async function submitTurn(
  conversationId: string,
  turnId: string,
  question: string,
  wait: Wait = sleep,
): Promise<WireTurn> {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await startTurn(conversationId, turnId, question)
    } catch (error) {
      if (error instanceof ChatApiError || attempt >= SUBMIT_RETRIES) throw error
      await wait(BACKOFF_MS[attempt])
    }
  }
}
