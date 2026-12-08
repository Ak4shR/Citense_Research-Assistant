"use client";

import { useEffect, useState } from "react";
import { Copy, Download } from "lucide-react";
import { apiText } from "@/lib/api";
import { download } from "./report-view";
import { Button, Dialog, ErrorNote, Skeleton, Tabs, useToast } from "./ui";

const STYLES = [
  { value: "bibtex", label: "BibTeX" },
  { value: "apa", label: "APA 7" },
  { value: "mla", label: "MLA" },
  { value: "ieee", label: "IEEE" },
  { value: "ris", label: "RIS" },
] as const;
type Style = (typeof STYLES)[number]["value"];

/** Formatted references for one or more papers, ready to copy or download. */
export function CiteDialog({ open, onClose, paperIds }: { open: boolean; onClose: () => void; paperIds: string[] }) {
  const [style, setStyle] = useState<Style>("bibtex");
  const [result, setResult] = useState<{ for: string; text?: string; error?: string } | null>(null);
  const toast = useToast();
  const key = paperIds.join(",");

  const want = `${key}|${style}`;
  useEffect(() => {
    if (!open || !key) return;
    let alive = true;
    apiText("/v1/cite", { paper_ids: key.split(","), style })
      .then((t) => alive && setResult({ for: `${key}|${style}`, text: t }))
      .catch((e) => alive && setResult({ for: `${key}|${style}`, error: e.message }));
    return () => {
      alive = false;
    };
  }, [open, key, style]);
  const text = result?.for === want ? (result.text ?? null) : null;
  const error = result?.for === want ? (result.error ?? null) : null;

  const ext = style === "bibtex" ? "bib" : style === "ris" ? "ris" : "txt";
  return (
    <Dialog open={open} onClose={onClose} title={paperIds.length > 1 ? `Cite ${paperIds.length} papers` : "Cite this paper"} wide>
      <Tabs value={style} onChange={setStyle} items={STYLES.map((s) => ({ value: s.value, label: s.label }))} />
      <div className="mt-4">
        <ErrorNote error={error} />
        {text === null && !error ? (
          <Skeleton className="h-28 w-full" />
        ) : (
          text && <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-[var(--radius-control)] border border-rule bg-paper p-3 text-sm leading-relaxed">{text}</pre>
        )}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" disabled={!text} onClick={() => text && download(`references.${ext}`, text, "text/plain")}>
          <Download className="size-4" /> Download .{ext}
        </Button>
        <Button
          disabled={!text}
          onClick={async () => {
            if (!text) return;
            await navigator.clipboard.writeText(text);
            toast("Copied to the clipboard");
          }}
        >
          <Copy className="size-4" /> Copy
        </Button>
      </div>
    </Dialog>
  );
}
