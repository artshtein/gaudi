import { expect, test } from "@playwright/test"

import {
  completeBrief,
  confirmTemplatePlan,
  operatorPage,
  shot,
  signUpWithProject,
} from "./helpers"

// Админка P1 (SPEC 5.9): оператор находит клиента, его проект и ответы анкеты
test("пользователи и проекты: поиск, проект, анкета", async ({ page, browser }, testInfo) => {
  const { email, projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)

  const op = (await operatorPage(browser)).page
  const errors: string[] = []
  op.on("console", (m) => m.type() === "error" && errors.push(m.text()))
  await op.goto("/admin/users")
  await op.getByLabel("Поиск по email или имени").fill(email)
  const user = op.locator(`[data-user="${email}"]`)
  await expect(user).toBeVisible()
  await shot(op, "admin-users", testInfo.project.name)
  await user.getByRole("link", { name: "Проекты: 1" }).click()

  await expect(op).toHaveURL(/\/admin\/projects\?user=/)
  const row = op.locator(`[data-project="${projectId}"]`)
  await expect(row).toContainText("Анкета заполнена")
  await row.getByRole("link").click()

  await expect(op).toHaveURL(new RegExp(`/admin/projects/${projectId}$`))
  await expect(op.getByText(email)).toBeVisible()
  await expect(op.getByText("White box, предчистовая отделка")).toBeVisible()
  await expect(op.locator('[data-event="brief_completed"]')).toBeVisible()
  await shot(op, "admin-project", testInfo.project.name)

  await op.goto("/admin/projects")
  await op.getByLabel("Поиск по названию, адресу или email").fill("нет-такого-проекта")
  await expect(op.getByText("Проектов не нашли")).toBeVisible()

  await op.goto("/admin/funnel")
  await expect(op.locator('[data-status="brief_done"] td').nth(1)).not.toHaveText("0")
  await expect(op.locator('[data-step="Анкета"]')).toBeVisible()
  await shot(op, "admin-funnel", testInfo.project.name)
  await op.route("**/api/v1/admin/funnel?days=7", (r) =>
    r.fulfill({ status: 500, json: { error: { code: "boom", message: "Сервер недоступен" } } }),
  )
  await op.getByLabel("Период").selectOption("7")
  await expect(op.getByText("Сервер недоступен")).toBeVisible()
  expect(errors.filter((e) => !e.includes("500"))).toEqual([])
})
