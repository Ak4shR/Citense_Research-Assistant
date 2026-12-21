"use client";

import "./matrix.css";
import { comparisonCSV } from "@/lib/comparison-export";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, CircleAlert, Download, RefreshCw } from "lucide-react";
import { getPapers } from "@/lib/data";
import { useAsync } from "@/lib/hooks";
import { PartialEvidence } from "@/components/partial-evidence";
import { JobControls } from "@/components/job-controls";
import { useAgentJob } from "@/lib/job";
import type { Citation, Comparison, Paper } from "@/lib/types";
import { AgentFlow } from "@/components/agent-flow";
import { CitedText } from "@/components/cited-text";
import { download } from "@/components/report-view";
import { SourceDrawer } from "@/components/source-drawer";
import { Button, EmptyState, ErrorNote, Skeleton, StatusPill, percent } from "@/components/ui";

const Results = dynamic(() => import("@/components/verified-results"));

function shortName(title: string, n = 4) {
  const head = title.split(/[:—–]\s|\s-\s/)[0].trim();
  const words = head.split(/\s+/);
  return words.length <= n ? head : `${words.slice(0, n).join(" ")}…`;
}

export function CompareView() {
  const raw = useSearchParams().get("ids") ?? "";
  return <Selection key={raw} raw={raw} />;
}

function Selection({ raw }: { raw: string }) {
  const ids = useMemo(() => [...new Set(raw.split(",").filter(Boolean))].slice(0, 6), [raw]);
  const papers = useAsync(ids ? `cmp:${ids.join(",")}` : null, () => getPapers(ids!));
  const job = useAgentJob<Comparison>();
  const [comp, setComp] = useState<Comparison | null>(null);
  const [source, setSource] = useState<Citation | null>(null);

  const run = async (refresh = false) => {
    if (!ids) return;
    const out = await job.run("/v1/compare", { paper_ids: ids, refresh });
    if (out) setComp(out);
  };

  useEffect(() => {
    // opening the page starts the comparison (shared ones return at once from the cache)
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (ids.length >= 2) void run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);

  if (ids.length < 2) {
    return (
      <EmptyState
        title="Choose papers to compare"
        action={
          <Link href="/library" className="font-medium text-pen">
            Go to your projects
          </Link>
        }
      >
        In a project, tick two to six papers and press Compare.
      </EmptyState>
    );
  }
  const byId = new Map((papers.data ?? []).map((p) => [p.id, p]));
  const back = papers.data?.[0]?.project_id;

  return (
    <div className="comparison-desk mx-auto max-w-6xl px-6 py-8 lg:px-10">
      {back && (
        <Link href={`/projects/${back}`} className="inline-flex items-center gap-1 text-sm text-ink-3 hover:text-pen">
          <ArrowLeft className="size-3.5" /> Project
        </Link>
      )}
      <div className="mt-1 flex flex-wrap items-end justify-between gap-4">
        <h1 className="font-serif text-4xl tracking-tight">Comparing {ids.length} papers</h1>
        {comp && (
          <div className="flex gap-1">
            <Button variant="ghost" size="sm" onClick={() => download("comparison.md", comp.report_markdown)}>
              <Download className="size-4" /> Markdown
            </Button>
            {!(papers.data ?? []).every((p) => p.is_public) && (
              <Button variant="ghost" size="sm" onClick={() => run(true)} busy={job.running}>
                {!job.running && <RefreshCw className="size-4" />} Redo
              </Button>
            )}
          </div>
        )}
      </div>
      <ol className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm text-ink-2">
        {(comp?.doc_ids ?? ids).map((id, i) => (
          <li key={id}>
            <span className="mr-1 font-semibold text-ink">{String.fromCharCode(65 + i)}</span>
            {byId.get(id) ? (
              <Link href={`/papers/${id}`} className="hover:text-pen">
                {byId.get(id)!.title}
              </Link>
            ) : (
              <Skeleton className="inline-block h-4 w-40 align-middle" />
            )}
          </li>
        ))}
      </ol>

      {job.running && (
        <div className="mt-6 space-y-3">
          <JobControls job={job} />
          <AgentFlow kind="compare" state={job.flow} message={job.message} />
          <p className="text-sm text-ink-3">
            Each paper is saved after checking. Reopen this comparison to resume.
          </p>
        </div>
      )}
      <div className="mt-4">
        <ErrorNote error={job.error} onRetry={() => run()} />
      </div>
      <PartialEvidence parts={job.parts} open={setSource} />
      {comp && <Dashboard comp={comp} papers={byId} onOpen={setSource} />}
      <SourceDrawer citation={source} onClose={() => setSource(null)} />
    </div>
  );
}

function Dashboard({
  comp,
  papers,
  onOpen,
}: {
  comp: Comparison;
  papers: Map<string, Paper>;
  onOpen: (c: Citation) => void;
}) {
  const [aspect, setAspect] = useState("");
  const letter = (id: string) => String.fromCharCode(65 + comp.doc_ids.indexOf(id));
  const name = (id: string) => shortName(comp.titles[id] ?? papers.get(id)?.title ?? id);
  return (
    <div className="comparison mt-8 space-y-12">
      <section>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold">Side by side</h2>
          <StatusPill status={comp.overall_faithfulness >= 0.8 ? "ok" : "warn"}>
            Average support {percent(comp.overall_faithfulness)}
          </StatusPill>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="flex flex-wrap items-center gap-2 text-sm font-medium">
            Focus on
            <select value={aspect} onChange={(e) => setAspect(e.target.value)}
              className="max-w-full rounded border border-rule-2 bg-sheet px-3 py-2">
              <option value="">All aspects</option>
              {comp.aspects.map((a) => <option key={a}>{a}</option>)}
            </select>
          </label>
          <Button variant="secondary" size="sm" onClick={() => download("comparison.csv", comparisonCSV(comp, aspect), "text/csv;charset=utf-8")}>
            <Download size={15} /> Export CSV
          </Button>
        </div>
        <div className="matrix-frame" tabIndex={0} role="region" aria-label="Comparison matrix">
          <table
            className="w-full min-w-[720px] table-fixed text-left"
            style={{ minWidth: 144 + comp.doc_ids.length * 255 }}
          >
            <thead>
              <tr className="border-b border-rule-2">
                <th className="w-36 px-4 py-3 text-sm font-medium text-ink-3">Aspect</th>
                {comp.doc_ids.map((d) => (
                  <th key={d} className="px-4 py-3 text-sm font-semibold">
                    <span className="mr-1.5 text-pen">{letter(d)}</span>
                    {name(d)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {comp.aspects.filter((a) => !aspect || a === aspect).map((a) => (
                <tr key={a} className="border-b border-rule align-top last:border-0">
                  <th scope="row" className="px-4 py-4 text-sm font-medium">
                    {a}
                  </th>
                  {comp.doc_ids.map((d) => {
                    const cell = comp.cells.find((c) => c.aspect === a && c.doc_id === d);
                    const refs = new Map((cell?.citations ?? []).map((c) => [c.marker, c]));
                    return (
                      <td key={d} className="px-4 py-4">
                        <div className="matrix-study" aria-hidden="true">{letter(d)} · {name(d)}</div>
                        {cell?.status === "verified" && cell.text && cell.citations.length && cell.citations.every(c => c.doc_id === d) ? (
                          <CitedText
                            text={cell.text}
                            markers={[...refs.keys()]}
                            className="text-[15px] leading-relaxed"
                            onCite={(n) => refs.get(n) && onOpen(refs.get(n)!)}
                          />
                        ) : (
                          <span className="inline-flex items-center gap-1 text-sm text-ink-3">
                            <CircleAlert className="size-3.5" /> No verified passage
                          </span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <Results results={comp.results} open={onOpen} />
      <section>
        <h2 className="font-serif text-2xl">Agreements and conflicts</h2>
        <p className="mt-1 text-ink-2">
          Inspect checked findings together. A difference in experimental setup alone cannot establish a conflict.
        </p>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          {comp.cells
            .filter((c) => c.aspect === "Key results" && c.status === "verified")
            .map((c) => (
              <article key={c.doc_id} className="folio">
                <h3 className="font-semibold">{name(c.doc_id)}</h3>
                <CitedText
                  text={c.text}
                  onCite={(n) => {
                    const ref = c.citations.find((r) => r.marker === n);
                    if (ref) onOpen(ref);
                  }}
                />
              </article>
            ))}
        </div>
        {!comp.cells.some((c) => c.aspect === "Key results" && c.status === "verified") && (
          <p>No verified results to compare.</p>
        )}
      </section>
      <section className="folio timeline">
        <h2 className="font-serif text-2xl">Timeline of approaches</h2>
        <ol className="mt-4 grid gap-4 md:grid-cols-2">
          {[...comp.doc_ids]
            .sort((a, b) => (comp.years[a] ?? Infinity) - (comp.years[b] ?? Infinity))
            .map((id) => {
              const cell = comp.cells.find(
                (c) => c.doc_id === id && c.aspect === "Approach & architecture" && c.status === "verified",
              );
              return (
                <li className="border-l-2 border-pen pl-4" key={id}>
                  <Link href={"/papers/" + id} className="font-medium text-pen">
                    {comp.years[id] ?? "Undated"} · {name(id)}
                  </Link>
                  {cell && (
                    <CitedText
                      text={cell.text}
                      onCite={(n) => {
                        const ref = cell.citations.find((c) => c.marker === n);
                        if (ref) onOpen(ref);
                      }}
                    />
                  )}
                </li>
              );
            })}
        </ol>
      </section>
      {comp.similarity.length > 1 && (
        <section>
          <h2 className="text-lg font-semibold">How close the topics are</h2>
          <p className="mt-1 max-w-[65ch] text-sm text-ink-3">
            Similarity of each pair&apos;s text, from their passage embeddings. Higher means the papers cover more of
            the same ground.
          </p>
          <Heatmap ids={comp.doc_ids} matrix={comp.similarity} letter={letter} name={name} />
        </section>
      )}
    </div>
  );
}

function Heatmap({
  ids,
  matrix,
  letter,
  name,
}: {
  ids: string[];
  matrix: number[][];
  letter: (id: string) => string;
  name: (id: string) => string;
}) {
  const off = matrix.flatMap((row, i) => row.filter((_, j) => j !== i));
  const lo = Math.min(...off);
  const hi = Math.max(...off);
  return (
    <div className="mt-4 overflow-x-auto">
      <table className="text-sm">
        <thead>
          <tr>
            <th />
            {ids.map((d) => (
              <th key={d} className="px-1 pb-2 text-center font-semibold" title={name(d)}>
                {letter(d)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ids.map((a, i) => (
            <tr key={a}>
              <th scope="row" className="pr-3 text-left font-normal text-ink-2">
                <span className="mr-1.5 font-semibold text-ink">{letter(a)}</span>
                {name(a)}
              </th>
              {ids.map((b, j) => {
                const v = matrix[i][j];
                const t = i === j ? 0 : hi > lo ? (v - lo) / (hi - lo) : 0.5;
                return (
                  <td key={b} className="p-0.5">
                    <div
                      className="flex size-14 items-center justify-center rounded-[4px] tabular-nums"
                      style={{
                        background:
                          i === j
                            ? "var(--color-rule)"
                            : `color-mix(in srgb, var(--color-pen) ${Math.round(6 + t * 20)}%, var(--color-sheet))`,
                        color: "var(--color-ink)",
                      }}
                      title={`${name(a)} and ${name(b)}: ${v.toFixed(2)}`}
                    >
                      {i === j ? "–" : v.toFixed(2)}
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
