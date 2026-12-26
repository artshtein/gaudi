import { describe, expect, it } from "vitest"

import { pinchView, zoomView, type View } from "./view"

const V: View = { x: 0, y: 0, w: 10000, h: 5000 }
const PX = 500 // 20 мм на пиксель
/** Где точка плана на экране. */
const screen = (v: View, p: { x: number; y: number }) => ({
  x: ((p.x - v.x) / v.w) * PX,
  y: ((p.y - v.y) / v.w) * PX,
})

describe("вид плана", () => {
  it("масштаб держит точку под курсором и не выходит за пределы", () => {
    const a = { x: 2000, y: 1000 }
    expect(screen(zoomView(V, 0.5, a), a)).toEqual(screen(V, a))
    expect(zoomView(V, 0.001, a).w).toBe(1500)
    expect(zoomView(V, 100, a).w).toBe(60000)
  })

  it("пальцы развели вдвое: план вдвое крупнее, точка между ними на месте", () => {
    const from: [{ x: number; y: number }, { x: number; y: number }] = [
      { x: 100, y: 100 },
      { x: 200, y: 100 },
    ]
    const v = pinchView(
      V,
      from,
      [
        { x: 50, y: 100 },
        { x: 250, y: 100 },
      ],
      { x: 3000, y: 2000 },
      PX,
    )
    expect(v.w).toBe(5000)
    expect(screen(v, { x: 3000, y: 2000 })).toEqual({ x: 150, y: 100 })
  })

  it("пальцы сдвинули вместе: план едет за ними без изменения масштаба", () => {
    const v = pinchView(
      V,
      [
        { x: 100, y: 100 },
        { x: 200, y: 100 },
      ],
      [
        { x: 130, y: 140 },
        { x: 230, y: 140 },
      ],
      { x: 3000, y: 2000 },
      PX,
    )
    expect(v.w).toBe(10000)
    expect(screen(v, { x: 3000, y: 2000 })).toEqual({ x: 180, y: 140 })
  })

  it("пальцы сошлись в точку: деления на ноль нет", () => {
    const p = { x: 100, y: 100 }
    const v = pinchView(V, [p, { x: 200, y: 100 }], [p, p], { x: 3000, y: 2000 }, PX)
    expect(Object.values(v).every(Number.isFinite)).toBe(true)
  })
})
