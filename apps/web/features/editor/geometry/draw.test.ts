import { describe, expect, it } from "vitest"

import { addWall, cursorAngle, moveNode, polarPoint, wallLength } from "."
import { RECT, flat, pt } from "./test-model"

describe("стена по длине и углу", () => {
  it("0° вправо, 90° вверх, 180° влево, 270° вниз", () => {
    const from = pt(1000, 1000)
    expect(polarPoint(from, 3215, 0)).toEqual(pt(4215, 1000))
    expect(polarPoint(from, 3215, 90)).toEqual(pt(1000, -2215))
    expect(polarPoint(from, 3215, 180)).toEqual(pt(-2215, 1000))
    expect(polarPoint(from, 3215, 270)).toEqual(pt(1000, 4215))
    expect(polarPoint(from, 3215, -90)).toEqual(pt(1000, 4215))
  })

  it("косая стена в целых мм, длина с точностью 1 мм", () => {
    for (const a of [17, 33.5, 45, 211]) {
      const end = polarPoint(pt(0, 0), 2777, a)
      expect(Number.isInteger(end.x) && Number.isInteger(end.y)).toBe(true)
      expect(Math.abs(wallLength({ start: pt(0, 0), end }) - 2777)).toBeLessThanOrEqual(1)
    }
  })

  it("угол курсора в той же системе, 0-359", () => {
    expect(cursorAngle(pt(0, 0), pt(100, 0))).toBe(0)
    expect(cursorAngle(pt(0, 0), pt(0, -100))).toBe(90)
    expect(cursorAngle(pt(0, 0), pt(0, 100))).toBe(270)
    expect(cursorAngle(pt(0, 0), pt(10000, 1))).toBe(0)
  })

  it("новая стена: толщина по типу, свой id, не короче 100 мм", () => {
    const m = flat(RECT)
    const r = addWall(m, pt(3000, 0), pt(3000, 4000), "partition")!
    expect(r.walls).toHaveLength(5)
    expect(r.walls[4]).toMatchObject({
      id: "w5",
      thickness: 100,
      kind: "partition",
      load_bearing: "no",
    })
    expect(addWall(m, pt(0, 0), pt(99, 0), "exterior")).toBeNull()
  })

  it("конец в пределах 5 мм от узла встаёт точно в узел, чтобы контур замкнулся", () => {
    const r = addWall(flat(RECT), pt(3000, 2000), pt(5996, 3998), "interior")!
    expect(r.walls[4].end).toEqual(pt(6000, 4000))
  })
})

describe("сдвиг узла и граница зон", () => {
  it("точка деления на стене остаётся на стене", () => {
    const m = flat(RECT)
    m.rooms = [
      { ...m.rooms[0], polygon: [pt(0, 0), pt(3000, 0), pt(3000, 4000), pt(0, 4000)] },
      {
        ...m.rooms[0],
        id: "r2",
        polygon: [pt(3000, 0), pt(6000, 0), pt(6000, 4000), pt(3000, 4000)],
      },
    ]
    // тянем стену вдоль оси: граница на месте
    const longer = moveNode(m, pt(6000, 0), pt(6500, 0))
    expect(longer.rooms[0].polygon[1]).toEqual(pt(3000, 0))
    // узел уходит вверх: граница поднимается вместе со стеной, у обеих зон одинаково
    const up = moveNode(m, pt(6000, 0), pt(6000, -600))
    expect(up.rooms[0].polygon[1].y).toBeLessThan(-290)
    expect(up.rooms[0].polygon[1]).toEqual(up.rooms[1].polygon[0])
  })
})
