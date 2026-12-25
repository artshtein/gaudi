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

const savedNotes = async (page: import("@playwright/test").Page, projectId: string) => {
  const r = await page.request.get(`/api/v1/projects/${projectId}/brief`, { headers: H })
  return JSON.stringify((await r.json()).answers)
}

test("связь пропала: ответ не теряется, уходит сам, когда она вернулась", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)
  await page.goto(`/app/p/${projectId}/brief?b=last`)
  let offline = true
  await page.route(`**/projects/${projectId}/brief`, (r) =>
    offline && r.request().method() === "PATCH" ? r.abort() : r.fallback(),
  )
  await page.getByRole("textbox").last().fill("Нужен стол у окна")
  await expect(page.getByText("Нет связи. Ответы целы")).toBeVisible()
  await page.getByRole("button", { name: "Готово" }).click()
  await expect(page.getByText("Ответы целы на этом устройстве")).toBeVisible()
  await expect(page).toHaveURL(/\/brief/)
  offline = false
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible({ timeout: 10_000 })
  expect(await savedNotes(page, projectId)).toContain("Нужен стол у окна")
})

test("вкладку закрыли без связи: ответ возвращается при следующем входе", async ({ page }) => {
  // прощальный запрос с keepalive идёт мимо page.route и setOffline, поэтому рвём сам fetch
  await page.addInitScript(() => {
    const real = window.fetch
    window.fetch = (...args) =>
      sessionStorage.getItem("e2e-offline")
        ? Promise.reject(new TypeError("Failed to fetch"))
        : real(...args)
  })
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)
  const url = `/app/p/${projectId}/brief?b=last`
  await page.goto(url)
  await expect(page.getByRole("textbox").last()).toBeVisible()
  await page.evaluate(() => sessionStorage.setItem("e2e-offline", "1"))
  await page.getByRole("textbox").last().fill("Нужен стол у окна")
  await expect(page.getByText("Нет связи. Ответы целы")).toBeVisible()
  await page.goto("/robots.txt")
  expect(await savedNotes(page, projectId)).not.toContain("Нужен стол у окна")
  await page.evaluate(() => sessionStorage.removeItem("e2e-offline"))
  await page.goto(url)
  await expect(page.getByRole("textbox").last()).toHaveValue("Нужен стол у окна")
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible()
  expect(await savedNotes(page, projectId)).toContain("Нужен стол у окна")
  expect(
    await page.evaluate((id) => localStorage.getItem(`gaudi:brief:${id}`), projectId),
  ).toBeNull()
})

test("один непринятый ответ не держит остальные", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)
  // ответ, который сервер не примет, лежит в очереди с прошлого раза вместе с хорошим
  await page.goto(`/app/p/${projectId}`)
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/tz`))
  await page.evaluate(
    (id) =>
      localStorage.setItem(
        `gaudi:brief:${id}`,
        JSON.stringify({
          at: Date.now(),
          answers: { q_finish_state: "нет такого", q_gone: "x", q_horizon: null },
        }),
      ),
    projectId,
  )
  await page.goto(`/app/p/${projectId}/brief?b=last`)
  await expect(page.getByText("Не сохранилось")).toBeVisible()
  expect(await savedNotes(page, projectId)).not.toContain("q_horizon")
  await page.getByRole("button", { name: "Готово" }).click()
  await expect(page.getByText("Один ответ не подошёл")).toBeVisible()
  const question = page.locator('[data-question="q_finish_state"]')
  await question.getByRole("radio").first().click()
  await expect(page.getByText("Сохранено", { exact: true })).toBeVisible()
})
