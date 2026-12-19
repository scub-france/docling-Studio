import { describe, expect, it } from 'vitest'
import { createLineSplitter, readTextLines, readTextStream } from './textStream'

/** A byte stream that delivers the given pieces one by one. */
function streamOf(pieces: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const piece of pieces) controller.enqueue(piece)
      controller.close()
    },
  })
}

const encode = (text: string) => new TextEncoder().encode(text)

describe('createLineSplitter', () => {
  it('gives the lines a chunk completes, and keeps the rest for the next', () => {
    const lines = createLineSplitter()
    expect(lines.push('one\ntw')).toEqual(['one'])
    expect(lines.push('o\n')).toEqual(['two'])
    expect(lines.push('')).toEqual([])
    expect(lines.end()).toEqual([])
  })

  it('reads LF, CRLF and CR, even a CRLF cut between two chunks', () => {
    const lines = createLineSplitter()
    expect(lines.push('a\r')).toEqual(['a'])
    expect(lines.push('\nb\r\nc\rd')).toEqual(['b', 'c'])
    expect(lines.end()).toEqual(['d'])
  })
})

describe('readTextStream', () => {
  it('hands over a character cut between two chunks whole', async () => {
    const bytes = encode('é à')
    const texts: string[] = []
    await readTextStream(streamOf([bytes.slice(0, 1), bytes.slice(1)]), (text) => texts.push(text))
    expect(texts.join('')).toBe('é à')
    expect(texts[0]).toBe('')
  })

  it('lets go of the stream once read', async () => {
    const body = streamOf([encode('x')])
    await readTextStream(body, () => {})
    expect(body.locked).toBe(false)
  })
})

describe('readTextLines', () => {
  it('hands over every line once, the last one even without its line end', async () => {
    const text = '{"status":"pulling"}\n{"status":"success"}'
    const bytes = encode(text)
    for (const size of [1, 3, 7, 64]) {
      const pieces: Uint8Array[] = []
      for (let at = 0; at < bytes.length; at += size) pieces.push(bytes.slice(at, at + size))
      const lines: string[] = []
      await readTextLines(streamOf(pieces), (line) => lines.push(line))
      expect(lines).toEqual(['{"status":"pulling"}', '{"status":"success"}'])
    }
  })
})
