"use client";

import { useEffect, useCallback, useRef, useState } from "react";
import { reduceFlow, type FlowState } from "@/components/agent-flow";
import { ApiError, apiStream } from "./api";
import type { AgentEvent, Citation } from "./types";

export type Part = {
  title?: string;
  aspect?: string;
  doc_id?: string;
  text: string;
  status: string;
  citations: Citation[];
};
type Pending = { pending: true; parts: Part[] };

/** Run a streamed agent job (report, comparison, review) and track its live agent activity. */
export function useAgentJob<T>() {
  const [parts, setParts] = useState<Part[]>([]);
  const [flow, setFlow] = useState<FlowState>({});
  const [message, setMessage] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ctrl = useRef<AbortController | null>(null);

  useEffect(() => () => ctrl.current?.abort(), []);

  const run = useCallback(async (path: string, body: unknown): Promise<T | null> => {
    if (ctrl.current) return null;
    setFlow({});
    setParts([]);
    setMessage("Starting…");
    setError(null);
    setRunning(true);
    const c = new AbortController();
    ctrl.current = c;
    try {
      let previous = -1;
      let stalled = 0;
      while (!c.signal.aborted) {
        const out = await apiStream<T | Pending>(
          path,
          body,
          (e) => {
            if (e.event === "agent") setFlow((f) => reduceFlow(f, e.data as AgentEvent));
            else if (e.event === "progress") {
              const d = e.data as { message?: string };
              if (d.message) setMessage(d.message);
            }
          },
          c.signal,
        );
        if (!out) throw new ApiError("Connection interrupted. Retry to resume.", 502);
        const step = out as Pending;
        if (!step.pending) {
          setParts([]);
          return out as T;
        }
        stalled = previous === step.parts.length ? stalled + 1 : 0;
        if (stalled > 110) throw new ApiError("Progress paused. Retry to resume your saved work.", 503);
        previous = step.parts.length;
        setParts(step.parts);
        setMessage(
          step.parts.length
            ? `${step.parts.length} checked · continuing with the next step…`
            : "Searching the selected papers…",
        );
        await new Promise((resolve) => setTimeout(resolve, 1200));
      }
      return null;
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError"))
        setError(e instanceof ApiError ? e.message : "Something went wrong.");
      return null;
    } finally {
      setRunning(false);
      ctrl.current = null;
    }
  }, []);

  return { run, parts, flow, message, running, error, cancel: () => ctrl.current?.abort() };
}
