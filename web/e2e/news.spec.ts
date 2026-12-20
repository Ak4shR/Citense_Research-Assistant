import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("the news edition exposes sources without login or generation @mobile", async ({ page }) => {
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST") writes.push(new URL(request.url()).pathname);
  });
  await page.goto("/demo");
  await page.getByRole("button", { name: "Controlled chart" }).click();
  await page.getByRole("button", { name: /Nucleus/ }).press("Enter");
  await expect(page.locator("mark")).toContainText("23.06");
  await page.getByText("View as table").click();
  await expect(page.getByRole("table")).toContainText("23.81");
  for (const mode of ["light", "dark"]) {
    await page.getByLabel("Appearance").selectOption(mode);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id)).toEqual([]);
  }
  await page.getByRole("button", { name: "Citation map" }).click();
  await page.getByText("BRIO → SimCLS").click();
  await expect(page.locator("mark")).toContainText("Liu and Liu");
  expect(writes).toEqual([]);
});
