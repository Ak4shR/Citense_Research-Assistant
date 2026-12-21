"use client";

import { useState } from "react";
import { ChevronDown, CircleAlert, CircleCheck, CircleSlash } from "lucide-react";
import type { SentenceCheck } from "@/lib/types";
import { StatusPill, cx } from "./ui";

/** How well an answer is supported: every sentence was checked against the passage it cites. */
export function AnswerChecks({
  sentences,
  removed,
  status,
}: {
  sentences: SentenceCheck[];
  faithfulness: number;
  removed: number;
  status: string;
}) {
  const [open, setOpen] = useState(false);
  const kept = sentences.filter((s) => !s.removed);
  const supported = kept.filter((s) => s.supported).length;
  if (removed && !kept.length) {
    return <p role="status" className="text-sm text-ink-2">We removed {removed} unsupported {removed === 1 ? "sentence" : "sentences"}. Try a narrower question or add another source.</p>;
  }
  if (status === "insufficient" || status === "error" || !sentences.length) return null;
  const tone = supported === kept.length ? "ok" : supported ? "warn" : "bad";
  return (
    <div className="rounded-[var(--radius-control)] border border-rule bg-sheet">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-left text-sm">
        <StatusPill status={tone}>
          {tone === "ok" ? <CircleCheck className="size-3.5" /> : <CircleAlert className="size-3.5" />}
          {supported} of {kept.length} sentences supported
        </StatusPill>
        {removed > 0 && (
          <span className="inline-flex items-center gap-1 text-xs text-ink-3">
            <CircleSlash className="size-3.5" /> {removed} unsupported {removed === 1 ? "sentence" : "sentences"} removed
          </span>
        )}
        <ChevronDown className={cx("ml-auto size-4 text-ink-3 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <ul className="space-y-2 border-t border-rule px-3 py-3 text-sm">
          {kept.map((s, i) => (
            <li key={i} className="flex gap-2">
              {s.supported ? (
                <CircleCheck className="mt-0.5 size-4 shrink-0 text-ok" aria-label="Supported" />
              ) : (
                <CircleAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-label="Weakly supported" />
              )}
              <span className="min-w-0">
                <span className="font-serif text-[15px]">{s.sentence}</span>
                {s.reason && <span className="block text-xs text-ink-3">{s.reason}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
