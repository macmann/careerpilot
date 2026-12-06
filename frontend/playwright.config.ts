import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 8000 },
  use: {
    actionTimeout: 12_000,
    baseURL: process.env.CAREERPILOT_TEST_ORIGIN ?? "http://localhost:3000",
    launchOptions: process.env.CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.CHROMIUM_EXECUTABLE } : {},
  },
});
