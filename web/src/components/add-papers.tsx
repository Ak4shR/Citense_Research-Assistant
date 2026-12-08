"use client";

import { useRef, useState } from "react";
import { CircleAlert, CircleCheck, FileUp, Link2, Type } from "lucide-react";
import { ApiError, apiStream } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { uploadPdf } from "@/lib/data";
import type { Paper } from "@/lib/types";
import { Button, Dialog, ErrorNote, Field, Spinner, Tabs, cx, inputClass } from "./ui";

type Mode = "upload" | "arxiv" | "text";
type Row = { name: string; state: "waiting" | "uploading" | "reading" | "done" | "failed"; note?: string };
const MAX_BYTES = 25 * 1024 * 1024;

export function AddPapersDialog({ open, onClose, projectId, onAdded }: { open: boolean; onClose: () => void; projectId: string; onAdded: (p?: Paper) => void }) {
  const [mode, setMode] = useState<Mode>("upload");
  return (
    <Dialog open={open} onClose={onClose} title="Add papers" wide>
      <Tabs
        value={mode}
        onChange={setMode}
        items={[
          { value: "upload", label: <span className="inline-flex items-center gap-1.5"><FileUp className="size-4" /> Upload PDFs</span> },
          { value: "arxiv", label: <span className="inline-flex items-center gap-1.5"><Link2 className="size-4" /> arXiv links</span> },
          { value: "text", label: <span className="inline-flex items-center gap-1.5"><Type className="size-4" /> Paste text</span> },
        ]}
      />
      <div className="pt-5">
        {mode === "upload" && <Upload projectId={projectId} onAdded={onAdded} />}
        {mode === "arxiv" && <Arxiv projectId={projectId} onAdded={onAdded} />}
        {mode === "text" && <PasteText projectId={projectId} onAdded={onAdded} onDone={onClose} />}
      </div>
    </Dialog>
  );
}

function RowList({ rows }: { rows: Row[] }) {
  if (!rows.length) return null;
  return (
    <ul className="mt-4 divide-y divide-rule rounded-[var(--radius-control)] border border-rule">
      {rows.map((r, i) => (
        <li key={i} className="flex items-center gap-3 px-3 py-2 text-sm">
          {r.state === "done" ? (
            <CircleCheck className="size-4 shrink-0 text-ok" />
          ) : r.state === "failed" ? (
            <CircleAlert className="size-4 shrink-0 text-bad" />
          ) : r.state === "waiting" ? (
            <span className="size-4 shrink-0 rounded-full border border-rule-2" />
          ) : (
            <Spinner className="size-4 shrink-0 text-pen" />
          )}
          <span className="min-w-0 flex-1 truncate">{r.name}</span>
          <span className={cx("shrink-0", r.state === "failed" ? "text-bad" : "text-ink-3")}>
            {r.note ?? { waiting: "Waiting", uploading: "Uploading", reading: "Reading and indexing", done: "Ready", failed: "Failed" }[r.state]}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Upload({ projectId, onAdded }: { projectId: string; onAdded: (p?: Paper) => void }) {
  const { user } = useAuth();
  const input = useRef<HTMLInputElement>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);

  async function handle(files: File[]) {
    if (!user || !files.length) return;
    const pdfs = files.slice(0, 10);
    const start = rows.length;
    setRows((r) => [...r, ...pdfs.map((f) => ({ name: f.name, state: "waiting" as const }))]);
    setBusy(true);
    const set = (i: number, row: Partial<Row>) => setRows((r) => r.map((x, j) => (j === start + i ? { ...x, ...row } : x)));
    for (const [i, f] of pdfs.entries()) {
      if (f.type !== "application/pdf" && !f.name.toLowerCase().endsWith(".pdf")) {
        set(i, { state: "failed", note: "Not a PDF" });
        continue;
      }
      if (f.size > MAX_BYTES) {
        set(i, { state: "failed", note: "Larger than 25 MB" });
        continue;
      }
      try {
        set(i, { state: "uploading" });
        const path = await uploadPdf(user.id, f);
        set(i, { state: "reading" });
        const out = await apiStream<{ paper: Paper }>("/v1/papers/upload", { project_id: projectId, pdf_path: path, filename: f.name }, (e) => {
          if (e.event === "progress") {
            const d = e.data as { stage?: string; chunks?: number };
            if (d.stage === "embedding") set(i, { note: `Indexing ${d.chunks} passages` });
          }
        });
        set(i, { state: "done", name: out.paper.title || f.name, note: `Ready, ${out.paper.n_pages} pages` });
        onAdded(out.paper);
      } catch (e) {
        set(i, { state: "failed", note: e instanceof Error ? e.message : "Failed" });
      }
    }
    setBusy(false);
  }

  return (
    <div>
      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          void handle(Array.from(e.dataTransfer.files));
        }}
        className={cx(
          "flex w-full flex-col items-center gap-2 rounded-[var(--radius-panel)] border-2 border-dashed px-6 py-10 text-center transition-colors",
          drag ? "border-pen bg-pen-wash/60" : "border-rule-2 hover:border-ink-3",
        )}
      >
        <FileUp className="size-6 text-pen" aria-hidden />
        <span className="font-medium">Drop PDFs here, or choose files</span>
        <span className="text-sm text-ink-3">Up to 10 at a time, 25 MB each. Text-based PDFs work best; scanned pages have no text to search.</span>
      </button>
      <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => handle(Array.from(e.target.files ?? []))} />
      <RowList rows={rows} />
      {busy && <p className="mt-3 text-sm text-ink-3">You can keep this open or close it; papers finish indexing either way.</p>}
    </div>
  );
}

function Arxiv({ projectId, onAdded }: { projectId: string; onAdded: (p?: Paper) => void }) {
  const [text, setText] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setRows([{ name: "Fetching from arXiv", state: "reading" }]);
    try {
      const out = await apiStream<{ rows: { ref: string; status: string; title: string; error?: string; paper?: Paper }[] }>(
        "/v1/papers/arxiv",
        { project_id: projectId, text },
        (ev) => {
          if (ev.event === "progress") {
            const d = ev.data as { ref?: string; index?: number; total?: number };
            if (d.ref) setRows([{ name: `arXiv:${d.ref}`, state: "reading", note: `${(d.index ?? 0) + 1} of ${d.total}` }]);
          }
        },
      );
      setRows(
        out.rows.map((r) => ({
          name: r.title || `arXiv:${r.ref}`,
          state: r.status === "added" || r.status === "exists" ? "done" : "failed",
          note: r.status === "exists" ? "Already here" : r.status === "added" ? "Added" : r.error,
        })),
      );
      out.rows.forEach((r) => r.status === "added" && onAdded(r.paper));
      setText("");
    } catch (err) {
      setRows([]);
      setError(err instanceof ApiError ? err.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="arXiv links or ids" hint="One or more, separated by spaces or new lines. Abstract, PDF and DOI links all work.">
        <textarea
          className={cx(inputClass, "min-h-28 font-sans")}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={"https://arxiv.org/abs/1706.03762\n2005.11401"}
        />
      </Field>
      <div className="flex justify-end">
        <Button type="submit" busy={busy} disabled={text.trim().length < 4}>
          Import from arXiv
        </Button>
      </div>
      <ErrorNote error={error} />
      <RowList rows={rows} />
    </form>
  );
}

function PasteText({ projectId, onAdded, onDone }: { projectId: string; onAdded: (p?: Paper) => void; onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const out = await apiStream<{ paper: Paper }>("/v1/papers/text", { project_id: projectId, title, text });
          onAdded(out.paper);
          onDone();
        } catch (err) {
          setError(err instanceof ApiError ? err.message : "Couldn't add the text.");
        } finally {
          setBusy(false);
        }
      }}
    >
      <Field label="Title">
        <input className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} placeholder="e.g. Lecture notes: dense retrieval" />
      </Field>
      <Field label="Text" hint="Notes, a preprint's text or a section of a paper. Headings on their own line become sections.">
        <textarea className={cx(inputClass, "min-h-48")} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <ErrorNote error={error} />
      <div className="flex justify-end">
        <Button type="submit" busy={busy} disabled={text.trim().split(/\s+/).length < 30}>
          Add text
        </Button>
      </div>
    </form>
  );
}
