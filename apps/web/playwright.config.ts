import { defineConfig, devices } from "@playwright/test"

// Поднимает API и фронт сам. Локально база SQLite-файл, в CI Postgres (DATABASE_URL из окружения).
const DB = process.env.DATABASE_URL ?? "sqlite:///./e2e.sqlite3"
const CI = !!process.env.CI
// свои порты, чтобы несколько рабочих копий гоняли e2e одновременно
const API_PORT = process.env.E2E_API_PORT ?? "8000"
const WEB_PORT = process.env.E2E_WEB_PORT ?? "3000"
const API_URL = `http://localhost:${API_PORT}`
const WEB_URL = `http://localhost:${WEB_PORT}`

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: CI ? 1 : 0,
  reporter: CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: WEB_URL, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
    // движок Safari, только по просьбе: E2E_SAFARI=1 pnpm exec playwright test --project=iphone
    ...(process.env.E2E_SAFARI
      ? [
          {
            name: "iphone",
            use: {
              ...devices["iPhone 14"],
              launchOptions: { executablePath: process.env.E2E_WEBKIT_PATH },
            },
          },
        ]
      : []),
  ],
  webServer: [
    {
      command:
        `rm -rf e2e.sqlite3 e2e-storage && uv run alembic upgrade head && ` +
        `uv run uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../api",
      url: `${API_URL}/api/v1/health`,
      // генерация сразу в запросе, файлы на диске, без LLM: сквозной путь до PDF без Redis и S3
      env: {
        DATABASE_URL: DB,
        DEV_STAFF_EMAILS: '["operator@example.com"]',
        GENERATION_INLINE: "true",
        STORAGE_BACKEND: "local",
        LOCAL_STORAGE_DIR: "./e2e-storage",
        LLM_PROVIDER: "none",
      },
      reuseExistingServer: !CI,
      timeout: 120_000,
    },
    {
      command: CI ? "pnpm start" : "pnpm dev",
      url: WEB_URL,
      env: { PORT: WEB_PORT, API_INTERNAL_URL: API_URL },
      reuseExistingServer: !CI,
      timeout: 180_000,
    },
  ],
})
