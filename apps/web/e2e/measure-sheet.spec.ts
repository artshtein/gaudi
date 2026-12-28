import { readFile } from "node:fs/promises"

import { expect, test, type Page } from "@playwright/test"

import { confirmTemplatePlan, shot, signUpWithProject } from "./helpers"

const SHEET = /\/apartment\/measure\.pdf$/

async function templatePlan(page: Page) {
  const { projectId } = await signUpWithProject(page)
  const h = { "x-gaudi-csrf": "1" }
  const list = await (
    await page.request.get(`/api/v1/templates?q=${encodeURIComponent("Двухкомнатная")}`)
  ).json()
  await page.request.post(`/api/v1/projects/${projectId}/plan/from-template`, {
    headers: h,
    data: { template_id: list[0].id },
  })
  await page.goto(`/app/p/${projectId}/plan/review`)
  return projectId
}

async function renameRoom(page: Page) {
  await page.locator('[data-kind="room"][data-id="r1"]').click({ force: true })
  await page.getByLabel("Название на плане").fill("Мастерская")
  await page.getByLabel("Название на плане").blur()
}

const files = (page: Page) => page.getByRole("group", { name: "Скачать обмерный план" })

test("обмерный план скачивается в PDF, PNG и SVG с русским именем", async ({ page }, info) => {
  await templatePlan(page)
  await expect(files(page)).toBeVisible()
  await shot(page, "review-download", info.project.name)
  for (const [button, name, magic] of [
    ["PDF, лист А3", "Обмерный план.pdf", "%PDF"],
    ["Картинка PNG", "Обмерный план.png", "PNG"],
    ["Чертёж SVG", "Обмерный план.svg", "<"],
  ]) {
    const wait = page.waitForEvent("download")
    await files(page).getByRole("button", { name: button }).click()
    const file = await wait
    expect(file.suggestedFilename().normalize("NFC")).toBe(name) // Safari отдаёт «й» двумя знаками
    expect((await readFile(await file.path())).subarray(0, 4).toString("latin1")).toContain(magic)
  }
  await expect(files(page).getByRole("alert")).toHaveCount(0)
})

test("несохранённая правка сохраняется до запроса файла", async ({ page }) => {
  const id = await templatePlan(page)
  await expect(files(page)).toBeVisible()
  const calls: string[] = []
  page.on("request", (r) => {
    if (r.method() === "PUT" && r.url().endsWith("/apartment")) calls.push("save")
    if (SHEET.test(r.url())) calls.push("sheet")
  })
  await renameRoom(page)
  const wait = page.waitForEvent("download")
  await files(page).getByRole("button", { name: "PDF" }).click()
  await wait
  expect(calls).toEqual(["save", "sheet"])
  const a = await (await page.request.get(`/api/v1/projects/${id}/apartment`)).json()
  expect(JSON.stringify(a.model.rooms)).toContain("Мастерская")
})

test("загрузка и ошибка видны рядом с кнопками, после ошибки можно повторить", async ({
  page,
}, info) => {
  await templatePlan(page)
  let release = () => {}
  const gate = new Promise<void>((done) => (release = done))
  await page.route(SHEET, async (route) => {
    await gate
    await route.fulfill({ status: 500, body: "" })
  })
  await files(page).getByRole("button", { name: "PDF" }).click()
  await expect(files(page).getByRole("button", { name: "Готовим PDF…" })).toBeDisabled()
  await shot(page, "review-download-loading", info.project.name)
  release()
  await expect(files(page).getByRole("alert")).toContainText("Попробуйте ещё раз")
  await files(page).scrollIntoViewIfNeeded()
  await shot(page, "review-download-error", info.project.name)

  await page.unroute(SHEET)
  const wait = page.waitForEvent("download")
  await files(page).getByRole("button", { name: "PDF" }).click()
  await wait
  await expect(files(page).getByRole("alert")).toHaveCount(0)
})

test("план не сохранился: файл не запрашиваем", async ({ page }) => {
  await templatePlan(page)
  await expect(files(page)).toBeVisible()
  let asked = false
  page.on("request", (r) => (asked ||= SHEET.test(r.url())))
  await page.route(/\/apartment$/, (route) =>
    route.request().method() === "PUT"
      ? route.fulfill({ status: 500, body: "" })
      : route.fallback(),
  )
  await renameRoom(page)
  await files(page).getByRole("button", { name: "PDF" }).click()
  await expect(files(page).getByRole("alert")).toHaveText(
    "Не получилось сохранить план. Попробуйте ещё раз",
  )
  expect(asked).toBe(false)
})

test("подтверждённый план тоже скачивается и остаётся подтверждённым", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/plan/review`)
  const wait = page.waitForEvent("download")
  await files(page).getByRole("button", { name: "PDF" }).click()
  await wait
  const a = await (await page.request.get(`/api/v1/projects/${projectId}/apartment`)).json()
  expect(a.status).toBe("confirmed")
})
