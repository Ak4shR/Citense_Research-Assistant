import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterAll, expect, it, vi } from "vitest";
import { CitationMap } from "@/components/citation-map";
import type { Paper } from "@/lib/types";

vi.mock("@/lib/data", () => ({
  getPages: async (id: string) => [
    "References\n" + (id === "a" ? "Measurements in clinical trials" : "Systematic reviews of treatments"),
  ],
}));
afterAll(() => {
  // Unmount before Vitest disposes the window used by React's scheduler.
  expect(document.body.childElementCount).toBe(0);
});

it("separates reciprocal arrows, opens exact keyboard evidence and links the entire node", async () => {
  const open = vi.fn();
  const papers = [
    { id: "a", title: "Systematic reviews of treatments" },
    { id: "b", title: "Measurements in clinical trials" },
  ] as Paper[];
  await act(async () => {
    render(<CitationMap open={open} papers={papers} />);
  });
  const arrows = await screen.findAllByRole("button", { name: / cites / });
  expect(arrows).toHaveLength(2);
  for (const arrow of arrows) expect(arrow.querySelector("path")?.getAttribute("d")).toContain("Q");
  fireEvent.keyDown(arrows[0], { key: "Enter" });
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({ doc_id: "a", page: 1, snippet: expect.stringContaining(papers[1].title) }),
  );
  const network = screen.getByRole("region", { name: "Citation network" });
  expect(network.querySelectorAll("a circle")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "List view" }));
  expect(screen.getAllByRole("button", { name: /→/ })).toHaveLength(2);
});
