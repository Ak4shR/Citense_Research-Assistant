import { expect, test } from "@playwright/test";

test("reading rail toggles by keyboard and opens a project", async ({ page, isMobile }) => {
  test.skip(isMobile, "Compact navigation uses the project switcher");
  await page.goto("/");
  await page.getByRole("button", { name: "Try it free" }).click();
  await expect(page).toHaveURL(/\/library$/);
  const rail = page.getByRole("navigation", { name: "Research library" });
  await expect(rail).toBeVisible({ timeout: 2500 });
  const toggle = rail.getByRole("button", { name: /navigation/ });
  await toggle.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.press("Space");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await rail.getByRole("link", { name: /Open project: Retrieval/ }).press("Enter");
  await expect(page.getByRole("heading", { name: /Retrieval-augmented/ })).toBeVisible();
  await expect(rail.getByRole("link", { name: /Open project: Retrieval/ })).toHaveAttribute("aria-current", "page");
});
