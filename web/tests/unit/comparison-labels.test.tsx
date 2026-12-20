import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CompareView } from "@/app/(workspace)/compare/compare-view";

afterEach(cleanup);
// Chart loading is asynchronous and unrelated to matrix order.
vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams("ids=x,y") }));
vi.mock("@/lib/hooks", () => ({
  useAsync: () => ({ data: [{ id: "x", title: "First" }, { id: "y", title: "Second" }] }),
}));
vi.mock("@/lib/job", () => ({
  useAgentJob: () => ({
    parts: [],
    run: async () => ({
      doc_ids: ["y", "x"],
      titles: { x: "First", y: "Second" },
      years: {}, aspects: [], cells: [], results: [], similarity: [], overall_faithfulness: 1,
    }),
  }),
}));

it("labels cached comparisons in matrix order even when selection order differs", async () => {
  render(<CompareView />);
  const columns = await screen.findAllByRole("columnheader");
  const legend = within(screen.getAllByRole("list")[0]).getAllByRole("listitem");
  expect(legend.map((item) => item.textContent)).toEqual(columns.slice(1).map((item) => item.textContent));
  expect(within(legend[0]).getByRole("link")).toHaveAttribute("href", "/papers/y");
});
