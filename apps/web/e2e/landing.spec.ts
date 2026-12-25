import { expect, test, type Page } from "@playwright/test"

async function openNavigation(page: Page) {
  const menu = page.getByRole("button", { name: "Меню", exact: true })
  if (await menu.isVisible()) await menu.click()
}

test("листать от плана к интерьеру и обратно", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" })
  await page.goto("/")
  await expect(page.locator("canvas")).toBeVisible()
  const slides = page.getByRole("article")
  await expect(slides).toHaveCount(6)
  await expect(slides.first().getByRole("heading", { level: 1 })).toHaveAccessibleName(
    "Больше чем дизайн-проект",
  )
  await expect(
    slides.first().getByText("Меняем подход к сфере с помощью инноваций"),
  ).toBeInViewport()
  for (let i = 0; i < 6; i++) {
    if (i) await page.getByRole("button", { name: "Следующий этап" }).click()
    await expect(slides.nth(i)).toBeInViewport({ ratio: 0.99 })
    await expect(page.locator("main")).toHaveAttribute("data-stage", String(i))
  }
  await page.getByRole("button", { name: "Интерьер", exact: true }).click()
  await expect(page.getByRole("heading", { name: "Что вы получите" })).toBeHidden()
  await page.getByRole("button", { name: "К проекту" }).click()
  await expect(page.getByRole("heading", { name: "Что вы получите" })).toBeInViewport()
  await page.getByRole("button", { name: "Предыдущий этап" }).click()
  await expect(slides.nth(4)).toBeInViewport({ ratio: 0.99 })
})

test("переходы по меню, чертежи и ответы", async ({ page }) => {
  await page.goto("/")
  await openNavigation(page)
  await page.getByRole("link", { name: "Пример проекта" }).click()
  await expect(page.getByRole("heading", { name: "Что вы получите" })).toBeInViewport()
  await page.getByRole("button", { name: "Освещение" }).click()
  const drawer = page.getByRole("region", { name: "Пример проекта", exact: true })
  const dialog = page.getByRole("dialog")
  await expect(drawer).toBeInViewport()
  await expect(dialog).toHaveCount(0)
  await expect(drawer.getByRole("link", { name: /Открыть чертёж/ })).toHaveAttribute(
    "href",
    /svet.webp$/,
  )
  await drawer.getByRole("button", { name: "Увеличить" }).click()
  const plan = drawer.locator("[data-zoom=true]")
  await expect(plan).toBeVisible()
  expect(await plan.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true)
  await drawer.getByRole("button", { name: "Весь лист" }).click()
  await page.getByRole("button", { name: "Отделка стен" }).last().click()
  await expect(drawer.getByRole("link", { name: /Открыть чертёж/ })).toHaveAttribute(
    "href",
    /razvertki.webp$/,
  )
  await drawer.getByRole("button", { name: "Свернуть чертёж" }).click()
  await expect(drawer).toBeHidden()
  await expect(page.getByRole("heading", { name: "Что вы получите" })).toBeInViewport()
  await openNavigation(page)
  await page.getByRole("button", { name: "Вопросы" }).click()
  await dialog.getByText("Сколько стоит дизайн-проект?").click()
  await expect(dialog.getByText(/Проект квартиры стоит/)).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(dialog).toBeHidden()
  await openNavigation(page)
  await page.getByRole("link", { name: "Как это работает" }).click()
  await expect(page.locator("#process")).toBeInViewport()
  await page.getByRole("button", { name: "Нет плана квартиры?", exact: true }).click()
  await expect(dialog.getByText(/Там можно открыть инструкцию/)).toBeVisible()
})

test("при ограничении движения листаем статичные кадры", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" })
  await page.goto("/")
  await page.getByRole("button", { name: "Следующий этап" }).click()
  await expect(page.getByRole("heading", { name: /обмеры/ })).toBeInViewport()
  await expect(page.locator("canvas")).toBeHidden()
  await expect(page.locator("main > div img").first()).toHaveAttribute("src", "/landing/shell.webp")
  await page.getByRole("button", { name: "Предыдущий этап" }).click()
  await expect(page.getByRole("heading", { level: 1 })).toBeInViewport()
})

test("один шаг колеса перелистывает страницу", async ({ page, isMobile }) => {
  test.skip(isMobile, "Для устройств с мышью")
  await page.goto("/")
  await expect(page.locator("canvas")).toBeVisible()
  await page.mouse.wheel(0, 100)
  await expect(page.locator("#process")).toBeInViewport({ ratio: 0.99 })
})

test("форма регистрации сменяет текст слева и возвращает к исходному кадру", async ({ page }) => {
  await page.goto("/")
  await expect(page.locator("canvas")).toBeVisible()
  const form = page.getByRole("form", { name: "Регистрация" })
  const start = page.getByRole("link", { name: "Создать проект" })
  const hero = page.getByRole("heading", { level: 1 })
  const left = (await hero.boundingBox())!.x
  await start.first().click()
  await expect(page).toHaveURL(/\/auth\/register$/)
  await expect(form).toBeInViewport({ ratio: 0.99 })
  await expect.poll(async () => Math.abs((await form.boundingBox())!.x - left)).toBeLessThan(2)
  await expect(page.getByRole("dialog")).toHaveCount(0)
  await page.keyboard.press("Escape")
  await expect(page.locator("#registration-title")).toHaveCount(0)
  await expect(start.first()).toBeFocused()
  await page.emulateMedia({ reducedMotion: "reduce" })
  await page.locator("#project").evaluate((el) => el.scrollIntoView({ behavior: "instant" }))
  await expect(page.locator("main")).toHaveAttribute("data-stage", "5")
  await start.last().click()
  await expect(form).toBeInViewport()
  await page.goBack()
  await expect(form).toBeHidden()
  await expect(start.last()).toBeInViewport()
  await page.goto("/auth/register")
  await expect(form).toBeInViewport()
  await expect(page.locator("#top")).toHaveCount(0)
})

test("вход с главной и переход на регистрацию", async ({ page }) => {
  await page.goto("/")
  await expect(page.locator("canvas")).toBeVisible()
  await page.getByRole("link", { name: "Войти" }).click()
  await expect(page).toHaveURL(/\/auth\/login$/)
  const form = page.getByRole("form", { name: "Вход" })
  await expect(form).toBeInViewport({ ratio: 0.99 })
  const password = form.getByLabel("Пароль")
  await expect(password).toHaveAttribute("type", "password")
  await form.getByRole("button", { name: "Показать символы" }).click()
  await expect(password).toHaveAttribute("type", "text")
  await expect(form.getByText("Нет аккаунта?")).toBeVisible()
  await form.getByRole("link", { name: "Зарегистрироваться" }).click()
  await expect(page.getByRole("form", { name: "Регистрация" })).toBeInViewport()
})

test("на регистрации люстра качается и учитывает ограничение движения", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" })
  await page.goto("/auth/register")
  const layer = page.locator("canvas")
  await expect(layer).toBeVisible({ timeout: 5000 })
  const cable = () =>
    layer.evaluate((canvas: HTMLCanvasElement) =>
      canvas.getContext("2d")!.getImageData(1290, 40, 56, 1).data.join(),
    )
  const first = await cable()
  await expect.poll(cable).not.toEqual(first)
  await page.emulateMedia({ reducedMotion: "reduce" })
  await expect(layer).toBeHidden()
  await expect(page.locator('img[src="/landing/room.webp"]')).toBeVisible()
})
