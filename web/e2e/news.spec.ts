import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("the news edition exposes sources without login or generation @mobile", async ({ page }) => {
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST") writes.push(new URL(request.url()).pathname);
  });
  await page.goto("/");
  await page.getByRole("link", { name: /Try the demo/ }).click();
  await expect(page).toHaveURL(/\/demo$/);
  await page.getByRole("button", { name: "Controlled chart" }).click();
  await page.getByRole("button", { name: /Nucleus/ }).press("Enter");
  await expect(page.getByRole("complementary", { name: "Original evidence" }).locator("mark")).toContainText("23.06");
  await page.getByRole("region", {name:"News summarization demo"}).getByText("View as table").click();
  await expect(page.getByRole("table")).toContainText("23.81");
  for (const mode of ["light", "dark"]) {
    await page.getByRole("combobox", { name: "Appearance" }).selectOption(mode);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => ["serious", "critical"].includes(v.impact ?? "")).map((v) => v.id)).toEqual([]);
  }
  await page.getByRole("button", { name: "Citation map" }).click();
  await page.getByRole("region", {name:"News summarization demo"}).getByText("BRIO → SimCLS").click();
  await expect(page.getByRole("complementary", { name: "Original evidence" }).locator("mark")).toContainText("Liu and Liu");
  expect(writes).toEqual([]);
});
