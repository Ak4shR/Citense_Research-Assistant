import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import { apiStream } from "@/lib/api";

vi.mock("@/lib/data", () => ({ listConversations: async () => [] }));
vi.mock("@/lib/api", () => ({ apiStream: vi.fn(), ApiError: class extends Error {} }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
it.each(["closed", "malformed"])(
  "recovers a %s stream without showing the draft or retrying automatically",
  async (failure) => {
    Element.prototype.scrollIntoView = vi.fn();
    vi.mocked(apiStream).mockImplementation(async (_path, _body, emit) => {
      emit?.({ event: "status", data: { stage: "checking" } });
      emit?.({ event: "token", data: "private draft" });
      if (failure === "malformed") emit?.({ event: "answer", data: { answer: "private draft" } });
    });
    render(<Chat projectId="demo" onOpenSource={vi.fn()} />);
    const field = screen.getByLabelText("Your question");
    fireEvent.change(field, { target: { value: "Why?" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/interrupted/));
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByText(/private draft/)).toBeNull();
    expect(apiStream).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(apiStream).toHaveBeenCalledTimes(2));
  },
);
