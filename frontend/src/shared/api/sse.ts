import { createLineSplitter } from './textStream'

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
