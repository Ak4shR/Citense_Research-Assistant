import { expect, it } from "vitest";
import { comparisonCSV } from "@/lib/comparison-export";

it("exports only supported rows with source locations and neutralizes spreadsheet formulas", () => {
  const result = comparisonCSV({
    titles: { a: " =2+3", b: "Second" },
    doc_ids: ["b", "a"],
    aspects: ["Findings"],
    cells: [
      {
        doc_id: "a",
        aspect: "Findings",
        status: "verified",
        text: '@SUM(1,2) "test" [1]',
        faithfulness: 1,
        citations: [
          {
            marker: 1,
            doc_id: "a",
            title: "Paper",
            page: 5,
            section: "Discussion",
            chunk_id: "x",
            year: null,
            snippet: "-1+2",
          },
        ],
      },
      {
        doc_id: "b",
        aspect: "Findings",
        status: "unsupported",
        text: "unsupported value",
        citations: [],
        faithfulness: 0,
      },
    ],
  });
  expect(result).toContain("' =2+3");
  expect(result).toContain("'@SUM(1,2)");
  expect(result).toContain('""test""');
  expect(result).toContain("p. 5");
  expect(result).not.toContain("unsupported value");
  expect(result.split("\r\n")[1]).toContain("Second");
});
