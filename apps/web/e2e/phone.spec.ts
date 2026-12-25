import { execFileSync } from "node:child_process"
import path from "node:path"

import { expect, test, type Page } from "@playwright/test"

import {
  BIG_FAMILY,
  completeBrief,
  confirmTemplatePlan,
  signUpWithProject,
  toConceptSelected,
} from "./helpers"

// Путь клиента с айфона: ширина 375, касания
test.use({ viewport: { width: 375, height: 812 }, hasTouch: true })

/** Снимок HEIC, как у айфона: лежит на боку, в EXIF поворот и камера. Кодирует pillow-heif. */
function heic(): Buffer {
  const code = [
    "import sys, pillow_heif",
    "from PIL import Image",
    "e = Image.Exif(); e[0x0112] = 6; e[0x010F] = 'SecretCamera'",
    "img = Image.new('RGB', (640, 400), 'white')",
    "pillow_heif.from_pillow(img).save(sys.stdout.buffer, exif=e.tobytes())",
  ].join("\n")
  return execFileSync("uv", ["run", "python", "-c", code], {
    cwd: path.resolve(__dirname, "../../api"),
  })
}

test("HEIC с пустым типом: план и референс", async ({ page }) => {
  test.setTimeout(90_000)
  const photo = { name: "IMG_0001.HEIC", mimeType: "", buffer: heic() }
  const { projectId } = await signUpWithProject(page)
  await page.goto(`/app/p/${projectId}/plan/upload`)
  await page.getByLabel("Файл плана").setInputFiles(photo)
  await expect(page).toHaveURL(/plan\/processing/, { timeout: 30_000 })
  const plan = await (await page.request.get(`/api/v1/projects/${projectId}/plan`)).json()
  const size = await page.evaluate(async (src) => {
    const img = new Image()
    img.src = src
    await img.decode()
    return [img.naturalWidth, img.naturalHeight]
  }, plan.underlay_url)
  expect(size).toEqual([400, 640]) // повёрнут

  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/brief?b=b14_style`)
  const q = page.locator('[data-question="q_references"]')
  await q.locator('input[type="file"]').setInputFiles(photo)
  await expect(q.getByRole("status")).toHaveText("1 из 10", { timeout: 30_000 })
  await expect
    .poll(() => q.getByRole("img").evaluate((i: HTMLImageElement) => i.naturalWidth))
    .toBe(400)
})

test("регистрация: понятно, какое поле исправить", async ({ page }) => {
  await page.goto("/auth/register")
  const submit = page.getByRole("button", { name: "Зарегистрироваться" })
  const alert = page.locator("form").getByRole("alert")
  await submit.click()
  await expect(alert).toHaveText("Введите имя")
  await expect(page.getByLabel("Имя")).toBeFocused()
  await page.getByLabel("Имя").fill("Анна")
  await expect(alert).toHaveCount(0)
  await page.getByLabel("Email").fill("anna@")
  await submit.click()
  await expect(alert).toContainText("Проверьте email")
  await expect(page.getByLabel("Email")).toBeFocused()
  await expect(page.getByLabel("Email")).toHaveAttribute("aria-invalid", "true")
  // показанный пароль айфон не должен начинать с большой буквы
  await page.getByRole("button", { name: "Показать символы" }).click()
  await expect(page.getByLabel("Пароль")).toHaveAttribute("autocapitalize", "none")
})

test("анкета: ребёнок без возраста не ломает сохранение", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/brief?b=b2_household`)
  await page.getByRole("button", { name: "Взрослого" }).click()
  await page.getByRole("button", { name: "Ребёнка" }).click()
  await page.getByRole("radio", { name: "Редко" }).click()
  const saved = async () =>
    (await (await page.request.get(`/api/v1/projects/${projectId}/brief`)).json()).answers
  await expect.poll(async () => (await saved()).q_guests).toBe("rare")

  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(page.getByText("Укажите возраст ребёнка")).toBeVisible()
  await page.getByLabel("Возраст").nth(1).fill("7")
  await expect(page.getByText("Укажите возраст ребёнка")).toHaveCount(0)
  await page.getByRole("button", { name: "Дальше" }).click()
  await expect(page.getByRole("heading", { name: "Образ жизни" })).toBeVisible()
  await page.goto(`/app/p/${projectId}/brief?b=b2_household`)
  await expect(page.getByLabel("Возраст").nth(1)).toHaveValue("7")
})

test("нет связи: ошибка с кнопкой вместо вечной загрузки", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await page.route("**/api/v1/auth/me", (route) => route.abort())
  await page.goto(`/app/p/${projectId}/plan`)
  await expect(page.getByText("Нет связи с сервером. Проверьте интернет")).toBeVisible()
  await page.unroute("**/api/v1/auth/me")
  await page.getByRole("button", { name: "Попробовать снова" }).click()
  await expect(page.getByRole("heading", { name: "Как добавим план квартиры?" })).toBeVisible()
})

test("уведомление не закрывает кнопки внизу", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/brief?b=b1_apartment`)
  await page.route("**/brief", (route) =>
    route.request().method() === "PATCH" ? route.abort() : route.continue(),
  )
  await page.getByRole("radio", { name: "Без отделки, бетон" }).click()
  await page.getByRole("button", { name: "Сохранить и выйти" }).click()
  const toast = page.locator("[data-sonner-toast]")
  await expect(toast).toBeVisible()
  await page.waitForTimeout(500) // уведомление въезжает
  const [a, b] = [await toast.boundingBox(), await page.locator("[data-step-nav]").boundingBox()]
  expect(a!.y + a!.height).toBeLessThan(b!.y)
})

test("правка плана сохраняется, когда вкладку свернули", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  const list = await (await page.request.get("/api/v1/templates")).json()
  await page.request.post(`/api/v1/projects/${projectId}/plan/from-template`, {
    headers: { "x-gaudi-csrf": "1" },
    data: { template_id: list[0].id },
  })
  await page.goto(`/app/p/${projectId}/plan/review`)
  await page.locator('[data-kind="room"][data-id="r1"]').click({ force: true })
  // автосохранение раз в 5 секунд выключаем: проверяем только сворачивание
  await page.evaluate(() => {
    for (let i = 1; i < 10_000; i++) clearInterval(i)
  })
  const input = page.getByLabel("Название")
  await input.fill("Комната у окна")
  await input.blur()
  const put = page.waitForRequest((r) => r.method() === "PUT" && r.url().endsWith("/apartment"))
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true })
    document.dispatchEvent(new Event("visibilitychange"))
  })
  expect((await put).postData()).toContain("Комната у окна")
})

/** Ширина, зум полей в iOS (шрифт меньше 16 px) и размер главных кнопок. */
async function fits(page: Page, url: string) {
  await page.goto(url)
  await expect(page.getByRole("heading").first()).toBeVisible()
  await expect(page.locator("[aria-busy=true]:visible")).toHaveCount(0)
  // экран въезжает сбоку: пока едет, он на пару пикселей шире окна
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((a) => a.playState !== "running" || a.effect?.getTiming().iterations === Infinity),
  )
  const problems = await page.evaluate(() => {
    const out: string[] = []
    if (document.documentElement.scrollWidth > innerWidth) out.push("горизонтальная прокрутка")
    const seen = (e: Element) =>
      !e.closest("[aria-hidden=true], .sr-only") && (e as HTMLElement).checkVisibility()
    const name = (e: Element) => e.getAttribute("aria-label") || e.textContent || e.id
    for (const e of document.querySelectorAll("input, textarea, select"))
      if (
        seen(e) &&
        !e.matches("[type=radio], [type=checkbox], [type=file]") &&
        parseFloat(getComputedStyle(e).fontSize) < 16
      )
        out.push(`айфон увеличит экран: ${name(e)}`)
    for (const e of document.querySelectorAll("a, button"))
      if (seen(e)) {
        const { width, height } = e.getBoundingClientRect()
        // 36 по ширине: стрелки галереи стоят рядом
        if (width && (height < 43.5 || width < 36)) out.push(`мелкая кнопка: ${name(e)}`)
      }
    return out
  })
  expect(problems, url).toEqual([])
}

test("въезд формы входа не даёт прокрутки вбок", async ({ page }) => {
  for (const url of ["/auth/register", "/auth/login"]) {
    await page.goto(url)
    await expect(page.getByRole("heading").first()).toBeVisible()
    const extra = await page.evaluate(() => {
      const enter = document
        .querySelector("form")!
        .closest("main")!
        .getAnimations({ subtree: true })
      // первый кадр въезда: форма сдвинута сильнее всего
      for (const a of enter) {
        a.pause()
        a.currentTime = 0
      }
      return { count: enter.length, px: document.documentElement.scrollWidth - innerWidth }
    })
    expect(extra.count, url).toBeGreaterThan(0)
    expect(extra.px, url).toBe(0)
  }
})

test("экраны помещаются в 375 px", async ({ page }) => {
  test.setTimeout(180_000)
  await fits(page, "/")
  await fits(page, "/auth/register")
  await fits(page, "/auth/login")
  const { projectId } = await signUpWithProject(page)
  const base = `/app/p/${projectId}`
  for (const url of [
    "/app/new",
    `${base}/plan`,
    `${base}/plan/upload`,
    `${base}/plan/templates`,
    `${base}/plan/no-plan`,
  ])
    await fits(page, url)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId, BIG_FAMILY)
  const cfg = await (await page.request.get("/api/v1/brief/config")).json()
  for (const b of cfg.blocks) await fits(page, `${base}/brief?b=${b.id}`)
  await fits(page, `${base}/tz`)
  await toConceptSelected(page, projectId)
  for (const x of ["plan/review", "concepts", "finish", "3d"]) await fits(page, `${base}/${x}`)
  await page.getByRole("link", { name: "К проекту" }).click()
  await expect(page).toHaveURL(new RegExp(`${base}/finish$`))
  await fits(page, "/app")
})
