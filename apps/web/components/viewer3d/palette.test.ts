import { describe, expect, it } from "vitest"

import {
  FINISH,
  FIXED,
  KITCHEN_UPPER,
  PARTITION,
  RISER,
  WALL,
  boxColor,
  floorColor,
  furnitureColor,
} from "./palette"

describe("boxColor", () => {
  it("цвет по виду коробки", () => {
    expect(boxColor("wall", "w0")).toBe(WALL)
    expect(boxColor("partition", "p1")).toBe(PARTITION)
    expect(boxColor("fixed", "riser_sewer")).toBe(RISER)
    expect(boxColor("fixed", "radiator")).toBe(FIXED)
    expect(boxColor("kitchen_upper", "kitchen_base")).toBe(KITCHEN_UPPER)
    expect(boxColor("furniture", "sofa")).toBe(furnitureColor("sofa"))
  })

  it("цвет из проекта главнее палитры", () => {
    expect(boxColor("finish", "accent", "#a0b1c2")).toBe("#a0b1c2")
    expect(boxColor("finish", "main", null)).toBe(FINISH)
    expect(boxColor("wall", "w0", undefined)).toBe(WALL)
    expect(floorColor("living", "#d8c3a0")).toBe("#d8c3a0")
    expect(floorColor("bathroom", null)).toBe(floorColor("bathroom"))
  })
})
