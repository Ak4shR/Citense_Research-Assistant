import { scaleLinear } from "d3-scale";
import type { ComparisonResult, Citation } from "@/lib/types";

export function comparable(results: ComparisonResult[]) {
  const groups = new Map<string, ComparisonResult[]>();
  for (const r of results) {
    if (
      !r.verified ||
      !r.page ||
      !r.evidence ||
      !Number.isFinite(r.value) ||
      r.value < 0 ||
      r.value > 100 ||
      !/(?:\d)\s*%/.test(r.evidence)
    )
      continue;
    const key = JSON.stringify([r.dataset.trim().toLowerCase(), r.metric.trim().toLowerCase(), r.higher_is_better]);
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  return [...groups.values()].filter((rows) => new Set(rows.map((r) => r.doc_id)).size > 1);
}

export default function VerifiedResults({
  results,
  open,
}: {
  results: ComparisonResult[];
  open: (c: Citation) => void;
}) {
  const width = scaleLinear().domain([0, 100]).range([0, 100]).clamp(true);
  const groups = comparable(results);
  return (
    <section className="folio">
      <h2 className="font-serif text-2xl">Comparable results</h2>
      {!groups.length ? (
        <p className="mt-2 text-ink-2">
          No two papers have checked percentages for the same dataset and metric. Compare their evidence in the matrix
          instead.
        </p>
      ) : (
        <p>Matched by dataset, metric and percentage units. Splits and experimental settings may differ.</p>
      )}
      {groups.map((rows, i) => {
        const same = rows.every((r) => r.value === rows[0].value);
        return (
          <figure key={i} className="mt-5">
            <figcaption className="font-semibold">
              {rows[0].dataset} · {rows[0].metric} (%)
            </figcaption>
            <p className="mb-2 text-sm text-ink-2">
              {same
                ? "Reported values agree."
                : "Reported values differ. Check the setups before inferring a conflict."}
            </p>
            <div className="overflow-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <th>Paper</th>
                    <th>Method</th>
                    <th>Result</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, j) => {
                    const cite = () =>
                      open({
                        doc_id: r.doc_id,
                        title: r.paper,
                        page: r.page!,
                        section: r.dataset,
                        year: null,
                        marker: j + 1,
                        snippet: r.evidence,
                        chunk_id: "",
                      });
                    return (
                      <tr key={j} className="border-t border-rule">
                        {[r.paper, r.method, r.value + "%", "p. " + r.page].map((label, k) => (
                          <td key={k} className="py-2 pr-3">
                            <button className="text-left text-pen hover:underline" onClick={cite}>
                              {label}
                            </button>
                          </td>
                        ))}
                        <td className="w-1/3 min-w-28">
                          <button
                            onClick={cite}
                            aria-label={r.paper + " " + r.value + " percent, show source"}
                            className="block h-7 w-full rounded bg-paper"
                          >
                            <span className="block h-4 rounded bg-pen" style={{ width: width(r.value) + "%" }} />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </figure>
        );
      })}
    </section>
  );
}
