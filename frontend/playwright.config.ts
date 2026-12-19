import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  use: { baseURL: "http://127.0.0.1:4173" },
  webServer: { command: "npm run preview", url: "http://127.0.0.1:4173", reuseExistingServer: true },
  // the downloaded headless Chromium is blocked by Windows Application Control here; the installed Edge is signed
  projects: [{ name: "edge", use: { ...devices["Desktop Edge"], channel: "msedge" } }],
});
