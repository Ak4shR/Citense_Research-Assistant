"use client";

import { useState } from "react";
import { CircleCheck, CircleSlash } from "lucide-react";
import { cx } from "../ui";

// Built from the synthetic HyRAG example paper that ships with Citense (data/sample) - illustrative numbers.
const PASSAGES = {
  1: {
    page: 3,
    section: "4 Results",
    before: "",
    mark: "On Natural Questions, HyRAG reaches 45.8 EM, compared with 41.5 EM for DPR and 32.6 EM for BM25.",
    after: " Retrieval recall@20 on Natural Questions improves to 84.1 for HyRAG.",
  },
  2: {
    page: 3,
    section: "4 Results",
    before: "Contextual chunk headers add 1.6 EM on Natural Questions. ",
    mark: "Varying the RRF constant between 20 and 100 changes EM by less than 0.5 points",
    after: ", showing that the method is insensitive to this hyperparameter.",
  },
} as const;

/** The landing page's live example: press a citation and see the passage it points to. */
export function Specimen() {
  const [active, setActive] = useState<1 | 2>(1);
  const p = PASSAGES[active];
  const cite = (n: 1 | 2) => (
    <button type="button" className="cite" aria-pressed={active === n} onClick={() => setActive(n)} aria-label={`Show source ${n}`}>
      {n}
    </button>
  );
  return (
    <div className="relative">
      <div className="rounded-[var(--radius-panel)] border border-rule bg-sheet p-5 shadow-[0_30px_60px_-35px_rgb(24_32_58/0.45)] sm:p-6">
        <p className="text-sm font-semibold text-ink">How much does hybrid retrieval help on Natural Questions?</p>
        <div className="prose-read mt-3 text-[16.5px]">
          <p>
            Fusing BM25 and dense results lifts exact match to 45.8, against 41.5 for DPR alone{cite(1)}. The gain is stable: changing the fusion
            constant moves the score by under half a point{cite(2)}.{" "}
            <span className="text-ink-3 line-through decoration-bad/60">It also halves retrieval latency.</span>
          </p>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <span className="inline-flex items-center gap-1 rounded-full bg-ok-wash px-2 py-0.5 text-xs font-medium text-ok">
            <CircleCheck className="size-3.5" /> 2 of 2 sentences supported
          </span>
          <span className="inline-flex items-center gap-1 text-ink-3">
            <CircleSlash className="size-3.5" /> 1 removed: not in the cited source
          </span>
        </div>
      </div>
      <div
        aria-live="polite"
        className="relative z-10 -mt-3 ml-6 rounded-[var(--radius-panel)] border border-rule bg-[#fdfdfb] p-5 shadow-[0_24px_50px_-30px_rgb(24_32_58/0.5)] sm:ml-14"
      >
        <div className="flex items-baseline justify-between text-xs text-ink-3">
          <span>HyRAG: Hybrid Sparse-Dense Retrieval (example paper)</span>
          <span>
            p. {p.page}, {p.section}
          </span>
        </div>
        <p key={active} className="mt-2 font-serif text-[15px] leading-relaxed text-ink-2">
          {p.before}
          <mark className={cx("evidence text-ink")}>{p.mark}</mark>
          {p.after}
        </p>
      </div>
    </div>
  );
}
