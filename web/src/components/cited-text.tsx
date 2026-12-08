"use client";

import { Fragment, type ReactNode } from "react";
import { matchItems } from "@/lib/highlight";
import { cx } from "./ui";

const MARKER = /\[(\d+(?:\s*[,;–—-]\s*\d+)*)\]/g;

export function expandMarkers(group: string): number[] {
  const out: number[] = [];
  for (const part of group.split(/\s*[,;]\s*/)) {
    const range = part.split(/\s*[–—-]\s*/).map((x) => parseInt(x, 10));
    if (range.length === 2 && range[1] >= range[0] && range[1] - range[0] < 30) {
      for (let i = range[0]; i <= range[1]; i++) out.push(i);
    } else if (!Number.isNaN(range[0])) out.push(range[0]);
  }
  return out;
}

function inline(text: string, active: number | null, onCite?: (n: number) => void, known?: Set<number>): ReactNode[] {
  const nodes: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(MARKER)) {
    const start = m.index ?? 0;
    if (start > last) nodes.push(...bold(text.slice(last, start), key++));
    for (const n of expandMarkers(m[1])) {
      if (known && !known.has(n)) continue;
      nodes.push(
        <button
          key={`c${key++}`}
          type="button"
          className="cite"
          aria-pressed={active === n}
          aria-label={`Show source ${n}`}
          onClick={() => onCite?.(n)}
        >
          {n}
        </button>,
      );
    }
    last = start + m[0].length;
  }
  if (last < text.length) nodes.push(...bold(text.slice(last), key++));
  return nodes;
}

function bold(text: string, key: number): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={`${key}-${i}`}>{part.slice(2, -2)}</strong> : <Fragment key={`${key}-${i}`}>{part}</Fragment>,
  );
}

/** Answer / report text with pressable citation markers. Paragraphs and "- " bullet lists are kept. */
export function CitedText({
  text,
  active = null,
  onCite,
  markers,
  className,
}: {
  text: string;
  active?: number | null;
  onCite?: (n: number) => void;
  markers?: number[];
  className?: string;
}) {
  const known = markers ? new Set(markers) : undefined;
  const blocks = text.trim().split(/\n\s*\n/);
  return (
    <div className={cx("prose-read", className)}>
      {blocks.map((block, bi) => {
        const lines = block.split("\n").filter((l) => l.trim());
        const bullets = lines.filter((l) => /^\s*(?:[-*•]|\d+[.)])\s+/.test(l));
        if (bullets.length && bullets.length === lines.length) {
          return (
            <ul key={bi}>
              {lines.map((l, li) => (
                <li key={li}>{inline(l.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, ""), active, onCite, known)}</li>
              ))}
            </ul>
          );
        }
        return <p key={bi}>{inline(lines.join(" "), active, onCite, known)}</p>;
      })}
    </div>
  );
}

/** Show `text` with the sentences that match `evidence` highlighted (tolerant of spacing, case and hyphenation). */
export function Highlighted({ text, evidence }: { text: string; evidence?: string }) {
  const flat = text.replace(/\s+/g, " ").trim();
  if (!evidence) return <>{flat}</>;
  const parts = flat.split(/(?<=[.!?])\s+(?=[A-Z0-9(\[])/);
  const hits = matchItems(parts, evidence, 3);
  if (!hits.size) return <>{flat}</>;
  return (
    <>
      {parts.map((p, i) => (
        <Fragment key={i}>
          {i > 0 && " "}
          {hits.has(i) ? <mark className="evidence">{p}</mark> : p}
        </Fragment>
      ))}
    </>
  );
}
