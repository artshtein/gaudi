import path from "node:path"

import { expect, test, type Locator, type Page } from "@playwright/test"

import {
  BIG_FAMILY,
  completeBrief,
  confirmTemplatePlan,
  operatorPage,
  shot,
  signUpWithProject,
} from "./helpers"

const pic = (name: string) => path.resolve(__dirname, "../public/brief", name)
const ROOMS = ["styles/scandi.webp", "styles/japandi.webp", "styles/loft.webp"].map(pic)

/** Снимок видимой области: анкета и ТЗ прокручиваются внутри экрана, fullPage их обрезает. */
async function view(target: Locator, name: string, project: string) {
  const page = target.page()
  const size = project === "mobile" ? { width: 375, height: 812 } : { width: 1440, height: 900 }
  const was = page.viewportSize()
  await page.setViewportSize(size)
  await target.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "instant" }))
  await page.screenshot({ path: `test-results/screens/${name}-${size.width}.png` })
  if (was) await page.setViewportSize(was)
}

const saved = async (page: Page, projectId: string) =>
  (await (await page.request.get(`/api/v1/projects/${projectId}/brief`)).json()).answers
    .q_references

// SPEC 5.5, P1: свои картинки с пометками, удаление, предел 10, админка
test("референсы: загрузка, пометки, удаление, предел и админка", async ({
  page,
  browser,
}, testInfo) => {
  test.setTimeout(120_000)
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/brief?b=b14_style`)
  const q = page.locator('[data-question="q_references"]')
  const input = q.locator('input[type="file"]')
  const pictures = q.getByRole("img")
  const status = q.getByRole("status")
  await expect(status).toHaveText("0 из 10")
  await expect(q.getByRole("button", { name: "На усмотрение дизайнера" })).toHaveCount(0)
  await view(q, "refs-empty", testInfo.project.name)

  // не картинка: понятная ошибка
  await input.setInputFiles([
    { name: "заметки.txt", mimeType: "text/plain", buffer: Buffer.from("текст") },
  ])
  await expect(q.getByRole("alert")).toContainText("заметки.txt: Подойдёт JPG, PNG, WEBP или HEIC")
  await view(q, "refs-error", testInfo.project.name)
  await input.setInputFiles(ROOMS)
  await expect(status).toHaveText("3 из 10")
  await expect(q.getByRole("alert")).toHaveCount(0)
  await expect(pictures).toHaveCount(3)
  await expect
    .poll(() =>
      pictures.evaluateAll((all) => all.every((i) => (i as HTMLImageElement).naturalWidth)),
    )
    .toBe(true)

  // пометки с клавиатуры
  const first = q.getByRole("group", { name: "Что нравится на картинке 1" })
  await first.getByRole("checkbox", { name: "Цвет" }).focus()
  await page.keyboard.press("Space")
  await expect(first.getByRole("checkbox", { name: "Цвет" })).toBeChecked()
  await first.getByRole("checkbox", { name: "Свет" }).click()
  await q
    .getByRole("group", { name: "Что нравится на картинке 2" })
    .getByRole("checkbox", { name: "Мебель" })
    .click()
  await view(q, "refs-filled", testInfo.project.name)
  await expect
    .poll(async () => (await saved(page, projectId)).map((x: { tags: string[] }) => x.tags))
    .toEqual([["color", "light"], ["furniture"], []])

  await page.reload()
  await expect(pictures).toHaveCount(3)
  await expect(first.getByRole("checkbox", { name: "Цвет" })).toBeChecked()
  await q.getByRole("button", { name: "Удалить картинку 3" }).click()
  await expect(pictures).toHaveCount(2)
  await expect(input).toBeFocused()
  expect(await saved(page, projectId)).toHaveLength(2)

  // инженер видит картинки рядом с ответами
  const op = await operatorPage(browser)
  await op.page.goto(`/admin/projects/${projectId}`)
  const list = op.page.getByRole("list", { name: "Картинки клиента" })
  await expect(list.getByRole("img")).toHaveCount(2)
  await expect(list).toContainText("Цвет, Свет")
  await list.scrollIntoViewIfNeeded()
  await expect
    .poll(() =>
      list
        .getByRole("img")
        .evaluateAll((all) => all.every((i) => (i as HTMLImageElement).naturalWidth)),
    )
    .toBe(true)
  await shot(op.page, "refs-admin", testInfo.project.name)
  await op.close()

  // предел: лишние не загружаются, кнопка выключается
  await input.setInputFiles(Array.from({ length: 9 }, () => ROOMS[0]))
  await expect(status).toHaveText("10 из 10", { timeout: 30_000 })
  await expect(q.getByRole("alert")).toContainText("Можно добавить не больше 10")
  await expect(input).toBeDisabled()
  expect(await saved(page, projectId)).toHaveLength(10)
})

test("референсы: раздел сменили во время загрузки", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.request.patch(`/api/v1/projects/${projectId}/brief`, {
    headers: { "x-gaudi-csrf": "1" },
    data: { answers: { q_style_like: ["scandi"] } },
  })
  await page.goto(`/app/p/${projectId}/brief?b=b14_style`)
  let release!: () => void
  const wait = new Promise<void>((r) => (release = r))
  await page.route("**/photos/q_references/commit", async (route) => {
    await wait
    await route.continue()
  })
  const q = page.locator('[data-question="q_references"]')
  await q.locator('input[type="file"]').setInputFiles(ROOMS[0])
  await expect(q.getByRole("status")).toHaveText("Загружаем картинку…")
  await page.getByRole("button", { name: "Дальше", exact: true }).click()
  await expect(page.getByRole("heading", { name: "Прихожая" })).toBeVisible()
  release()
  await expect.poll(async () => (await saved(page, projectId))?.length).toBe(1)
  await page.getByRole("button", { name: "Назад", exact: true }).click()
  await expect(q.getByRole("img")).toHaveCount(1)
})

const TEXT = "Стол на 6 человек. Не хотим люстру в спальне"

// SPEC 5.6, P1. LLM в e2e выключена: сначала настоящий путь без неё, потом подменные ответы API
test("ТЗ: пожелания клиента пунктами и правка", async ({ page }, testInfo) => {
  test.setTimeout(90_000)
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await completeBrief(page, projectId, { ...BIG_FAMILY, q_missed: TEXT })
  const url = `/app/p/${projectId}/tz`
  const notes = page.locator('[data-section="notes"]')
  await page.goto(url)
  await expect(notes).toContainText(TEXT)
  await expect(notes.getByRole("button")).toHaveCount(0)
  await view(notes, "notes-source", testInfo.project.name)

  let state: { status: string; items: string[] } = { status: "pending", items: [] }
  let parses = 0
  let release!: () => void
  const thinking = new Promise<void>((r) => (release = r))
  const api = `**/api/v1/projects/${projectId}/tz`
  await page.route(api, async (route) => {
    const res = await route.fetch()
    await route.fulfill({
      response: res,
      json: { ...(await res.json()), notes: { ...state, text: TEXT } },
    })
  })
  const real = async () => ({
    ...(await (await page.request.get(`/api/v1/projects/${projectId}/tz`)).json()),
    notes: { ...state, text: TEXT },
  })
  await page.route(`${api}/notes/parse`, async (route) => {
    parses += 1
    await thinking
    state = { status: "parsed", items: ["Стол на 6 человек", "Без люстры в спальне"] }
    await route.fulfill({ json: await real() })
  })
  await page.route(`${api}/notes`, async (route) => {
    state = { status: "parsed", items: route.request().postDataJSON().items }
    await route.fulfill({ json: await real() })
  })

  await page.goto(url)
  // модель думает, а ТЗ уже открыто
  await expect(notes).toContainText(TEXT)
  await expect(notes.getByRole("status")).toContainText("Раскладываем ваш текст по пунктам")
  await expect(page.locator('[data-section="kitchen"]')).toBeVisible()
  await view(notes, "notes-loading", testInfo.project.name)
  release()
  await expect(notes.getByRole("listitem")).toHaveText([
    "Стол на 6 человек",
    "Без люстры в спальне",
  ])
  await expect(notes).toContainText(TEXT)
  await view(notes, "notes-parsed", testInfo.project.name)

  await notes.getByRole("button", { name: "Поправить пункты" }).click()
  await expect(page.getByRole("button", { name: "ТЗ верное" })).toBeDisabled()
  await expect(page.getByText("Сохраните или отмените правку пожеланий")).toBeVisible()
  await notes.getByRole("textbox", { name: "Пожелание 1" }).fill("Стол на 8 человек")
  await notes.getByRole("button", { name: "Удалить пожелание 2" }).click()
  await notes.getByRole("button", { name: "Добавить пункт" }).click()
  await expect(notes.getByRole("textbox", { name: "Пожелание 2" })).toBeFocused()
  await page.keyboard.type("Тихая спальня")
  await view(notes, "notes-edit", testInfo.project.name)
  await notes.getByRole("button", { name: "Сохранить пункты" }).click()
  await expect(notes.getByRole("listitem")).toHaveText(["Стол на 8 человек", "Тихая спальня"])
  await expect(notes.getByRole("button", { name: "Поправить пункты" })).toBeFocused()
  expect(parses).toBe(1)
})
