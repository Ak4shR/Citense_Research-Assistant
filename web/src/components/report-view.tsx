"use client";

import { useState } from "react";
import { CircleAlert, CircleCheck, Download, RefreshCw } from "lucide-react";
import type { Citation, Report } from "@/lib/types";
import { CitedText } from "./cited-text";
import { Button, StatusPill, percent } from "./ui";

export function download(name: string, text: string, type = "text/markdown") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function slug(s: string) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "citense";
}

/** A paper's structured report. Every statement carries citations into the paper. */
export function ReportView({ report, onOpen, onRefresh, refreshing }: { report: Report; onOpen: (c: Citation) => void; onRefresh?: () => void; refreshing?: boolean }) {
  const [active, setActive] = useState<number | null>(null);
  const refs = new Map(report.references.map((r) => [r.marker, r]));
  const ex = report.extraction;
  const verified = report.sections.filter((s) => s.status === "verified").length;
  const open = (n: number) => {
    const c = refs.get(n);
    if (c) {
      setActive(n);
      onOpen(c);
    }
  };
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill status={report.overall_faithfulness >= 0.8 ? "ok" : "warn"}>
          <CircleCheck className="size-3.5" /> {verified} of {report.sections.length} sections verified
        </StatusPill>
        <span className="text-sm text-ink-3">Average support {percent(report.overall_faithfulness)}</span>
        <div className="ml-auto flex gap-1">
          <Button variant="ghost" size="sm" onClick={() => download(`${slug(report.title)}-report.md`, report.report_markdown)}>
            <Download className="size-4" /> Markdown
          </Button>
          {onRefresh && (
            <Button variant="ghost" size="sm" onClick={onRefresh} busy={refreshing}>
              {!refreshing && <RefreshCw className="size-4" />} Rewrite
            </Button>
          )}
        </div>
      </div>

      {report.keywords.length > 0 && (
        <div className="flex flex-wrap gap-1.5" aria-label="Distinctive terms">
          {report.keywords.map((k) => (
            <span key={k} className="rounded-full bg-sheet px-2.5 py-0.5 text-sm text-ink-2 ring-1 ring-rule">
              {k}
            </span>
          ))}
        </div>
      )}

      {report.sections.map((s) => (
        <section key={s.title}>
          <h3 className="mb-2 flex items-center gap-2 text-base font-semibold">
            {s.title}
            {s.status !== "verified" && <CircleAlert className="size-4 text-warn" aria-label="Not enough evidence" />}
          </h3>
          {s.text ? (
            <CitedText text={s.text} active={active} onCite={open} />
          ) : (
            <p className="text-ink-3">The paper doesn&apos;t give enough evidence for this section.</p>
          )}
        </section>
      ))}

      {ex && (ex.results.length > 0 || ex.datasets.length > 0 || ex.methods.length > 0) && (
        <section>
          <h3 className="mb-3 text-base font-semibold">Methods, data and results</h3>
          <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[8rem_1fr]">
            {ex.methods.length > 0 && (
              <>
                <dt className="text-ink-3">Methods</dt>
                <dd>{ex.methods.join(", ")}</dd>
              </>
            )}
            {ex.datasets.length > 0 && (
              <>
                <dt className="text-ink-3">Datasets</dt>
                <dd>{ex.datasets.join(", ")}</dd>
              </>
            )}
            {ex.sample_size ? (
              <>
                <dt className="text-ink-3">Sample size</dt>
                <dd>{ex.sample_size.toLocaleString()}</dd>
              </>
            ) : null}
          </dl>
          {ex.results.length > 0 && (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[480px] text-sm">
                <thead>
                  <tr className="border-b border-rule-2 text-left text-ink-3">
                    <th className="py-2 pr-4 font-medium">Method</th>
                    <th className="py-2 pr-4 font-medium">Dataset</th>
                    <th className="py-2 pr-4 font-medium">Metric</th>
                    <th className="py-2 pr-4 text-right font-medium">Value</th>
                    <th className="py-2 font-medium">Page</th>
                  </tr>
                </thead>
                <tbody>
                  {ex.results.map((r, i) => (
                    <tr key={i} className="border-b border-rule" title={r.evidence}>
                      <td className="py-2 pr-4">{r.method}</td>
                      <td className="py-2 pr-4">{r.dataset}</td>
                      <td className="py-2 pr-4">
                        {r.metric} <span className="text-ink-3">{r.higher_is_better ? "(higher is better)" : "(lower is better)"}</span>
                      </td>
                      <td className="py-2 pr-4 text-right font-medium tabular-nums">{r.value.toLocaleString(undefined, { maximumFractionDigits: 4 })}</td>
                      <td className="py-2">
                        {r.page ? (
                          <button className="text-pen underline underline-offset-2" onClick={() => onOpen({ marker: 0, chunk_id: "", doc_id: report.doc_id, title: report.title, page: r.page!, section: "", snippet: r.evidence, year: report.year })}>
                            p. {r.page}
                          </button>
                        ) : (
                          "–"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-ink-3">Each number was found verbatim in the paper. Press a page to see it.</p>
            </div>
          )}
        </section>
      )}

      {report.warnings.length > 0 && <p className="text-sm text-ink-3">{report.warnings.join(" ")}</p>}
    </div>
  );
}
