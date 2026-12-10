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
