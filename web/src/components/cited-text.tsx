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

type Part = { kind: "text"; text: string } | { kind: "cite"; ns: number[] };

function citeButtons(ns: number[], key: string, active: number | null, onCite?: (n: number) => void): ReactNode[] {
  return ns.map((n, i) => (
    <button
      key={`${key}-${i}`}
      type="button"
      className="cite"
      aria-pressed={active === n}
      aria-label={`Show source ${n}`}
      onClick={() => onCite?.(n)}
    >
      {n}
    </button>
  ));
}

/**
 * Text with pressable citation markers. Each group of markers is kept on one line with the word before it and the
 * punctuation before the group ("pairs.¹ ²"), so a marker never wraps onto a line of its own.
 */
function inline(text: string, active: number | null, onCite?: (n: number) => void, known?: Set<number>): ReactNode[] {
  // 1. split into text and marker groups; consecutive groups ("[1] [2]") merge into one
  const parts: Part[] = [];
  let last = 0;
  for (const m of text.matchAll(MARKER)) {
    const start = m.index ?? 0;
    const between = text.slice(last, start);
    const ns = expandMarkers(m[1]).filter((n) => !known || known.has(n));
    const prev = parts[parts.length - 1];
    if (prev?.kind === "cite" && !between.trim()) prev.ns.push(...ns);
    else {
      const after = text.slice(start + m[0].length).trimStart().charAt(0);
      // a dropped marker right before punctuation mustn't leave a stray space ("one ." -> "one.")
      const keep = !ns.length && /[.,;:!?)。！？]/.test(after) ? between.replace(/\s+$/, "") : between;
      if (keep) parts.push({ kind: "text", text: keep });
      if (ns.length) parts.push({ kind: "cite", ns });
    }
    last = start + m[0].length;
    if (!ns.length) last += text.slice(last).match(/^\s+(?=[.,;:!?)。！？])/)?.[0].length ?? 0;
  }
  if (last < text.length) parts.push({ kind: "text", text: text.slice(last) });

  // 2. render, gluing each marker group to its neighbours
  const nodes: ReactNode[] = [];
  let key = 0;
  for (let i = 0; i < parts.length; i++) {
    const part = parts[i];
    if (part.kind === "text") {
      // text right before a marker group is rendered with the group, so its last word can be glued to it
      if (parts[i + 1]?.kind !== "cite") nodes.push(...bold(part.text, key++));
      continue;
    }
    let word = "";
    const prev = parts[i - 1];
    if (prev?.kind === "text") {
      const trimmed = prev.text.replace(/\s+$/, "");
      word = trimmed.match(/\S+$/)?.[0] ?? "";
      nodes.push(...bold(trimmed.slice(0, trimmed.length - word.length), key++));
    }
    // and the punctuation off the text that follows
    let punct = "";
    const next = parts[i + 1];
    if (next?.kind === "text") {
      const m = next.text.match(/^\s*([.,;:!?)\]。！？]+)/);
      if (m) {
        punct = m[1];
        next.text = next.text.slice(m[0].length);
      }
    }
    nodes.push(
      <span key={`g${key++}`} className="whitespace-nowrap">
        {word && bold(word, key++)}
        {punct}
        {citeButtons(part.ns, `c${key++}`, active, onCite)}
      </span>,
    );
  }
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
