import { describe, expect, it } from "vitest"

import { FIXED, KITCHEN_UPPER, PARTITION, RISER, WALL, boxColor, furnitureColor } from "./palette"

describe("boxColor", () => {
  it("цвет по виду коробки", () => {
    expect(boxColor("wall", "w0")).toBe(WALL)
    expect(boxColor("partition", "p1")).toBe(PARTITION)
    expect(boxColor("fixed", "riser_sewer")).toBe(RISER)
    expect(boxColor("fixed", "radiator")).toBe(FIXED)
    expect(boxColor("kitchen_upper", "kitchen_base")).toBe(KITCHEN_UPPER)
    expect(boxColor("furniture", "sofa")).toBe(furnitureColor("sofa"))
  })
})
