import { render, fireEvent, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Appearance } from "@/components/appearance";

it("persists an explicit theme and restores the system preference", () => {
  render(<Appearance />);
  const control = screen.getByLabelText("Appearance");
  for (const value of ["dark", "light", "system"]) {
    fireEvent.change(control, { target: { value } });
    expect(document.documentElement.dataset.theme).toBe(value);
    expect(localStorage.getItem("citense-theme")).toBe(value);
  }
});
