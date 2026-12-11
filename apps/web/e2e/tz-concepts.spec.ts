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
  await expect(cards.first()).toContainText("Почему мы это предложили")
  await expect(cards.first()).toContainText("Вам нравится скандинавский стиль")
  const firstRound = await cards.evaluateAll((els) =>
    els.map((e) => e.getAttribute("data-concept")),
  )

  await page.getByRole("button", { name: "Не нравится ни одна" }).click()
  await expect(page.getByText("Подборка 2 из 3")).toBeVisible()
  const second = await cards.evaluateAll((els) => els.map((e) => e.getAttribute("data-concept")))
  expect(second.filter((s) => firstRound.includes(s))).toHaveLength(0)

  await cards.first().getByRole("button", { name: "Выбрать эту концепцию" }).click()
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/finish`))
  const res = await page.request.get(`/api/v1/projects/${projectId}`)
  expect((await res.json()).status).toBe("concept_selected")
})
