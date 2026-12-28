import { expect, test, type Locator } from "@playwright/test"

import { confirmTemplatePlan, signUpWithProject } from "./helpers"

async function expectPicturesLoaded(pictures: Locator, count: number) {
  await expect(pictures).toHaveCount(count)
  await expect
    .poll(() =>
      pictures.evaluateAll(
        (images) => images.filter((image) => (image as HTMLImageElement).naturalWidth > 0).length,
      ),
    )
    .toBe(count)
}

// SPEC этап 3: анкета по блокам, обязательные вопросы, промежуточный экран, завершение
test("анкета: от первого блока до ТЗ", async ({ page }) => {
  test.setTimeout(90_000)
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/brief`)

  await expect(page.getByRole("heading", { name: "Квартира", exact: true })).toBeVisible()
  await expectPicturesLoaded(page.locator('[data-question="q_finish_state"] img'), 4)
  // обязательный вопрос не пускает дальше
  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(page.getByText("Ответьте на этот вопрос")).toBeVisible()
  await page.getByRole("radio", { name: "White box, предчистовая отделка" }).click()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Кто живёт" })).toBeVisible()
  await expectPicturesLoaded(page.locator('[data-question="q_pets"] img'), 5)
  await page.getByRole("button", { name: "Взрослого" }).click()
  await page.getByRole("button", { name: "Взрослого" }).click()
  await page.getByRole("button", { name: "Ребёнка" }).click()
  await page.getByLabel("Возраст").nth(2).fill("7")
  const gender = page.getByRole("combobox", { name: "Пол", exact: true })
  await gender.click()
  await page.getByRole("option", { name: "Девочка" }).click()
  await expect(gender).toHaveText("Девочка")
  await page.getByRole("checkbox", { name: "Кошка" }).click()
  await expect(page.getByText("Что нужно предусмотреть для питомца?")).toBeVisible()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Образ жизни" })).toBeVisible()
  await expectPicturesLoaded(page.locator('[data-question="q_hobbies"] img'), 10)
  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(page.getByRole("heading", { name: "Помещения" })).toBeVisible()
  const kitchen = page.locator('[data-question="q_kitchen_type"]')
  await expectPicturesLoaded(kitchen.locator("img"), 4)
  const designer = kitchen.getByRole("radio", { name: "На усмотрение дизайнера" })
  await designer.click()
  await expect(designer).toBeChecked()
  await kitchen.getByRole("radio", { name: "Как в плане" }).click()
  await expect(designer).not.toBeChecked()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Что мы поняли про вашу квартиру" })).toBeVisible()
  await expect(page.getByText("из них детей: 1")).toBeVisible()
  await page.getByRole("button", { name: "Дальше" }).click()

  await expect(page.getByRole("heading", { name: "Стиль" })).toBeVisible()
  const interiors = page.locator('[data-question="q_style_like"] img')
  await expect(interiors).toHaveCount(10)
  const scale = page.locator('[data-question="q_detail"]')
  await expect(scale.locator("img")).toHaveCount(5)
  await scale.getByRole("radio", { name: "3 из 5" }).click()
  await page.getByRole("checkbox", { name: "Скандинавский" }).first().click()
  await page.getByRole("checkbox", { name: "Джапанди" }).first().click()
  await expectPicturesLoaded(page.locator("[data-question] img"), 64)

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
  expect(brief.answers.q_detail).toBe(3)
  await page.getByRole("button", { name: "Назад", exact: true }).click()
  await expect(page.getByRole("heading", { name: "Сроки и финал" })).toBeVisible()
  await expect(page.locator('[aria-current="step"]')).toContainText("Анкета")
})

test("анкета: сохранить ответ и вернуться из списка проектов", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  const url = `/app/p/${projectId}/brief`
  await page.goto(url)
  const option = page.getByRole("radio", { name: "Без отделки, бетон" })
  await option.click()
  await page.getByRole("button", { name: "Сохранить и выйти" }).click()
  await expect(page).toHaveURL(/\/app$/)
  await page.goto(url)
  await expect(option).toBeChecked()
})

test("назад из анкеты к плану и из второго раздела к первому", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  const base = `/app/p/${projectId}`
  await page.goto(`${base}/brief`)
  const back = page.getByRole("button", { name: "Назад", exact: true })
  const option = page.getByRole("radio", { name: "С отделкой от застройщика" })
  await option.click()
  await back.click()
  await expect(page).toHaveURL(new RegExp(`${base}/plan/review$`))
  await expect(page.locator('[aria-current="step"]')).toContainText("План")
  await page.getByRole("button", { name: "Дальше, к анкете" }).click()
  await expect(option).toBeChecked()
  await page.getByRole("button", { name: "Дальше", exact: true }).click()
  await expect(page.getByRole("heading", { name: "Кто живёт" })).toBeVisible()
  await back.click()
  await expect(option).toBeChecked()
})
