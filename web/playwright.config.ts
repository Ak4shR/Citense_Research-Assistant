import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run the real web app against scripts/e2e_stack.py: the real Citense API on an in-memory
 * stand-in for Supabase, with hashing embeddings and quote-mode answers (no network, no keys).
 */
const PORT = 3100;
const STACK = 8799;
const chrome = process.env.PLAYWRIGHT_CHROME_PATH;

export default defineConfig({
  snapshotPathTemplate: process.platform === "linux" ? "{testDir}/snapshots/linux/{projectName}/{arg}{ext}" : "{testDir}/snapshots/{projectName}/{arg}{ext}",
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    launchOptions: chrome ? { executablePath: chrome, args: ["--no-sandbox"] } : undefined,
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"], viewport:{width:360,height:800} }, grep: /@mobile/ },
  ],
  webServer: [
    {
      command: `python ../scripts/e2e_stack.py --port ${STACK}`,
      url: `http://127.0.0.1:${STACK}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npx next build && npx next start -p ${PORT}`,
      url: `http://127.0.0.1:${PORT}`,
      reuseExistingServer: false,
      timeout: 300_000,
      env: {
        NEXT_PUBLIC_SUPABASE_URL: `http://127.0.0.1:${STACK}/sb`,
        NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "e2e-publishable-key",
        NEXT_PUBLIC_API_URL: `http://127.0.0.1:${STACK}`,
        NEXT_DIST_DIR: ".next-e2e",
      },
    },
  ],
});
