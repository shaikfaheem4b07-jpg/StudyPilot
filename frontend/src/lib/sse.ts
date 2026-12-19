/**
 * Small Server-Sent Events parser for the chat stream.
 *
 * The backend sends `event: <name>` and one `data:` JSON line per event,
 * separated by a blank line. This parser accepts chunks that split anywhere,
 * including in the middle of a line or an event.
 */

export interface SseMessage {
  event: string
  data: string
}

function parseBlock(block: string): SseMessage | null {
  const dataLines: string[] = []
  let event = 'message'
  for (const line of block.split('\n')) {
    if (!line || line.startsWith(':')) {
      continue
    }
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) {
      value = value.slice(1)
    }
    if (field === 'event') {
      event = value
    } else if (field === 'data') {
      dataLines.push(value)
    }
  }
  if (dataLines.length === 0) {
    return null
  }
  return { event, data: dataLines.join('\n') }
}

export class SseParser {
  private buffer = ''

  push(chunk: string): SseMessage[] {
    this.buffer = (this.buffer + chunk).replace(/\r\n/g, '\n')
    return this.drain(false)
  }

  flush(): SseMessage[] {
    return this.drain(true)
  }

  private drain(final: boolean): SseMessage[] {
    const messages: SseMessage[] = []
    let index = this.buffer.indexOf('\n\n')
    while (index !== -1) {
      const block = this.buffer.slice(0, index)
      this.buffer = this.buffer.slice(index + 2)
      const parsed = parseBlock(block)
      if (parsed) {
        messages.push(parsed)
      }
      index = this.buffer.indexOf('\n\n')
    }
    if (final && this.buffer.trim()) {
      const parsed = parseBlock(this.buffer)
      if (parsed) {
        messages.push(parsed)
      }
      this.buffer = ''
    }
    return messages
  }
}
