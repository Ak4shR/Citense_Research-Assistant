"use client";

import { useEffect, useCallback, useRef, useState } from "react";
import { reduceFlow, type FlowState } from "@/components/agent-flow";
import { ApiError, apiStream } from "./api";
import type { AgentEvent } from "./types";

/** Run a streamed agent job (report, comparison, review) and track its live agent activity. */
export function useAgentJob<T>() {
  const [flow, setFlow] = useState<FlowState>({});
  const [message, setMessage] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ctrl = useRef<AbortController | null>(null);

  useEffect(() => () => ctrl.current?.abort(), []);

  const run = useCallback(async (path: string, body: unknown): Promise<T | null> => {
    if (ctrl.current) return null;
    setFlow({});
    setMessage("Starting…");
    setError(null);
    setRunning(true);
    const c = new AbortController();
    ctrl.current = c;
    try {
      return await apiStream<T>(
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
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError")) setError(e instanceof ApiError ? e.message : "Something went wrong.");
      return null;
    } finally {
      setRunning(false);
      ctrl.current = null;
    }
  }, []);

  return { run, flow, message, running, error, cancel: () => ctrl.current?.abort() };
}
