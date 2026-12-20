import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("a truncated answer stops progress and enables an explicit retry @mobile", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try it free" }).click();
  await page.getByRole("link", { name: /Retrieval-augmented generation \(demo\)/ }).click();
  await page.getByRole("tab", { name: "Ask" }).click();
  await page.route(
    "**/v1/ask",
    (r) =>
      r.fulfill({
        contentType: "text/event-stream",
        headers: { "access-control-allow-origin": "*" },
        body: 'event: status\ndata: {"stage":"checking"}\n\nevent: token\ndata: "unverified draft"\n\n',
      }),
    { times: 1 },
  );
  await page.getByLabel("Your question").fill("How does hybrid retrieval work?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("article").getByRole("alert")).toContainText("interrupted");
  await expect(page.getByText("unverified draft")).toHaveCount(0);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.filter((v) => ["critical", "serious"].includes(v.impact ?? "")).map((v) => v.id)).toEqual([]);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
});
