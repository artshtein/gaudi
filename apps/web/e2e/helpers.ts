import { expect, type Page } from "@playwright/test"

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
