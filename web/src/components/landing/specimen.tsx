"use client";

import { useEffect, useRef, useState } from "react";
import { CircleCheck, FileText } from "lucide-react";

const passages = [
  {
    claim: "The Transformer replaces recurrence and convolutions with attention.",
    section: "Abstract",
    page: 1,
    lead: "We propose a new simple network architecture, the Transformer, ",
    mark: "based solely on attention mechanisms, dispensing with recurrence and convolutions entirely.",
  },
  {
    claim: "It encodes word position with sine and cosine functions.",
    section: "3.5   Positional encoding",
    page: 6,
    lead: "In this work, ",
    mark: "we use sine and cosine functions of different frequencies:",
  },
];

export function Specimen() {
  const [active, setActive] = useState(0);
  const p = passages[active];
  const stage = useRef<HTMLDivElement>(null);
  const line = useRef<SVGPathElement>(null);
  useEffect(() => {
    const root = stage.current!;
    const draw = () => {
      const box = root.getBoundingClientRect();
      const start = root.querySelector('[aria-pressed="true"]')!.getBoundingClientRect();
      const end = root.querySelector("mark")!.getClientRects()[0];
      if (!end) return;
      const x = start.right - box.left,
        y = start.top - box.top + start.height / 2;
      const u = root.querySelector("article")!.getBoundingClientRect().left - box.left;
      const v = end.top - box.top + end.height / 2;
      // Keep the connector out of both text columns.
      const right = root.querySelector("section")!.getBoundingClientRect().right - box.left;
      const mid = (u + right) / 2;
      line.current?.setAttribute(
        "d",
        u > x
          ? "M" + x + " " + y + " H" + right + " C" + mid + " " + y + " " + mid + " " + v + " " + u + " " + v
          : "M" + x + " " + y + " H" + (right + 6) + " V" + v + " H" + right,
      );
    };
    const observer = new ResizeObserver(draw);
    observer.observe(root);
    observer.observe(root.querySelector("article")!);
    draw();
    return () => observer.disconnect();
  }, [active]);
  return (
    <div ref={stage} className="proof-stage">
      <section>
        <h2>How does the Transformer handle word order?</h2>
        {passages.map(({ claim }, i) => (
          <p key={i}>
            <span className={i === active ? "sweep" : ""}>{claim}</span>
            <button
              type="button"
              className="cite"
              aria-pressed={active === i}
              onClick={() => setActive(i)}
              aria-label={"Show source " + (i + 1)}
            >
              {i + 1}
            </button>
          </p>
        ))}
        <div className="flex flex-wrap items-center gap-2 text-sm text-ink-2">
          <CircleCheck size={16} className="text-ok" /> Both claims supported
        </div>
      </section>
      <svg aria-hidden="true" className="connector">
        <path ref={line} key={active} pathLength="1" />
      </svg>
      <article aria-live="polite">
        <div className="flex items-center gap-2 border-b border-rule pb-3 text-sm font-medium">
          <FileText size={16} /> Attention Is All You Need{" "}
          <span className="ml-auto whitespace-nowrap">p. {p.page}</span>
        </div>
        <h3>{p.section}</h3>
        <p>
          {p.lead}
          <mark className="evidence sweep" key={active}>
            {p.mark}
          </mark>
        </p>
        <div className="mt-5 text-xs text-ink-3">Vaswani et al. · 2017</div>
      </article>
    </div>
  );
}
