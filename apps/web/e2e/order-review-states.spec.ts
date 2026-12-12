import { expect, test } from "@playwright/test"

import { operatorPage, shot } from "./helpers"

// Состояния экрана «Проверка проекта», которых нет в сквозном пути: загрузка, пусто, ошибка
const ID = "00000000-0000-0000-0000-000000000001"
const URL = `**/api/v1/admin/orders/${ID}/design`
const EMPTY = {
  order_id: ID,
  order_status: "failed",
  delivered_at: null,
  job: {
    id: ID,
    status: "failed",
    error: "RuntimeError: S3 недоступно",
    llm_tokens: 0,
    created_at: "2026-12-12T10:00:00Z",
    finished_at: "2026-12-12T10:01:00Z",
  },
  design: null,
  versions: 0,
}

test("проверка проекта: загрузка, пусто, ошибка", async ({ browser }, testInfo) => {
  const op = await operatorPage(browser)
  const page = op.page

  let release: () => void = () => {}
  const gate = new Promise<void>((r) => (release = r))
  await page.route(URL, async (route) => {
    await gate // держим ответ, чтобы снять загрузку
    await route.fulfill({ json: EMPTY })
  })
  await page.goto(`/admin/orders/${ID}`)
  await expect(page.locator('[data-slot="skeleton"]').first()).toBeVisible()
  await shot(page, "admin-review-loading", testInfo.project.name)
  release()
  await expect(page.getByText("Генерация не удалась")).toBeVisible()
  await expect(page.getByText("RuntimeError: S3 недоступно")).toBeVisible()
  await expect(page.getByText("Версий пока нет")).toBeVisible()
  await expect(page.getByRole("button", { name: "Перегенерировать" })).toBeEnabled()
  await shot(page, "admin-review-empty", testInfo.project.name)

  await page.unroute(URL)
  await page.route(URL, (route) =>
    route.fulfill({
      status: 500,
      json: { error: { code: "internal", message: "Сервер недоступен" } },
    }),
  )
  await page.reload()
  await expect(page.getByText("Не получилось загрузить")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole("button", { name: "Попробовать снова" })).toBeVisible()
  await shot(page, "admin-review-error", testInfo.project.name)
  await op.close()
})
