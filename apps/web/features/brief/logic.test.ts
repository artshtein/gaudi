import { readFileSync, statSync } from "node:fs"
import path from "node:path"

import { describe, expect, it } from "vitest"

import { apply, derived, isAnswered, pickPairs, resolve } from "./logic"
import type { BriefConfig } from "./types"

const PKG = path.resolve(__dirname, "../../../../packages/brief")
const cfg = JSON.parse(readFileSync(path.join(PKG, "brief.json"), "utf8")) as BriefConfig
type Family = {
  id: string
  answers: Record<string, unknown>
  plan: Record<string, unknown>
  derived: unknown
  visible: string[]
}
const families: Family[] = JSON.parse(
  readFileSync(path.join(PKG, "fixtures/families.expected.json"), "utf8"),
)

describe("логика анкеты совпадает с бэкендом", () => {
  it.each(families)("$id", ({ answers, plan, derived: d, visible }) => {
    expect(derived(answers, plan)).toEqual(d)
    expect(resolve(cfg, answers, plan).visible).toEqual(visible)
  })
})

describe("JSONLogic", () => {
  it("сравнение с null всегда false", () => {
    expect(apply({ "<=": [{ var: "derived.min_kid_age" }, 6] }, { derived: {} })).toBe(false)
  })
  it("in, if, !", () => {
    expect(apply({ in: ["sport", { var: "a" }] }, { a: ["sport"] })).toBe(true)
    expect(apply({ if: [false, 1, true, 2, 3] }, {})).toBe(2)
    expect(apply({ "!": [{ var: "a" }] }, { a: [] })).toBe(true)
  })
})

it("ребёнок без возраста: ответ о жильцах неполный", () => {
  const q = cfg.blocks.flatMap((b) => b.questions).find((x) => x.id === "q_people")!
  const adult = { role: "adult" }
  expect(isAnswered(q, [adult])).toBe(true)
  expect(isAnswered(q, [adult, { role: "child", age: null }])).toBe(false)
  expect(isAnswered(q, [adult, { role: "child", age: 0 }])).toBe(true)
  expect(isAnswered(q, [{ role: "child", age: 7 }])).toBe(false)
})

it("пары стилей: сначала с понравившимися", () => {
  expect(pickPairs(cfg, ["loft"])[0]).toEqual(["loft", "modern"])
  expect(pickPairs(cfg, [])).toHaveLength(3)
})

it("для каждого варианта с иллюстрацией есть файл в public", () => {
  const root = path.resolve(__dirname, "../../public")
  for (const block of cfg.blocks) {
    for (const q of block.questions) {
      if (!q.images) continue
      for (const option of q.options ?? []) {
        const image = option.image
        if (!image) throw new Error(`Нет изображения для ${q.id} / ${option.id}`)
        expect(statSync(path.join(root, image)).size).toBeGreaterThan(0)
      }
    }
  }
})
