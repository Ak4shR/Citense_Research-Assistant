import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import type { Citation, Report } from "@/lib/types";
import { SourceDrawer } from "@/components/source-drawer";
import { ReportView } from "@/components/report-view";
import { CitedText } from "@/components/cited-text";

it("keeps markup-like paper titles and model answers inert", () => {
  const text = "<b>untrusted</b> [link](javascript:void(0))";
  const c = { marker: 1, page: 4, doc_id: "abc", title: text, snippet: text, section: "Results" } as Citation;
  const close = vi.fn();
  const { container } = render(
    <>
      <CitedText text={text} />
      <SourceDrawer citation={c} onClose={close} />
    </>,
  );
  expect(container.querySelector("b,script,a[href^='javascript:']")).toBeNull();
  expect(screen.getByRole("link")).toHaveAttribute("href", expect.stringContaining("/papers/abc?page=4"));
  const panel = screen.getByRole("complementary");
  expect(panel).toHaveFocus();
  fireEvent.keyDown(panel, { key: "Escape" });
  expect(close).toHaveBeenCalled();
});

it("withholds unchecked report values and opens verified cells at the supporting page", () => {
  const open = vi.fn();
  const row = {
    page: 2,
    method: "Atlas",
    dataset: "News",
    value: 71,
    metric: "accuracy",
    verified: true,
    evidence: "Atlas gets 71% accuracy on News.",
  };
  const report = {
    doc_id: "d",
    title: "Study",
    year: 2021,
    sections: [],
    references: [],
    keywords: [],
    warnings: [],
    overall_faithfulness: 0,
    extraction: { results: [row, { ...row, value: 999, verified: false }] },
  } as unknown as Report;
  render(<ReportView report={report} onOpen={open} />);
  expect(screen.queryByText("999")).toBeNull();
  expect(screen.getByText(/Unverified/)).toBeVisible();
  for (const cell of ["Atlas", "News", "accuracy", "71"]) {
    fireEvent.click(screen.getByRole("button", { name: cell }));
    expect(open).toHaveBeenLastCalledWith(expect.objectContaining({ snippet: row.evidence, page: 2, doc_id: "d" }));
  }
});
