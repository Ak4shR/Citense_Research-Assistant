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

describe("CitedText markers", () => {
  it("keeps each marker group on one line with its word and punctuation", () => {
    const { container } = render(<CitedText text="Dense retrieval beats **BM25** by far [1] [2]. It is fast [3]." />);
    const groups = [...container.querySelectorAll("span.whitespace-nowrap")].map((g) => g.textContent);
    expect(groups).toEqual(["far.12", "fast.3"]);
    expect(container.textContent).toBe("Dense retrieval beats BM25 by far.12 It is fast.3");
    expect(container.querySelector("strong")?.textContent).toBe("BM25");
  });

  it("drops markers outside the known set and leaves plain text alone", () => {
    const { container } = render(<CitedText text="No sources here, and an unknown one [9] ." markers={[1]} />);
    expect(container.querySelectorAll("button.cite")).toHaveLength(0);
    expect(container.textContent).toBe("No sources here, and an unknown one.");
  });
});

it("places sentence punctuation before grouped source buttons without changing decimals", () => {
  const { container } = render(
    <CitedText text="Recall reached 84.3% [1] [2] . Next [2]！ End. [1]" markers={[1, 2]} />,
  );
  expect(container.textContent).toBe("Recall reached 84.3%.12 Next！2 End.1");
});
