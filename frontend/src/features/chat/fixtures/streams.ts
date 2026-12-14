/**
 * Event streams for the tests of Chat, each as the frames a turn sends.
 *
 * `BACKEND_STREAMS` are the golden files of the backend, read where its own
 * tests assert them (`document-parser/tests/fixtures/chat_sse/`): the wire
 * format cannot drift between the two. `HANDMADE_STREAMS` are scenarios the
 * backend does not emit yet, written from docs/design/chat-tab.md §7.2 next
 * to this file; each gives way to the backend's file of the same name.
 */
import { createSseParser } from '@/shared/api/sse'
import { applyChatEvent, blankTurn } from '../turnReducer'
import { readChatEvent } from '../turnStream'
import type { ChatEventRecord } from '../events'
import type { ChatTurn } from '../types'

const backend = import.meta.glob<string>(
  '../../../../../document-parser/tests/fixtures/chat_sse/*.sse',
  { query: '?raw', import: 'default', eager: true },
)
const handmade = import.meta.glob<string>('./*.sse', {
  query: '?raw',
  import: 'default',
  eager: true,
})

const nameOf = (path: string): string => path.slice(path.lastIndexOf('/') + 1, -'.sse'.length)
const byName = (files: Record<string, string>): Record<string, string> =>
  Object.fromEntries(Object.entries(files).map(([path, text]) => [nameOf(path), text]))

export const BACKEND_STREAMS: Readonly<Record<string, string>> = byName(backend)
export const HANDMADE_STREAMS: Readonly<Record<string, string>> = byName(handmade)

function textOf(name: string): string {
  const text = HANDMADE_STREAMS[name] ?? BACKEND_STREAMS[name]
  if (text === undefined) throw new Error(`No stream named ${name}`)
  return text
}

/** The numbered events of a stream, in order. */
export function eventsOf(name: string): ChatEventRecord[] {
  return createSseParser()
    .push(textOf(name))
    .map(readChatEvent)
    .filter((record): record is ChatEventRecord => record !== null)
}

/** The turn the first `count` events of a stream build; all of them by default. */
export function turnOf(name: string, count = Infinity): ChatTurn {
  return eventsOf(name).slice(0, count).reduce(applyChatEvent, blankTurn())
}
