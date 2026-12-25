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
  await op.goto("/admin/plans")
  await expect(op.getByRole("heading", { name: "Очередь планов" })).toBeVisible()
  await op.setViewportSize({ width: testInfo.project.name === "mobile" ? 375 : 1440, height: 900 })
  const menu = op.getByRole("button", { name: "Меню" })
  if (testInfo.project.name === "mobile") {
    await menu.click()
    await op.keyboard.press("Escape")
    await expect(menu).toHaveAttribute("aria-expanded", "false")
    await menu.click()
  }
  const nav = op.getByRole("navigation", { name: "Админка" })
  await expect(nav.getByRole("link")).toHaveCount(7)
  await nav.getByRole("link", { name: "Пользователи" }).click()
  if (testInfo.project.name === "mobile")
    await expect(menu).toHaveAttribute("aria-expanded", "false")
  await op.getByLabel("Поиск по email или имени").fill(email)
  const user = op.locator(`[data-user="${email}"]`)
  await expect(user).toBeVisible()
  await shot(op, "admin-users", testInfo.project.name)
  const toggle = user.getByRole("button", { name: "Проекты: 1" })
  await expect(toggle).toHaveAttribute("aria-expanded", "false")
  await toggle.click()
  await expect(toggle).toHaveAttribute("aria-expanded", "true")
  await expect(op).toHaveURL(/\/admin\/users$/)
  const row = user.locator(`[data-project="${projectId}"]`)
  await expect(row).toContainText("Анкета заполнена")
  await expect(user.getByRole("link", { name: "Поиск по проектам пользователя" })).toHaveAttribute(
    "href",
    /\/admin\/projects\?user=/,
  )
  await toggle.click()
  await expect(row).toBeHidden()
  await toggle.press("Enter")
  await expect(row).toBeVisible()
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
  await op.getByRole("combobox", { name: "Период", exact: true }).click()
  await op.getByRole("option", { name: "За 7 дней", exact: true }).click()
  await expect(op.getByText("Сервер недоступен")).toBeVisible()
  expect(errors.filter((e) => !e.includes("500"))).toEqual([])
})
