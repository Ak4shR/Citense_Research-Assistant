import { expect, it } from "vitest";
import { references, method } from "@/lib/library";
import type { Paper, ReviewSection } from "@/lib/types";
const a = { id: "1", title: "A project paper" } as Paper,
  b = { id: "2", title: "Attention Is All You Need" } as Paper;
it("requires a reference heading, skips duplicate titles and preserves exact page", () => {
  expect(references(a, [b.title], [a, b])).toEqual([]);
  const pages = ["intro", "References\nA. Author. Attention is all\nyou need. 2017"];
  expect(references(a, pages, [a, b])).toMatchObject([
    { from: "1", to: "2", citation: { page: 2, snippet: expect.stringContaining("all\nyou") } },
  ]);
  expect(references(a, pages, [a, b, { ...b, id: "3" }])).toEqual([]);
});
it("requires a verified method backed by a passage", () => {
  const s = {
    status: "verified",
    text: "Dense retrieval [1]",
    citations: [{ snippet: "Other methods" }],
  } as ReviewSection;
  expect(method(s).citation).toBeNull();
  s.citations[0].snippet = "We use dense retrieval";
  expect(method(s).name).toBe("dense retrieval");
  expect(method({ ...s, status: "retry" }).citation).toBeNull();
});
