"use client";

import {useEffect, useRef} from "react";
import Link from "next/link";
import { ArrowUpRight, X } from "lucide-react";
import type { Citation } from "@/lib/types";
import { Highlighted } from "./cited-text";
import { cx } from "./ui";

export function paperLink(c: { doc_id: string; page: number; snippet: string }, evidence?: string) {
  const q = new URLSearchParams({ page: String(c.page), passage: (evidence || c.snippet).slice(0, 400) });
  return `/papers/${c.doc_id}?${q.toString()}`;
}

/** A cited passage shown beside a project-level answer, with a way into the paper at that page. */
export function SourceDrawer({ citation, evidence, onClose }: { citation: Citation | null; evidence?: string; onClose: () => void }) {
  const panel = useRef<HTMLElement>(null);
  useEffect(()=>{
    if(!citation)return
    const previous=document.activeElement
    panel.current?.focus()
    return ()=>{if(previous instanceof HTMLElement)previous.focus({preventScroll:true})}
  },[citation])
  return (
    <aside ref={panel} tabIndex={-1} onKeyDown={e=>{if(e.key==="Escape")onClose()}}
      aria-label="Cited passage"
      className={cx(
        "fixed inset-y-0 right-0 z-40 w-full max-w-md border-l border-rule bg-sheet shadow-[-12px_0_40px_-20px_rgb(24_32_58/0.3)] transition-transform",
        citation ? "translate-x-0" : "invisible translate-x-full",
      )}
    >
      {citation && (
        <div className="flex h-full flex-col">
          <div className="flex items-start justify-between gap-3 border-b border-rule px-5 py-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="cite" style={{ verticalAlign: "baseline", fontSize: "0.75rem" }}>
                  {citation.marker}
                </span>
                <span className="text-sm text-ink-3">
                  Page {citation.page}
                  {citation.section ? `, ${citation.section}` : ""}
                </span>
              </div>
              <h2 className="mt-1 font-medium leading-snug">{citation.title}</h2>
            </div>
            <button onClick={onClose} aria-label="Close" className="rounded p-1 text-ink-3 hover:bg-pen-wash hover:text-ink">
              <X className="size-4" />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-5">
            <p className="prose-read">
              {evidence ? <Highlighted text={citation.snippet} evidence={evidence} /> : <mark className="evidence">{citation.snippet}</mark>}
            </p>
          </div>
          <div className="border-t border-rule px-5 py-3">
            <Link aria-label={"Open the paper at page "+citation.page+" · Open in PDF"} href={paperLink(citation, evidence)} className="inline-flex items-center gap-1 font-medium text-pen hover:underline">
              Open in PDF · page {citation.page} <ArrowUpRight className="size-4" />
            </Link>
          </div>
        </div>
      )}
    </aside>
  );
}
