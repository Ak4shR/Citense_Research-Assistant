import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Edition } from "@/components/news/edition";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("preserves each study's reported variant and page in a subset", () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  render(<Edition full />);
  fireEvent.click(screen.getByText("Choose studies"));
  fireEvent.click(screen.getByRole("checkbox", { name: "PGA" }));
  expect(screen.queryByText("23.81")).toBeNull();
  fireEvent.click(screen.getByText("22.32"));
  expect(screen.getByRole("complementary")).toHaveTextContent("BART + MatchSum 45.94 22.32 42.48");
  expect(screen.getByRole("link", { name: /Open in PDF/ })).toHaveAttribute(
    "href",
    "https://aclanthology.org/2021.naacl-main.384.pdf#page=6",
  );
});
it("shows no source or invented number for missing evidence", () => {
  render(<Edition />);
  fireEvent.click(screen.getByText("Ask"));
  fireEvent.click(screen.getByText(/energy cost/));
  expect(screen.getByRole("complementary")).toHaveTextContent("No evidence");
  expect(screen.queryByText(/Open in PDF/)).toBeNull();
});

it("places comparable results on a labelled point scale and opens the exact row", () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  render(<Edition full />);
  fireEvent.click(screen.getByText("Controlled chart"));
  expect(screen.getByText(/22–24/)).toBeVisible();
  const point = screen.getByRole("button", { name: /Nucleus/ });
  fireEvent.click(point);
  expect(point).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("complementary")).toHaveTextContent("Nucleus† 46.57 23.06 43.37");
  expect(point.querySelector("i")?.style.left).toBe("53%");
});
