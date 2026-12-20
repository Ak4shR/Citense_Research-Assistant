import { test, expect } from "@playwright/test";

test("sign-in instructions arrive in the first document before hydration @mobile", async ({ browser }) => {
  const page = await browser.newPage({ javaScriptEnabled: false });
  try {
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Sign in to Citense" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Continue as a guest" })).toBeDisabled();
    await expect(page.getByLabel("Email", { exact: true })).toBeDisabled();
  } finally {
    await page.close();
  }
});
