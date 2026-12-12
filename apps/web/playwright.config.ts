import { defineConfig, devices } from "@playwright/test"

// Поднимает API и фронт сам. Локально база SQLite-файл, в CI Postgres (DATABASE_URL из окружения).
const DB = process.env.DATABASE_URL ?? "sqlite:///./e2e.sqlite3"
const CI = !!process.env.CI

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: CI ? 1 : 0,
  reporter: CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: [
    {
      command:
        `rm -rf e2e.sqlite3 e2e-storage && uv run alembic upgrade head && ` +
        `uv run uvicorn app.main:app --port 8000`,
      cwd: "../api",
      url: "http://localhost:8000/api/v1/health",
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
      url: "http://localhost:3000",
      reuseExistingServer: !CI,
      timeout: 180_000,
    },
  ],
})
