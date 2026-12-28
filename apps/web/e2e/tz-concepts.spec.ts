import { expect, test } from "@playwright/test"

import { completeBrief, confirmTemplatePlan, signUpWithProject } from "./helpers"

// SPEC 5.6-5.7: конфликт по спальням, решение меняет ТЗ, подтверждение, три концепции, выбор
test("ТЗ с конфликтом и выбор концепции", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)

  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/tz`))
  await expect(page.getByRole("heading", { name: "Техническое задание" })).toBeVisible()

  const bedrooms = page.locator('[data-conflict="bedrooms"]')
  await expect(bedrooms).toContainText("жилых комнат в плане: 2")
  const confirm = page.getByRole("button", { name: "ТЗ верное" })
  await expect(confirm).toBeDisabled()

  const spaces = page.locator('[data-section="spaces"]')
  await expect(spaces).not.toContainText("Детям: общая")
  await bedrooms.getByRole("radio", { name: "Одна детская на всех детей" }).click()
  await expect(spaces).toContainText("Детям: общая")
  await expect(page.locator('[data-section="decisions"]')).toContainText(
    "одна детская на всех детей",
  )

  // остальные несовпадения: решит дизайнер
  for (const card of await page.locator("[data-conflict]").all()) {
    const picked = await card.locator('[aria-checked="true"]').count()
    if (!picked) {
      await card.getByRole("radio").last().click()
      await expect(card.getByRole("radio").last()).toHaveAttribute("aria-checked", "true")
    }
  }
  await expect(confirm).toBeEnabled()
  await expect(page.getByRole("link", { name: "Изменить: Кухня" })).toHaveAttribute(
    "href",
    /b=b6_kitchen/,
  )
  await confirm.click()

  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/concepts`))
  const cards = page.locator("[data-concept]")
  await expect(cards).toHaveCount(3)
  await expect(page.locator('[aria-current="step"]')).toContainText("Концепция")
  await expect(page.getByRole("link", { name: "Назад" })).toHaveAttribute(
    "href",
    `/app/p/${projectId}/tz`,
  )
  const slides = cards.getByRole("tab").locator("img")
  await expect(slides).toHaveCount(12)
  const cover = cards.first().locator("[data-cover] img").first()
  await expect(cover).toHaveAttribute("src", /kitchen_living\.webp$/)
  const width = await cover.evaluate(async (image: HTMLImageElement) => {
    await image.decode()
    return image.naturalWidth
  })
  expect(width).toBeGreaterThanOrEqual(1500)
  await slides.evaluateAll((images) =>
    Promise.all(images.map((i) => (i as HTMLImageElement).decode())),
  )
  await cards.first().getByRole("tab", { name: "Спальня" }).click()
  await cards.first().getByRole("button", { name: "Подробнее" }).click()
  const dialog = page.getByRole("dialog")
  await expect(dialog.getByRole("tab", { name: "Спальня" })).toHaveAttribute(
    "aria-selected",
    "true",
  )
  await expect(dialog.getByText("Почему мы это предложили")).toBeVisible()
  await expect(dialog.getByText("Вам нравится скандинавский стиль")).toBeVisible()
  await dialog.getByRole("button", { name: "Показать материалы" }).click()
  await expect(dialog.getByRole("button", { name: "Скрыть подписи" })).toBeVisible()
  await dialog.getByRole("button", { name: "Закрыть" }).click()
  await expect(dialog).not.toBeVisible()
  await cards.first().getByRole("button", { name: "Увеличить фото" }).click()
  await expect(dialog.getByRole("img", { name: "Спальня" })).toBeVisible()
  await page.keyboard.press("ArrowLeft")
  await expect(dialog.getByRole("img", { name: "Кухня-гостиная" })).toBeVisible()
  await page.keyboard.press("Escape")
  const nav = page.getByRole("navigation", { name: "Концепции" }).getByRole("button")
  await nav.nth(1).click()
  await expect(nav.nth(1)).toHaveAttribute("aria-current", "location")
  await expect(cards.nth(1)).toBeInViewport()
  await page.keyboard.press("ArrowDown")
  await expect(nav.last()).toHaveAttribute("aria-current", "location")
  const firstRound = await cards.evaluateAll((els) =>
    els.map((e) => e.getAttribute("data-concept")),
  )

  await page.getByRole("button", { name: "Не нравится ни одна" }).click()
  await expect(page.getByText("Подборка 2 из 3")).toBeVisible()
  await expect(nav.first()).toHaveAttribute("aria-current", "location")
  await expect(cards.first()).toBeInViewport()
  const second = await cards.evaluateAll((els) => els.map((e) => e.getAttribute("data-concept")))
  expect(second.filter((s) => firstRound.includes(s))).toHaveLength(0)

  const firstName = await cards.first().locator("[data-slot=card-title]").innerText()
  await cards.first().getByRole("button", { name: "Выбрать эту концепцию" }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/finish`))
  const res = await page.request.get(`/api/v1/projects/${projectId}`)
  expect((await res.json()).status).toBe("concept_selected")
  const previous = page.getByText(`Концепция «${firstName}»`)
  await expect(previous).toBeVisible()
  await page.locator(`a[href="/app/p/${projectId}/concepts"]`).click()
  const next = cards.nth(1)
  const nextName = await next.locator("[data-slot=card-title]").innerText()
  // Пока итог загружается повторно, прошлый выбор не должен появляться на экране.
  const path = `**/api/v1/projects/${projectId}/finish`
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(path, async (route) => {
    await pending
    await route.continue()
  })
  try {
    await Promise.all([
      page.waitForRequest(path),
      next.getByRole("button", { name: "Выбрать эту концепцию" }).click(),
    ])
    await expect(previous).toHaveCount(0, { timeout: 1000 })
  } finally {
    release()
  }
  await expect(page.getByText(`Концепция «${nextName}»`)).toBeVisible()
})
