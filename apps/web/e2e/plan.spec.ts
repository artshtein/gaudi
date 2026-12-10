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

  // выбрать помещение и поменять тип: площадь и подпись обновляются
  await page.locator('[data-kind="room"][data-id="r1"]').click({ force: true })
  await page.getByLabel("Тип").selectOption("kids")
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
