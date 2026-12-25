import { expect, test } from "@playwright/test"

import { completeBrief, confirmTemplatePlan, signUpWithProject } from "./helpers"

const H = { "x-gaudi-csrf": "1" }

test("«Готово» ждёт сохранение, которое уже в пути: последний ответ попадает в ТЗ", async ({
  page,
}) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)
  const order: string[] = []
  await page.route(`**/projects/${projectId}/brief`, async (r) => {
    if (r.request().method() !== "PATCH") return r.fallback()
    await new Promise((ok) => setTimeout(ok, 1500))
    await r.continue()
    order.push("patch")
  })
  page.on("request", (r) => {
    if (r.url().endsWith("/brief/complete")) order.push("complete")
  })
  await page.goto(`/app/p/${projectId}/brief?b=last`)
  const sent = page.waitForRequest((r) => r.method() === "PATCH")
  await page.getByRole("textbox").last().fill("Нужен стол у окна")
  await sent // сохранение ушло само, ответа ещё нет
  await page.getByRole("button", { name: "Готово" }).click()
  await expect(page).toHaveURL(/\/tz$/)
  await expect(page.getByText("Нужен стол у окна").first()).toBeVisible()
  expect(order.slice(0, 2)).toEqual(["patch", "complete"])
})

test("без ?b= ответ на последний вопрос не перекидывает в другой раздел", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)
  const brief = await (
    await page.request.get(`/api/v1/projects/${projectId}/brief`, { headers: H })
  ).json()
  expect(brief.answers).toBeTruthy()
  // оставляем без ответа один вопрос первого раздела
  await page.request.patch(`/api/v1/projects/${projectId}/brief`, {
    headers: H,
    data: { answers: { q_finish_state: null } },
  })
  await page.goto(`/app/p/${projectId}/brief`)
  const title = page.getByRole("heading", { level: 2 })
  const before = await title.textContent()
  await page.locator('[data-question="q_finish_state"]').getByRole("radio").first().click()
  await expect(page.getByText("Сохранено")).toBeVisible()
  await expect(title).toHaveText(before!)
})
