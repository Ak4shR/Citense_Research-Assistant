import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { apiStream } from "@/lib/api";
import { useAgentJob } from "@/lib/job";

vi.mock("@/lib/api", () => ({ apiStream: vi.fn(), ApiError: class extends Error {} }));
it("pauses after a pending checkpoint and resumes the exact same request", async () => {
  vi.useFakeTimers();
  const pending = { pending: true, parts: [{ status: "verified", text: "Saved", citations: [] }] };
  vi.mocked(apiStream).mockResolvedValueOnce(pending).mockResolvedValueOnce({ complete: true });
  const { result, unmount } = renderHook(() => useAgentJob());
  try {
    const body = { refresh: true, paper_ids: ["a", "b"] };
    let done: Promise<unknown> | undefined;
    await act(async () => {
      done = result.current.run("/v1/compare", body);
    });
    act(() => result.current.pause());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60000);
    });
    expect(apiStream).toHaveBeenCalledTimes(1);
    expect(result.current.message).toContain("Paused");
    expect(result.current.parts[0].text).toBe("Saved");
    await act(async () => {
      result.current.resume();
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(await done).toEqual({ complete: true });
    expect(vi.mocked(apiStream).mock.calls[1][1]).toEqual(body);
  } finally {
    unmount();
    vi.useRealTimers();
  }
});
