import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { TryButton } from "@/components/landing/try-button";

afterEach(cleanup);
const push = vi.fn();
const list = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/supabase", () => ({
  supabaseConfigured: () => true,
  supabase: () => ({ auth: { getSession: async () => ({ data: { session: {} } }) } }),
}));
vi.mock("@/lib/data", () => ({ listProjects: () => list() }));

it("opens the public demo even if a private project has the same title", async () => {
  const name = "Retrieval-augmented generation (demo)";
  list.mockResolvedValueOnce([
    { name, id: "private" },
    { name, id: "shared", is_public: true },
  ]);
  render(<TryButton demo>Explore</TryButton>);
  fireEvent.click(screen.getByRole("button"));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/projects/shared"));
});

it("offers a recovery link when the demo lookup fails", async () => {
  list.mockRejectedValueOnce(new Error("internal"));
  render(<TryButton demo>Explore</TryButton>);
  fireEvent.click(screen.getByRole("button"));
  expect(await screen.findByRole("alert")).not.toHaveTextContent("internal");
  expect(screen.getByRole("link")).toHaveAttribute("href", "/library");
});
