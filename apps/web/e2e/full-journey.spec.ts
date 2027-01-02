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
  await expect(page.locator('[aria-current="step"]')).toContainText("Проект")
  await expect(page.getByText(`Концепция «${name}»`)).toBeVisible()
  await page.getByRole("button", { name: "Меню проекта" }).click()
  await expect(page.locator('[aria-current="step"]')).toBeVisible()
  await page.keyboard.press("Escape")
  await page.getByRole("button", { name: /Главное из задания/ }).click()
  await expect(page.getByRole("dialog").getByRole("listitem").first()).toBeVisible()
  await page.keyboard.press("Escape")
  const contents = page.getByRole("button", { name: "Что будет в проекте: 32 листа A3" })
  await contents.click()
  const preview = page.getByRole("dialog")
  await expect(preview.getByText("Планировка и концепция")).toBeVisible()
  await expect(page.locator('[data-stage="tech"]')).toContainText("Развёртки стен по помещениям")
  await preview.getByRole("button", { name: "Закрыть" }).click()
  await expect(page.getByRole("img", { name: "План квартиры" })).toBeVisible()
  await page.getByRole("button", { name: "Увеличить план" }).click()
  await expect(preview.getByRole("img", { name: "План квартиры" })).toBeVisible()
  await preview.getByRole("button", { name: "Закрыть" }).click()
  const background = page.getByRole("button", { name: "Рассмотреть концепцию" })
  await expect(background.locator("img")).toHaveAttribute("src", /kitchen_living\.webp$/)
  await background.click()
  await preview.getByRole("tab", { name: "Спальня" }).click()
  await expect(preview.getByRole("tabpanel").getByRole("img", { name: "Спальня" })).toBeVisible()
  await preview.getByRole("button", { name: "Закрыть" }).click()
  await expect(background.getByRole("img", { name: "Спальня" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Всё задание" })).toHaveAttribute(
    "href",
    `/app/p/${projectId}/tz`,
  )

  await page.getByRole("button", { name: "Создать проект" }).click()
  // генерация идёт прямо в запросе заказа, на нагруженной машине до минуты
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/order`), { timeout: 90_000 })
  await expect(page.getByRole("heading", { name: "Команда готовит ваш проект" })).toBeVisible()
  await expect(page.getByText(/готов в течение 1\sрабочего дня/)).toBeVisible()
  await expect(page.getByText(/Стоимость 10\s000\s₽\. Сейчас платить не нужно/)).toBeVisible()
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible()
  await expect(page.getByRole("link", { name: "Детали проекта" })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Меню проекта" })).toHaveCount(0)
  await expect(page.locator("#concept-project")).toHaveCount(0)
  await expect(page.getByRole("link", { name: "К моим проектам" })).toHaveAttribute("href", "/app")
  await expect(page.getByText("В работе", { exact: true })).toBeVisible()
  await page.getByRole("tab", { name: "Спальня" }).click()
  await page.getByRole("button", { name: /Спальня.*О проекте/ }).click()
  await expect(page.getByRole("dialog").getByRole("listitem").first()).toBeVisible()
  await page.keyboard.press("Escape")
  // Более свежий черновик не должен заслонять заказ в работе.
  const draft = await page.request.post("/api/v1/projects", {
    headers: { "x-gaudi-csrf": "1" },
    data: { title: "Новый черновик", city: "moscow" },
  })
  expect(draft.ok()).toBeTruthy()
  await page.getByRole("link", { name: "К моим проектам" }).click()
  const priorityCard = page.getByRole("article").first()
  await expect(priorityCard.getByText("В работе", { exact: true })).toBeVisible()
  await expect(priorityCard.getByRole("link", { name: /Статус заказа/ })).toBeInViewport()
  const projectSheet = page.getByRole("region", { name: "Другие проекты" })
  await expect(projectSheet.getByRole("article")).toHaveCount(1)
  await expect(projectSheet.getByRole("heading", { name: "Новый черновик" })).toBeVisible()
  await expect(projectSheet.getByRole("link", { name: "Новый проект" })).toHaveAttribute(
    "href",
    "/app/new",
  )
  await projectSheet.getByRole("button", { name: "Поднять список проектов" }).click()
  await expect(projectSheet.getByRole("link", { name: /Продолжить/ })).toBeInViewport()
  await projectSheet.getByRole("button", { name: "Вернуться к текущему проекту" }).press("Enter")
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0)
  if (await page.evaluate(() => matchMedia("(hover: hover)").matches)) {
    // При увеличении фото рамка обложки должна совпадать с границами заказа.
    await priorityCard.hover()
    const frame = priorityCard.locator('div[aria-hidden="true"]').first()
    await frame.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)))
    await expect(frame).toBeVisible()
    expect(await frame.boundingBox()).toEqual(await priorityCard.boundingBox())
  }
  await page.getByRole("link", { name: /Статус заказа/ }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/order`))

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
  await expect(page.getByRole("link", { name: /Изменить|Всё задание/ })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Назад" })).toHaveCount(0)
  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/order`))

  const op = await operatorPage(browser)
  await op.page.goto("/admin/orders")
  const row = op.page.locator(`[data-order="${o1.id}"]`)
  await expect(row).toContainText(name)
  const search = op.page.getByRole("searchbox", { name: "Поиск по проекту, концепции или городу" })
  await search.fill("несуществующий-проект")
  await expect(op.page.getByText("Заказов нет")).toBeVisible()
  await search.fill(name)
  await expect(row).toBeVisible()
  await search.clear()
  await expect(row.getByRole("link", { name: "Скачать JSON" })).toHaveAttribute(
    "href",
    `/api/v1/admin/orders/${o1.id}/package`,
  )
  const pkg = await (await op.page.request.get(`/api/v1/admin/orders/${o1.id}/package`)).json()
  expect(pkg.package_version).toBe("1.0")
  // генерация в e2e идёт сразу (GENERATION_INLINE): заказ уже на проверке
  await expect(row.locator("[data-status]")).toHaveText("На проверке")
  await op.page.getByRole("combobox", { name: "Фильтр", exact: true }).click()
  await op.page.getByRole("option", { name: "На проверке", exact: true }).click()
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
  await expect(page.getByRole("link", { name: "Квартира в 3D" })).toHaveAttribute(
    "href",
    `/app/p/${projectId}/3d`,
  )
  await shot(page, "client-delivered", testInfo.project.name)
  await page.getByRole("link", { name: "К моим проектам" }).click()
  await expect(page.getByText("Проект готов", { exact: true })).toBeVisible()
  await expect(projectSheet).toHaveCount(0)
  await expect(page.getByText("В работе", { exact: true })).toHaveCount(0)
  await page.getByRole("link", { name: /Открыть проект/ }).click()
  await expect(page.getByRole("link", { name: "Скачать проект (PDF)" })).toBeVisible()
  await op.close()
})
