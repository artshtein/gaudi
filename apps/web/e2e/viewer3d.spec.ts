import { expect, test } from "@playwright/test"

import { confirmTemplatePlan, signUpWithProject } from "./helpers"

const SHOTS = process.env.SHOTS_DIR

test("3D: квартира с планом, пресеты камеры без ошибок", async ({ page }, info) => {
  const errors: string[] = []
  page.on("pageerror", (e) => errors.push(e.message))
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()))
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  await page.goto(`/app/p/${projectId}/3d`)
  await expect(page.getByRole("img", { name: "3D-вид квартиры" })).toBeVisible()
  await expect(page.locator("canvas")).toBeVisible()
  await expect(page.getByText("Мебель появится, когда проект будет готов")).toBeVisible()
  await page.waitForTimeout(800) // первый кадр и пролёт камеры
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/3d-top-${info.project.name}.png` })
  await page.getByRole("button", { name: "От входа" }).click()
  await expect(page.getByRole("button", { name: "От входа" })).toHaveAttribute(
    "aria-pressed",
    "true",
  )
  await page.waitForTimeout(600)
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/3d-entrance-${info.project.name}.png` })
  expect(errors).toEqual([])
})

test("3D: без плана пустое состояние со ссылкой на план", async ({ page }, info) => {
  const { projectId } = await signUpWithProject(page)
  await page.goto(`/app/p/${projectId}/3d`)
  await expect(page.getByText("Плана пока нет")).toBeVisible()
  await expect(page.getByRole("link", { name: "Добавить план" })).toHaveAttribute(
    "href",
    `/app/p/${projectId}/plan`,
  )
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/3d-empty-${info.project.name}.png` })
})

test("3D: ошибка сервера и загрузка", async ({ page }, info) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  let release: () => void = () => {}
  const gate = new Promise<void>((r) => (release = r))
  await page.route("**/scene", async (route) => {
    await gate
    await route.fulfill({ status: 500, body: "{}" })
  })
  await page.goto(`/app/p/${projectId}/3d`)
  await expect(page.locator('[aria-busy="true"]').first()).toBeVisible()
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/3d-loading-${info.project.name}.png` })
  release()
  await expect(page.getByText("3D-вид не открылся. Обновите страницу")).toBeVisible()
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/3d-error-${info.project.name}.png` })
})

test("3D: чужой проект не открывается", async ({ page, browser }) => {
  const { projectId } = await signUpWithProject(page)
  await confirmTemplatePlan(page, projectId)
  const other = await browser.newPage()
  await signUpWithProject(other)
  await other.goto(`/app/p/${projectId}/3d`)
  await expect(other.getByText("Не получилось загрузить")).toBeVisible()
  await expect(other.locator("canvas")).toHaveCount(0)
  await other.close()
})
