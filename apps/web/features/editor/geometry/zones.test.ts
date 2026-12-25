import { describe, expect, it } from "vitest"

import { useEditor } from "../model/store"
import { polygonArea, recompute, type Model, type Pt } from "."
import { RECT, U_SHAPE, flat, pt, room, wall } from "./test-model"
import { mergeDetected, splitRoom } from "./zones"

const area = (p: Pt[]) => Math.abs(polygonArea(p))
const total = (m: Model) => m.rooms.reduce((s, r) => s + (r.area_m2 ?? 0), 0)

function split(m: Model, a: Pt, b: Pt) {
  const r = splitRoom(m, "r1", a, b)
  if (!r.ok) throw new Error(r.reason)
  return r
}

describe("деление помещения на зоны", () => {
  it("прямоугольник: две зоны, площади складываются в исходную", () => {
    const m = recompute(flat(RECT))
    const { model, newId } = split(m, pt(2000, 1000), pt(2000, 3000))
    expect(model.rooms).toHaveLength(2)
    // большая часть сохраняет имя и id, вторая новая
    expect(model.rooms[0]).toMatchObject({ id: "r1", name: "Гостиная", number: "01" })
    expect(model.rooms[1]).toMatchObject({ id: newId, type: "other", number: "02" })
    // внутри 5800×3800, граница зон без толщины: 1900×3800 и 3900×3800
    expect(model.rooms[0].area_m2).toBe(14.82)
    expect(model.rooms[1].area_m2).toBe(7.22)
    expect(total(model)).toBeCloseTo(m.rooms[0].area_m2!, 2)
    expect(model.walls).toBe(m.walls)
  })

  it("направление линии не важно", () => {
    const m = flat(RECT)
    const a = split(m, pt(2000, 1000), pt(2000, 3000)).model
    const b = split(m, pt(2000, 3000), pt(2000, 1000)).model
    expect(a.rooms.map((r) => r.area_m2)).toEqual(b.rooms.map((r) => r.area_m2))
  })

  it("косая линия: координаты целые, площадь по осям сохраняется", () => {
    const { model } = split(flat(RECT), pt(1000, 500), pt(3333, 3500))
    const s = model.rooms.reduce((x, r) => x + area(r.polygon), 0)
    expect(Math.abs(s - area(RECT))).toBeLessThan(5000)
    for (const p of model.rooms.flatMap((r) => r.polygon))
      expect(Number.isInteger(p.x) && Number.isInteger(p.y)).toBe(true)
  })

  it("линия через вершины: диагональ без лишних точек", () => {
    const { model } = split(flat(RECT), pt(0, 0), pt(6000, 4000))
    expect(model.rooms.map((r) => r.polygon.length)).toEqual([3, 3])
    expect(area(model.rooms[0].polygon)).toBe(12_000_000)
  })

  it("одна вершина и одно ребро", () => {
    const { model } = split(flat(RECT), pt(0, 0), pt(3000, 4000))
    expect(model.rooms.map((r) => r.polygon.length).sort()).toEqual([3, 4])
    expect(model.rooms.reduce((s, r) => s + area(r.polygon), 0)).toBe(area(RECT))
  })

  it("вогнутое помещение: режется только та ножка, где провели линию", () => {
    const { model } = split(flat(U_SHAPE), pt(500, 4500), pt(2500, 4500))
    expect(model.rooms).toHaveLength(2)
    const areas = model.rooms.map((r) => area(r.polygon))
    expect(areas).toEqual([area(U_SHAPE) - 4_500_000, 4_500_000])
  })

  it("вогнутое помещение: линия вдоль полки идёт через внутренние углы", () => {
    const { model } = split(flat(U_SHAPE), pt(500, 3000), pt(2800, 3000))
    expect(model.rooms.map((r) => area(r.polygon))).toEqual([area(U_SHAPE) - 9_000_000, 9_000_000])
  })

  it("линия мимо помещения и линия по стене ничего не делят", () => {
    const m = flat(RECT)
    expect(splitRoom(m, "r1", pt(7000, 0), pt(7000, 4000))).toEqual({ ok: false, reason: "miss" })
    expect(splitRoom(m, "r1", pt(0, 0), pt(6000, 0))).toEqual({ ok: false, reason: "miss" })
    expect(splitRoom(m, "r1", pt(100, 100), pt(100, 100))).toEqual({ ok: false, reason: "miss" })
    // прямая задела бы вторую ножку, но сам отрезок в проёме между ножками
    expect(splitRoom(flat(U_SHAPE), "r1", pt(3500, 4500), pt(5500, 4500)).ok).toBe(false)
  })

  it("зона меньше 1 м² не создаётся", () => {
    expect(splitRoom(flat(RECT), "r1", pt(200, 0), pt(200, 4000))).toEqual({
      ok: false,
      reason: "small",
    })
  })

  it("стояк переходит в зону, где стоит", () => {
    const m = flat(RECT, {
      fixed: [
        {
          id: "f1",
          type: "riser_water",
          position: pt(500, 500),
          size: { w: 150, d: 150 },
          rotation: 0,
          wall_id: null,
          room_id: "r1",
        },
      ],
    })
    const { model, newId } = split(m, pt(2000, 1000), pt(2000, 3000))
    expect(model.fixed[0].room_id).toBe(newId)
  })

  it("отменяется одним шагом", () => {
    const m = recompute(flat(RECT))
    useEditor.getState().load(m, 1, "draft")
    useEditor.getState().apply(split(m, pt(2000, 1000), pt(2000, 3000)).model)
    useEditor.getState().undo()
    expect(useEditor.getState().model).toEqual(m)
    expect(useEditor.getState().past).toHaveLength(0)
  })
})

describe("«Найти помещения» и ручные зоны", () => {
  const zoned = split(recompute(flat(RECT)), pt(2000, 1000), pt(2000, 3000)).model

  it("контур, покрытый зонами, не сливается", () => {
    const r = mergeDetected(zoned, [RECT])
    expect(r.keptZones).toBe(2)
    expect(r.lostZones).toBe(0)
    expect(r.rooms.map((x) => x.polygon)).toEqual(zoned.rooms.map((x) => x.polygon))
    expect(r.rooms.map((x) => x.number)).toEqual(["01", "02"])
  })

  it("по просьбе клиента зоны сливаются, имя берётся у большей", () => {
    const r = mergeDetected(zoned, [RECT], { keepZones: false })
    expect(r.rooms).toHaveLength(1)
    expect(r.rooms[0]).toMatchObject({ id: "r1", name: "Гостиная", polygon: RECT })
  })

  it("одну зону удалили: контур снова одно помещение", () => {
    const m = { ...zoned, rooms: zoned.rooms.slice(0, 1) }
    const r = mergeDetected(m, [RECT])
    expect(r.rooms).toHaveLength(1)
    expect(r.keptZones).toBe(0)
  })

  it("контур изменился и зоны его не покрывают: одно помещение и честный счёт потерь", () => {
    const wider = [pt(0, 0), pt(8000, 0), pt(8000, 4000), pt(0, 4000)]
    const r = mergeDetected(zoned, [wider])
    expect(r.rooms).toHaveLength(1)
    expect(r.lostZones).toBe(2)
  })

  it("новая стена по границе зон: каждая зона становится помещением со своим именем", () => {
    const m = { ...zoned, walls: [...zoned.walls, wall("w5", pt(2000, 0), pt(2000, 4000))] }
    const left = [pt(0, 0), pt(2000, 0), pt(2000, 4000), pt(0, 4000)]
    const right = [pt(2000, 0), pt(6000, 0), pt(6000, 4000), pt(2000, 4000)]
    const r = mergeDetected(m, [left, right])
    expect(r.rooms.map((x) => x.id).sort()).toEqual(["r1", "r2"])
    expect(r.rooms.find((x) => x.id === "r1")!.polygon).toEqual(right)
    expect(r.keptZones + r.lostZones).toBe(0)
  })

  it("помещение разделили стеной: id не повторяются, вторая часть без типа", () => {
    const m = flat(RECT)
    const left = [pt(0, 0), pt(2000, 0), pt(2000, 4000), pt(0, 4000)]
    const right = [pt(2000, 0), pt(6000, 0), pt(6000, 4000), pt(2000, 4000)]
    const r = mergeDetected(m, [left, right])
    expect(new Set(r.rooms.map((x) => x.id)).size).toBe(2)
    expect(r.rooms.map((x) => x.type).sort()).toEqual(["living", "other"])
  })

  it("новые помещения получают разные id", () => {
    const m = { ...flat(RECT), rooms: [] }
    const far = RECT.map((p) => pt(p.x + 6000, p.y))
    const r = mergeDetected(m, [RECT, far])
    expect(new Set(r.rooms.map((x) => x.id)).size).toBe(2)
  })

  it("контур буквой «П»: помещение находит своё имя, хотя центр снаружи", () => {
    const m = flat(U_SHAPE, { rooms: [room("r7", U_SHAPE, { name: "Холл" })] })
    expect(mergeDetected(m, [U_SHAPE]).rooms[0]).toMatchObject({ id: "r7", name: "Холл" })
  })
})

describe("узлы стен в найденных контурах", () => {
  it("сервер отдаёт контур без Т-стыков, площадь от этого не меняется", () => {
    // верхняя сторона из двух стен разной толщины, стык посередине
    const m = flat(RECT)
    m.walls = [
      wall("a", pt(0, 0), pt(2500, 0)),
      wall("b", pt(2500, 0), pt(6000, 0)),
      ...m.walls.slice(1),
    ]
    const r = mergeDetected(m, [RECT])
    expect(r.rooms[0].polygon).toEqual([pt(0, 0), pt(2500, 0), ...RECT.slice(1)])
    expect(recompute({ ...m, rooms: r.rooms }).rooms[0].area_m2).toBe(22.04)
  })
})
