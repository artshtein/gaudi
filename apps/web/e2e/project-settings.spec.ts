import { expect, test } from "@playwright/test"

import { completeBrief, confirmTemplatePlan, shot, signUpWithProject } from "./helpers"

const H = { "x-gaudi-csrf": "1" }

test("клиент переименовывает и удаляет проект", async ({ page }, info) => {
  await signUpWithProject(page)
  await page.request.post("/api/v1/projects", {
    headers: H,
    data: { city: "moscow", title: "Дача" },
  })
  await page.goto("/app")
  await page.getByRole("button", { name: "Настройки проекта · Моя квартира" }).click()
  const dialog = page.getByRole("dialog", { name: "Настройки проекта" })
  await expect(dialog).toBeVisible()
  await shot(page, "project-settings", info.project.name)

  const title = dialog.getByLabel("Название проекта")
  await title.fill("   ")
  await expect(dialog.getByText("Введите название проекта")).toBeVisible()
  await expect(dialog.getByRole("button", { name: "Сохранить" })).toBeDisabled()
  await title.fill("Двушка на Лесной")
  await dialog.getByLabel("Адрес или ЖК").fill("ЖК «Северный»")
  await dialog.getByRole("button", { name: "Сохранить" }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole("heading", { name: "Двушка на Лесной" })).toBeVisible()
  await expect(page.getByText("ЖК «Северный»")).toBeVisible()

  await page.getByRole("button", { name: "Настройки проекта · Дача" }).click()
  await dialog.getByRole("button", { name: "Удалить проект" }).click()
  await expect(dialog.getByRole("button", { name: "Оставить" })).toBeFocused()
  await shot(page, "project-delete", info.project.name)
  await dialog.getByRole("button", { name: "Удалить проект" }).click()
  await expect(page.getByText("Проект удалён")).toBeVisible()
  await expect(page.getByRole("heading", { name: "Дача" })).toHaveCount(0)
  await expect(page.getByRole("heading", { name: "Двушка на Лесной" })).toBeVisible()
  await shot(page, "projects", info.project.name)
})

test("ошибка удаления видна, проект остаётся", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await page.route(`**/api/v1/projects/${projectId}`, (r) =>
    r.request().method() === "DELETE"
      ? r.fulfill({
          status: 409,
          json: { error: { code: "order_in_work", message: "Команда уже готовит этот проект" } },
        })
      : r.fallback(),
  )
  await page.goto("/app")
  await page.getByRole("button", { name: /Настройки проекта/ }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByRole("button", { name: "Удалить проект" }).click()
  await dialog.getByRole("button", { name: "Удалить проект" }).click()
  await expect(dialog.getByRole("alert")).toContainText("Команда уже готовит этот проект")
})

test("анкета и ТЗ пишут события воронки", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  const events: { name: string; props: Record<string, unknown>; project_id: string }[] = []
  page.on("request", (r) => {
    if (r.url().endsWith("/api/v1/events")) events.push(r.postDataJSON())
  })
  const named = (name: string) => events.filter((e) => e.name === name)

  await page.goto(`/app/p/${projectId}/brief`)
  await expect.poll(() => named("brief_block_started").length).toBe(1)
  const block = named("brief_block_started")[0].props.block
  await page.getByRole("button", { name: "Сохранить и выйти" }).click()
  await expect(page).toHaveURL(/\/app$/)
  expect(named("brief_abandoned").map((e) => e.props.block)).toEqual([block])

  await completeBrief(page, projectId)
  await page.goto(`/app/p/${projectId}/tz`)
  await expect.poll(() => named("conflict_shown").length).toBeGreaterThan(0)
  await page.locator("[data-conflict]").first().getByRole("radio").last().click()
  await expect.poll(() => named("conflict_resolved").length).toBe(1)
  const rules = named("conflict_shown").map((e) => e.props.rule)
  expect(new Set(rules).size).toBe(rules.length)
  expect(events.every((e) => e.project_id === projectId)).toBe(true)
})
