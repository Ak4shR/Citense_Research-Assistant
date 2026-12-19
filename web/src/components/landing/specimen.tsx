"use client";

import { useState } from "react";
import { CircleCheck } from "lucide-react";
import { cx } from "../ui";

// Demo corpus, Attention Is All You Need, pages 1 and 6.
const PASSAGES = {
  1: {page:1,section:"Abstract",mark:"based solely on attention mechanisms, dispensing with recurrence and convolutions entirely"},
  2: {page:6,section:"§ 3.5",mark:"we use sine and cosine functions of different frequencies"}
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
    <div className="relative isolate before:absolute before:inset-0 before:-z-10 before:rotate-3 before:rounded-3xl before:bg-pen-wash before:ring-1 before:ring-rule">
      <div className="rounded-[var(--radius-panel)] border border-rule bg-sheet p-5 shadow-[0_30px_60px_-35px_rgb(24_32_58/0.45)] sm:p-6">
        <p className="text-sm font-semibold text-ink">How does the Transformer handle word order without recurrence?</p>
        <div className="prose-read mt-3 text-[16.5px]">
          <p>
            The Transformer replaces recurrence and convolutions with attention{cite(1)}. It encodes position using sine and cosine functions at different frequencies{cite(2)}.
          </p>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <span className="inline-flex items-center gap-1 rounded-full bg-ok-wash px-2 py-0.5 text-xs font-medium text-ok">
            <CircleCheck className="size-3.5" /> 2 of 2 sentences supported
          </span>
          <span className="text-ink-3">Select a citation to inspect it</span>
        </div>
      </div>
      <div
        aria-live="polite"
        className="relative z-10 -mt-3 ml-6 rounded-[var(--radius-panel)] border border-rule bg-sheet p-5 shadow-[0_24px_50px_-30px_rgb(24_32_58/0.5)] sm:ml-14"
      >
        <div className="flex items-baseline justify-between text-xs text-ink-3">
          <span>Attention Is All You Need</span>
          <span>
            p. {p.page}, {p.section}
          </span>
        </div>
        <p key={active} className="mt-2 font-serif text-[15px] leading-relaxed text-ink-2">
          
          <mark className={cx("evidence text-ink")}>{p.mark}</mark>
          
        </p>
      </div>
    </div>
  );
}
