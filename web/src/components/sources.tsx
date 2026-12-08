"use client";

import { FileText } from "lucide-react";
import type { Citation, SentenceCheck } from "@/lib/types";
import { Highlighted } from "./cited-text";
import { cx } from "./ui";

/** The passages an answer cites. Pressing one opens it in the reader. */
export function SourceList({
  citations,
  sentences = [],
  active,
  onOpen,
  showTitles = true,
}: {
  citations: Citation[];
  sentences?: SentenceCheck[];
  active?: number | null;
  onOpen?: (c: Citation) => void;
  showTitles?: boolean;
}) {
  if (!citations.length) return null;
  const evidenceFor = (marker: number) => sentences.find((s) => s.markers.includes(marker) && !s.removed)?.evidence;
  return (
    <ol className="space-y-2">
      {citations.map((c) => (
        <li key={`${c.marker}-${c.chunk_id}`} id={`source-${c.marker}`}>
          <button
            type="button"
            onClick={() => onOpen?.(c)}
            className={cx(
              "group flex w-full gap-3 rounded-[var(--radius-control)] border px-3 py-2.5 text-left transition-colors",
              active === c.marker ? "border-pen bg-pen-wash/50" : "border-rule bg-sheet hover:border-rule-2",
            )}
          >
            <span className="cite mt-1 shrink-0 self-start" style={{ verticalAlign: "baseline", fontSize: "0.75rem" }}>
              {c.marker}
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex items-baseline justify-between gap-3 text-sm">
                <span className="truncate font-medium text-ink">{showTitles ? c.title : c.section || "Passage"}</span>
                <span className="inline-flex shrink-0 items-center gap-1 text-ink-3">
                  <FileText className="size-3.5" aria-hidden /> p. {c.page}
                </span>
              </span>
              {showTitles && c.section && <span className="block text-xs text-ink-3">{c.section}</span>}
              <span className="mt-1 line-clamp-3 block font-serif text-[15px] leading-snug text-ink-2">
                <Highlighted text={c.snippet} evidence={evidenceFor(c.marker)} />
              </span>
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}
