import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";

vi.mock("@/lib/data", () => ({ listConversations: async () => [] }));
vi.mock("@/lib/api", () => ({
  apiStream: async (_url: string, _body: unknown, emit: (event: unknown) => void) => {
    emit({ event: "token", data: "Unverified draft" });
    emit({ event: "verified", data: { answer: "Malformed response" } });
    emit({ event: "verified", data: {
      answer: "The authors used the archive [1].", status: "ok", warnings: [],
      faithfulness: 1, removed_sentences: 0, contexts: [],
      sentences: [{ sentence: "The authors used the archive.", evidence: "The archive", markers: [1],
        removed: false, supported: true, reason: "", numbers_ok: true }],
      citations: [{ marker: 1, doc_id: "p", title: "Archive study", snippet: "The archive", section: "Methods", page: 2 }],
    } });
    await new Promise(() => {});
  },
}));

it("shows a checked lead with a working citation before the final answer", () => {
  Element.prototype.scrollIntoView = vi.fn();
  const open = vi.fn();
  render(<Chat projectId="demo" onOpenSource={open} />);
  const input = screen.getByLabelText("Your question");
  fireEvent.change(input, { target: { value: "What collection?" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(screen.getByText(/First sentence checked/)).toBeVisible();
  expect(screen.queryByText(/Unverified draft|Malformed response/)).toBeNull();
  fireEvent.click(screen.getAllByText("1")[0]);
  expect(open).toHaveBeenCalled();
});
