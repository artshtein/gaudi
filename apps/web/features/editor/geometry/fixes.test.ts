import { describe, expect, it } from "vitest"

import { convertOpening, fixesFor, unsure } from "./fixes"
import { flat, opening, pt, RECT, wall } from "./test-model"
import type { Issue, Model } from "./types"

const issue = (code: string, element_id: string): Issue => ({
  level: "error",
  code,
  message: code,
  element_id,
})
const run = (m: Model, code: string, id: string, n = 0) => fixesFor(m, issue(code, id))[n].apply(m)

describe("convertOpening", () => {
  it("окно в балконную дверь: порог на полу, высота двери, сомнение снято", () => {
    const o = {
      ...opening("o1", "w1", 500, 1500),
      type: "window" as const,
      height: 1500,
      sill_height: 850,
      swing: "none" as const,
      confidence: 0.4,
    }
    expect(convertOpening(o, "balcony_door")).toMatchObject({
      type: "balcony_door",
      sill_height: 0,
      height: 2100,
      swing: "left_in",
      confidence: null,
    })
  })
  it("дверь в окно и в проём", () => {
    const o = opening("o1", "w1", 500, 900)
    expect(convertOpening(o, "window")).toMatchObject({ sill_height: 850, height: 1500 })
    expect(convertOpening(o, "arch")).toMatchObject({ swing: "none", height: 2100 })
  })
  it("тот же тип: размеры не трогаем", () => {
    const o = { ...opening("o1", "w1", 500, 900), height: 2300, confidence: 0.3 }
    expect(convertOpening(o, "door")).toEqual({ ...o, confidence: null })
  })
})

it("сомнительные проёмы берём из модели", () => {
  const m = flat(RECT, {
    openings: [
      { ...opening("o1", "w1", 500, 900), confidence: 0.4 },
      { ...opening("o2", "w2", 500, 900), confidence: 0.9 },
      opening("o3", "w3", 500, 900),
    ],
  })
  expect(unsure(m).map((o) => o.id)).toEqual(["o1"])
})

describe("fixesFor", () => {
  it("висячий конец дотягиваем до стены по своей оси", () => {
    const m = flat(RECT)
    m.walls.push(wall("w5", pt(3000, 0), pt(3000, 3700)))
    const next = run(m, "wall_dangling", "w5")
    expect(next.walls[4].end).toEqual(pt(3000, 4000))
    expect(next.walls.slice(0, 4)).toEqual(m.walls.slice(0, 4))
  })
  it("оси разошлись на пару сантиметров: сводим концы, стена с дверью остаётся", () => {
    const m = flat(RECT)
    // перегородка из двух кусков: у левого ось на 20 мм ниже, под ним стена вниз
    m.walls.push(wall("w5", pt(0, 2020), pt(3000, 2020)))
    m.walls.push(wall("w6", pt(3000, 2020), pt(3000, 4000)))
    m.walls.push(wall("w7", pt(3040, 2000), pt(6000, 2000)))
    m.openings.push(opening("o1", "w7", 500, 900))
    const [fix] = fixesFor(m, issue("wall_dangling", "w7"))
    expect(fix.label).toBe("Дотянуть до стены")
    const next = fix.apply(m)
    const w7 = next.walls.find((w) => w.id === "w7")!
    const others = next.walls.filter((w) => w.id !== "w7").flatMap((w) => [w.start, w.end])
    expect(others).toContainEqual(w7.start)
    expect(next.openings).toHaveLength(1)
  })
  it("далеко от стен: остаётся только убрать", () => {
    const m = flat(RECT)
    m.walls.push(wall("w5", pt(3000, 0), pt(3000, 1000)))
    const fixes = fixesFor(m, issue("wall_dangling", "w5"))
    expect(fixes.map((f) => f.label)).toEqual(["Убрать стену"])
    expect(fixes[0].apply(m).walls).toHaveLength(4)
  })
  it("короткая стена исчезает, соседние остаются соединены и ровные", () => {
    const poly = [
      pt(0, 0),
      pt(6000, 0),
      pt(6000, 4000),
      pt(3000, 4000),
      pt(3000, 4050),
      pt(0, 4050),
    ]
    const m = flat(poly)
    const next = run(m, "wall_short", "w4")
    expect(next.walls).toHaveLength(5)
    const ends = next.walls.map((w) => w.end)
    next.walls.forEach((w) => expect(ends).toContainEqual(w.start))
    expect(next.rooms[0].polygon).toHaveLength(5)
  })
  it("проём вплотную к углу сдвигаем, слишком широкий сужаем", () => {
    const m = flat(RECT, { openings: [opening("o1", "w1", 10, 900)] })
    expect(run(m, "opening_outside", "o1").openings[0]).toMatchObject({ offset: 50, width: 900 })
    m.openings = [{ ...opening("o1", "w2", 0, 4000), type: "arch" }]
    expect(run(m, "opening_outside", "o1").openings[0]).toMatchObject({ offset: 50, width: 3900 })
  })
  it("широкая дверь: проём без двери или ширина в пределах нормы", () => {
    const m = flat(RECT, { openings: [opening("o1", "w1", 1000, 1500)] })
    expect(run(m, "door_width", "o1").openings[0].type).toBe("arch")
    expect(run(m, "door_width", "o1", 1).openings[0]).toMatchObject({ offset: 1150, width: 1200 })
  })
  it("почти ровную стену выравниваем", () => {
    const m = flat([pt(0, 0), pt(6000, 30), pt(6000, 4000), pt(0, 4000)])
    const w = run(m, "wall_skew", "w1").walls[0]
    expect(w.start.y).toBe(w.end.y)
  })
  it("неизвестное замечание и пропавший элемент: исправлений нет", () => {
    const m = flat(RECT)
    expect(fixesFor(m, issue("wet_no_riser", "r1"))).toEqual([])
    expect(fixesFor(m, issue("wall_short", "нет"))).toEqual([])
  })
})
