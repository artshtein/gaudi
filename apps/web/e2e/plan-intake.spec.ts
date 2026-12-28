import { expect, test, type Page } from "@playwright/test"

import { shot, signUpWithProject } from "./helpers"

// SPEC 5.3: этапы распознавания, просьба переснять, предложенная страница PDF.
// Очереди и хранилища в e2e нет, поэтому ответ о плане подменяем поверх настоящего.
const SHEET =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='420' height='297'%3E%3Crect x='40' y='40' width='340' height='217' fill='white' stroke='black' stroke-width='8'/%3E%3C/svg%3E"

// опрос идёт каждые 2 секунды: конец теста застаёт запрос в пути
test.afterEach(({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }))

async function fakePlan(page: Page, projectId: string, state: () => object) {
  await page.route(`/api/v1/projects/${projectId}/plan`, async (route) => {
    const response = await route.fetch()
    await route.fulfill({
      json: { ...(await response.json()), source_id: projectId, underlay_url: SHEET, ...state() },
    })
  })
}

test("видно, какой этап распознавания идёт", async ({ page }, info) => {
  const { projectId } = await signUpWithProject(page)
  let stage: string | null = null
  await fakePlan(page, projectId, () => ({
    job_status: stage ? "running" : "queued",
    job_stage: stage,
  }))
  await page.goto(`/app/p/${projectId}/plan/processing`)
  const stages = page.getByRole("list", { name: "Этапы распознавания" })
  await expect(stages.getByRole("listitem")).toHaveCount(4)
  await expect(stages.locator("[aria-current]")).toHaveCount(0)
  stage = "openings"
  await expect(stages.locator("[aria-current=step]")).toHaveText("Двери и окна")
  await expect(stages.getByText("готово")).toHaveCount(2)
  await shot(page, "plan-stages", info.project.name)
})

test("плохой снимок: причина и загрузка другого файла", async ({ page }, info) => {
  const { projectId } = await signUpWithProject(page)
  await fakePlan(page, projectId, () => ({
    job_status: "needs_operator",
    job_message: "План сложный, его проверит инженер. Обычно до 2 часов в рабочее время.",
    retake: [{ code: "photo_tilted", text: "План снят под углом. Переснимите его ровно сверху." }],
  }))
  await page.goto(`/app/p/${projectId}/plan/processing`)
  await expect(page.getByText("План снят под углом")).toBeVisible()
  await expect(page.getByRole("button", { name: "Пока заполнить анкету" })).toBeVisible()
  await shot(page, "plan-retake", info.project.name)
  await page.getByRole("link", { name: "Загрузить другой файл" }).click()
  await expect(page).toHaveURL(/plan\/upload/)
  await expect(page.getByLabel("Файл плана")).toBeEnabled()
})

test("сложный план: клиент сам открывает черновик", async ({ page }, info) => {
  const { projectId } = await signUpWithProject(page)
  await fakePlan(page, projectId, () => ({
    job_status: "needs_operator",
    job_message: "План сложный, его проверит инженер.",
    draft_ready: true,
  }))
  await page.goto(`/app/p/${projectId}/plan/processing`)
  await expect(page.getByRole("heading", { name: "Черновик плана готов" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Пока заполнить анкету" })).toBeVisible()
  await shot(page, "plan-draft", info.project.name)
  // черновика на сервере нет: клиент видит, что делать дальше
  await page.getByRole("button", { name: "Открыть черновик" }).click()
  await expect(page.getByText("Черновика пока нет")).toBeVisible()
})

test("в многостраничном PDF сразу выбран лист с планом", async ({ page }, info) => {
  const { projectId } = await signUpWithProject(page)
  await fakePlan(page, projectId, () => ({
    pages: [0, 1, 2].map((index) => ({ index, url: SHEET })),
    chosen_page: null,
    suggested_page: 2,
  }))
  await page.goto(`/app/p/${projectId}/plan/upload`)
  await expect(page.getByText("Похоже, план на странице 3")).toBeVisible()
  await expect(page.getByRole("button", { name: "Страница 3" })).toHaveAttribute(
    "aria-pressed",
    "true",
  )
  await shot(page, "plan-page", info.project.name)
  await page.getByRole("button", { name: "Страница 1" }).click()
  await expect(page.getByAltText("Выбрана страница 1")).toBeVisible()
})
