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
  await page.evaluate(async () => {
    await Promise.allSettled(document.getAnimations().filter(a=>a instanceof CSSTransition).map(a=>a.finished))
  })
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`)).toEqual([]);
}

test("landing page explains the product and its citation example works", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Read across papers. See the evidence.");
  await page.getByRole("button", { name: /Nucleus/ }).press("Enter");
  await expect(page.locator("figure mark")).toContainText("23.06");
  await expect(page.getByRole("button", { name: /Nucleus/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("link", { name: /Open cited table/ })).toHaveAttribute("href", /151.pdf#page=7/);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("complementary")).toContainText("reconstruct the original text");
  await noSeriousA11yIssues(page);
});

test("a guest gets a first project and the shared demo library", async ({ page }) => {
  await startAsGuest(page);
  await expect(page.getByRole("link", { name: "My research" }).first()).toBeVisible();
  await expect(page.getByText("You're using a guest session")).toBeVisible();
  await noSeriousA11yIssues(page);
});

test("Explore five papers opens the public project directly @mobile", async ({ page }) => {
  await page.goto("/demo");
  await page.getByRole("button", { name: "Explore five papers" }).click();
  await expect(page).toHaveURL(/\/projects\/[^/]+$/);
  await expect(page.getByRole("heading", { name: /Retrieval-augmented generation/ })).toBeVisible();
  await expect(page.getByText("Demo, read-only")).toBeVisible();
});

test("asking the demo library streams a cited, checked answer", async ({ page }) => {
  await startAsGuest(page);
  await openDemo(page);
  await page.getByRole("tab", { name: "Ask" }).click();
  await page.getByLabel("Your question").fill("How much does HyRAG improve over DPR on Natural Questions?");
  const response = page.waitForResponse((r) => r.url().endsWith("/v1/ask") && r.request().method() === "POST");
  await page.keyboard.press("Enter");
  const stream = await response;
  expect(stream.request().postDataJSON()).toMatchObject({
    question: expect.any(String),
    project_id: expect.any(String),
  });
  const { parseSSEChunk } = await import("../src/lib/sse");
  const { events } = parseSSEChunk(await stream.text());
  expect(events.find((e) => e.event === "answer")?.data).toMatchObject({
    route: "paper",
    answer: expect.any(String),
    sentences: expect.any(Array),
    citations: expect.arrayContaining([
      expect.objectContaining({ doc_id: expect.any(String), page: expect.any(Number), snippet: expect.any(String) }),
    ]),
  });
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

test("comparing demo papers shows the side-by-side table and similarity @mobile", async ({ page }) => {
  await startAsGuest(page);
  await openDemo(page);
  for (const name of [/^Select HyRAG/, /^Select Sparse Still Matters/])
    await page.getByRole("checkbox", { name }).check();
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Side by side" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("heading", { name: "How close the topics are" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Comparable results" })).toBeVisible();
  await expect(page).toHaveScreenshot("compare.png", {
    animations: "disabled",
    scale: "css",
    maxDiffPixelRatio: 0.025,
  });
  await noSeriousA11yIssues(page);
  const matrix = page.getByRole("region", { name: "Comparison matrix" });
  await page.getByLabel("Focus on").selectOption({ index: 1 });
  await expect(matrix.locator("tbody tr")).toHaveCount(1);
  if (page.viewportSize()!.width < 800) {
    expect(await matrix.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    await expect(matrix.locator(".matrix-study").first()).toBeVisible();
  }
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export CSV" }).click();
  expect((await file).suggestedFilename()).toBe("comparison.csv");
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

test("email confirmation, settings and deletion on the local auth fake", async ({ page }) => {
  await page.goto("/login");
  await page.locator("input[type=email]").fill("reader@example.test");
  await page.getByRole("button", { name: "Email me a sign-in link" }).click();
  await expect(page.getByRole("heading", { name: "Check your inbox" })).toBeVisible();
  await page.goto("/auth/callback?code=local-confirmation&next=/settings");
  await expect(page.getByRole("heading", { name: "Account and usage" })).toBeVisible();
  await noSeriousA11yIssues(page);
  await page.getByRole("button", { name: "Delete account" }).click();
  const confirm = page.getByRole("button", { name: "Delete everything" });
  await expect(confirm).toBeDisabled();
  await page.getByRole("dialog").getByRole("textbox").fill("delete");
  await confirm.click();
  await expect(page).toHaveURL(/\/$/);
});

test("project controls and opt-in notes @mobile", async ({ page }) => {
  await startAsGuest(page);
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("searchbox")).toBeFocused();
  await page.keyboard.press("Escape");
  await openDemo(page);
  await page.getByRole("combobox", { name: "Appearance" }).selectOption("dark");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await noSeriousA11yIssues(page);
  const view = page.getByLabel("Paper view");
  for (const mode of ["Timeline", "Methods", "Citation map"]) await view.selectOption(mode);
  await page.getByRole("button", { name: "List view" }).click();
  await expect(page.getByRole("button", { name: "Graph view" })).toBeVisible();
  let calls = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/v1/review")) calls++;
  });
  await page.getByRole("button", { name: "Generate research notes" }).click();
  await expect(page.getByRole("dialog")).toContainText("12 model calls");
  expect(calls).toBe(0);
  await page.getByRole("button", { name: "Start generation" }).click();
  await expect(page.getByRole("heading", { name: "Shared themes" })).toBeVisible();
  expect(calls).toBe(1);
  const questions: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith("/v1/ask")) questions.push(req.postDataJSON().question);
  });
  await page.getByLabel("Ask across this project").fill("Which methods do the papers use?");
  await page.getByLabel("Ask across this project").press("Enter");
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("");
  expect(questions).toEqual(["Which methods do the papers use?"]);
});

test("a failed report can be retried after receiving progress", async ({ page }) => {
  await startAsGuest(page);
  await page.getByRole("link", { name: "My research" }).first().click();
  await page.getByRole("button", { name: "Add papers" }).first().click();
  await page.locator("input[type=file]").setInputFiles(SAMPLE_PDF);
  await expect(page.getByRole("dialog").getByText(/^Ready/)).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("link", { name: /^HyRAG/ }).click();
  await page.route("**/v1/papers/*/report", (route) =>
    route.request().method() === "POST"
      ? route.fulfill({
          contentType: "text/event-stream",
          body: 'event: agent\ndata: {"node":"writer","status":"running"}\n\nevent: error\ndata: {"message":"Please retry","status":503}\n\n',
        })
      : route.continue(),
  );
  const write = page.getByRole("button", { name: "Write the report" });
  await write.click();
  await expect(page.getByText("Please retry")).toBeVisible();
  await expect(write).toBeEnabled();
});

test("main layouts and both palettes @mobile", async ({ page }) => {
  test.setTimeout(150000);
  const capture = async (name: string) => {
    await page.evaluate(() => document.fonts.ready);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await noSeriousA11yIssues(page);
    await expect(page).toHaveScreenshot(name + ".png", {
      animations: "disabled",
      scale: "css",
      maxDiffPixelRatio: 0.025,
    });
  };
  await page.goto("/");
  await capture("home");
  await page.getByRole("combobox", { name: "Appearance" }).selectOption("dark");
  await capture("home-dark");
  await page.getByRole("combobox", { name: "Appearance" }).selectOption("light");
  await startAsGuest(page);
  await capture("library");
  await openDemo(page);
  await expect(page.getByLabel("Paper view")).toBeVisible();
  await capture("project");
  await page.getByRole("combobox", { name: "Appearance" }).selectOption("dark");
  await capture("project-dark");
  await page.getByRole("link", { name: /^HyRAG/ }).click();
  await expect(page.getByRole("tab", { name: "About" })).toBeVisible();
  await page.getByRole("tab", { name: "About" }).click();
  await expect(page.getByRole("heading", { name: "Abstract" })).toBeVisible();
  await capture("paper-dark");
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Account and usage" })).toBeVisible();
  await capture("settings-dark");
});

test("a checked section appears before a paused worker resumes", async ({ page }) => {
  await startAsGuest(page);
  await page.getByRole("link", { name: "My research" }).first().click();
  await page.getByRole("button", { name: "Add papers" }).first().click();
  await page.locator("input[type=file]").setInputFiles(SAMPLE_PDF);
  await expect(page.getByRole("dialog").getByText(/^Ready/)).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("link", { name: /^HyRAG/ }).click();
  const write = page.getByRole("button", {name:"Write the report"});
  await write.waitFor();
  let polls = 0;
  await page.route("**/v1/papers/*/report", route => {
    if (route.request().method() !== "POST" || polls++ > 0) return route.continue();
    const pending = {pending:true,parts:[{title:"Checked section",text:"First claim [1].",status:"verified",
      citations:[{marker:1,title:"Sample evidence",page:1}]}]};
    return route.fulfill({contentType:"text/event-stream",body:"event: result\ndata: "+JSON.stringify(pending)+"\n\n"});
  });
  await write.click();
  await expect(page.getByRole("heading",{name:"Checked section"})).toBeVisible();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByText(/No new steps/)).toBeVisible();
  await page.waitForTimeout(1500); // Longer than the normal polling interval.
  expect(polls).toBe(1);
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText(/sections verified/)).toBeVisible();
  expect(polls).toBe(2);
});

test("opening a listed project fetches its activity only once", async ({ page }) => {
  await startAsGuest(page);
  const reads: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "GET") reads.push(new URL(r.url()).pathname.split("/").pop()!);
  });
  await page.route("**/rest/v1/papers?*", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 350));
    await route.continue();
  });
  await openDemo(page);
  await expect(page.getByLabel("Ask across this project")).toBeVisible();
  await expect(page.getByRole("button", { name: "Generate research notes" })).toBeVisible();
  expect(reads.filter((r) => r === "overview")).toHaveLength(1);
  expect(reads).not.toContain("projects");
});
