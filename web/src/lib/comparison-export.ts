import type { Comparison } from "./types";

// Guard spreadsheet formula prefixes even behind whitespace, then escape RFC 4180 fields.
function field(raw: string) {
  const text = /^[\s\u0000-\u001f]*[=+@-]/u.test(raw.normalize("NFKC")) ? "'" + raw : raw;
  return '"' + text.replaceAll('"', '""') + '"';
}

export function comparisonCSV(comp: Pick<Comparison, "titles" | "doc_ids" | "aspects" | "cells">, aspect = "") {
  const rows = [["Paper", "Title", "Aspect", "Finding", "Evidence"]];
  for (const a of comp.aspects) {
    if (aspect && a !== aspect) continue;
    comp.doc_ids.forEach((id, i) => {
      const cell = comp.cells.find((c) => c.doc_id === id && c.aspect === a);
      const verified =
        cell?.status === "verified" &&
        cell.text &&
        cell.citations.length &&
        cell.citations.every((c) => c.doc_id === id);
      const evidence = verified
        ? cell.citations
            .map((c) => "[" + c.marker + "] p. " + c.page + " · " + c.section + " · " + c.snippet)
            .join("\n")
        : "";
      rows.push([
        String.fromCharCode(65 + i),
        comp.titles[id] ?? id,
        a,
        verified ? cell.text : "No verified passage",
        evidence,
      ]);
    });
  }
  return rows.map((row) => row.map(field).join(",")).join("\r\n");
}
