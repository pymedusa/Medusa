import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  use: {
    baseURL: process.env.MEDUSA_TEST_URL ?? "http://127.0.0.1:8081",
    trace: "retain-on-failure",
  },
  reporter: "list",
});
