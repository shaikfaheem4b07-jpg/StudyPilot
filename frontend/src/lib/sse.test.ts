import { describe, expect, it } from 'vitest'
import { SseParser } from './sse'

describe('SSE parser', () => {
  it('parses events that arrive in one chunk', () => {
    const parser = new SseParser()
    const events = parser.push('event: meta\ndata: {"mode":"extractive"}\n\nevent: token\ndata: {"text":"Hi"}\n\n')
    expect(events).toEqual([
      { event: 'meta', data: '{"mode":"extractive"}' },
      { event: 'token', data: '{"text":"Hi"}' },
    ])
  })

  it('keeps partial events across chunks, including a split marker', () => {
    const parser = new SseParser()
    expect(parser.push('event: tok')).toEqual([])
    expect(parser.push('en\ndata: {"text":"H')).toEqual([])
    expect(parser.push('i"}\n\nevent: done\ndata: {"message_id":"m1"}\n\n')).toEqual([
      { event: 'token', data: '{"text":"Hi"}' },
      { event: 'done', data: '{"message_id":"m1"}' },
    ])
  })

  it('handles CRLF line endings and comments', () => {
    const parser = new SseParser()
    const events = parser.push(': keep-alive\r\nevent: token\r\ndata: {"text":"a"}\r\n\r\n')
    expect(events).toEqual([{ event: 'token', data: '{"text":"a"}' }])
  })

  it('flushes a final event that has no trailing blank line', () => {
    const parser = new SseParser()
    expect(parser.push('event: done\ndata: {"ok":true}')).toEqual([])
    expect(parser.flush()).toEqual([{ event: 'done', data: '{"ok":true}' }])
  })

  it('joins multiple data lines and ignores blocks without data', () => {
    const parser = new SseParser()
    const events = parser.push('event: note\ndata: one\ndata: two\n\nevent: empty\n\n')
    expect(events).toEqual([{ event: 'note', data: 'one\ntwo' }])
  })
})
