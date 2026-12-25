import { expect, test } from "@playwright/test"

import layouts from "./fixtures/layouts.json"
import { operatorPage, shot } from "./helpers"

// Варианты расстановки в проверке проекта (D-092): данные из генератора, сервер подменён
const ID = "00000000-0000-0000-0000-000000000002"
const API = `**/api/v1/admin/orders/${ID}`
const view = (over = {}) => ({
  order_id: ID,
  order_status: "review",
  delivered_at: null,
  job: null,
  versions: 1,
  design: {
    id: ID,
    version: 1,
    status: "review",
    author: "generator",
    report: {},
    pdf_url: null,
    previews: [],
    preview_titles: [],
    hard: [],
    soft: [],
    designer_todo: [],
    layouts,
    note: "",
    created_at: "2026-12-25T10:00:00Z",
    ...over,
  },
})

test("дизайнер выбирает расстановку комнаты и пересобирает проект", async ({
  browser,
}, testInfo) => {
  const op = await operatorPage(browser)
  const page = op.page
  const [first, second] = layouts
  const kept = { ...second, picked: true }
  await page.route(`${API}/design`, (r) =>
    r.fulfill({ json: view({ layouts: [first, kept, ...layouts.slice(2)] }) }),
  )
  let sent: unknown
  await page.route(`${API}/regenerate`, (r) => {
    sent = r.request().postDataJSON()
    return r.fulfill({ json: { ...view(), order_status: "generating" } })
  })
  await page.goto(`/admin/orders/${ID}`)

  const room = page.getByRole("group", { name: first.name, exact: true })
  const apply = page.getByRole("button", { name: "Пересобрать с выбранной расстановкой" })
  await expect(room.getByRole("radio")).toHaveCount(first.options.length)
  await expect(room.getByRole("radio", { name: /в проекте/ })).toBeChecked()
  await expect(apply).toBeDisabled()

  const other = first.options.findIndex((o) => o.id !== first.chosen)
  await room.getByRole("radio").nth(other).focus()
  await page.keyboard.press("Space")
  await expect(apply).toBeEnabled()
  await shot(page, "admin-layouts", testInfo.project.name)
  await page.setViewportSize({ width: 375, height: 812 })
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )
  expect(extra, "панель шире экрана телефона").toBeLessThanOrEqual(0)
  await apply.click()
  await expect(page.getByText("Генерация идёт")).toBeVisible()
  // новая комната выбрана, закреплённая раньше не сброшена
  expect(sent).toEqual({
    layout_picks: { [first.room_id]: first.options[other].id, [second.room_id]: second.chosen },
  })
  await op.close()
})

test("у выданного проекта расстановку не поменять", async ({ browser }) => {
  const op = await operatorPage(browser)
  await op.page.route(`${API}/design`, (r) =>
    r.fulfill({ json: { ...view({ status: "approved" }), order_status: "delivered" } }),
  )
  await op.page.goto(`/admin/orders/${ID}`)
  await expect(op.page.getByRole("radio").first()).toBeDisabled()
  await expect(op.page.getByRole("button", { name: /Пересобрать/ })).toHaveCount(0)
  await op.close()
})
