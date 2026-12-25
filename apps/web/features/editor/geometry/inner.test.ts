import { readFileSync, readdirSync } from "node:fs"
import path from "node:path"

import { describe, expect, it } from "vitest"

import { normalize } from "."
import { innerChains, innerSpan, scaleByInner, visibleChains } from "./inner"
import { RECT, U_SHAPE, flat, pt, wall } from "./test-model"

const DIR = path.resolve(__dirname, "../../../../../packages/apartment-schema/fixtures")
const read = (f: string) => JSON.parse(readFileSync(path.join(DIR, f), "utf8"))
const names = readdirSync(DIR).filter((f) => f.endsWith(".json"))

describe("внутренние размеры", () => {
  it.each(names)("%s: те же числа, что на листе", (f) => {
    const chains = innerChains(normalize(read(f).model))
    expect(chains.map((c) => ({ room: c.roomId, marks: c.marks }))).toEqual(read(`dim-chains/${f}`))
  })

  it("комната 6×4 м по осям внутри меньше на толщину стены", () => {
    const totals = innerChains(flat(RECT)).map((c) => c.marks.at(-1))
    expect(totals).toEqual([5800, 3800, 5800, 3800])
  })

  it("одинаковый размер у противоположной стены не повторяется", () => {
    const shown = visibleChains(innerChains(flat(RECT)))
    expect(shown.map((c) => c.marks.at(-1)).sort()).toEqual([3800, 5800])
    // у буквы «П» обе ножки по 2800: один размер, остальные разные
    const all = innerChains(flat(U_SHAPE))
    expect(visibleChains(all).length).toBeLessThan(all.length)
  })
})

describe("масштаб по внутреннему размеру", () => {
  it.each([3000, 5799, 5801, 7123, 14_000])("%i мм выходит точно", (length) => {
    const next = scaleByInner(flat(RECT), "w1", length)
    expect(innerSpan(next, "w1")!.length).toBe(length)
    expect(next.walls[0].start).toEqual(RECT[0])
    expect(next.walls.every((w) => w.thickness === 200)).toBe(true)
  })

  it("на настоящей планировке выходит точно при любой длине", () => {
    const m = normalize(read("demo-2k-54.json").model)
    // w2 начинается не в углу помещения: обе вершины округляются сами, возможен 1 мм
    for (const [id, tolerance] of [
      ["w1", 0],
      ["w2", 1],
    ] as const)
      for (let length = 1000; length < 12_000; length += 37) {
        const got = innerSpan(scaleByInner(m, id, length), id)!.length
        expect(Math.abs(got - length), `${id}, ${length} мм`).toBeLessThanOrEqual(tolerance)
      }
  })

  it("узел перегородки с другой стороны стены размер не режет", () => {
    // у комнаты 6×4 на стене w1 узел: раньше предлагали 3900 вместо 5800, и верный план раздувало
    const m = flat([pt(0, 0), pt(4000, 0), ...RECT.slice(1)], { walls: flat(RECT).walls })
    expect(innerSpan(m, "w1")!.length).toBe(5800)
    expect(scaleByInner(m, "w1", 5800)).toBe(m)
    const demo = normalize(read("demo-2k-54.json").model)
    // низ спальни собран из w7 и w4
    for (const id of ["w4", "w7"])
      expect(innerChains(demo).some((c) => c.wallIds.includes(id) && c.marks.at(-1) === 3200)).toBe(
        true,
      )
  })

  it("у распознанных стен толщина масштабируется вместе с планом", () => {
    const m = flat(RECT)
    const seen = { ...m, walls: m.walls.map((w) => ({ ...w, confidence: 0.9 })) }
    const next = scaleByInner(seen, "w1", 11_600)
    expect(innerSpan(next, "w1")!.length).toBe(11_600)
    expect(next.walls[0].thickness).toBe(400)
  })

  it("без помещения рядом внутреннего размера нет", () => {
    const m = flat(RECT)
    const alone = { ...m, walls: [...m.walls, wall("w9", pt(9000, 0), pt(9000, 4000))] }
    expect(innerSpan(alone, "w9")).toBeNull()
    expect(scaleByInner(alone, "w9", 5000)).toBe(alone)
  })
})
