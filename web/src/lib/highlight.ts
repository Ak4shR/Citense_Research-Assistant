/**
 * Find which text items of a PDF page belong to a cited passage.
 *
 * PDF text comes in fragments (roughly one per line) and hyphenation / spacing differ from the extracted text, so
 * matching is done on word 4-grams: every page word that starts a 4-gram also found in the passage (and the words
 * it covers) is part of the highlight. Returns the indices of the items to mark.
 */
const word = /[\p{L}\p{N}]+/gu;

export function tokens(text: string): string[] {
  return (text.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").match(word) ?? []).filter(Boolean);
}

export function matchItems(items: string[], passage: string, n = 4): Set<number> {
  const target = tokens(passage);
  const hits = new Set<number>();
  if (target.length < n) {
    if (!target.length) return hits;
    n = target.length;
  }
  const grams = new Set<string>();
  for (let i = 0; i + n <= target.length; i++) grams.add(target.slice(i, i + n).join(" "));

  const pageWords: string[] = [];
  const owner: number[] = [];
  items.forEach((str, idx) => {
    for (const t of tokens(str)) {
      pageWords.push(t);
      owner.push(idx);
    }
  });
  const covered = new Uint8Array(pageWords.length);
  for (let i = 0; i + n <= pageWords.length; i++) {
    if (grams.has(pageWords.slice(i, i + n).join(" "))) covered.fill(1, i, i + n);
  }
  // ignore stray matches: keep only runs of at least 2n words (a real passage, not a common phrase)
  let start = -1;
  for (let i = 0; i <= covered.length; i++) {
    if (i < covered.length && covered[i]) {
      if (start < 0) start = i;
    } else if (start >= 0) {
      if (i - start >= Math.min(2 * n, target.length)) for (let j = start; j < i; j++) hits.add(owner[j]);
      start = -1;
    }
  }
  return hits;
}

export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
