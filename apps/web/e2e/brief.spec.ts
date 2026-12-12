import { expect, test } from "@playwright/test"

import { confirmTemplatePlan, signUpWithProject } from "./helpers"

// SPEC этап 3: анкета по блокам, обязательные вопросы, промежуточный экран, завершение
test("анкета: от первого блока до ТЗ", async ({ page }) => {
  test.setTimeout(90_000)
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/brief`)

  await expect(page.getByRole("heading", { name: "Квартира", exact: true })).toBeVisible()
  // обязательный вопрос не пускает дальше
  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(page.getByText("Ответьте на этот вопрос")).toBeVisible()
  await page.getByRole("radio", { name: "White box, предчистовая отделка" }).click()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Кто живёт" })).toBeVisible()
  await page.getByRole("button", { name: "Взрослого" }).click()
  await page.getByRole("button", { name: "Взрослого" }).click()
  await page.getByRole("button", { name: "Ребёнка" }).click()
  await page.getByLabel("Возраст").nth(2).fill("7")
  await page.getByRole("checkbox", { name: "Кошка" }).click()
  await expect(page.getByText("Что нужно предусмотреть для питомца?")).toBeVisible()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Образ жизни" })).toBeVisible()
  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(page.getByRole("heading", { name: "Помещения" })).toBeVisible()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Что мы поняли про вашу квартиру" })).toBeVisible()
  await expect(page.getByText("из них детей: 1")).toBeVisible()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Стиль" })).toBeVisible()
  await page.getByRole("checkbox", { name: "Скандинавский" }).first().click()
  await page.getByRole("checkbox", { name: "Джапанди" }).first().click()

  // до бюджета: проходим блоки без ответов, там всё необязательное
  // ждём смены заголовка блока, а не адреса: ?b= в адресе уже есть, и на медленном
  // `pnpm dev` следующий клик уходил по старому экрану
  const title = page.getByRole("heading", { level: 2 }).first()
  while (!(await page.getByRole("heading", { name: "Бюджет и приоритеты" }).isVisible())) {
    const before = (await title.textContent()) ?? ""
    await page.getByRole("button", { name: "Дальше" }).click()
    await expect(title).not.toHaveText(before)
  }
  await expect(page.getByRole("heading", { name: "Детская" })).toHaveCount(0) // пропустили по пути
  await page.getByRole("radio", { name: /Средний: Divan.ru/ }).click()
  await page.getByRole("radio", { name: "1-2 млн ₽" }).click()
  await page
    .getByRole("radiogroup", { name: /Бюджет на чистовые/ })
    .getByRole("radio", { name: "Пока не знаю" })
    .click()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Сроки и финал" })).toBeVisible()
  await page.getByRole("button", { name: "Готово" }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/tz`))

  const res = await page.request.get(`/api/v1/projects/${projectId}`)
  // экран ТЗ открывается сразу и переводит проект в tz_review
  expect(["brief_done", "tz_review"]).toContain((await res.json()).status)
  const brief = await (await page.request.get(`/api/v1/projects/${projectId}/brief`)).json()
  expect(brief.answers.q_people).toHaveLength(3)
  expect(brief.answers.q_pets).toEqual(["cat"])
})
