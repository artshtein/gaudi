import { expect, test } from "@playwright/test"

import { shot, signUpWithProject } from "./helpers"

test("несуществующий адрес: понятная страница и выход к проектам", async ({ page }, info) => {
  await signUpWithProject(page)
  const res = await page.goto("/takoi-stranicy-net")
  expect(res?.status()).toBe(404)
  await expect(page.getByRole("heading", { name: "Такой страницы нет" })).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
  await shot(page, "not-found", info.project.name)
  await page.getByRole("link", { name: "Мои проекты" }).click()
  await expect(page.getByRole("heading", { name: "Мои проекты" })).toBeVisible()
})

test("чужой или удалённый проект: ошибка вместо вечной загрузки", async ({ page }) => {
  await signUpWithProject(page)
  await page.goto("/app/p/00000000-0000-0000-0000-000000000000")
  await expect(page.getByRole("main").getByRole("alert")).toContainText("не найден")
  await expect(page.getByRole("button", { name: "Попробовать снова" })).toBeVisible()
  // тот же вид, что у остальных экранов: в шапке есть выход к своим проектам
  await expect(page.getByRole("link", { name: "Мои проекты", exact: true })).toBeVisible()
})

test("защитные заголовки есть у страниц и у API, служебные разделы закрыты от поиска", async ({
  request,
}) => {
  for (const path of ["/", "/api/v1/health"]) {
    const h = (await request.get(path)).headers()
    expect(h["x-content-type-options"]).toBe("nosniff")
    expect(h["x-frame-options"]).toBe("SAMEORIGIN")
    expect(h["content-security-policy"]).toContain("frame-ancestors 'self'")
    expect(h["x-powered-by"]).toBeUndefined()
  }
  const robots = await (await request.get("/robots.txt")).text()
  expect(robots).toContain("Disallow: /admin")
})
