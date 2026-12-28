import { describe, expect, it } from "vitest"

import { useEditor } from "../model/store"
import { scaleByWall, scaleModel, wallLength, type Model } from "."
import { RECT, flat, opening, pt } from "./test-model"

const withUnderlay = (m: Model, x: number, y: number): Model => ({
  ...m,
  meta: {
    ...m.meta,
    underlay: { key: "u", width_mm: 10000, offset: { x, y }, opacity: 0.5 },
  },
})
const integers = (m: Model) =>
  JSON.stringify([m.walls, m.openings, m.rooms.map((r) => r.polygon)]).match(/\d+\.\d+/g)

describe("масштаб по одной стене", () => {
  it("подложка едет вместе со стенами: точка картинки остаётся под своей стеной", () => {
    const m = withUnderlay(flat(RECT), -1500, 700)
    const next = scaleModel(m, 1.5)
    expect(next.meta.underlay).toMatchObject({ width_mm: 15000, offset: { x: -2250, y: 1050 } })
  })

  it("масштаб от начала стены: начало на месте, длина ровно та, что ввели", () => {
    const m = withUnderlay(flat(RECT.map((p) => pt(p.x + 333, p.y + 777))), 100, 200)
    const next = scaleByWall(m, "w1", 7777)
    expect(next.walls[0].start).toEqual(m.walls[0].start)
    expect(wallLength(next.walls[0])).toBe(7777)
    // доля ширины картинки, где стоит узел, не меняется
    const share = (x: Model) =>
      (x.walls[1].end.x - x.meta.underlay!.offset.x) / x.meta.underlay!.width_mm
    expect(share(next)).toBeCloseTo(share(m), 3)
  })

  it("контуры остаются замкнутыми и целыми при дробном коэффициенте", () => {
    const next = scaleByWall(flat(RECT), "w2", 3333)
    next.walls.forEach((w, i) => expect(w.end).toEqual(next.walls[(i + 1) % 4].start))
    expect(next.rooms[0].polygon).toEqual(next.walls.map((w) => w.start))
    expect(integers(next)).toBeNull()
  })

  it("проём у края стены не вылезает за неё после округления", () => {
    for (let L = 1000; L < 1400; L += 7) {
      const m = flat([pt(0, 0), pt(L, 0), pt(L, 4000), pt(0, 4000)], {
        openings: [opening("d1", "w1", L - 801, 801)],
      })
      for (const k of [0.753, 0.9, 1.0007, 1.3337]) {
        const next = scaleModel(m, k)
        const o = next.openings[0]
        expect(o.offset + o.width).toBeLessThanOrEqual(wallLength(next.walls[0]))
      }
    }
  })

  it("проём стоял не ближе 50 мм к углу и после сжатия стоит так же", () => {
    const m = flat(RECT, {
      openings: [opening("d1", "w1", 50, 900), opening("d2", "w1", 5050, 900)],
    })
    const next = scaleModel(m, 0.8)
    expect(next.openings[0].offset).toBe(50)
    const o = next.openings[1]
    expect(o.offset + o.width).toBe(wallLength(next.walls[0]) - 50)
  })

  it("туда и обратно: расхождение не больше 1 мм", () => {
    const m = withUnderlay(flat(RECT, { openings: [opening("d1", "w1", 1234, 877)] }), -1500, 700)
    const back = scaleModel(scaleModel(m, 1.37), 1 / 1.37)
    back.walls.forEach((w, i) => {
      expect(Math.abs(w.start.x - m.walls[i].start.x)).toBeLessThanOrEqual(1)
      expect(Math.abs(w.start.y - m.walls[i].start.y)).toBeLessThanOrEqual(1)
    })
    expect(Math.abs(back.openings[0].offset - 1234)).toBeLessThanOrEqual(1)
    expect(Math.abs(back.openings[0].width - 877)).toBeLessThanOrEqual(1)
    expect(Math.abs(back.meta.underlay!.offset.x + 1500)).toBeLessThanOrEqual(1)
  })

  it("толщина: снятая с картинки меняется вместе с планом, введённая руками нет", () => {
    const m = flat(RECT)
    m.walls[0] = { ...m.walls[0], thickness: 250, confidence: 0.9 }
    m.walls[1] = { ...m.walls[1], thickness: 60, confidence: 0.9 }
    const next = scaleModel(m, 0.8)
    expect(next.walls.map((w) => w.thickness)).toEqual([200, 50, 200, 200])
  })

  it("высоты не меняются", () => {
    const next = scaleModel(flat(RECT, { openings: [opening("d1", "w1", 1000, 900)] }), 0.5)
    expect(next.openings[0].height).toBe(2100)
    expect(next.meta.ceiling_height).toBe(2700)
  })

  it("отменяется одним шагом", () => {
    const m = withUnderlay(flat(RECT), -1500, 700)
    const s = useEditor.getState()
    s.load(m, 1, "draft")
    s.apply(scaleByWall(m, "w1", 7000))
    useEditor.getState().undo()
    expect(useEditor.getState().model).toEqual(m)
    expect(useEditor.getState().past).toHaveLength(0)
  })
})
