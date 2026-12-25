import { expect, test, type Page } from "@playwright/test"

import { confirmTemplatePlan, signUpWithProject } from "./helpers"

async function openMethods(page: Page) {
  const { projectId } = await signUpWithProject(page)
  const plan = `/app/p/${projectId}/plan`
  await page.goto(plan)
  const header = page.getByRole("banner")
  const steps = page.getByRole("list", { name: "Этапы проекта" })
  // По одним и тем же локаторам после перехода могли бы найтись уже новые элементы.
  const originalHeader = await header.evaluateHandle((node) => node)
  const originalSteps = await steps.evaluateHandle((node) => node)
  const checkFrame = async () => {
    expect(await header.evaluate((node, first) => node === first, originalHeader)).toBe(true)
    expect(await steps.evaluate((node, first) => node === first, originalSteps)).toBe(true)
    await expect(steps.locator('[aria-current="step"]')).toContainText("План")
  }
  return { plan, checkFrame }
}

test("при смене способа добавления плана сохраняются шапка и шкала этапов", async ({ page }) => {
  const { plan, checkFrame } = await openMethods(page)
  const methods = [
    { name: /Загрузить план/, route: "upload", content: page.getByText("Выбрать файл") },
    { name: /Найти мой ЖК/, route: "templates", content: page.getByLabel("Поиск") },
    {
      name: /У меня нет плана/,
      route: "no-plan",
      content: page.getByRole("heading", { name: "Как обмерить квартиру самому" }),
    },
  ]
  for (const { name, route, content } of methods) {
    await page.getByRole("link", { name }).click()
    await expect(page).toHaveURL(`${plan}/${route}`)
    await expect(content).toBeVisible()
    await checkFrame()
    await page.getByRole("link", { name: "Другой способ" }).click()
    await expect(page).toHaveURL(plan)
    await expect(page.getByRole("link", { name })).toBeVisible()
    await checkFrame()
  }
})

test("при ограничении движения доступны переход и возврат кнопкой браузера", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" })
  const { plan, checkFrame } = await openMethods(page)
  const upload = page.getByRole("link", { name: /Загрузить план/ })
  await upload.click()
  await expect(page).toHaveURL(`${plan}/upload`)
  await expect(page.getByText("Выбрать файл")).toBeVisible()
  const animations = await page
    .getByRole("main")
    .evaluate(
      (node) =>
        node
          .getAnimations({ subtree: true })
          .filter((animation) => animation.playState === "running").length,
    )
  expect(animations).toBe(0)
  await checkFrame()
  await page.goBack()
  await expect(page).toHaveURL(plan)
  await expect(upload).toBeVisible()
  await checkFrame()
})

test("«Назад» из подтверждённого плана сохраняет подтверждение", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  const plan = `/app/p/${projectId}/plan`
  await page.goto(`${plan}/review`)
  await expect(page.getByText("План подтверждён.")).toBeVisible()
  const back = page.getByRole("button", { name: "Назад", exact: true })
  await expect(back).toBeInViewport()
  await back.click()
  await expect(page).toHaveURL(plan)
  await expect(page.getByRole("heading", { name: "Как добавим план квартиры?" })).toBeVisible()
  const saved = await page.request.get(`/api/v1/projects/${projectId}/apartment`)
  expect((await saved.json()).status).toBe("confirmed")
})

test("«Назад» из черновика ждёт сохранения и оставляет правки при ошибке", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  const api = `/api/v1/projects/${projectId}`
  const plan = `/app/p/${projectId}/plan`
  await page.request.post(`${api}/plan/manual`, {
    headers: { "x-gaudi-csrf": "1" },
    data: { use_underlay: false },
  })
  await page.goto(`${plan}/review`)
  const back = page.getByRole("button", { name: "Назад", exact: true })
  await expect(back).toBeInViewport()
  const height = page.getByLabel(/Высота потолка/)
  await page.route(`${api}/apartment`, (route) =>
    route.request().method() === "PUT" ? route.fulfill({ status: 500 }) : route.continue(),
  )
  await height.fill("2935")
  await back.click()
  await expect(page.getByText(/Не получилось сохранить план/)).toBeVisible()
  await expect(page).toHaveURL(`${plan}/review`)
  await expect(height).toHaveValue("2935")
  await page.unroute(`${api}/apartment`)
  await back.click()
  await expect(page).toHaveURL(plan)
  const saved = await page.request.get(`${api}/apartment`)
  expect((await saved.json()).model.meta.ceiling_height).toBe(2935)
})

test("распознавание плана: из очереди к ручной обводке", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  const api = `/api/v1/projects/${projectId}/plan`
  const plan = `/app/p/${projectId}/plan`
  const initial = await (await page.request.get(api)).json()
  let status = "queued"
  await page.route(api, (route) =>
    route.fulfill({
      json: {
        ...initial,
        job_status: status,
        underlay_url:
          "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='10'/%3E",
      },
    }),
  )
  await page.goto(`${plan}/processing`)
  await expect(page.getByRole("heading", { name: "Распознаём план" })).toBeVisible()
  const manual = page.getByRole("button", { name: /нарисовать план/i })
  await expect(manual).toHaveCount(0)
  // Следующий опрос сервера должен открыть ручную обводку без перезагрузки.
  status = "needs_operator"
  await expect(manual).toBeVisible()
  await page.unroute(api)
  const [request] = await Promise.all([
    page.waitForRequest((req) => req.url().endsWith(`${api}/manual`) && req.method() === "POST"),
    manual.click(),
  ])
  expect(request.postDataJSON()).toEqual({ use_underlay: true })
  await expect(page).toHaveURL(`${plan}/review`)
})
