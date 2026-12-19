"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import { escapeHtml, matchItems } from "@/lib/highlight";
import { Spinner } from "./ui";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

export type PdfTarget = { page: number; text: string; nonce: number } | null;

const DOC_OPTIONS = {};

/** Scrollable PDF with lazy page rendering; `target` scrolls to a page and highlights a passage on it. */
export default function PdfViewer({ url, target, onPages }: { url: string; target: PdfTarget; onPages?: (n: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [numPages, setNumPages] = useState(0);
  const [visible, setVisible] = useState<Set<number>>(() => new Set([1, 2]));
  const [marks, setMarks] = useState<{ page: number; items: Set<number> } | null>(null);
  const [failed, setFailed] = useState(false);
  const texts = useRef(new Map<number, string[]>());

  const highlight = useCallback((page: number, passage: string) => {
    const items = texts.current.get(page);
    if (!items) return false;
    const hits = matchItems(items, passage);
    setMarks({ page, items: hits });
    // go to the page now, then centre the highlight once the text layer has re-rendered with it
    box.current?.querySelector(`[data-page="${page}"]`)?.scrollIntoView({ block: "start" });
    if (hits.size) {
      let tries = 0;
      const find = () => {
        const el = box.current?.querySelector(`[data-page="${page}"] mark.evidence`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
        else if (++tries < 30) setTimeout(find, 100);
      };
      setTimeout(find, 50);
    }
    return true;
  }, []);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(280, Math.min(900, Math.floor(e.contentRect.width) - 32))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // render pages as they scroll into view (and keep them)
  useEffect(() => {
    const root = box.current;
    if (!root || !numPages) return;
    const io = new IntersectionObserver(
      (entries) => {
        const add = entries.filter((e) => e.isIntersecting).map((e) => Number((e.target as HTMLElement).dataset.page));
        if (add.length) setVisible((v) => new Set([...v, ...add, ...add.map((p) => p + 1)]));
      },
      { root, rootMargin: "600px 0px" },
    );
    root.querySelectorAll("[data-page]").forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [numPages]);

  useEffect(() => {
    if (!target || !numPages) return;
    const page = Math.min(Math.max(1, target.page), numPages);
    // a new citation was chosen: make its page render and scroll to it
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setVisible((v) => new Set([...v, page, page + 1]));
    // a page whose text is already loaded is highlighted now; otherwise when its text arrives
    if (!highlight(page, target.text)) {
      setMarks(null);
      requestAnimationFrame(() => {
        box.current?.querySelector(`[data-page="${page}"]`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
  }, [target, numPages, highlight]);

  const onText = useCallback(
    (page: number) => (content: { items: { str?: string }[] }) => {
      texts.current.set(page, content.items.map((i) => i.str ?? ""));
      if (target && page === Math.min(Math.max(1, target.page), numPages || target.page)) highlight(page, target.text);
    },
    [target, numPages, highlight],
  );

  const renderer = useMemo(
    () =>
      ({ str, itemIndex, pageNumber }: { str: string; itemIndex: number; pageNumber: number }) =>
        marks && marks.page === pageNumber && marks.items.has(itemIndex) ? `<mark class="evidence">${escapeHtml(str)}</mark>` : escapeHtml(str),
    [marks],
  );

  if (failed) {
    return <div className="p-6 text-sm text-ink-2">This PDF couldn&apos;t be displayed. The extracted text is still searchable and cited.</div>;
  }

  return (
    <div ref={box} role="region" aria-label="PDF pages" tabIndex={0} className="h-full overflow-y-auto bg-rule px-4 py-4">
      <Document
        file={url}
        options={DOC_OPTIONS}
        onLoadSuccess={({ numPages }) => {
          setNumPages(numPages);
          onPages?.(numPages);
        }}
        onLoadError={() => setFailed(true)}
        loading={
          <div className="flex justify-center py-20 text-ink-3">
            <Spinner />
          </div>
        }
      >
        {Array.from({ length: numPages }, (_, i) => i + 1).map((p) => (
          <div key={p} data-page={p} className="mx-auto mb-4 bg-white shadow-sm" style={{ width, minHeight: width * 1.29 }}>
            {visible.has(p) && (
              <Page
                pageNumber={p}
                width={width}
                renderAnnotationLayer={false}
                customTextRenderer={renderer as never}
                onGetTextSuccess={onText(p) as never}
                loading={<div style={{ height: width * 1.29 }} />}
              />
            )}
          </div>
        ))}
      </Document>
    </div>
  );
}
