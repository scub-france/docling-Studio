/**
 * Event streams for the tests of Chat, each as the frames a turn sends.
 *
 * They are the golden files of the backend, read where its own tests assert
 * them (`document-parser/tests/fixtures/chat_sse/`): `<scenario>.sse` is what
 * the pipeline sends, byte for byte, and `<scenario>.view.json` the turn the
 * server stores for it. Nothing here is written by hand, so the wire format
 * cannot drift between the two sides.
 */
import { createSseParser } from '@/shared/api/sse'
import { applyChatEvent, blankTurn } from '../turnReducer'
import { readChatEvent } from '../turnStream'
import type { ChatEventRecord } from '../events'
import type { ChatTurn } from '../types'

const GOLDEN = '../../../../../document-parser/tests/fixtures/chat_sse'

const nameOf = (path: string, suffix: string): string =>
  path.slice(path.lastIndexOf('/') + 1, -suffix.length)
const byName = <T>(files: Record<string, T>, suffix: string): Record<string, T> =>
  Object.fromEntries(Object.entries(files).map(([path, file]) => [nameOf(path, suffix), file]))

/** What the pipeline sends for each scenario. */
export const STREAMS: Readonly<Record<string, string>> = byName(
  import.meta.glob<string>('../../../../../document-parser/tests/fixtures/chat_sse/*.sse', {
    query: '?raw',
    import: 'default',
    eager: true,
  }),
  '.sse',
)

/** The turn the server stores for each scenario, as a conversation returns it. */
export const STORED_TURNS: Readonly<Record<string, ChatTurn>> = byName(
  import.meta.glob<ChatTurn>('../../../../../document-parser/tests/fixtures/chat_sse/*.view.json', {
    import: 'default',
    eager: true,
  }),
  '.view.json',
)

/** The text of a stream, as the server sends it. */
export function streamOf(name: string): string {
  const text = STREAMS[name]
  if (text === undefined) throw new Error(`No stream named ${name} in ${GOLDEN}`)
  return text
}

/** The numbered events of a stream, in order. */
export function eventsOf(name: string): ChatEventRecord[] {
  return createSseParser()
    .push(streamOf(name))
    .map(readChatEvent)
    .filter((record): record is ChatEventRecord => record !== null)
}

/** The turn the first `count` events of a stream build; all of them by default. */
export function turnOf(name: string, count = Infinity): ChatTurn {
  return eventsOf(name).slice(0, count).reduce(applyChatEvent, blankTurn())
}
