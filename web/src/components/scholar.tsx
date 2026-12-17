"use client";

import { safeExternalUrl } from "@/lib/safe";
import { useState } from "react";
import { Check, ExternalLink, Plus, Quote } from "lucide-react";
import { ApiError, apiStream } from "@/lib/api";
import type { Paper, ScholarPaper } from "@/lib/types";
import { Button, authorsLine, cx, useToast } from "./ui";

/** One discovered paper with an "Add to project" action. */
export function ScholarRow({ p, projectId, onAdded }: { p: ScholarPaper; projectId?: string; onAdded?: (paper: Paper) => void }) {
  const [state, setState] = useState<"idle" | "busy" | "added">("idle");
  const [more, setMore] = useState(false);
  const toast = useToast();
  const summary = p.tldr || p.abstract;
  async function add() {
    if (!projectId) return;
    setState("busy");
    try {
      const out = await apiStream<{ status: string; paper: Paper; note?: string }>("/v1/papers/scholar", { project_id: projectId, s2_id: p.s2_id });
      setState("added");
      toast(out.status === "exists" ? "Already in this project" : out.note ?? "Added to the project");
      onAdded?.(out.paper);
    } catch (e) {
      setState("idle");
      toast(e instanceof ApiError ? e.message : "Couldn't add this paper", "bad");
    }
  }
  return (
    <li className="border-b border-rule py-4 last:border-0">
      <div className="flex items-start gap-4">
        <div className="min-w-0 flex-1">
          <a href={safeExternalUrl(p.url)} target="_blank" rel="noopener noreferrer" className="font-medium leading-snug text-ink hover:text-pen">
            {p.title}
          </a>
          <div className="mt-0.5 text-sm text-ink-3">
            {authorsLine(p.authors)}
            {p.year ? `, ${p.year}` : ""}
            {p.venue ? `. ${p.venue}` : ""}
          </div>
          {p.context && (
            <p className="mt-2 flex gap-2 font-serif text-[15px] italic text-ink-2">
              <Quote className="mt-1 size-3.5 shrink-0 text-ink-3" aria-hidden />
              {p.context}
            </p>
          )}
          {summary && !p.context && (
            <p className={cx("mt-2 font-serif text-[15px] text-ink-2", !more && "line-clamp-2")}>
              {summary}
              {summary.length > 220 && (
                <button className="ml-1 font-sans text-sm text-pen" onClick={() => setMore((m) => !m)}>
                  {more ? "Less" : "More"}
                </button>
              )}
            </p>
          )}
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-3">
            <span>{p.citation_count.toLocaleString()} citations</span>
            {p.arxiv_id ? <span>arXiv {p.arxiv_id}</span> : p.pdf_url ? <span>Open-access PDF</span> : <span>Abstract only</span>}
            <a href={safeExternalUrl(p.url)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-pen">
              Semantic Scholar <ExternalLink className="size-3" />
            </a>
          </div>
        </div>
        {projectId && (
          <Button variant={state === "added" ? "ghost" : "secondary"} size="sm" onClick={add} busy={state === "busy"} disabled={state === "added"}>
            {state === "added" ? <Check className="size-4 text-ok" /> : state === "idle" && <Plus className="size-4" />}
            {state === "added" ? "Added" : "Add"}
          </Button>
        )}
      </div>
    </li>
  );
}
