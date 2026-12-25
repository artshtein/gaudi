import { type Browser, expect, type Page } from "@playwright/test"

/** Регистрирует пользователя через API (куки попадают в контекст страницы) и создаёт проект. */
export async function signUpWithProject(page: Page, city: "spb" | "moscow" = "spb") {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`
  const h = { "x-gaudi-csrf": "1" }
  const consent = await (await page.request.get("/api/v1/consents/current")).json()
  const r = await page.request.post("/api/v1/auth/register", {
    headers: h,
    data: { name: "Тест", email, password: "secret123", consent_version: consent.version },
  })
  expect(r.status()).toBe(201)
  const p = await page.request.post("/api/v1/projects", { headers: h, data: { city } })
  expect(p.status()).toBe(201)
  const project = await p.json()
  return { email, projectId: project.id as string }
}

/** План из демо-шаблона, подтверждённый через API: для тестов следующих шагов. */
export async function confirmTemplatePlan(page: Page, projectId: string, name = "Двухкомнатная") {
  const h = { "x-gaudi-csrf": "1" }
  const list = await (
    await page.request.get(`/api/v1/templates?q=${encodeURIComponent(name)}`)
  ).json()
  await page.request.post(`/api/v1/projects/${projectId}/plan/from-template`, {
    headers: h,
    data: { template_id: list[0].id },
  })
  const a = await (await page.request.get(`/api/v1/projects/${projectId}/apartment`)).json()
  const r = await page.request.post(`/api/v1/projects/${projectId}/apartment/confirm`, {
    headers: h,
    data: { base_version: a.version },
  })
  expect(r.status()).toBe(200)
}

/** Семья из приёмки SPEC 5.6: 2 взрослых + 3 детей (4, 9, 15), анкета заполнена через API. */
export const BIG_FAMILY = {
  q_finish_state: "white_box",
  q_people: [
    { role: "adult", age: 40 },
    { role: "adult", age: 38 },
    { role: "child", age: 4, gender: "m" },
    { role: "child", age: 9, gender: "f" },
    { role: "child", age: 15, gender: "m" },
  ],
  q_kids_rooms: "separate",
  q_kitchen_type: "separate",
  q_style_like: ["scandi"],
  q_tier: "mid",
  q_budget_furniture: "1_2m",
  q_budget_finish: "unknown",
}

export async function completeBrief(
  page: Page,
  projectId: string,
  answers: Record<string, unknown> = BIG_FAMILY,
) {
  const h = { "x-gaudi-csrf": "1" }
  await page.request.patch(`/api/v1/projects/${projectId}/brief`, { headers: h, data: { answers } })
  const r = await page.request.post(`/api/v1/projects/${projectId}/brief/complete`, { headers: h })
  expect(r.status()).toBe(200)
}

export const OPERATOR = { email: "operator@example.com", password: "secret123" }

/** Инженер в отдельном контексте браузера. Роль даёт DEV_STAFF_EMAILS (только dev и e2e). */
export async function operatorPage(browser: Browser) {
  const ctx = await browser.newContext({
    baseURL: `http://localhost:${process.env.E2E_WEB_PORT ?? "3000"}`,
  })
  const page = await ctx.newPage()
  const h = { "x-gaudi-csrf": "1" }
  const consent = await (await page.request.get("/api/v1/consents/current")).json()
  const r = await page.request.post("/api/v1/auth/register", {
    headers: h,
    data: { name: "Инженер", ...OPERATOR, consent_version: consent.version },
  })
  if (r.status() === 409) {
    const l = await page.request.post("/api/v1/auth/login", { headers: h, data: OPERATOR })
    expect(l.status()).toBe(200)
  } else expect(r.status()).toBe(201)
  const me = await (await page.request.get("/api/v1/auth/me")).json()
  expect(me.role).toBe("operator")
  return { page, close: () => ctx.close() }
}

/** До выбора концепции через API: план из шаблона, анкета, решения «решит дизайнер», первая концепция. */
export async function toConceptSelected(page: Page, projectId: string) {
  const h = { "x-gaudi-csrf": "1" }
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId)
  const t = await (await page.request.get(`/api/v1/projects/${projectId}/tz`)).json()
  for (const c of t.conflicts)
    await page.request.post(`/api/v1/projects/${projectId}/tz/resolve`, {
      headers: h,
      data: { conflict_id: c.id, option_id: c.options[c.options.length - 1].id },
    })
  expect(
    (await page.request.post(`/api/v1/projects/${projectId}/tz/confirm`, { headers: h })).status(),
  ).toBe(200)
  const cs = await (await page.request.get(`/api/v1/projects/${projectId}/concepts`)).json()
  await page.request.post(`/api/v1/projects/${projectId}/concepts/select`, {
    headers: h,
    data: { slug: cs.offered[0].slug },
  })
}

/** Скриншот экрана для PR: 1440 px на desktop, 375 px на mobile (test-results/screens). */
export async function shot(page: Page, name: string, project: string) {
  const size = project === "mobile" ? { width: 375, height: 812 } : { width: 1440, height: 900 }
  const was = page.viewportSize()
  await page.setViewportSize(size)
  await page.screenshot({ path: `test-results/screens/${name}-${size.width}.png`, fullPage: true })
  if (was) await page.setViewportSize(was)
}
