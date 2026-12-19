import type { Citation, Paper, ReviewSection } from "./types";

export type Activity = {
  notes?: import("./types").LiteratureReview;
  reports: Record<string, ReviewSection[]>;
  questions: { question: string; paper: string | null; conversation: string }[];
};
export type Edge = { from: string; to: string; citation: Citation; corroborated?: boolean };

const words = (s: string) =>
  s
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();

export function references(source: Paper, pages: string[], papers: Paper[]): Edge[] {
  const found: Edge[] = [];
  let bibliography = false;
  for (const [index, page] of pages.entries()) {
    const heading = page.match(
      /(?:^|\n)\s*(?:\d+\.?\s*)?(references|bibliography|参考文献|literaturverzeichnis)\s*(?:\n|$)/i,
    );
    if (heading) bibliography = true;
    if (!bibliography) continue;
    const text = page.slice(heading?.index ?? 0);
    if (/^\s*appendix\b/im.test(text) && !heading) break;
    for (const target of papers) {
      const title = words(target.title);
      if (
        target.id === source.id ||
        title.length < 14 ||
        found.some((e) => e.to === target.id) ||
        papers.filter((p) => words(p.title) === title).length !== 1
      )
        continue;
      const match = new RegExp(
        "(?<![\\p{L}\\p{N}])" + title.split(" ").join("[^\\p{L}\\p{N}]+") + "(?![\\p{L}\\p{N}])",
        "iu",
      ).exec(text);
      if (match)
        found.push({
          from: source.id,
          to: target.id,
          citation: {
            doc_id: source.id,
            title: source.title,
            page: index + 1,
            year: source.year,
            marker: found.length + 1,
            section: "References",
            snippet: text.slice(Math.max(0, match.index - 65), match.index + match[0].length + 70),
            chunk_id: source.id + "-" + index,
          },
        });
    }
  }
  return found;
}

export function method(section?: ReviewSection) {
  if (section?.status === "verified") {
    for (const citation of section.citations) {
      for (const pattern of [
        /\b(?:dense|sparse|hybrid) retrieval\b/i,
        /\b(?:random forests?|support vector machines?|transformers?|convolutional neural networks?|reinforcement learning|graph neural networks?|diffusion models?|contrastive learning|late interaction|regression|meta-analysis|randomized controlled trial)\b/i,
      ]) {
        const term = citation.snippet.match(pattern)?.[0].toLowerCase();
        if (term && section.text.toLowerCase().includes(term)) return { name: term, citation };
      }
    }
  }
  return { name: "Unclassified", citation: null };
}
