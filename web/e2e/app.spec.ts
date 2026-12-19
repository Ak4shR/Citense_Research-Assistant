import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const SAMPLE_PDF = path.join(__dirname, "..", "..", "data", "sample", "pdfs", "02_hyrag_hybrid_retrieval.pdf");

async function startAsGuest(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Try it free" }).click();
  await expect(page).toHaveURL(/\/library$/);
  await expect(page.getByRole("link", { name: /Retrieval-augmented generation \(demo\)/ })).toBeVisible();
}

async function openDemo(page: Page) {
  await page.getByRole("link", { name: /Retrieval-augmented generation \(demo\)/ }).click();
  await expect(page.getByRole("heading", { name: /Retrieval-augmented generation/ })).toBeVisible();
}

async function noSeriousA11yIssues(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
}

test("landing page explains the product and its citation example works", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Answers you can trace to the page.");
  await page.getByRole("button", { name: "Show source 2" }).click();
  await expect(page.locator("mark.evidence")).toContainText("sine and cosine functions");
  await noSeriousA11yIssues(page);
});

test("a guest gets a first project and the shared demo library", async ({ page }) => {
  await startAsGuest(page);
  await expect(page.getByRole("link", { name: "My research" }).first()).toBeVisible();
  await expect(page.getByText("You're using a guest session")).toBeVisible();
  await noSeriousA11yIssues(page);
});

test("asking the demo library streams a cited, checked answer", async ({ page }) => {
  await startAsGuest(page);
  await openDemo(page);
  await page.getByRole("tab", { name: "Ask" }).click();
  await page.getByLabel("Your question").fill("How much does HyRAG improve over DPR on Natural Questions?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await expect(page.getByText(/sentences supported/).first()).toBeVisible();
  await page.locator("article").getByRole("button", { name: "Show source 1" }).first().click();
  const drawer = page.getByRole("complementary", { name: "Cited passage" });
  await expect(drawer.locator("mark.evidence")).toBeVisible();
  await expect(drawer.getByRole("link", { name: /Open the paper at page/ })).toBeVisible();
});

test("a paper report cites passages that light up in the PDF", async ({ page }) => {
  await startAsGuest(page);
  await openDemo(page);
  await page.getByRole("link", { name: /^HyRAG/ }).click();
  await page.getByRole("button", { name: "Write the report" }).click();
  await expect(page.getByText(/sections verified/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Show source 1" }).first().click();
  await expect(page.locator(".react-pdf__Page__textContent mark.evidence").first()).toBeVisible();
  await page.getByRole("tab", { name: "About" }).click();
  await expect(page.getByRole("heading", { name: "Abstract" })).toBeVisible();
  await page.getByRole("button", { name: "Cite" }).click();
  await expect(page.locator("pre")).toContainText("@misc{okafor2022hyrag");
  await page.getByRole("tab", { name: "APA 7" }).click();
  await expect(page.locator("pre")).toContainText("(2022).");
});

test("uploading a PDF to your own project makes it searchable", async ({ page }) => {
  await startAsGuest(page);
  await page.getByRole("link", { name: "My research" }).first().click();
  await page.getByRole("button", { name: "Add papers" }).first().click();
  await page.locator('input[type="file"]').setInputFiles(SAMPLE_PDF);
  await expect(page.getByRole("dialog").getByText(/^Ready/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("link", { name: /HyRAG: Hybrid Sparse-Dense/ })).toBeVisible();
  await page.getByRole("tab", { name: "Ask" }).click();
  await page.getByLabel("Your question").fill("What is reciprocal rank fusion?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
});

test("comparing demo papers shows the side-by-side table and similarity", async ({ page }) => {
  await startAsGuest(page);
  await openDemo(page);
  for (const name of [/^Select HyRAG/, /^Select Sparse Still Matters/]) await page.getByRole("checkbox", { name }).check();
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Side by side" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("heading", { name: "How close the topics are" })).toBeVisible();
  await noSeriousA11yIssues(page);
});

test("finding papers on Semantic Scholar and adding one @mobile", async ({ page }) => {
  await startAsGuest(page);
  await page.goto("/library");
  await page.getByRole("link", { name: "My research" }).last().click();
  await page.getByRole("tab", { name: "Find papers" }).click();
  await page.getByLabel("Search papers").fill("dense passage retrieval");
  await page.getByRole("button", { name: "Search" }).click();
  await page.getByRole("button", { name: "Add", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Added", exact: true }).first()).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test("signed-out visitors are sent to sign in @mobile", async ({ page }) => {
  await page.goto("/library");
  await expect(page).toHaveURL(/\/login\?next=%2Flibrary/);
  await expect(page.getByRole("heading", { name: "Sign in to Citense" })).toBeVisible();
  await page.getByLabel("Email").fill("someone@example.com");
  await page.getByRole("button", { name: "Email me a sign-in link" }).click();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
});
