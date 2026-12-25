import { expect, test } from "@playwright/test"

import { signUpWithProject } from "./helpers"

// SPEC этап 1-2: план из шаблона ЖК, правка в редакторе, подтверждение
test("план из шаблона: правка, отмена, подтверждение", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await page.goto(`/app/p/${projectId}/plan`)

  await page.getByRole("link", { name: /Найти мой ЖК/ }).click()
  await expect(page).toHaveURL(/plan\/templates/)
  await page.getByLabel("Поиск").fill("Двухкомнатная")
  const card = page.getByRole("listitem").filter({ hasText: "Двухкомнатная" })
  await card.getByRole("button", { name: "Это моя квартира" }).click()

  await expect(page).toHaveURL(/plan\/review/)
  await expect(page.getByRole("heading", { name: "Проверьте план" })).toBeVisible()
  await expect(page.getByText(/Площадь помещений: 5\d,\d\d м²/)).toBeVisible()

  const bar = page.getByRole("toolbar")
  const fixed = bar.getByRole("button", { name: "Стояки и щиты" })
  if (await fixed.isVisible()) {
    await page.evaluate(() => document.fonts.ready)
    const positions = () =>
      Promise.all([
        bar.getByRole("button", { name: "Отменить" }).boundingBox(),
        bar.getByRole("button", { name: "Повторить" }).boundingBox(),
        bar.getByRole("button", { name: "Найти помещения" }).boundingBox(),
        page.getByRole("application").boundingBox(),
      ])
    const initial = await positions()
    for (const name of ["Стена", "Дверь", "Окно", "Стояки и щиты", "Выбор"]) {
      await bar.getByRole("button", { name, exact: true }).click()
      expect(await positions()).toEqual(initial)
    }
  }

  // выбрать помещение и поменять тип: площадь и подпись обновляются
  await page.locator('[data-kind="room"][data-id="r1"]').click({ force: true })
  await page.getByRole("combobox", { name: "Тип" }).click()
  await page.getByRole("option", { name: "Детская", exact: true }).click()
  await expect(page.locator("svg[role=application]")).toContainText("Детская")
  await page.getByRole("button", { name: "Отменить" }).click()
  await expect(page.locator("svg[role=application]")).toContainText("Спальня")

  await page.getByRole("button", { name: "План верный" }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/brief`))

  // план подтверждён: статус проекта ушёл дальше
  const res = await page.request.get(`/api/v1/projects/${projectId}`)
  expect((await res.json()).status).toBe("plan_confirmed")
})

test("без плана: заявка на обмерщика", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await page.goto(`/app/p/${projectId}/plan/no-plan`)
  await expect(page.getByRole("heading", { name: "Как обмерить квартиру самому" })).toBeVisible()
  await page.getByLabel("Телефон").fill("+70000000000")
  await page.getByLabel("Адрес квартиры").fill("Тестовая улица, 1")
  await page.getByRole("button", { name: "Отправить заявку" }).click()
  await expect(page.getByText("Заявка принята")).toBeVisible()
})

test("загрузка плана: повтор после ошибки и выбор страницы PDF", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  const plan = `/api/v1/projects/${projectId}/plan`
  // В e2e нет S3. Проверяем выбор файла и восстановление листов из ответа сервера.
  await page.route(`${plan}/upload-url`, (route) =>
    route.fulfill({ status: 400, json: { error: { message: "Файл слишком большой" } } }),
  )
  await page.goto(`/app/p/${projectId}/plan`)
  await page.getByRole("link", { name: /Загрузить план/ }).click()
  const [dialog] = await Promise.all([
    page.waitForEvent("filechooser"),
    page.getByText("Выбрать файл").click(),
  ])
  await dialog.setFiles({
    name: "plan.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("pdf"),
  })
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Файл слишком большой")
  await expect(page.getByLabel("Файл плана")).toBeEnabled()

  await page.route(plan, async (route) => {
    const response = await route.fetch()
    const pages = [0, 1].map((index) => ({
      index,
      url: "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='10'/%3E",
    }))
    await route.fulfill({
      json: { ...(await response.json()), source_id: "pdf", pages, chosen_page: null },
    })
  })
  await page.reload()
  const second = page.getByRole("button", { name: "Страница 2" })
  await second.click()
  await expect(second).toHaveAttribute("aria-pressed", "true")
  await page.getByRole("button", { name: "Выбрать другой файл" }).click()
  await expect(page.getByLabel("Файл плана")).toBeEnabled()
  await page.getByRole("link", { name: "Другой способ" }).click()
  await expect(page).toHaveURL(/\/plan$/)
})

test("фильтры ЖК: выбор, сброс и закрытие без изменения", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await page.goto(`/app/p/${projectId}/plan/templates`)
  const rooms = page.getByRole("combobox", { name: "Комнат" })
  const city = page.getByRole("combobox", { name: "Город" })
  await expect(city).toHaveText("Санкт-Петербург")
  await rooms.click()
  await page.getByRole("option", { name: "2 комнаты" }).click()
  await expect(rooms).toHaveText("2 комнаты")
  await expect(page.getByRole("listbox")).toBeHidden()
  await city.press("Enter")
  await expect(page.getByRole("option", { name: "Москва" })).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(page.getByRole("listbox")).toBeHidden()
  await expect(city).toBeFocused()
  await expect(city).toHaveText("Санкт-Петербург")
  await rooms.click()
  await page.getByRole("option", { name: "Любое число комнат" }).click()
  await expect(rooms).toHaveText("Любое число комнат")
})
