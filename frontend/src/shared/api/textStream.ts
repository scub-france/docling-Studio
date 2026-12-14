/**
 * Reading a text body as it arrives (Ask's events, a model download). A
 * chunk can stop anywhere, even inside a character or a line: what is not
 * finished waits for the next chunk.
 */

/**
 * Cuts text that arrives in chunks into lines. A line ends at LF, CRLF or CR,
 * as in a `text/event-stream`; a CRLF cut between two chunks counts once.
 */
export function createLineSplitter() {
  let pending = ''
  let afterCr = false
  return {
    /** The lines this chunk completes, in order. */
    push(chunk: string): string[] {
      if (!chunk) return []
      // A CRLF cut in two: the CR ended its line with the chunk before.
      const text = afterCr && chunk.startsWith('\n') ? chunk.slice(1) : chunk
      afterCr = chunk.endsWith('\r')
      const lines = (pending + text).split(/\r\n|\n|\r/)
      // The last piece is a line that has not ended yet.
      pending = lines.pop() ?? ''
      return lines
    },
    /** The last line, when the text ends without a line end. */
    end(): string[] {
      const last = pending
      pending = ''
      afterCr = false
      return last ? [last] : []
    },
  }
}

/**
 * Decode a byte stream and hand over its text chunk by chunk. A character
 * cut between two chunks is handed over whole, with the second.
 */
export async function readTextStream(
  body: ReadableStream<Uint8Array>,
  onText: (text: string) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      onText(decoder.decode(value, { stream: true }))
    }
    const rest = decoder.decode()
    if (rest) onText(rest)
  } finally {
    reader.releaseLock?.()
  }
}

/** Hand over each line of a byte stream once it ends; the last one even without its line end. */
export async function readTextLines(
  body: ReadableStream<Uint8Array>,
  onLine: (line: string) => void,
): Promise<void> {
  const splitter = createLineSplitter()
  await readTextStream(body, (text) => splitter.push(text).forEach(onLine))
  splitter.end().forEach(onLine)
}
