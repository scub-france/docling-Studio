/**
 * What the Chat API answers, for the tests: a stream that can be fed frame
 * by frame, and a conversation as `GET /api/chat/conversations/{id}` returns it.
 */
import type { ChatTurn, ConversationDetail, WireTurn } from '../types'
import { BACKEND_STREAMS, HANDMADE_STREAMS } from './streams'

/** The frames of a stream, each as the text the server sends; comments left out. */
export function framesOf(name: string): string[] {
  const text = HANDMADE_STREAMS[name] ?? BACKEND_STREAMS[name]
  return text
    .split('\n\n')
    .filter((frame) => frame.startsWith('id:'))
    .map((frame) => `${frame}\n\n`)
}

/** An event stream the test writes to while the page reads it. */
export function openStream(): { response: Response; send(...frames: string[]): void; end(): void } {
  const encoder = new TextEncoder()
  let controller!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({
    start(started) {
      controller = started
    },
  })
  return {
    response: new Response(body, { status: 200 }),
    send: (...frames) => frames.forEach((frame) => controller.enqueue(encoder.encode(frame))),
    end: () => controller.close(),
  }
}

/** A stream that sends its frames and closes. */
export function closedStream(...frames: string[]): Response {
  const stream = openStream()
  stream.send(...frames)
  stream.end()
  return stream.response
}

/** A turn as the API returns it: through JSON, as it travels. */
export const asWire = (turn: ChatTurn): WireTurn => JSON.parse(JSON.stringify(turn)) as WireTurn

export function conversationOf(
  turns: ChatTurn[],
  over: Partial<ConversationDetail> = {},
): ConversationDetail {
  const running = turns.find((turn) => turn.status === 'running')
  const last = turns[turns.length - 1]
  return {
    id: last?.conversationId ?? 'conv-1',
    title: turns[0]?.question ?? '',
    perimeter: { kind: last?.perimeter.kind ?? 'library', tag: null, documentId: null },
    perimeterLabel: last?.perimeter.label ?? '',
    createdAt: '2026-12-14T09:00:00Z',
    updatedAt: '2026-12-14T09:00:00Z',
    runningTurnId: running?.id ?? null,
    turns: turns.map(asWire),
    ...over,
  }
}
