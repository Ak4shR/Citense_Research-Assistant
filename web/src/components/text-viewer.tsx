"use client";

import { useEffect, useRef } from "react";
import { matchItems } from "@/lib/highlight";
import type { PdfTarget } from "./pdf-viewer";

/** Reader for papers without a PDF (pasted text, abstract-only): the extracted pages, with the cited passage marked. */
export function TextViewer({ pages, target }: { pages: string[]; target: PdfTarget }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!target) return;
    requestAnimationFrame(() => {
      const el = box.current?.querySelector("mark.evidence") ?? box.current?.querySelector(`[data-page="${target.page}"]`);
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }, [target]);
  return (
    <div ref={box} className="h-full overflow-y-auto px-6 py-6">
      {pages.map((text, i) => {
        const page = i + 1;
        const paras = text.split(/\n\s*\n|\n(?=[A-Z0-9])/).filter((p) => p.trim());
        const hits = target && target.page === page ? matchItems(paras, target.text) : new Set<number>();
        return (
          <section key={page} data-page={page} className="mx-auto mb-8 max-w-[68ch]">
            <div className="mb-2 text-xs text-ink-3">Page {page}</div>
            <div className="prose-read text-[16px]">
              {paras.map((p, j) => (
                <p key={j}>{hits.has(j) ? <mark className="evidence">{p}</mark> : p}</p>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
