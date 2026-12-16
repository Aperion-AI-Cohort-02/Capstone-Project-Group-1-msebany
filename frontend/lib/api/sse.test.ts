import { describe, expect, it } from "vitest"

import { readSse, type SseMessage } from "./sse"

function streamOf(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const c of chunks) controller.enqueue(encoder.encode(c))
      controller.close()
    },
  })
}

async function collect(chunks: string[]): Promise<SseMessage[]> {
  const out: SseMessage[] = []
  for await (const m of readSse(streamOf(chunks))) out.push(m)
  return out
}

describe("readSse", () => {
  it("reads the backend's events", async () => {
    expect(
      await collect([
        'event: run_started\ndata: {"case_id":"c1","run_id":"r1"}\n\n',
        'event: step_finished\ndata: {"case_id":"c1","node":"intake"}\n\n',
      ])
    ).toEqual([
      { event: "run_started", data: '{"case_id":"c1","run_id":"r1"}' },
      { event: "step_finished", data: '{"case_id":"c1","node":"intake"}' },
    ])
  })

  it("joins events split across chunks, even inside a CRLF", async () => {
    expect(await collect(["eve", "nt: finished\r", "\ndata: {}\r\n", "\r\n"])).toEqual([
      { event: "finished", data: "{}" },
    ])
  })

  it("handles multi-line data, comments, and the default event name", async () => {
    expect(await collect([": keep-alive\n\ndata: a\ndata: b\n\n"])).toEqual([
      { event: "message", data: "a\nb" },
    ])
  })

  it("drops an event that was never closed by a blank line", async () => {
    expect(await collect(["event: finished\ndata: {}\n"])).toEqual([])
  })

  it("stops when the signal aborts", async () => {
    const controller = new AbortController()
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(new TextEncoder().encode("data: 1\n\n"))
      },
    })
    const seen: string[] = []
    for await (const m of readSse(stream, controller.signal)) {
      seen.push(m.data)
      controller.abort()
    }
    expect(seen).toEqual(["1"])
  })
})
