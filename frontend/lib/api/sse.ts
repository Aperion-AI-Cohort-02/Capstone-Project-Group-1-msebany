/**
 * A small Server-Sent Events reader for fetch bodies (EventSource cannot POST). Handles events
 * split across chunks, CRLF/CR line endings, multi-line data and comment lines.
 */
export type SseMessage = { event: string; data: string }

export async function* readSse(
  stream: ReadableStream<Uint8Array>,
  signal?: AbortSignal
): AsyncGenerator<SseMessage> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ""
  let event = ""
  let data: string[] = []

  const onAbort = () => void reader.cancel().catch(() => {})
  signal?.addEventListener("abort", onAbort, { once: true })
  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      // A trailing "\r" may be the first half of "\r\n": keep it until more arrives.
      const lines = buffer.split(done ? /\r\n|\n|\r/ : /\r\n|\n|\r(?!$)/)
      // The last piece is an unfinished line (or "" after a final newline), never a blank line.
      buffer = lines.pop()!
      for (const line of lines) {
        if (line === "") {
          if (data.length > 0) yield { event: event || "message", data: data.join("\n") }
          event = ""
          data = []
        } else if (!line.startsWith(":")) {
          const colon = line.indexOf(":")
          const field = colon === -1 ? line : line.slice(0, colon)
          let value = colon === -1 ? "" : line.slice(colon + 1)
          if (value.startsWith(" ")) value = value.slice(1)
          if (field === "event") event = value
          else if (field === "data") data.push(value)
        }
      }
      if (done) {
        // An event the server did not close with a blank line is incomplete: dropped, as
        // browsers do.
        return
      }
    }
  } finally {
    signal?.removeEventListener("abort", onAbort)
    reader.releaseLock()
  }
}
