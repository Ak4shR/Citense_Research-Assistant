import { describe, expect, it } from "vitest";
import { parseSSEChunk, readSSE } from "@/lib/sse";

describe("server-sent events", () => {
  it("parses complete events and keeps the unfinished tail", () => {
    const { events, rest } = parseSSEChunk(': open\n\nevent: token\ndata: "Hel"\n\nevent: result\ndata: {"a":1}\n\nevent: tok');
    expect(events).toEqual([
      { event: "token", data: "Hel" },
      { event: "result", data: { a: 1 } },
    ]);
    expect(rest).toBe("event: tok");
  });

  it("joins multi-line data and tolerates CRLF and plain text", () => {
    const { events } = parseSSEChunk("event: note\r\ndata: line one\r\ndata: line two\r\n\r\n");
    expect(events).toEqual([{ event: "note", data: "line one\nline two" }]);
  });

  it("reads a stream split at arbitrary byte boundaries", async () => {
    const text = 'event: token\ndata: "π ≈ 3.14"\n\nevent: result\ndata: {"ok":true}\n\n';
    const bytes = new TextEncoder().encode(text);
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        for (let i = 0; i < bytes.length; i += 5) c.enqueue(bytes.slice(i, i + 5));
        c.close();
      },
    });
    const out = [];
    for await (const e of readSSE(stream)) out.push(e);
    expect(out).toEqual([
      { event: "token", data: "π ≈ 3.14" },
      { event: "result", data: { ok: true } },
    ]);
  });
});
