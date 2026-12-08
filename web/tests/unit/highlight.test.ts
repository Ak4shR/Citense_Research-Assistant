import { describe, expect, it } from "vitest";
import { escapeHtml, matchItems, tokens } from "@/lib/highlight";

const page = [
  "4 Results",
  "On Natural Questions, HyRAG reaches 45.8 EM, compared with 41.5 EM for DPR and 32.6 EM for BM25.",
  "Retrieval recall@20 on Natural Questions improves to 84.1 for HyRAG. On HotpotQA, HyRAG obtains",
  "38.9 EM while Contriever obtains 35.2 EM.",
  "Contextual chunk headers add 1.6 EM on Natural Questions.",
];

describe("finding a cited passage on a PDF page", () => {
  it("marks the lines that hold the passage, across line breaks", () => {
    const hits = matchItems(page, "Retrieval recall@20 on Natural Questions improves to 84.1 for HyRAG. On HotpotQA, HyRAG obtains 38.9 EM while Contriever obtains 35.2 EM.");
    expect([...hits].sort()).toEqual([2, 3]);
  });

  it("survives hyphenation, case and accents", () => {
    const hits = matchItems(["Café-style re-", "ranking improves the RESULTS a lot here today"], "cafe style re ranking improves the results a lot");
    expect(hits.size).toBe(2);
  });

  it("ignores short, common overlaps", () => {
    expect(matchItems(page, "Natural Questions is a dataset of real Google search queries with answers").size).toBe(0);
    expect(matchItems(page, "").size).toBe(0);
  });

  it("tokenises and escapes safely", () => {
    expect(tokens("Recall@20, nDCG@10!")).toEqual(["recall", "20", "ndcg", "10"]);
    expect(escapeHtml(`<img src=x onerror="a">&'`)).toBe("&lt;img src=x onerror=&quot;a&quot;&gt;&amp;&#39;");
  });
});
