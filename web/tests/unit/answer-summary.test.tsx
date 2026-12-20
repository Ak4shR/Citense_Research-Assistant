import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { AnswerChecks } from "@/components/checks";

const kept = {
  sentence: "A checked statement.", markers: [1], support: 1, supported: true,
  evidence: "A checked statement.", entailment: null, contradiction: null,
  numbers_ok: true, reason: "", removed: false,
};

it("separates the retained evidence from the draft removal count", () => {
  render(<AnswerChecks sentences={[kept, kept, kept]} faithfulness={0.3} removed={7} status="low_confidence" />);
  expect(screen.getByText("3 of 3 sentences supported")).toHaveClass("text-ok");
  expect(screen.getByText(/7 unsupported sentences removed/)).toHaveClass("text-ink-3");
});
