import { expect, test } from "@playwright/test"

import { completeBrief, operatorPage, signUpWithProject } from "./helpers"

// Весь путь клиента (SPEC 5.3-5.8): шаблон ЖК → план → анкета → ТЗ → концепция → итог → заказ.
// Анкету по экранам проверяет brief.spec.ts, здесь она заполняется через API.
test("сквозной путь до заказа и заказ в админке", async ({ page, browser }) => {
  const { projectId } = await signUpWithProject(page)

  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/plan$`))
  await page.getByRole("link", { name: /Найти мой ЖК/ }).click()
  await page.getByLabel("Поиск").fill("Двухкомнатная")
  await page
    .getByRole("listitem")
    .filter({ hasText: "Двухкомнатная" })
    .getByRole("button", { name: "Это моя квартира" })
    .click()
  await page.getByRole("button", { name: "План верный" }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/brief`))

  await completeBrief(page, projectId)
  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/tz`))
  await expect(page.locator('[data-conflict="bedrooms"]')).toBeVisible()
  for (const card of await page.locator("[data-conflict]").all()) {
    await card.getByRole("radio").last().click()
    await expect(card.getByRole("radio").last()).toHaveAttribute("aria-checked", "true")
  }
  await page.getByRole("button", { name: "ТЗ верное" }).click()

  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/concepts`))
  const first = page.locator("[data-concept]").first()
  const name = (await first.locator("[data-slot=card-title]").first().textContent()) ?? ""
  await first.getByRole("button", { name: "Выбрать эту концепцию" }).click()

  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/finish`))
  await expect(page.getByRole("heading", { name: "Всё готово к созданию проекта" })).toBeVisible()
  await expect(page.getByText(`Концепция «${name}»`)).toBeVisible()
  await expect(page.getByText("Что будет в проекте: 30 листов A3")).toBeVisible()
  await expect(page.locator('[data-stage="tech"]')).toContainText("Развёртки стен по помещениям")
  await expect(page.getByRole("img", { name: "План квартиры" })).toBeVisible()

  await page.getByRole("button", { name: "Создать проект" }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/order`))
  await expect(page.getByRole("heading", { name: "Команда готовит ваш проект" })).toBeVisible()

  // повторное нажатие не создаёт второй заказ
  const h = { "x-gaudi-csrf": "1" }
  const o1 = await (
    await page.request.post(`/api/v1/projects/${projectId}/order`, { headers: h })
  ).json()
  const o2 = await (await page.request.get(`/api/v1/projects/${projectId}/order`)).json()
  expect(o1.id).toBe(o2.id)
  await page.goto(`/app/p/${projectId}/finish`)
  await expect(page.getByRole("button", { name: "К статусу заказа" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Создать проект" })).toHaveCount(0)
  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/order`))

  const op = await operatorPage(browser)
  await op.page.goto("/admin/orders")
  const row = op.page.locator(`[data-order="${o1.id}"]`)
  await expect(row).toContainText(name)
  await expect(row.getByRole("link", { name: "Скачать JSON" })).toHaveAttribute(
    "href",
    `/api/v1/admin/orders/${o1.id}/package`,
  )
  const pkg = await (await op.page.request.get(`/api/v1/admin/orders/${o1.id}/package`)).json()
  expect(pkg.package_version).toBe("1.0")
  await expect(row.locator("[data-status]")).toHaveText("В очереди")
  await op.page.getByLabel("Фильтр").selectOption("queued")
  await expect(row).toBeVisible()
  await row.getByRole("button", { name: "Отменить заказ" }).click()
  await row.getByRole("button", { name: "Не отменять" }).click() // без подтверждения не отменяем
  await expect(row.locator("[data-status]")).toHaveText("В очереди")
  await row.getByRole("button", { name: "Отменить заказ" }).click()
  await row.getByRole("button", { name: "Да, отменить" }).click()
  await expect(row).toHaveCount(0) // ушёл из фильтра «В очереди»
  await op.page.getByLabel("Фильтр").selectOption("cancelled")
  await expect(row.locator("[data-status]")).toHaveText("Отменён")
  await op.close()
})
