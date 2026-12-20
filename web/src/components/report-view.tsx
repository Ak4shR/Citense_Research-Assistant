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
  return (
    s
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 60) || "citense"
  );
}

/** A paper's structured report. Every statement carries citations into the paper. */
export function ReportView({
  report,
  onOpen,
  onRefresh,
  refreshing,
}: {
  report: Report;
  onOpen: (c: Citation) => void;
  onRefresh?: () => void;
  refreshing?: boolean;
}) {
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
          <Button
            variant="ghost"
            size="sm"
            onClick={() => download(`${slug(report.title)}-report.md`, report.report_markdown)}
          >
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

      <div className="report-grid grid gap-4 xl:grid-cols-2">
        {report.sections.map((s) => (
          <section key={s.title} className={s.title === "Summary" ? "folio xl:col-span-2" : "folio"}>
            <h2 className="mb-2 flex items-center gap-2 font-serif text-xl">
              {s.title}
              {s.status !== "verified" && <CircleAlert className="size-4 text-warn" aria-label="Not enough evidence" />}
            </h2>
            {s.status === "verified" && s.text ? (
              <CitedText text={s.text} active={active} onCite={open} />
            ) : (
              <p className="text-ink-3">The paper doesn&apos;t give enough evidence for this section.</p>
            )}
          </section>
        ))}
      </div>
      <section className="folio">
        <h2 className="mb-3 font-serif text-xl">Datasets and metrics</h2>
        {ex?.results.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead>
                <tr>
                  {["Method", "Dataset", "Metric", "Value", "Evidence"].map((h) => (
                    <th className="p-2" key={h}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ex.results.map((r, i) => {
                  if (!r.verified || !r.page || !r.evidence)
                    return (
                      <tr key={i}>
                        <td colSpan={5} className="p-2 text-warn">
                          Unverified · value withheld{" "}
                          {r.page && (
                            <button
                              className="underline"
                              onClick={() =>
                                onOpen({
                                  marker: i + 1,
                                  doc_id: report.doc_id,
                                  title: report.title,
                                  year: report.year,
                                  page: r.page!,
                                  section: "Results",
                                  snippet: r.evidence,
                                  chunk_id: "",
                                })
                              }
                            >
                              Inspect p. {r.page}
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  return (
                    <tr key={i} className="border-t border-rule">
                      {[r.method, r.dataset, r.metric, String(r.value), "Verified · p. " + r.page].map((v, j) => (
                        <td key={j} className="p-2">
                          <button
                            className="text-left text-pen underline"
                            onClick={() =>
                              onOpen({
                                marker: i + 1,
                                doc_id: report.doc_id,
                                title: report.title,
                                year: report.year,
                                page: r.page!,
                                section: "Results",
                                snippet: r.evidence,
                                chunk_id: "",
                              })
                            }
                          >
                            {v}
                          </button>
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p>No numerical results could be linked to a passage.</p>
        )}
      </section>

      {report.warnings.length > 0 && <p className="text-sm text-ink-3">{report.warnings.join(" ")}</p>}
    </div>
  );
}
