import { readFileSync, readdirSync } from "node:fs"
import path from "node:path"

import { describe, expect, it } from "vitest"

import {
  insetPolygon,
  moveNode,
  normalize,
  polygonArea,
  recompute,
  scaleModel,
  setWallLength,
  snapPoint,
  totalArea,
  wallChain,
  wallLength,
} from "."

const FIXTURES = path.resolve(__dirname, "../../../../../packages/apartment-schema/fixtures")
const fixtures = readdirSync(FIXTURES)
  .filter((f) => f.endsWith(".json"))
  .map((f) => ({ name: f, ...JSON.parse(readFileSync(path.join(FIXTURES, f), "utf8")) }))

describe("площади совпадают с бэкендом", () => {
  it.each(fixtures)("$name", ({ model, total_area_m2 }) => {
    const before = normalize(model)
    const m = recompute(before)
    m.rooms.forEach((r, i) => expect(r.area_m2).toBeCloseTo(before.rooms[i].area_m2 ?? 0, 2))
    expect(totalArea(m)).toBeCloseTo(total_area_m2, 2)
  })
})

describe("геометрия", () => {
  it("отступ квадрата 4000 на 100 со всех сторон", () => {
    const sq = [
      { x: 0, y: 0 },
      { x: 4000, y: 0 },
      { x: 4000, y: 4000 },
      { x: 0, y: 4000 },
    ]
    expect(Math.abs(polygonArea(insetPolygon(sq, [100, 100, 100, 100])))).toBeCloseTo(3800 * 3800)
  })

  const m = normalize(fixtures.find((f) => f.name === "demo-2k-54.json")!.model)

  it("сдвиг узла двигает концы всех стен и вершины помещений", () => {
    const n = m.walls[0].end
    const to = { x: n.x + 200, y: n.y }
    const next = moveNode(m, n, to)
    const touched = m.walls.filter(
      (w) => (w.start.x === n.x && w.start.y === n.y) || (w.end.x === n.x && w.end.y === n.y),
    )
    expect(touched.length).toBeGreaterThan(1)
    for (const w of touched) {
      const nw = next.walls.find((x) => x.id === w.id)!
      expect([nw.start, nw.end]).toContainEqual(to)
    }
    expect(next.rooms.some((r) => r.polygon.some((p) => p.x === to.x && p.y === to.y))).toBe(true)
  })

  it("длина стены задаётся в мм и остаётся целой", () => {
    const w = m.walls[0]
    const next = setWallLength(m, w.id, wallLength(w) + 123)
    const nw = next.walls.find((x) => x.id === w.id)!
    expect(wallLength(nw)).toBe(wallLength(w) + 123)
    expect(Number.isInteger(nw.end.x) && Number.isInteger(nw.end.y)).toBe(true)
  })

  it("масштаб по известной длине стены", () => {
    const next = scaleModel(m, 2)
    expect(wallLength(next.walls[0])).toBe(wallLength(m.walls[0]) * 2)
    expect(next.walls[0].thickness).toBe(m.walls[0].thickness)
  })

  it("цепочка размеров режется проёмами", () => {
    const o = m.openings[0]
    const w = m.walls.find((x) => x.id === o.wall_id)!
    expect(wallChain(w, m.openings)).toEqual(
      expect.arrayContaining([0, o.offset, o.offset + o.width, wallLength(w)]),
    )
  })

  it("привязка к узлу и ортогонали", () => {
    const n = m.walls[0].start
    expect(snapPoint(m, { x: n.x + 30, y: n.y - 20 }, 50)).toEqual(n)
    expect(snapPoint(m, { x: 100003, y: 5040 }, 0, { x: 0, y: 5000 })).toEqual({
      x: 100000,
      y: 5000,
    })
  })
})
