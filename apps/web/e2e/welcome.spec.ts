import { expect, test, type Page } from "@playwright/test"

import { shot } from "./helpers"

async function registerByForm(page: Page) {
  const email = `hi-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`
  await page.goto("/auth/register")
  await page.getByLabel("Имя").fill("Тест")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Пароль").fill("secret123")
  await page.getByRole("checkbox").click()
  await page.getByRole("button", { name: "Зарегистрироваться" }).click()
  await expect(page).toHaveURL("/app/welcome")
  return email
}

test("знакомство после регистрации: три шага и создание проекта, второй раз не показываем", async ({
  page,
}, info) => {
  const email = await registerByForm(page)
  const h = page.getByRole("heading", { level: 1 })
  await expect(h).toHaveText("Кто мы")
  await expect(page.getByText("1 из 3")).toBeVisible()
  // ролика ещё нет: пустого плеера на экране быть не должно
  await expect(page.locator("video")).toHaveCount(0)
  await expect
    .poll(() => page.locator("main img").evaluate((i: HTMLImageElement) => i.naturalWidth))
    .toBeGreaterThan(0)
  await page.waitForTimeout(600)
  await shot(page, "welcome-1", info.project.name)

  // дальше с клавиатуры: фокус переходит на заголовок шага
  await page.getByRole("button", { name: "Дальше" }).press("Enter")
  await expect(h).toHaveText("Что вы получите")
  await expect(h).toBeFocused()
  await page.waitForTimeout(600)
  await shot(page, "welcome-2", info.project.name)
  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(h).toHaveText("Что от вас нужно")
  await expect(page.getByRole("button", { name: "Пропустить" })).toHaveCount(0)
  await page.waitForTimeout(600)
  await shot(page, "welcome-3", info.project.name)
  await page.getByRole("button", { name: "Назад" }).click()
  await expect(h).toHaveText("Что вы получите")
  await page.getByRole("button", { name: "Дальше" }).click()

  await page.getByRole("button", { name: "Создать проект" }).click()
  await expect(page).toHaveURL("/app/new")
  await expect(h).toHaveText("Новый проект")

  await page.goto("/app/welcome")
  await expect(page).toHaveURL("/app/new")

  await page.getByRole("button", { name: "Выйти" }).click()
  await expect(page).toHaveURL("/")
  await page.goto("/auth/login")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Пароль").fill("secret123")
  await page.getByRole("button", { name: "Войти" }).click()
  await expect(page).toHaveURL("/app/new")
})

test("знакомство можно пропустить, экран помещается в ширину телефона", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await registerByForm(page)
  for (let i = 0; i < 2; i++) {
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)
    expect(wide).toBe(false)
    if (!i) await page.getByRole("button", { name: "Дальше" }).click()
  }
  await page.getByRole("button", { name: "Пропустить" }).click()
  await expect(page).toHaveURL("/app/new")
})
