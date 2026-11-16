import { defineConfig } from "@playwright/test";

// End-to-end tests run the REAL stack: FastAPI + embedded ingestion worker + Postgres/pgvector
// (scratch database atlas_test, connecting as the restricted atlas_app role so row-level security
// is active) + the Vite frontend. The AI model is the offline extractive answerer, so no API key
// is needed. Requires Docker's database container (docker compose up -d db) and Google Chrome.
// Run with `npm run e2e` (it resets and seeds the scratch database first).
const DB = "postgresql+psycopg://atlas:atlas@localhost:5433/atlas_test";
const APP_DB = "postgresql+psycopg://atlas_app:atlas_app@localhost:5433/atlas_test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  retries: 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "e2e-report" }]],
  use: {
    baseURL: "http://localhost:5181",
    channel: "chrome",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: "uv run uvicorn app.main:app --port 8020",
      cwd: "../backend",
      url: "http://localhost:8020/api/health",
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        DATABASE_URL: DB,
        APP_DATABASE_URL: APP_DB,
        EMBEDDED_WORKER: "true",
        LLM_PROVIDER: "extractive",
        STORAGE_PATH: "./.e2e-storage",
        CORS_ORIGINS: "http://localhost:5181",
        DEV_AUTH_ENABLED: "false",
        LOGIN_RATE_PER_MIN: "200", // the suite signs in many times from one address
      },
    },
    {
      command: "npx vite --strictPort",
      url: "http://localhost:5181",
      reuseExistingServer: false,
      timeout: 60_000,
      env: { VITE_PORT: "5181", API_TARGET: "http://localhost:8020" },
    },
  ],
});
