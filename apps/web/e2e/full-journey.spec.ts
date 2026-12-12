import { expect, test } from "@playwright/test"

import { completeBrief, operatorPage, shot, signUpWithProject } from "./helpers"

// Весь путь клиента (SPEC 5.3-5.8): шаблон ЖК → план → анкета → ТЗ → концепция → итог → заказ.
// Анкету по экранам проверяет brief.spec.ts, здесь она заполняется через API.
test("сквозной путь: заказ, проверка в админке, PDF у клиента", async ({
  page,
  browser,
}, testInfo) => {
  test.setTimeout(240_000)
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
  // генерация идёт прямо в запросе заказа, на нагруженной машине до минуты
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/order`), { timeout: 90_000 })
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
  // генерация в e2e идёт сразу (GENERATION_INLINE): заказ уже на проверке
  await expect(row.locator("[data-status]")).toHaveText("На проверке")
  await op.page.getByLabel("Фильтр").selectOption("review")
  await expect(row).toBeVisible()
  await row.getByRole("button", { name: "Отменить заказ" }).click()
  await row.getByRole("button", { name: "Не отменять" }).click() // без подтверждения не отменяем
  await expect(row.locator("[data-status]")).toHaveText("На проверке")

  // проверка проекта: отметить жёсткие нарушения, одобрить и отправить
  await row.getByRole("link", { name: "Проверка" }).click()
  await expect(op.page.getByRole("heading", { name: "Проверка проекта" })).toBeVisible()
  await expect(op.page.getByRole("heading", { name: /^Версия 1 из 1/ })).toBeVisible()
  const sheet = op.page.getByRole("img", { name: /^Лист 1\. / })
  await expect(sheet).toBeVisible()
  await expect // превью грузится по подписанной ссылке
    .poll(() => sheet.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth))
    .toBeGreaterThan(0)
  const send = op.page.getByRole("button", { name: "Одобрить и отправить" })
  const hard = op.page.getByRole("checkbox", { name: "Решит дизайнер" })
  expect(await hard.count()).toBeGreaterThan(0) // демо-квартира без LLM даёт нарушения NEED
  for (let i = 0; i < (await hard.count()); i++) {
    await expect(send).toBeDisabled()
    await hard.nth(i).click()
    await expect(hard.nth(i)).toBeChecked()
  }
  await shot(op.page, "admin-review", testInfo.project.name)
  await send.click()
  await op.page.getByRole("button", { name: "Не отправлять" }).click()
  await expect(op.page.locator("[data-status]")).toHaveText("На проверке")
  await send.click()
  await op.page.getByRole("button", { name: "Да, отправить" }).click()
  await expect(op.page.locator("[data-status]")).toHaveText("Выдан клиенту")
  await expect(send).toHaveCount(0)

  // клиент видит готовый проект и скачивает PDF
  await page.reload()
  await expect(page.getByRole("heading", { name: "Проект готов" })).toBeVisible()
  const pdf = page.getByText("Скачать проект (PDF)")
  const href = await pdf.getAttribute("href")
  expect(href).toBe(`/api/v1/projects/${projectId}/order/pdf`) // постоянная ссылка
  const file = await page.request.get(href!)
  expect(file.status()).toBe(200)
  expect(file.headers()["content-type"]).toBe("application/pdf")
  expect((await file.body()).subarray(0, 4).toString()).toBe("%PDF")
  await shot(page, "client-delivered", testInfo.project.name)
  await op.close()
})
