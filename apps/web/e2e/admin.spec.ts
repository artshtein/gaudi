import { expect, test } from "@playwright/test"

import { confirmTemplatePlan, operatorPage, shot, signUpWithProject } from "./helpers"

const H = { "x-gaudi-csrf": "1" }
// PNG 1×1: план-картинка для очереди инженера
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
)

test("клиент без роли не видит админку", async ({ page }) => {
  await signUpWithProject(page)
  await page.goto("/admin/plans")
  await expect(page.getByText("Нет доступа")).toBeVisible()
  await expect(page.getByRole("link", { name: "Админка" })).toHaveCount(0)
})

// SPEC 5.9: план уходит инженеру, он рисует и возвращает клиенту на проверку
test("очередь планов: инженер возвращает план клиенту", async ({ page, browser }) => {
  const { projectId } = await signUpWithProject(page)
  const up = await (
    await page.request.post(`/api/v1/projects/${projectId}/plan/upload-url`, {
      headers: H,
      data: { filename: "plan.png", content_type: "image/png", size: PNG.length },
    })
  ).json()
  let s3ok = true
  try {
    const r = await page.request.post(up.url, {
      multipart: { ...up.fields, file: { name: "plan.png", mimeType: "image/png", buffer: PNG } },
    })
    s3ok = r.ok()
  } catch {
    s3ok = false
  }
  test.skip(!s3ok, "нет S3: тест идёт в docker-окружении (make up)")
  const c = await page.request.post(`/api/v1/projects/${projectId}/plan/commit`, {
    headers: H,
    data: { file_key: up.file_key },
  })
  expect(c.status()).toBe(200)
  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(/plan\/processing/)

  const op = await operatorPage(browser)
  await op.page.goto("/admin/plans")
  await op.page.locator(`a[href*="project=${projectId}"]`).click()
  await expect(op.page.getByRole("heading", { name: "План клиента" })).toBeVisible()
  await expect(op.page.getByRole("button", { name: "Готово, вернуть клиенту" })).toBeDisabled()

  // обводка по подложке: подставляем готовую модель через API инженера и перечитываем экран
  const tpl = (await (await op.page.request.get("/api/v1/templates?q=Двухкомнатная")).json())[0]
  const a = await (
    await op.page.request.get(`/api/v1/admin/projects/${projectId}/apartment`)
  ).json()
  const put = await op.page.request.put(`/api/v1/admin/projects/${projectId}/apartment`, {
    headers: H,
    data: { model: { ...tpl.model, meta: a.model.meta }, base_version: a.version },
  })
  expect(put.status()).toBe(200)
  await op.page.reload()
  await op.page.getByRole("button", { name: "Готово, вернуть клиенту" }).click()
  await expect(op.page).toHaveURL(/\/admin\/plans$/)
  await expect(op.page.locator(`a[href*="project=${projectId}"]`)).toHaveCount(0)

  await page.goto(`/app/p/${projectId}`, { waitUntil: "commit" })
  await expect(page).toHaveURL(/plan\/review/)
  await expect(page.getByRole("heading", { name: "Проверьте план" })).toBeVisible()
  await op.close()
})

test("шаблоны ЖК и заявки на обмер", async ({ page, browser }) => {
  const { projectId } = await signUpWithProject(page)
  // база в docker между прогонами не чистится: адрес делаем уникальным
  const address = `Тестовая улица, ${Date.now()}`
  await page.request.post(`/api/v1/projects/${projectId}/measurer-request`, {
    headers: H,
    data: { phone: "+70000000001", address, preferred_time: "утро" },
  })

  const op = await operatorPage(browser)
  await op.page.goto("/admin/measurers")
  const req = op.page.locator("[data-request]").filter({ hasText: address })
  await expect(req).toContainText("+70000000001")
  await req.getByRole("combobox", { name: "Статус заявки", exact: true }).click()
  await op.page.getByRole("option", { name: "Связались", exact: true }).click()
  await expect(req).toHaveCount(0) // фильтр «Новая»
  await op.page.getByRole("combobox", { name: "Фильтр", exact: true }).click()
  await op.page.getByRole("option", { name: "Связались", exact: true }).click()
  await expect(req).toBeVisible()

  // шаблон из проекта инженера с готовым планом
  const p = await (
    await op.page.request.post("/api/v1/projects", { headers: H, data: { city: "spb" } })
  ).json()
  await confirmTemplatePlan(op.page, p.id)
  const zhk = `ЖК Проверка ${Date.now()}`
  await op.page.goto("/admin/templates")
  await op.page.getByLabel("Id проекта с планом").fill(p.id)
  await op.page.getByLabel("Застройщик").fill("Тест-Девелопер")
  await op.page.getByLabel("ЖК", { exact: true }).fill(zhk)
  await op.page.getByRole("button", { name: "Создать" }).click()
  const row = op.page.locator(`[data-template="${zhk}"]`)
  await expect(row).toContainText("Скрыт")
  await row.getByRole("button", { name: "Опубликовать" }).click()
  await expect(row).toContainText("Опубликован")

  const q = `/api/v1/templates?q=${encodeURIComponent(zhk)}`
  expect(await (await page.request.get(q)).json()).toHaveLength(1)
  // снимаем с публикации: тестовые ЖК не должны попадать в поиск клиентов в dev-базе
  await row.getByRole("button", { name: "Снять с публикации" }).click()
  await expect(row).toContainText("Скрыт")
  expect(await (await page.request.get(q)).json()).toHaveLength(0)

  // правка геометрии шаблона через черновик (D-058)
  await row.getByRole("link", { name: "Править план" }).click()
  await expect(op.page.getByRole("heading", { name: `План шаблона: ${zhk}` })).toBeVisible()
  await expect(op.page.getByRole("application", { name: "Редактор плана квартиры" })).toBeVisible()
  await shot(op.page, "admin-template-plan", test.info().project.name)
  await op.page.getByRole("button", { name: "Начать заново", exact: true }).click()
  await op.page.getByRole("button", { name: "Да, начать заново" }).click()
  // exact: иначе локатор совпадёт и с «Да, начать заново» до перезагрузки плана
  await expect(op.page.getByRole("button", { name: "Начать заново", exact: true })).toBeVisible()
  // правка и сразу «Сохранить в шаблон», не дожидаясь автосохранения: правка в шаблоне
  const ceiling = op.page.getByLabel("Высота потолка от чернового пола")
  await ceiling.fill("2850")
  await ceiling.press("Enter")
  await expect(op.page.getByText("Есть несохранённые изменения")).toBeVisible()
  await op.page.getByRole("button", { name: "Сохранить в шаблон" }).click()
  await expect(op.page).toHaveURL(/\/admin\/templates$/)
  await expect(op.page.getByText("План шаблона обновлён")).toBeVisible()
  const tid = (await row.getByRole("link", { name: "Править план" }).getAttribute("href"))!.split(
    "/",
  )[3]
  const ws = await (
    await op.page.request.post(`/api/v1/admin/templates/${tid}/workspace`, {
      headers: H,
      data: { reset: true },
    })
  ).json()
  const saved = await (
    await op.page.request.get(`/api/v1/admin/projects/${ws.project_id}/apartment`)
  ).json()
  expect(saved.model.meta.ceiling_height).toBe(2850)
  await op.close()
})
