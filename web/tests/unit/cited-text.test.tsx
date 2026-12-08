import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CitedText, Highlighted, expandMarkers } from "@/components/cited-text";
import { reduceFlow, type FlowState } from "@/components/agent-flow";

describe("citation markers", () => {
  it("expands lists and ranges", () => {
    expect(expandMarkers("1, 3")).toEqual([1, 3]);
    expect(expandMarkers("2-4")).toEqual([2, 3, 4]);
    expect(expandMarkers("5–6; 8")).toEqual([5, 6, 8]);
  });

  it("renders markers as buttons that open their source", () => {
    const onCite = vi.fn();
    render(<CitedText text={"Hybrid search helps [1, 2].\n\n- BM25 is strong [2]\n- Unknown [9]"} markers={[1, 2]} onCite={onCite} active={2} />);
    const buttons = screen.getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(["1", "2", "2"]); // [9] has no source and is dropped
    fireEvent.click(screen.getByRole("button", { name: "Show source 1" }));
    expect(onCite).toHaveBeenCalledWith(1);
    expect(screen.getAllByRole("button", { name: "Show source 2" })[0]).toHaveAttribute("aria-pressed", "true");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });

  it("highlights the evidence sentence inside a passage", () => {
    const { container } = render(
      <Highlighted text="We propose HyRAG. Across three datasets HyRAG improves recall and accuracy over either retriever. It is simple." evidence="Across three datasets HyRAG improves recall and accuracy" />,
    );
    expect(container.querySelector("mark")?.textContent).toBe("Across three datasets HyRAG improves recall and accuracy over either retriever.");
  });
});

describe("agent activity", () => {
  it("tracks status, timing and retries per agent", () => {
    let s: FlowState = {};
    s = reduceFlow(s, { node: "retriever", status: "running" });
    s = reduceFlow(s, { node: "retriever", status: "done", ms: 120, detail: "round 1" });
    s = reduceFlow(s, { node: "retriever", status: "running" });
    expect(s.retriever).toEqual({ status: "running", ms: 120, detail: "round 1", runs: 2 });
  });
});
