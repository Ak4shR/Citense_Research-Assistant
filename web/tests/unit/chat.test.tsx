import { StrictMode } from "react";
import { cleanup, waitFor } from "@testing-library/react";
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

it("sends a dashboard submission once under strict effects and leaves history editable", async () => {
  cleanup();
  Element.prototype.scrollIntoView = vi.fn();
  const consume = vi.fn();
  const view = render(
    <StrictMode>
      <Chat projectId="demo" initialQuestion="What did they test?" onSubmitted={consume} onOpenSource={vi.fn()} />
    </StrictMode>,
  );
  await waitFor(() => expect(consume).toHaveBeenCalledTimes(1));
  expect(screen.getAllByRole("status")).toHaveLength(1);
  view.unmount();
  render(<Chat projectId="demo" initialQuestion="Saved" onOpenSource={vi.fn()} />);
  expect(screen.getByLabelText("Your question")).toHaveValue("Saved");
  expect(screen.queryByRole("status")).toBeNull();
});
