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
  await expect(page.getByLabel("Paper view")).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 620 });
  for (const theme of ["light", "dark"]) {
    await page.getByRole("combobox", { name: "Appearance" }).selectOption(theme);
    await page.waitForLoadState("networkidle");
    await page.evaluate(() => Promise.allSettled(document.getAnimations().map(a => a.finished)));
    const capture = await page.screenshot({ fullPage: true, animations: "disabled" });
    const pixels = await page.evaluate(async encoded => {
      const img = new Image();
      img.src = "data:image/png;base64," + encoded;
      await img.decode();
      const canvas = document.createElement("canvas");
      canvas.width = img.width;
      canvas.height = img.height;
      const ctx = canvas.getContext("2d")!;
      ctx.drawImage(img, 0, 0);
      const color = (y: number) => Array.from(ctx.getImageData(6, y, 1, 1).data);
      return { height: img.height, top: color(5), bottom: color(img.height - 5) };
    }, capture.toString("base64"));
    expect(pixels.height).toBeGreaterThan(620);
    expect(pixels.bottom).toEqual(pixels.top);
    await toggle.press("Enter");
  }
});

test("paper shortcuts scope Ask and prepare a comparison without starting one @mobile", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try it free" }).click();
  await page.getByRole("link", { name: /Retrieval-augmented generation \(demo\)/ }).first().click();
  const rows = page.locator(".source-row");
  await expect(rows.first().getByText(/Report ready|No report yet/)).toBeVisible();
  await rows.first().getByRole("button", { name: /^Ask about/ }).press("Enter");
  await expect(page.getByText(/Asking about 1 selected paper/)).toBeVisible();
  await page.getByRole("button", { name: "Ask about all papers instead" }).click();
  await page.getByRole("tab", { name: "Overview" }).click();
  for (const i of [0,1]) {
    await rows.nth(i).getByText("Compare", { exact: true }).click();
    await expect(rows.nth(i).getByRole("checkbox")).toBeChecked();
  }
  await expect(page.getByRole("button", { name: "Compare", exact: true })).toBeEnabled();
});
