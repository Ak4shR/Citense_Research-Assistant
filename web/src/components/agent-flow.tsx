"use client";

import { Check, RotateCcw, TriangleAlert } from "lucide-react";
import type { AgentEvent } from "@/lib/types";
import { cx } from "./ui";

export const FLOWS = {
  report: ["planner", "extractor", "retriever", "writer", "fact_checker", "composer"],
  compare: ["planner", "extractor", "retriever", "analyst", "fact_checker", "synthesizer", "composer"],
  review: ["planner", "retriever", "writer", "fact_checker", "composer"],
} as const;

const LABEL: Record<string, string> = {
  planner: "Plan",
  extractor: "Extract",
  retriever: "Search",
  writer: "Write",
  analyst: "Analyse",
  fact_checker: "Fact-check",
  synthesizer: "Synthesise",
  composer: "Assemble",
};

const ROLE: Record<string, string> = {
  planner: "Decides which sections to write",
  extractor: "Pulls methods, datasets and results",
  retriever: "Finds the passages for each section",
  writer: "Drafts each section from those passages",
  analyst: "Drafts each comparison cell",
  fact_checker: "Checks every sentence against its source",
  synthesizer: "Summarises similarities and differences",
  composer: "Puts the result together",
};

export type FlowState = Record<string, { status: AgentEvent["status"]; ms?: number; detail?: string; runs: number }>;

export function reduceFlow(state: FlowState, e: AgentEvent): FlowState {
  const prev = state[e.node] ?? { status: "running", runs: 0 };
  return {
    ...state,
    [e.node]: {
      status: e.status,
      ms: e.ms ?? prev.ms,
      detail: e.detail || prev.detail,
      runs: prev.runs + (e.status === "running" ? 1 : 0),
    },
  };
}

/** Live view of the agents working on a job, in the order they hand work to each other. */
export function AgentFlow({ kind, state, message }: { kind: keyof typeof FLOWS; state: FlowState; message?: string }) {
  const nodes = FLOWS[kind];
  const retries = Math.max(0, (state.retriever?.runs ?? 0) - 1);
  const active = nodes.find((n) => state[n]?.status === "running");
  return (
    <div className="rounded-[var(--radius-panel)] border border-rule bg-sheet p-4" aria-live="polite">
      <ol className="flex flex-wrap items-center gap-y-3">
        {nodes.map((n, i) => {
          const s = state[n];
          return (
            <li key={n} className="flex items-center">
              <div
                title={ROLE[n]}
                className={cx(
                  "flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-sm transition-colors",
                  !s && "border-rule text-ink-3",
                  s?.status === "running" && "node-running border-pen bg-pen-wash font-medium text-pen",
                  s?.status === "done" && "border-ok/40 bg-ok-wash text-ok",
                  s?.status === "error" && "border-bad/40 bg-bad-wash text-bad",
                )}
              >
                {s?.status === "done" && <Check className="size-3.5" aria-hidden />}
                {s?.status === "error" && <TriangleAlert className="size-3.5" aria-hidden />}
                {LABEL[n] ?? n}
                {n === "retriever" && retries > 0 && (
                  <span className="inline-flex items-center gap-0.5 text-xs" title="Sections that failed the fact-check were searched again">
                    <RotateCcw className="size-3" aria-hidden />
                    {retries}
                  </span>
                )}
              </div>
              {i < nodes.length - 1 && <span aria-hidden className={cx("mx-1.5 h-px w-4", s?.status === "done" ? "bg-ok/50" : "bg-rule-2")} />}
            </li>
          );
        })}
      </ol>
      <p className="mt-3 min-h-5 text-sm text-ink-2">
        {active ? (
          <>
            <span className="font-medium text-ink">{LABEL[active]}:</span> {ROLE[active].toLowerCase()}
            {state[active]?.detail ? ` (${state[active].detail})` : ""}
          </>
        ) : (
          message ?? ""
        )}
      </p>
    </div>
  );
}
