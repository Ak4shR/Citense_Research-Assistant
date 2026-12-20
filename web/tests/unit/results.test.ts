import { it, expect } from "vitest";
import { comparable } from "@/components/verified-results";
import type { ComparisonResult } from "@/lib/types";
it("requires two distinct papers with matching explicit percentage units and evidence", () => {
  const a = {
    verified: true,
    doc_id: "a",
    metric: "accuracy",
    dataset: "A",
    page: 1,
    value: 70,
    evidence: "70% accuracy",
  } as ComparisonResult;
  const b = { ...a, doc_id: "b" };
  expect(comparable([a, b])).toHaveLength(1);
  for (const patch of [
    { verified: false },
    { page: null },
    { doc_id: "a" },
    { metric: "f1" },
    { dataset: "B" },
    { evidence: "70 points" },
  ]) {
    expect(comparable([a, { ...b, ...patch }])).toEqual([]);
  }
});
