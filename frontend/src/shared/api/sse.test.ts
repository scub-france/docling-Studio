import { describe, expect, it } from 'vitest'
import { createSseParser } from './sse'

const frame = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`

describe('createSseParser', () => {
  it('reads a frame: its event and its data', () => {
    const parser = createSseParser()
    expect(parser.push('event: delta\ndata: {"text":"Hi"}\n\n')).toEqual([
      { event: 'delta', data: '{"text":"Hi"}' },
    ])
  })

  it('reads several frames arriving in one chunk, in order', () => {
    const parser = createSseParser()
    const frames = parser.push(frame('read', { ref: '#/texts/1' }) + frame('delta', { text: 'a' }))
    expect(frames.map((item) => item.event)).toEqual(['read', 'delta'])
  })

  it('waits for the rest of a frame cut anywhere: in a name, in the data, before the blank line', () => {
    const parser = createSseParser()
    expect(parser.push('eve')).toEqual([])
    expect(parser.push('nt: delta\nda')).toEqual([])
    expect(parser.push('ta: {"text":"Bon')).toEqual([])
    expect(parser.push('jour"}\n')).toEqual([])
    expect(parser.push('\n')).toEqual([{ event: 'delta', data: '{"text":"Bonjour"}' }])
  })

  it('gives every frame once, whatever the size of the chunks', () => {
    const text =
      frame('selection', { level: 'answer' }) + frame('delta', { text: 'é à' }) + frame('done', {})
    for (const size of [1, 2, 3, 7, 64]) {
      const parser = createSseParser()
      const frames = []
      for (let at = 0; at < text.length; at += size)
        frames.push(...parser.push(text.slice(at, at + size)))
      expect(frames.map((item) => item.event)).toEqual(['selection', 'delta', 'done'])
      expect(JSON.parse(frames[1].data)).toEqual({ text: 'é à' })
    }
  })

  it('reads CRLF line ends, even when a chunk stops between the CR and the LF', () => {
    const parser = createSseParser()
    expect(parser.push('event: delta\r')).toEqual([])
    expect(parser.push('\ndata: {"text":"x"}\r\n\r')).toEqual([
      { event: 'delta', data: '{"text":"x"}' },
    ])
    expect(parser.push('\nevent: done\r\ndata: {}\r\n\r\n')).toEqual([
      { event: 'done', data: '{}' },
    ])
  })

  it('skips comments and unknown fields, joins the lines of a data, and names a bare frame "message"', () => {
    const parser = createSseParser()
    expect(parser.push(': keep-alive\n\nretry: 10\ndata: a\ndata: b\n\n')).toEqual([
      { event: 'message', data: 'a\nb' },
    ])
  })

  it('reads the id of a frame, and gives none to a frame that has none', () => {
    const parser = createSseParser()
    const frames = parser.push('id: 4\nevent: delta\ndata: {}\n\nevent: done\ndata: {}\n\n')
    expect(frames).toEqual([
      { event: 'delta', data: '{}', id: '4' },
      { event: 'done', data: '{}' },
    ])
    expect('id' in frames[1]).toBe(false)
  })

  it('does not carry the id of a comment-only block into the next frame', () => {
    const parser = createSseParser()
    expect(parser.push(': ping\n\nid: 7\nevent: delta\ndata: {}\n\n')).toEqual([
      { event: 'delta', data: '{}', id: '7' },
    ])
  })
})
