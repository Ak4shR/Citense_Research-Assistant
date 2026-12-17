"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, CircleAlert, Download, RefreshCw } from "lucide-react";
import { getPapers } from "@/lib/data";
import { useAsync } from "@/lib/hooks";
import { useAgentJob } from "@/lib/job";
import type { Citation, Comparison, ComparisonResult, Paper } from "@/lib/types";
import { AgentFlow } from "@/components/agent-flow";
import { CitedText } from "@/components/cited-text";
import { download } from "@/components/report-view";
import { SourceDrawer } from "@/components/source-drawer";
import { Button, EmptyState, ErrorNote, Skeleton, StatusPill, percent } from "@/components/ui";

function shortName(title: string, n = 4) {
  const head = title.split(/[:—–]\s|\s-\s/)[0].trim();
  const words = head.split(/\s+/);
  return words.length <= n ? head : `${words.slice(0, n).join(" ")}…`;
}

export function CompareView() {
  const raw = useSearchParams().get("ids") ?? "";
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
      <EmptyState title="Choose papers to compare" action={<Link href="/library" className="font-medium text-pen">Go to your projects</Link>}>
        In a project, tick two to six papers and press Compare.
      </EmptyState>
    );
  }
  const byId = new Map((papers.data ?? []).map((p) => [p.id, p]));
  const back = papers.data?.[0]?.project_id;

  return (
    <div className="mx-auto max-w-6xl px-6 py-8 lg:px-10">
      {back && (
        <Link href={`/projects/${back}`} className="inline-flex items-center gap-1 text-sm text-ink-3 hover:text-pen">
          <ArrowLeft className="size-3.5" /> Project
        </Link>
      )}
      <div className="mt-1 flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Comparing {ids.length} papers</h1>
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
        {ids.map((id, i) => (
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

      {(job.running || (!comp && Object.keys(job.flow).length > 0)) && (
        <div className="mt-6 space-y-3">
          <AgentFlow kind="compare" state={job.flow} message={job.message} />
          <p className="text-sm text-ink-3">Comparisons of the demo papers are shared and appear instantly; new ones take one to three minutes.</p>
        </div>
      )}
      <div className="mt-4">
        <ErrorNote error={job.error} onRetry={() => run()} />
      </div>
      {comp && <Dashboard comp={comp} papers={byId} onOpen={setSource} />}
      <SourceDrawer citation={source} onClose={() => setSource(null)} />
    </div>
  );
}

function Dashboard({ comp, papers, onOpen }: { comp: Comparison; papers: Map<string, Paper>; onOpen: (c: Citation) => void }) {
  const letter = (id: string) => String.fromCharCode(65 + comp.doc_ids.indexOf(id));
  const name = (id: string) => shortName(comp.titles[id] ?? papers.get(id)?.title ?? id);
  return (
    <div className="mt-8 space-y-12">
      <section className="grid gap-8 lg:grid-cols-[1.4fr_1fr]">
        <div>
          <h2 className="text-lg font-semibold">In short</h2>
          <p className="prose-read mt-2">{comp.summary}</p>
          {comp.best_for.length > 0 && (
            <dl className="mt-5 space-y-3">
              {comp.best_for.map((b) => (
                <div key={b.paper}>
                  <dt className="font-medium">{b.paper}</dt>
                  <dd className="text-ink-2">Use when {b.use_when.replace(/^use (it )?when /i, "")}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
        <div className="space-y-6">
          {comp.similarities.length > 0 && (
            <div>
              <h3 className="font-semibold">What they share</h3>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-ink-2">{comp.similarities.map((s) => <li key={s}>{s}</li>)}</ul>
            </div>
          )}
          {comp.differences.length > 0 && (
            <div>
              <h3 className="font-semibold">Where they differ</h3>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-ink-2">{comp.differences.map((s) => <li key={s}>{s}</li>)}</ul>
            </div>
          )}
        </div>
      </section>

      <section>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold">Side by side</h2>
          <StatusPill status={comp.overall_faithfulness >= 0.8 ? "ok" : "warn"}>Average support {percent(comp.overall_faithfulness)}</StatusPill>
        </div>
        <div className="mt-3 overflow-x-auto rounded-[var(--radius-panel)] border border-rule bg-sheet">
          <table className="w-full min-w-[720px] table-fixed text-left">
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
              {comp.aspects.map((a) => (
                <tr key={a} className="border-b border-rule align-top last:border-0">
                  <th scope="row" className="px-4 py-4 text-sm font-medium">
                    {a}
                  </th>
                  {comp.doc_ids.map((d) => {
                    const cell = comp.cells.find((c) => c.aspect === a && c.doc_id === d);
                    const refs = new Map((cell?.citations ?? []).map((c) => [c.marker, c]));
                    return (
                      <td key={d} className="px-4 py-4">
                        {cell?.text ? (
                          <CitedText text={cell.text} className="text-[15px] leading-relaxed" onCite={(n) => refs.get(n) && onOpen(refs.get(n)!)} />
                        ) : (
                          <span className="inline-flex items-center gap-1 text-sm text-ink-3">
                            <CircleAlert className="size-3.5" /> Not stated in the paper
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

      {comp.results.length > 0 && <Results results={comp.results} letter={letter} />}

      {comp.similarity.length > 1 && (
        <section>
          <h2 className="text-lg font-semibold">How close the topics are</h2>
          <p className="mt-1 max-w-[65ch] text-sm text-ink-3">Similarity of each pair&apos;s text, from their passage embeddings. Higher means the papers cover more of the same ground.</p>
          <Heatmap ids={comp.doc_ids} matrix={comp.similarity} letter={letter} name={name} />
        </section>
      )}
    </div>
  );
}

/** Reported numbers grouped by dataset and metric; the best value in each group is marked. */
function Results({ results, letter }: { results: ComparisonResult[]; letter: (id: string) => string }) {
  const groups = useMemo(() => {
    const m = new Map<string, ComparisonResult[]>();
    for (const r of results) {
      const k = `${r.dataset}|${r.metric}`;
      m.set(k, [...(m.get(k) ?? []), r]);
    }
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length).slice(0, 8);
  }, [results]);
  return (
    <section>
      <h2 className="text-lg font-semibold">Reported results</h2>
      <p className="mt-1 text-sm text-ink-3">Numbers as each paper reports them. Setups can differ, so compare within a paper&apos;s own conditions.</p>
      <div className="mt-4 grid gap-8 md:grid-cols-2">
        {groups.map(([key, rows]) => {
          const [dataset, metric] = key.split("|");
          const higher = rows[0].higher_is_better;
          const max = Math.max(...rows.map((r) => Math.abs(r.value))) || 1;
          const best = higher ? Math.max(...rows.map((r) => r.value)) : Math.min(...rows.map((r) => r.value));
          const sorted = [...rows].sort((a, b) => (higher ? b.value - a.value : a.value - b.value)).slice(0, 8);
          return (
            <figure key={key}>
              <figcaption className="text-sm">
                <span className="font-medium">{metric}</span> on {dataset} <span className="text-ink-3">({higher ? "higher" : "lower"} is better)</span>
              </figcaption>
              <ul className="mt-2 space-y-1.5">
                {sorted.map((r, i) => (
                  <li key={i} className="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3 text-sm" title={r.evidence}>
                    <span className="truncate text-ink-2">
                      <span className="mr-1 font-semibold text-ink">{letter(r.doc_id)}</span>
                      {r.method}
                    </span>
                    <span className="flex items-center gap-2">
                      <span
                        className="h-3.5 rounded-r-[4px]"
                        style={{
                          width: `${Math.max(2, (Math.abs(r.value) / max) * 100) * 0.78}%`,
                          background: r.value === best ? "var(--color-pen)" : "color-mix(in srgb, var(--color-pen) 35%, white)",
                        }}
                      />
                      <span className="tabular-nums text-ink">
                        {r.value.toLocaleString(undefined, { maximumFractionDigits: 3 })}
                        {r.value === best && <span className="ml-1 text-ink-3">best</span>}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </figure>
          );
        })}
      </div>
    </section>
  );
}

function Heatmap({ ids, matrix, letter, name }: { ids: string[]; matrix: number[][]; letter: (id: string) => string; name: (id: string) => string }) {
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
                        background: i === j ? "var(--color-rule)" : `color-mix(in srgb, var(--color-pen) ${Math.round(12 + t * 70)}%, white)`,
                        color: t > 0.55 && i !== j ? "#fff" : "var(--color-ink)",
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
