import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";

vi.mock("@/lib/data", () => ({ listConversations: async () => [] }));
vi.mock("@/lib/api", () => ({
  apiStream: async (_url: string, _body: unknown, emit: (event: unknown) => void) => {
    emit({ event: "status", data: { stage: "searching", papers: 5 } });
    emit({ event: "token", data: "Unverified draft" });
    await new Promise(() => {});
  },
}));

it("announces paper count and never paints an intermediate draft", async () => {
  Element.prototype.scrollIntoView = vi.fn();
  render(<Chat projectId="demo" onOpenSource={vi.fn()} />);
  const input = screen.getByLabelText("Your question");
  fireEvent.change(input, { target: { value: "What did they find?" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(screen.queryByText("Unverified draft")).not.toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Searching 5 papers");
});
