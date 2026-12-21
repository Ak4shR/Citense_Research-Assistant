import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import path from "node:path";

test("create, compare, export a review and remove a paper @mobile", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try it free" }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByRole("dialog").getByLabel("Name", { exact: true }).fill("Retrieval seminar");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name: "Retrieval seminar" })).toBeVisible();
  const project = page.url();
  for (const file of ["02_hyrag_hybrid_retrieval.pdf", "01_sparse_still_matters.pdf"]) {
    await page.getByRole("button", { name: "Add papers" }).first().click();
    await page.locator('input[type="file"]').setInputFiles(path.join(__dirname, "../../data/sample/pdfs", file));
    await expect(page.getByRole("dialog").getByText(/^Ready/)).toBeVisible();
    await page.getByRole("button", { name: "Close" }).click();
  }
  await page.getByRole("button", { name: "Select all to compare" }).click();
  await expect(page).toHaveURL(project);
  for (const name of [/^Select HyRAG/, /^Select Sparse Still Matters/])
    await expect(page.getByRole("checkbox", { name })).toBeChecked();
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Side by side" })).toBeVisible();
  await page.goto(project);
  await page.getByRole("tab", { name: "Literature review" }).click();
  await page.getByLabel(/Review topic/).fill("Methods for retrieval");
  await page.getByRole("button", { name: "Write the review" }).click();
  await expect(page.getByRole("heading", { name: "Methods for retrieval" })).toBeVisible();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download Markdown" }).click();
  const file = await downloaded;
  expect(file.suggestedFilename()).toMatch(/\.md$/);
  const stream = await file.createReadStream();
  let content = "";
  for await (const chunk of stream) content += chunk.toString();
  expect(content).toContain("Methods for retrieval");
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.filter((v) => ["critical", "serious"].includes(v.impact ?? "")).map((v) => v.id)).toEqual([]);
  await page.getByRole("tab", { name: "Overview" }).click();
  await page.getByRole("button", { name: /Actions for HyRAG/ }).click();
  await page.getByRole("button", { name: "Delete paper" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete paper" }).click();
  await expect(page.getByRole("link", { name: /^HyRAG/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /^Sparse Still Matters/ })).toBeVisible();
});

test("compare three demo studies and inspect limitations by keyboard @mobile", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try it free" }).press("Enter");
  await page.getByRole("link", { name: /Retrieval-augmented generation \(demo\)/ }).press("Enter");
  await expect(page.getByRole("link", { name: /^HyRAG/ })).toBeVisible();
  const url = page.url();
  for (const i of [0, 1, 2]) {
    const item = page.getByRole("checkbox", { name: /^Select / }).nth(i);
    await item.press("Space");
    await expect(item).toBeChecked();
  }
  await page.getByRole("button", { name: "Compare" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Comparing 3 papers" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Side by side" })).toBeVisible();
  await page.goto(url);
  await page.getByRole("link", { name: /^HyRAG/ }).press("Enter");
  const write = page.getByRole("button", { name: "Write the report" });
  const limitations = page.getByRole("heading", { name: /Limitations/ });
  await expect(write.or(limitations)).toBeVisible();
  if (await write.isVisible()) await write.press("Enter");
  await expect(page.getByRole("heading", { name: /Limitations/ })).toBeVisible();
});
