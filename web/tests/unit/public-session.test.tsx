import { render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Providers } from "@/components/providers";

const session = vi.hoisted(() => vi.fn());
vi.mock("@/lib/supabase", () => ({ supabase: session }));

it("renders public content without opening a Supabase session", () => {
  const page = render(<Providers>Privacy</Providers>);
  expect(page.getByText("Privacy")).toBeVisible();
  expect(session).not.toHaveBeenCalled();
  page.unmount();
});
