import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { getPages } from "@/lib/data";
import { apiGet } from "@/lib/api";
import type { Citation, Paper, ScholarPaper } from "@/lib/types";
import { references, type Edge } from "@/lib/library";
import { useAsync } from "@/lib/hooks";
import { Button, ErrorNote } from "./ui";

export function CitationMap({ papers, open }: { papers: Paper[]; open: (c: Citation) => void }) {
  const [list, setList] = useState(false);
  const [selected, setSelected] = useState("");
  const key = papers.map((p) => p.id).join(",");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  const graph = useAsync(key, async () => {
    active.current?.abort();
    const ctrl = new AbortController();
    active.current = ctrl;
    const signal = ctrl.signal;
    const edges: Edge[] = [];
    let unavailable = 0,
      lookups = 0;
    for (const p of papers) {
      if (signal.aborted) break;
      let local;
      try {
        local = references(p, await getPages(p.id), papers);
      } catch {
        unavailable++;
        continue;
      }
      if (local.length && (p.arxiv_id || p.doi || p.s2_id) && lookups < 5) {
        if (lookups++) await new Promise((r) => setTimeout(r, 1100));
        if (signal.aborted) break;
        try {
          const out = await apiGet<{ papers: ScholarPaper[] }>(
            "/v1/papers/" + p.id + "/discover?kind=references&limit=30",
          );
          for (const edge of local) {
            const t = papers.find((x) => x.id === edge.to)!;
            edge.corroborated = out.papers.some(
              (x) =>
                (x.doi && x.doi === t.doi) ||
                (x.s2_id && x.s2_id === t.s2_id) ||
                (x.arxiv_id && x.arxiv_id === t.arxiv_id),
            );
          }
        } catch {
          unavailable++;
        }
      }
      edges.push(...local);
    }
    return { edges, unavailable };
  });
  if (!graph.data)
    return graph.error ? (
      <ErrorNote error={graph.error} onRetry={graph.reload} />
    ) : (
      <p role="status">Matching bibliography entries to project papers…</p>
    );
  const { edges, unavailable } = graph.data;
  const nodes = papers
    .map((p, i) => ({ ...p, i, count: edges.filter((e) => e.to === p.id).length }))
    .sort((a, b) => b.count - a.count);
  const pairs = new Set(edges.map((e) => e.from + "/" + e.to));
  const visible = edges.filter((e) => !selected || e.from === selected || e.to === selected);
  const size = Math.max(400, nodes.length * 44);
  function node(id: string) {
    const i = nodes.findIndex((n) => n.id === id),
      theta = (i * 2 * Math.PI) / nodes.length - Math.PI / 2;
    return {
      ...nodes[i],
      x: size / 2 + (size / 2 - 68) * Math.cos(theta),
      y: size / 2 + (size / 2 - 68) * Math.sin(theta),
    };
  }
  return (
    <section className="space-y-3 p-3">
      <Button variant="secondary" onClick={() => setList(!list)}>
        {list ? "Graph view" : "List view"}
      </Button>
      <p className="text-sm text-ink-2">
        Arrows point to cited papers. Larger nodes have more incoming matches within this project. Only matching titles
        in readable bibliographies are shown. Coverage may be incomplete.
      </p>
      {!!unavailable && (
        <p role="status">
          Some sources were unavailable.{" "}
          <button className="text-pen underline" onClick={graph.reload}>
            Retry
          </button>
        </p>
      )}
      {!edges.length && <p>No matching references found.</p>}
      {!list && edges.length > 0 && (
        <div className="overflow-auto" tabIndex={0} role="region" aria-label="Citation network">
          <svg className="mx-auto max-w-full h-auto" width={size} height={size} viewBox={"0 0 " + size + " " + size}>
            <defs>
              <marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">
                <path d="M0 0 L6 3 L0 6Z" fill="var(--color-pen)" />
              </marker>
            </defs>
            {visible.map((e) => {
              const a = node(e.from),
                b = node(e.to),
                direction = Math.atan2(b.y - a.y, b.x - a.x),
                curve = pairs.has(e.to + "/" + e.from) ? 38 : 0,
                x = (a.x + b.x) / 2 - curve * Math.sin(direction),
                y = (a.y + b.y) / 2 + curve * Math.cos(direction),
                angle = Math.atan2(b.y - y, b.x - x),
                r = 19 + Math.min(10, b.count * 3);
              const d =
                "M" +
                a.x +
                " " +
                a.y +
                " Q" +
                x +
                " " +
                y +
                " " +
                (b.x - r * Math.cos(angle)) +
                " " +
                (b.y - r * Math.sin(angle));
              return (
                <g
                  key={a.id + b.id}
                  role="button"
                  tabIndex={0}
                  aria-label={a.title + " cites " + b.title}
                  onClick={() => open(e.citation)}
                  onKeyDown={(k) => {
                    if (k.key === "Enter" || k.key === " ") {
                      k.preventDefault();
                      open(e.citation);
                    }
                  }}
                >
                  <path fill="none" d={d} stroke="transparent" strokeWidth="16" />
                  <path fill="none" d={d} stroke="var(--color-pen)" strokeWidth="2" markerEnd="url(#arrow)" />
                </g>
              );
            })}
            {nodes.map((p) => {
              const n = node(p.id);
              return (
                <g key={n.id} transform={"translate(" + n.x + " " + n.y + ")"}>
                  {n.count > 0 && n.count === nodes[0].count && (
                    <circle r={33} fill="none" stroke="var(--marker)" strokeWidth="6" />
                  )}
                  <a href={"/papers/" + p.id} aria-label={p.title}>
                    <circle
                      r={17 + Math.min(10, n.count * 3)}
                      fill={selected === p.id ? "var(--color-pen)" : "var(--color-pen-wash)"}
                      stroke="var(--color-pen)"
                    />
                    <title>{p.title}</title>
                    {nodes.length <= 8 && <text y={n.y < size / 2 ? -41 : 48} textAnchor="middle" fill="var(--color-ink)" fontSize={13} fontWeight={600}>
                      {p.title.split(":")[0].slice(0, 15)}{p.title.split(":")[0].length > 15 ? "…" : ""}
                    </text>}
                    <text
                      y="5"
                      textAnchor="middle"
                      fill={selected === p.id ? "var(--color-sheet)" : "var(--color-pen)"}
                    >
                      {p.i + 1}
                    </text>
                  </a>
                </g>
              );
            })}
          </svg>
        </div>
      )}
      {nodes.map((n) => (
        <div key={n.id} className="flex justify-between gap-2 text-sm">
          <Link className="hover:underline" href={"/papers/" + n.id}>
            {n.i + 1}. {n.title}
          </Link>
          <button
            className="shrink-0 text-pen"
            aria-pressed={selected === n.id}
            onClick={() => setSelected(selected === n.id ? "" : n.id)}
          >
            {n.count} incoming
          </button>
        </div>
      ))}
      {visible.map((e) => (
        <button className="block text-left text-pen underline" key={e.from + e.to} onClick={() => open(e.citation)}>
          {node(e.from).title} → {node(e.to).title} · p. {e.citation.page}
          {e.corroborated ? " · Semantic Scholar match" : ""}
        </button>
      ))}
    </section>
  );
}
