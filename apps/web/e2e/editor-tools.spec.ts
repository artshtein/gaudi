import { expect, test, type Page } from "@playwright/test"

import { shot, signUpWithProject } from "./helpers"

// SPEC 5.4: масштаб по одной стене, стена с клавиатуры, деление помещения на зоны
const H = { "x-gaudi-csrf": "1" }
type Pt = { x: number; y: number }
type Wall = { id: string; start: Pt; end: Pt; thickness: number }
type Saved = {
  version: number
  model: {
    walls: Wall[]
    rooms: { id: string; type: string; area_m2: number; polygon: Pt[] }[]
    openings: unknown[]
    meta: { underlay: { width_mm: number; offset: Pt } | null }
  }
}

const load = async (page: Page, id: string): Promise<Saved> =>
  (await page.request.get(`/api/v1/projects/${id}/apartment`)).json()

async function templatePlan(page: Page) {
  const { projectId } = await signUpWithProject(page)
  const q = encodeURIComponent("Двухкомнатная")
  const list = await (await page.request.get(`/api/v1/templates?q=${q}`)).json()
  await page.request.post(`/api/v1/projects/${projectId}/plan/from-template`, {
    headers: H,
    data: { template_id: list[0].id },
  })
  return projectId
}

/** Точка чертежа (мм) в координатах экрана. */
const at = (page: Page, p: Pt) =>
  page.getByRole("application").evaluate((svg, { x, y }) => {
    const q = new DOMPoint(x, y).matrixTransform((svg as SVGSVGElement).getScreenCTM()!)
    return { x: q.x, y: q.y }
  }, p)
const clickAt = async (page: Page, p: Pt) => {
  const q = await at(page, p)
  await page.mouse.move(q.x, q.y)
  await page.mouse.click(q.x, q.y)
}
const saved = (page: Page) => expect(page.getByText("Сохранено")).toBeVisible({ timeout: 15_000 })
const len = (w: Wall) => Math.round(Math.hypot(w.end.x - w.start.x, w.end.y - w.start.y))

test("масштаб: подсказка при угаданном масштабе, пересчёт, отмена одним шагом", async ({
  page,
}, info) => {
  const projectId = await templatePlan(page)
  const api = `/api/v1/projects/${projectId}`
  const a = await load(page, projectId)
  const before = a.model
  before.meta.underlay = {
    key: "e2e/plan.png",
    width_mm: 12000,
    offset: { x: -900, y: 400 },
  } as never
  const put = await page.request.put(`${api}/apartment`, {
    headers: H,
    data: { model: before, base_version: a.version },
  })
  expect(put.status()).toBe(200)
  // распознавание в e2e не запускается: подставляем его ответ
  await page.route(`${api}/plan`, async (route) => {
    const r = await route.fetch()
    const issue = { code: "scale_guess", element_id: null, text: "Масштаб задан примерно" }
    await route.fulfill({ json: { ...(await r.json()), issues: [issue] } })
  })
  await page.goto(`/app/p/${projectId}/plan/review`)
  const notice = page.getByTestId("scale-notice")
  await expect(notice).toContainText("Размеры на плане примерные")
  await shot(page, "editor-scale-notice", info.project.name)

  // по стене в стороне от угла, где сходятся соседние стены, и от проёмов
  const w1 = before.walls[0]
  const k0 = 600 / len(w1)
  await clickAt(page, {
    x: w1.start.x + (w1.end.x - w1.start.x) * k0,
    y: w1.start.y + (w1.end.y - w1.start.y) * k0,
  })
  await notice.getByRole("button", { name: "Ввести длину" }).click()
  const field = page.getByLabel("Настоящая длина этой стены, мм")
  await expect(field).toBeFocused()
  await field.fill("4,5")
  await field.press("Enter")
  await expect(page.getByText("Введите длину в миллиметрах")).toBeVisible()
  await shot(page, "editor-scale-form", info.project.name)

  // высота спальни внутри: 3750 по граням стен, а не 4000 по осям, как на листе обмерного плана
  const was = 3750
  await expect(field).toHaveValue(/4,5/)
  await expect(page.getByText("Меряем внутри помещения «Спальня»")).toBeVisible()
  await expect(
    page.getByTestId("dimensions").getByText("3200", { exact: true }).first(),
  ).toBeVisible()
  const real = was + 1111
  await field.fill(String(real))
  await field.press("Enter")
  await expect(page.getByText(/План пересчитали/)).toBeVisible()
  await expect(notice).toBeHidden()
  await expect(field).toHaveValue(String(real))

  const undo = page.getByRole("button", { name: "Отменить" })
  await undo.click()
  await expect(field).toHaveValue(String(was))
  await expect(notice).toBeVisible()
  await expect(undo).toBeDisabled()
  await page.getByRole("button", { name: "Повторить" }).click()
  await expect(notice).toBeHidden()
  await saved(page)

  const { model } = await load(page, projectId)
  // толщина нарисованных стен не меняется, поэтому ось растёт чуть иначе, чем внутренний размер
  const k = len(model.walls[0]) / len(before.walls[0])
  const o = before.walls[0].start
  expect(len(model.walls[0]) - real).toBe(len(before.walls[0]) - was)
  expect(Math.abs(model.meta.underlay!.width_mm - 12000 * k)).toBeLessThan(5)
  const { offset } = model.meta.underlay!
  expect(Math.abs(offset.x - (o.x + (-900 - o.x) * k))).toBeLessThan(2)
  expect(Math.abs(offset.y - (o.y + (400 - o.y) * k))).toBeLessThan(2)
  expect(model.openings).toHaveLength(before.openings.length)
  // после перезагрузки подсказка не возвращается, хотя сервер ещё помнит scale_guess
  await page.reload()
  await expect(page.getByRole("application")).toBeVisible()
  await expect(page.getByText(/Площадь помещений/)).toBeVisible()
  await expect(notice).toBeHidden()
})

test.describe("рисование на компьютере", () => {
  test.skip(({ isMobile }) => isMobile, "на телефоне рисование скрыто")

  test("стена с клавиатуры: длина и угол, Enter ставит, Esc отменяет", async ({ page }, info) => {
    const { projectId } = await signUpWithProject(page)
    await page.request.post(`/api/v1/projects/${projectId}/plan/manual`, {
      headers: H,
      data: { use_underlay: false },
    })
    await page.goto(`/app/p/${projectId}/plan/review`)
    const wall = page.getByRole("toolbar").getByRole("button", { name: "Стена", exact: true })
    await expect(wall).toBeVisible()
    // русская раскладка: на клавише W буква «ц»
    await page.evaluate(() =>
      document.body.dispatchEvent(
        new KeyboardEvent("keydown", { key: "ц", code: "KeyW", bubbles: true }),
      ),
    )
    await expect(wall).toHaveAttribute("aria-pressed", "true")
    await expect(page.getByText("Отметьте начало стены")).toBeVisible()
    await clickAt(page, { x: 2000, y: 2000 })

    // первая цифра сама попадает в поле «Длина», направление берётся по курсору
    const start = await at(page, { x: 3000, y: 2000 })
    await page.mouse.move(start.x, start.y)
    await page.keyboard.type("4015")
    const length = page.getByLabel("Длина, мм")
    const angle = page.getByLabel("Угол, °")
    await expect(length).toBeFocused()
    await expect(length).toHaveValue("4015")
    await expect(angle).toHaveAttribute("placeholder", "0")
    await expect(page.getByTestId("draw-preview")).toContainText("4015 мм")
    await shot(page, "editor-wall-entry", info.project.name)
    const edit = page.waitForRequest((r) => r.url().endsWith("/api/v1/events"))
    await page.keyboard.press("Enter")
    const walls = page.locator('[data-kind="wall"]')
    expect((await edit).postDataJSON()).toMatchObject({
      name: "plan_edit_action",
      props: { type: "wall_added" },
      project_id: projectId,
    })
    await expect(walls).toHaveCount(1)

    // буквы горячих клавиш в поле инструмент не переключают
    await length.pressSequentially("dofv")
    await expect(wall).toHaveAttribute("aria-pressed", "true")
    await expect(length).toHaveAttribute("aria-invalid", "true")
    await page.keyboard.press("Enter")
    await expect(walls).toHaveCount(1)

    for (const [l, a] of [
      ["3000", "270"],
      ["4015", "180"],
      ["3000", "90"],
    ]) {
      await length.fill(l)
      await angle.fill(a)
      await angle.press("Enter")
      await expect(length).toHaveValue("")
    }
    await expect(walls).toHaveCount(4)

    // Esc в поле отменяет начатую стену, инструмент остаётся; второй Esc возвращает «Выбор»
    await length.fill("1500")
    await length.press("Escape")
    await expect(length).toBeHidden()
    await expect(walls).toHaveCount(4)
    await expect(wall).toHaveAttribute("aria-pressed", "true")
    await page.keyboard.press("Escape")
    await expect(wall).toHaveAttribute("aria-pressed", "false")

    // контур замкнулся до миллиметра: сервер находит помещение
    await page.getByRole("button", { name: "Найти помещения" }).click()
    await expect(page.getByText("Помещений: 1. Укажите тип у новых")).toBeVisible()
    await saved(page)
    const { model } = await load(page, projectId)
    expect(model.walls.map(len)).toEqual([4015, 3000, 4015, 3000])
    expect(model.walls[3].end).toEqual(model.walls[0].start)
    expect(model.rooms[0].area_m2).toBeCloseTo(3.715 * 2.7, 2)

    await page.getByRole("button", { name: "Отменить" }).click()
    await page.getByRole("button", { name: "Отменить" }).click()
    await expect(walls).toHaveCount(3)
  })

  test("зоны: линия делит помещение, отмена, «Найти помещения» зоны не теряет", async ({
    page,
  }, info) => {
    const projectId = await templatePlan(page)
    const before = (await load(page, projectId)).model
    const r1 = before.rooms.find((r) => r.id === "r1")!
    await page.goto(`/app/p/${projectId}/plan/review`)
    const rooms = page.locator('[data-kind="room"]')
    const n = before.rooms.length
    await expect(rooms).toHaveCount(n)

    await page.locator('[data-kind="room"][data-id="r1"]').click({ force: true })
    await page.getByRole("button", { name: "Разделить на зоны" }).click()
    await expect(page.getByText("Отметьте первую точку границы")).toBeVisible()
    const xs = r1.polygon.map((p) => p.x)
    const ys = r1.polygon.map((p) => p.y)
    const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
    const [y0, y1] = [Math.min(...ys), Math.max(...ys)]
    const y = Math.round((y0 + y1) / 20) * 10
    const cut = async () => {
      await clickAt(page, { x: x0 + (x1 - x0) * 0.3, y })
      const q = await at(page, { x: x0 + (x1 - x0) * 0.7, y })
      await page.mouse.move(q.x, q.y)
      await expect(page.getByTestId("draw-preview")).toContainText("м²")
    }
    // линия мимо помещения ничего не делит
    await clickAt(page, { x: x0 - 1500, y: y0 - 700 })
    await clickAt(page, { x: x0 - 1500, y: y0 - 1100 })
    await expect(page.getByText("Линия не прошла через помещение")).toBeVisible()
    await expect(rooms).toHaveCount(n)

    await cut()
    await shot(page, "editor-zones-draw", info.project.name)
    await page.mouse.down()
    await page.mouse.up()
    await expect(rooms).toHaveCount(n + 1)
    await expect(page.getByRole("combobox", { name: "Тип" })).toHaveText("Помещение")
    const undo = page.getByRole("button", { name: "Отменить" })
    await undo.click()
    await expect(rooms).toHaveCount(n)
    await expect(undo).toBeDisabled()
    await page.getByRole("button", { name: "Повторить" }).click()
    await expect(rooms).toHaveCount(n + 1)

    await page.getByRole("button", { name: "Найти помещения" }).click()
    await expect(page.getByText(/Зоны без стен между ними оставили: 2/)).toBeVisible()
    await expect(rooms).toHaveCount(n + 1)
    await shot(page, "editor-zones-done", info.project.name)
    await saved(page)
    const { model } = await load(page, projectId)
    // площади считает сервер: зоны вместе дают исходное помещение
    const known = new Set(before.rooms.map((r) => r.id))
    const zones = model.rooms.filter((r) => r.id === "r1" || !known.has(r.id))
    expect(zones).toHaveLength(2)
    expect(Math.abs(zones[0].area_m2 + zones[1].area_m2 - r1.area_m2)).toBeLessThanOrEqual(0.02)
    // остальные помещения «Найти помещения» не меняет
    for (const r of before.rooms.filter((x) => x.id !== "r1"))
      expect(model.rooms.find((x) => x.id === r.id)?.area_m2).toBeCloseTo(r.area_m2, 2)
    const check = await page.request.post(`/api/v1/projects/${projectId}/apartment/validate`, {
      headers: H,
      data: { model },
    })
    const issues = (await check.json()).issues as { level: string }[]
    expect(issues.filter((i) => i.level === "error")).toEqual([])

    await page.getByRole("button", { name: "Объединить" }).click()
    await expect(rooms).toHaveCount(n)
  })
})

test("на телефоне рисование скрыто, размеры править можно", async ({ page, isMobile }) => {
  test.skip(!isMobile, "проверка для телефона")
  const projectId = await templatePlan(page)
  await page.goto(`/app/p/${projectId}/plan/review`)
  const bar = page.getByRole("toolbar")
  await expect(bar.getByRole("button", { name: "Выбор" })).toBeVisible()
  await expect(bar.getByRole("button", { name: "Стена", exact: true })).toBeHidden()
  await expect(bar.getByRole("button", { name: "Зоны" })).toBeHidden()
  await page.locator('[data-kind="room"][data-id="r1"]').click({ force: true })
  await expect(page.getByRole("combobox", { name: "Тип" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Разделить на зоны" })).toBeHidden()
})

/** Касания несколькими пальцами: события браузера, а не вызов кода редактора. */
async function toucher(page: Page) {
  const cdp = await page.context().newCDPSession(page)
  return (type: "Start" | "Move" | "End", points: Pt[]) =>
    cdp.send("Input.dispatchTouchEvent", {
      type: `touch${type}`,
      touchPoints: points.map((p, id) => ({ ...p, id })),
    })
}

test("щипок на телефоне: план крупнее, точка между пальцами на месте, план не изменён", async ({
  page,
  isMobile,
  browserName,
}) => {
  test.skip(!isMobile || browserName !== "chromium", "касания через протокол Chromium")
  const projectId = await templatePlan(page)
  const before = await load(page, projectId)
  await page.goto(`/app/p/${projectId}/plan/review`)
  const canvas = page.getByRole("application")
  await expect(canvas).toBeVisible()
  const box = (await canvas.boundingBox())!
  const c = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
  const read = () =>
    canvas.evaluate((svg, q) => {
      const m = (svg as SVGSVGElement).getScreenCTM()!
      const p = new DOMPoint(q.x, q.y).matrixTransform(m.inverse())
      return { scale: m.a, x: p.x, y: p.y }
    }, c)
  const was = await read()
  const apart = (d: number) => [
    { x: c.x - d, y: c.y },
    { x: c.x + d, y: c.y },
  ]
  const touch = await toucher(page)
  await touch("Start", [apart(30)[0]])
  await touch("Start", apart(30))
  for (const d of [40, 50, 60]) await touch("Move", apart(d))
  await touch("End", [])
  const now = await read()
  expect(now.scale / was.scale).toBeCloseTo(2, 1)
  expect(Math.hypot(now.x - was.x, now.y - was.y)).toBeLessThan(60)
  await expect(page.getByRole("button", { name: "Отменить" })).toBeDisabled()
  expect((await load(page, projectId)).version).toBe(before.version)
})

test("колесо над планом меняет масштаб и не прокручивает страницу", async ({ page, isMobile }) => {
  test.skip(isMobile, "колесо есть у мыши")
  const projectId = await templatePlan(page)
  await page.setViewportSize({ width: 1280, height: 560 })
  await page.goto(`/app/p/${projectId}/plan/review`)
  const canvas = page.getByRole("application")
  await expect(canvas).toBeVisible()
  const before = await canvas.getAttribute("viewBox")
  const prevented = canvas.evaluate(
    (svg) =>
      new Promise<boolean>((done) =>
        window.addEventListener("wheel", (e) => done(e.defaultPrevented && svg !== null), {
          once: true,
        }),
      ),
  )
  await canvas.hover()
  await page.mouse.wheel(0, 200)
  expect(await prevented).toBe(true)
  await expect(canvas).not.toHaveAttribute("viewBox", before!)
})

test("обход замечаний: место на плане, исправление одной кнопкой, подтверждение", async ({
  page,
}, info) => {
  const projectId = await templatePlan(page)
  const a = await load(page, projectId)
  const m = a.model as unknown as {
    walls: Wall[]
    rooms: { id: string; type: string; name: string }[]
    openings: { id: string; type: string; confidence: number | null }[]
  }
  // изъяны, которые оставляет распознавание: обрывок стены, сомнительная дверь, комната без типа
  const w = m.walls[0]
  const mid = {
    x: Math.round((w.start.x + w.end.x) / 2),
    y: Math.round((w.start.y + w.end.y) / 2),
  }
  m.walls.push({ ...w, id: "w900", start: mid, end: { x: mid.x + 60, y: mid.y + 60 } })
  const door = m.openings.find((o) => o.type === "door")!
  door.confidence = 0.3
  const room = m.rooms.find((r) => r.type === "bedroom")!
  Object.assign(room, { type: "other", name: "Помещение" })
  // распознавание пропустило комнату: она найдётся сама, когда стену исправят
  const total = m.rooms.length
  m.rooms = m.rooms.filter((r) => r.type !== "bathroom" && r.type !== "bathroom_combined")
  expect(m.rooms.length).toBeLessThan(total)
  const put = await page.request.put(`/api/v1/projects/${projectId}/apartment`, {
    headers: H,
    data: { model: m, base_version: a.version },
  })
  expect(put.status()).toBe(200)

  await page.goto(`/app/p/${projectId}/plan/review`)
  const bar = page.getByRole("group", { name: "Проверка плана" })
  await expect(bar).toContainText("Мест, которые нужно проверить")
  await bar.getByRole("button", { name: "Проверить по одному" }).click()
  await shot(page, "editor-review-bar", info.project.name)

  const next = bar.getByRole("button", { name: "Следующее место" })
  const goTo = async (text: string) => {
    for (let i = 0; i < 12 && !(await bar.innerText()).includes(text); i++) await next.click()
    await expect(bar).toContainText(text)
  }
  await goTo("Стена короче 10 см")
  await bar.getByRole("button", { name: "Убрать стену" }).click()
  await expect(bar).not.toContainText("Стена короче 10 см")
  await expect(page.getByText(`Помещений стало больше: ${total}`)).toBeVisible()
  await goTo("Что здесь на самом деле?")
  await bar.getByRole("button", { name: "Проём без двери" }).click()
  await expect(bar).not.toContainText("Что здесь на самом деле?")
  await goTo("Укажите тип помещения")
  await bar.getByRole("combobox", { name: "Тип помещения" }).click()
  await page.getByRole("option", { name: "Спальня", exact: true }).click()
  await saved(page)

  const after = (await load(page, projectId)).model as unknown as typeof m
  expect(after.walls.some((x) => x.id === "w900")).toBe(false)
  expect(after.openings.find((o) => o.id === door.id)!.type).toBe("arch")
  // без типа были две: пропущенная и найденная заново, одной тип указали
  expect(after.rooms.length).toBe(total)
  expect(after.rooms.filter((r) => r.type === "other").length).toBe(1)
})
