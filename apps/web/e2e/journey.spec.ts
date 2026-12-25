import { expect, test } from "@playwright/test"

// Этап 0 (SPEC 11): регистрация → пустой проект. Дальше тест растёт вместе с путём клиента.
test("регистрация, проект, выход, вход сразу на текущий шаг", async ({ page }) => {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`

  await page.goto("/")
  await page.getByRole("link", { name: "Создать проект" }).first().click()
  await expect(page).toHaveURL(/\/auth\/register/)

  await page.getByLabel("Имя").fill("Тест")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Пароль").fill("secret123")
  await page.getByRole("button", { name: "Зарегистрироваться" }).click()
  await expect(page.getByText("Чтобы продолжить, дайте согласие")).toBeVisible()

  await page.getByRole("checkbox").click()
  await page.getByRole("button", { name: "Зарегистрироваться" }).click()
  await expect(page).toHaveURL("/app/welcome")
  await page.getByRole("button", { name: "Пропустить" }).click()
  await expect(page).toHaveURL(/\/app\/new/)
  await expect(page.getByRole("link", { name: "Назад" })).toHaveAttribute("href", "/")
  await expect(page.getByRole("link", { name: "Мои проекты", exact: true })).toHaveCount(0)

  await page.getByRole("button", { name: "Создать и перейти к плану" }).click()
  await expect(page.getByText("Выберите город")).toBeVisible()
  await page.getByRole("radio", { name: "Санкт-Петербург" }).click()
  await page.getByLabel("Название").fill("Двушка на Петроградке")
  await page.getByRole("button", { name: "Создать и перейти к плану" }).click()

  await expect(page).toHaveURL(/\/app\/p\/[0-9a-f-]+\/plan$/)
  await expect(page.getByRole("heading", { name: "Двушка на Петроградке" })).toBeVisible()
  await expect(page.locator('[aria-current="step"]')).toHaveText("1. План")
  await expect(page.getByText("Как добавим план квартиры?")).toBeVisible()
  const planUrl = page.url()

  await page.getByRole("link", { name: "Мои проекты", exact: true }).click()
  await expect(page.getByText("Шаг 1 из 5")).toBeVisible()
  await expect(page.getByText("Нужен план квартиры")).toBeVisible()
  await expect(page.getByRole("heading", { name: "Мои проекты" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Новый проект" })).toHaveAttribute("href", "/app/new")
  await expect(page.getByRole("link", { name: /Продолжить/ })).toHaveAttribute(
    "href",
    new URL(planUrl).pathname,
  )

  await page.getByRole("link", { name: "Новый проект" }).click()
  await expect(page.getByRole("link", { name: "Назад" })).toHaveAttribute("href", "/app")
  await page.getByRole("link", { name: "Назад" }).click()
  await expect(page).toHaveURL("/app")
  await page.getByRole("button", { name: "Выйти" }).click()
  await expect(page).toHaveURL("/")

  await page.goto("/app")
  await expect(page).toHaveURL(/\/auth\/login\?next=/)

  await page.goto("/auth/login")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Пароль").fill("wrong-pass1")
  await page.getByRole("button", { name: "Войти" }).click()
  await expect(page.getByText("Неверный email или пароль")).toBeVisible()

  await page.getByLabel("Пароль").fill("secret123")
  await page.getByRole("button", { name: "Войти" }).click()
  await expect(page).toHaveURL(planUrl)
})

test("повторная регистрация на тот же email даёт понятную ошибку", async ({ page, request }) => {
  const email = `dup-${Date.now()}@example.com`
  const consent = await (await request.get("/api/v1/consents/current")).json()
  const r = await request.post("/api/v1/auth/register", {
    headers: { "x-gaudi-csrf": "1" },
    data: { name: "А", email, password: "secret123", consent_version: consent.version },
  })
  expect(r.status()).toBe(201)

  await page.goto("/auth/register")
  await page.getByLabel("Имя").fill("Б")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Пароль").fill("secret123")
  await page.getByRole("checkbox").click()
  await page.getByRole("button", { name: "Зарегистрироваться" }).click()
  await expect(page.getByText("Этот email уже зарегистрирован")).toBeVisible()
})

test("без проектов сразу открывается создание, возврат ведёт на главную", async ({ page }) => {
  const email = `new-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`
  const consent = await (await page.request.get("/api/v1/consents/current")).json()
  const register = await page.request.post("/api/v1/auth/register", {
    headers: { "x-gaudi-csrf": "1" },
    data: { name: "Тест", email, password: "secret123", consent_version: consent.version },
  })
  expect(register.status()).toBe(201)
  await page.goto("/app")
  await expect(page).toHaveURL("/app/new")
  await expect(page.getByRole("link", { name: "Gaudi, на главную" })).toHaveAttribute("href", "/")
  await page.getByRole("link", { name: "Назад" }).click()
  await expect(page).toHaveURL("/")
  await page.goto("/app/new")
  await page.getByRole("button", { name: "Выйти" }).click()
  await expect(page).toHaveURL("/")
  await page.goto("/auth/login?next=/app")
  await page.getByLabel("Email").fill(email)
  await page.getByLabel("Пароль").fill("secret123")
  await page.getByRole("button", { name: "Войти" }).click()
  await expect(page).toHaveURL("/app/new")
  await expect(page.getByRole("heading", { name: "Новый проект" })).toBeVisible()
  expect(await (await page.request.get("/api/v1/projects")).json()).toEqual([])
})
